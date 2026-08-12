import sqlite3
import shutil
import os
from werkzeug.security import generate_password_hash, check_password_hash

def create_user(db_conn, username, password, display_name=None, is_admin=0, is_active=1):
    """
    Creates a new family user account with secure password hashing.
    Returns the newly created user ID or raises ValueError.
    """
    username = username.strip().lower()
    if not username:
        raise ValueError("Username cannot be empty")
    if not password:
        raise ValueError("Password cannot be empty")
    
    display_name = display_name.strip() if display_name else username
    password_hash = generate_password_hash(password)

    try:
        cursor = db_conn.cursor()
        cursor.execute(
            """INSERT INTO users (username, password_hash, display_name, is_admin, is_active)
               VALUES (?, ?, ?, ?, ?)""",
            (username, password_hash, display_name, 1 if is_admin else 0, 1 if is_active else 0)
        )
        db_conn.commit()
        return cursor.lastrowid
    except sqlite3.IntegrityError:
        db_conn.rollback()
        raise ValueError(f"Username '{username}' already exists")
    except Exception as e:
        db_conn.rollback()
        raise e

def get_user_by_username(db_conn, username):
    """Fetch user record by username."""
    if not username:
        return None
    cursor = db_conn.cursor()
    cursor.execute("SELECT * FROM users WHERE username = ?", (username.strip().lower(),))
    return cursor.fetchone()

def get_user_by_id(db_conn, user_id):
    """Fetch user record by ID."""
    if not user_id:
        return None
    cursor = db_conn.cursor()
    cursor.execute("SELECT * FROM users WHERE id = ?", (user_id,))
    return cursor.fetchone()

def username_exists(db_conn, username):
    """Check if username exists in database."""
    return get_user_by_username(db_conn, username) is not None

def verify_password(stored_hash, raw_password):
    """Safely verify raw password against stored Werkzeug password hash."""
    if not stored_hash or not raw_password:
        return False
    return check_password_hash(stored_hash, raw_password)

def update_user(db_conn, user_id, display_name=None, password=None, is_active=None):
    """Update user's profile info, password, or active status."""
    updates = []
    params = []
    
    if display_name is not None and display_name.strip() != "":
        updates.append("display_name = ?")
        params.append(display_name.strip())
        
    if password is not None and password != "":
        updates.append("password_hash = ?")
        params.append(generate_password_hash(password))

    if is_active is not None:
        updates.append("is_active = ?")
        params.append(1 if is_active else 0)

    if not updates:
        return False
        
    params.append(user_id)
    query = f"UPDATE users SET {', '.join(updates)} WHERE id = ?"
    
    cursor = db_conn.cursor()
    cursor.execute(query, tuple(params))
    db_conn.commit()
    return cursor.rowcount > 0

def change_user_password(db_conn, user_id, current_password, new_password):
    """Change user password after verifying the current password."""
    user = get_user_by_id(db_conn, user_id)
    if not user:
        raise ValueError("User not found")
    if not verify_password(user['password_hash'], current_password):
        raise ValueError("Current password is incorrect")
    if not new_password:
        raise ValueError("New password cannot be empty")
        
    return update_user(db_conn, user_id, password=new_password)

def deactivate_user(db_conn, user_id):
    """Deactivate a user account (sets is_active = 0)."""
    cursor = db_conn.cursor()
    cursor.execute("UPDATE users SET is_active = 0 WHERE id = ?", (user_id,))
    db_conn.commit()
    return cursor.rowcount > 0

def activate_user(db_conn, user_id):
    """Activate a user account (sets is_active = 1)."""
    cursor = db_conn.cursor()
    cursor.execute("UPDATE users SET is_active = 1 WHERE id = ?", (user_id,))
    db_conn.commit()
    return cursor.rowcount > 0

def delete_user(db_conn, user_id, requesting_user_id):
    """
    Deletes a family member account with safety checks.
    Cannot delete self or the main admin account (ID 1).
    """
    if user_id == requesting_user_id:
        raise ValueError("You cannot delete your own account")
        
    target = get_user_by_id(db_conn, user_id)
    if not target:
        raise ValueError("User not found")
        
    if target['id'] == 1 or (target['is_admin'] and target['username'] == 'admin'):
        raise ValueError("The primary administrator account cannot be deleted")

    cursor = db_conn.cursor()
    cursor.execute("DELETE FROM users WHERE id = ?", (user_id,))
    db_conn.commit()
    return cursor.rowcount > 0

def get_all_users(db_conn):
    """Retrieve all family users (for admin management)."""
    cursor = db_conn.cursor()
    cursor.execute("SELECT id, username, display_name, is_active, is_admin, created_at FROM users ORDER BY id ASC")
    return cursor.fetchall()

def get_dashboard_summary(storage_dir, db_conn, user_id=None, is_admin=False):
    """
    Calculate storage disk usage statistics and item counts for files, photos, videos.
    Extremely lightweight for 2 GB RAM hardware.
    """
    # Disk Usage
    try:
        total_b, used_b, free_b = shutil.disk_usage(storage_dir)
    except Exception:
        total_b, used_b, free_b = 64 * 1024**3, 0, 64 * 1024**3

    def format_size(bytes_val):
        gb = bytes_val / (1024 ** 3)
        if gb >= 1.0:
            return f"{gb:.1f} GB"
        mb = bytes_val / (1024 ** 2)
        return f"{mb:.1f} MB"

    # Item counts from SQLite files table
    cursor = db_conn.cursor()
    if is_admin:
        cursor.execute("SELECT file_type, COUNT(*) as cnt FROM files GROUP BY file_type")
    else:
        cursor.execute("SELECT file_type, COUNT(*) as cnt FROM files WHERE user_id = ? OR is_shared = 1 GROUP BY file_type", (user_id,))
        
    type_counts = dict(cursor.fetchall())
    
    # Query total files count
    if is_admin:
        cursor.execute("SELECT COUNT(*) FROM files")
    else:
        cursor.execute("SELECT COUNT(*) FROM files WHERE user_id = ? OR is_shared = 1", (user_id,))
        
    total_files_count = cursor.fetchone()[0]

    return {
        'total_storage': format_size(total_b),
        'used_storage': format_size(used_b),
        'free_storage': format_size(free_b),
        'files_count': total_files_count,
        'photos_count': type_counts.get('photo', 0) + type_counts.get('image', 0),
        'videos_count': type_counts.get('video', 0)
    }
