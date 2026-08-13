import os
import uuid
import mimetypes
from werkzeug.utils import secure_filename
from database import get_db

CHUNK_SIZE = 64 * 1024  # 64 KB streaming chunk size (low RAM footprint for 2 GB RAM)

def get_user_base_dir(storage_dir, user_id):
    """
    Returns absolute path to user's root storage directory: storage/users/<user_id>/
    Ensures directory exists.
    """
    user_dir = os.path.abspath(os.path.join(storage_dir, 'users', str(user_id)))
    os.makedirs(os.path.join(user_dir, 'files'), exist_ok=True)
    os.makedirs(os.path.join(user_dir, 'photos'), exist_ok=True)
    os.makedirs(os.path.join(user_dir, 'videos'), exist_ok=True)
    return user_dir

def validate_safe_path(base_dir, relative_path):
    """
    Protects against path traversal attacks (../, absolute paths, null bytes).
    Ensures target path stays strictly inside base_dir.
    Raises PermissionError if path traversal is detected.
    """
    if not relative_path:
        return os.path.realpath(base_dir)

    # Check for null bytes or control characters
    if '\x00' in relative_path:
        raise PermissionError("Access Denied: Null byte detected in path.")
    
    canonical_base = os.path.realpath(base_dir)
    target_path = os.path.realpath(os.path.join(canonical_base, relative_path))

    if not (target_path == canonical_base or target_path.startswith(canonical_base + os.sep)):
        raise PermissionError("Access Denied: Path traversal attempt detected.")

    return target_path

def sanitize_filename_input(original_name):
    """Sanitize client-provided filename using secure_filename with safe fallback."""
    if not original_name:
        return f"unnamed_{uuid.uuid4().hex[:8]}"
    
    clean_name = secure_filename(original_name.strip())
    if not clean_name:
        clean_name = f"file_{uuid.uuid4().hex[:8]}"
    return clean_name

def determine_file_category(mime_type, filename):
    """Classify file into 'photo', 'video', or 'file'."""
    ext = os.path.splitext(filename)[1].lower()
    
    if (mime_type and mime_type.startswith('image/')) or ext in ['.jpg', '.jpeg', '.png', '.gif', '.webp', '.bmp', '.svg', '.heic']:
        return 'photo'
    elif (mime_type and mime_type.startswith('video/')) or ext in ['.mp4', '.mkv', '.avi', '.mov', '.webm', '.3gp', '.flv']:
        return 'video'
    else:
        return 'file'

def save_uploaded_file(db_conn, storage_dir, user_id, file_obj, folder_id=None):
    """
    Streams uploaded file to disk and records metadata in SQLite.
    Does NOT load entire file into RAM (suitable for Samsung M01 Core 2 GB RAM).
    """
    if folder_id is not None:
        cursor = db_conn.cursor()
        cursor.execute("SELECT id FROM folders WHERE id = ? AND user_id = ?", (folder_id, user_id))
        if not cursor.fetchone():
            raise ValueError("Target folder not found or access denied.")

    raw_name = file_obj.filename or "unnamed_file"
    clean_name = sanitize_filename_input(raw_name)
    
    mime_type = file_obj.mimetype or mimetypes.guess_type(clean_name)[0] or 'application/octet-stream'
    category = determine_file_category(mime_type, clean_name)
    
    user_base = get_user_base_dir(storage_dir, user_id)
    target_folder_dir = os.path.join(user_base, f"{category}s")  # files, photos, or videos
    os.makedirs(target_folder_dir, exist_ok=True)

    # Generate unique stored filename to prevent collisions on filesystem
    unique_prefix = uuid.uuid4().hex[:12]
    stored_name = f"{unique_prefix}_{clean_name}"
    
    full_target_path = validate_safe_path(target_folder_dir, stored_name)
    
    # Stream file to disk in 64 KB chunks
    file_size = 0
    with open(full_target_path, 'wb') as dst:
        while True:
            chunk = file_obj.read(CHUNK_SIZE)
            if not chunk:
                break
            dst.write(chunk)
            file_size += len(chunk)

    # Store relative path from user root
    rel_path = os.path.relpath(full_target_path, user_base)

    cursor = db_conn.cursor()
    cursor.execute(
        """INSERT INTO files (user_id, original_name, stored_name, file_path, file_size, file_type, mime_type, folder_id)
           VALUES (?, ?, ?, ?, ?, ?, ?, ?)""",
        (user_id, clean_name, stored_name, rel_path, file_size, category, mime_type, folder_id)
    )
    db_conn.commit()
    return cursor.lastrowid

def create_folder(db_conn, user_id, name, parent_id=None):
    """Create a new folder for the user."""
    name = name.strip()
    if not name:
        raise ValueError("Folder name cannot be empty")
    
    cursor = db_conn.cursor()
    if parent_id:
        cursor.execute("SELECT id FROM folders WHERE id = ? AND user_id = ?", (parent_id, user_id))
        if not cursor.fetchone():
            raise ValueError("Parent folder not found or access denied")
        cursor.execute("SELECT id FROM folders WHERE user_id = ? AND parent_id = ? AND name = ?", (user_id, parent_id, name))
    else:
        cursor.execute("SELECT id FROM folders WHERE user_id = ? AND parent_id IS NULL AND name = ?", (user_id, name))
        
    if cursor.fetchone():
        raise ValueError(f"A folder named '{name}' already exists here")

    cursor.execute(
        "INSERT INTO folders (name, parent_id, user_id) VALUES (?, ?, ?)",
        (name, parent_id, user_id)
    )
    db_conn.commit()
    return cursor.lastrowid

def rename_folder(db_conn, user_id, folder_id, new_name):
    """Rename a folder."""
    new_name = new_name.strip()
    if not new_name:
        raise ValueError("Folder name cannot be empty")

    cursor = db_conn.cursor()
    cursor.execute("UPDATE folders SET name = ? WHERE id = ? AND user_id = ?", (new_name, folder_id, user_id))
    db_conn.commit()
    return cursor.rowcount > 0

def delete_folder(db_conn, user_id, folder_id):
    """
    Deletes an EMPTY folder.
    Raises ValueError if folder contains files or subfolders.
    """
    cursor = db_conn.cursor()
    
    # Verify folder ownership
    cursor.execute("SELECT id, name FROM folders WHERE id = ? AND user_id = ?", (folder_id, user_id))
    folder = cursor.fetchone()
    if not folder:
        raise ValueError("Folder not found")

    # Check for subfolders
    cursor.execute("SELECT COUNT(*) FROM folders WHERE parent_id = ? AND user_id = ?", (folder_id, user_id))
    subfolders_count = cursor.fetchone()[0]

    # Check for files
    cursor.execute("SELECT COUNT(*) FROM files WHERE folder_id = ? AND user_id = ?", (folder_id, user_id))
    files_count = cursor.fetchone()[0]

    if subfolders_count > 0 or files_count > 0:
        raise ValueError(f"Folder '{folder['name']}' is not empty. Please delete or move contents first.")

    cursor.execute("DELETE FROM folders WHERE id = ? AND user_id = ?", (folder_id, user_id))
    db_conn.commit()
    return True

def delete_file(db_conn, storage_dir, user_id, file_id):
    """
    Deletes physical file from disk and removes SQLite metadata.
    Enforces user ownership check.
    """
    cursor = db_conn.cursor()
    cursor.execute("SELECT * FROM files WHERE id = ? AND user_id = ?", (file_id, user_id))
    file_record = cursor.fetchone()
    
    if not file_record:
        raise ValueError("File not found or access denied")

    user_base = get_user_base_dir(storage_dir, user_id)
    file_path = validate_safe_path(user_base, file_record['file_path'])

    if os.path.exists(file_path):
        os.remove(file_path)

    cursor.execute("DELETE FROM files WHERE id = ? AND user_id = ?", (file_id, user_id))
    db_conn.commit()
    return True

def rename_file(db_conn, user_id, file_id, new_name):
    """Rename original_name of a file in database metadata."""
    clean_name = sanitize_filename_input(new_name)
    cursor = db_conn.cursor()
    cursor.execute("UPDATE files SET original_name = ?, updated_at = CURRENT_TIMESTAMP WHERE id = ? AND user_id = ?", (clean_name, file_id, user_id))
    db_conn.commit()
    return cursor.rowcount > 0

def get_file_record(db_conn, user_id, file_id):
    """Fetch file record ensuring ownership."""
    cursor = db_conn.cursor()
    cursor.execute("SELECT * FROM files WHERE id = ? AND user_id = ?", (file_id, user_id))
    return cursor.fetchone()

def get_user_photos(db_conn, user_id):
    """Fetch all photos belonging to user_id."""
    cursor = db_conn.cursor()
    cursor.execute("SELECT * FROM files WHERE user_id = ? AND file_type = 'photo' ORDER BY created_at DESC", (user_id,))
    return cursor.fetchall()

def get_user_videos(db_conn, user_id):
    """Fetch all videos belonging to user_id."""
    cursor = db_conn.cursor()
    cursor.execute("SELECT * FROM files WHERE user_id = ? AND file_type = 'video' ORDER BY created_at DESC", (user_id,))
    return cursor.fetchall()

def get_folder_contents(db_conn, user_id, folder_id=None):
    """
    Fetch subfolders and files inside folder_id for user_id.
    If folder_id is None, fetches root items.
    """
    cursor = db_conn.cursor()
    
    if folder_id:
        cursor.execute("SELECT * FROM folders WHERE parent_id = ? AND user_id = ? ORDER BY name ASC", (folder_id, user_id))
        subfolders = cursor.fetchall()
        
        cursor.execute("SELECT * FROM files WHERE folder_id = ? AND user_id = ? ORDER BY original_name ASC", (folder_id, user_id))
        files = cursor.fetchall()
    else:
        cursor.execute("SELECT * FROM folders WHERE parent_id IS NULL AND user_id = ? ORDER BY name ASC", (user_id,))
        subfolders = cursor.fetchall()
        
        cursor.execute("SELECT * FROM files WHERE folder_id IS NULL AND user_id = ? ORDER BY original_name ASC", (user_id,))
        files = cursor.fetchall()

    return subfolders, files

def get_breadcrumbs(db_conn, user_id, folder_id=None):
    """Return list of parent folders for navigation breadcrumbs."""
    breadcrumbs = []
    curr_id = folder_id
    cursor = db_conn.cursor()

    while curr_id:
        cursor.execute("SELECT id, name, parent_id FROM folders WHERE id = ? AND user_id = ?", (curr_id, user_id))
        row = cursor.fetchone()
        if not row:
            break
        breadcrumbs.insert(0, row)
        curr_id = row['parent_id']

    return breadcrumbs

def format_bytes(size):
    """Format bytes into readable string."""
    if size < 1024:
        return f"{size} B"
    elif size < 1024 * 1024:
        return f"{size / 1024:.1f} KB"
    elif size < 1024 * 1024 * 1024:
        return f"{size / (1024 * 1024):.1f} MB"
    else:
        return f"{size / (1024 * 1024 * 1024):.1f} GB"
