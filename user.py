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

def format_bytes_human(size):
    """Format bytes into human-readable string."""
    if size <= 0:
        return "0 B"
    if size < 1024:
        return f"{size} B"
    elif size < 1024 * 1024:
        return f"{size / 1024:.1f} KB"
    elif size < 1024 * 1024 * 1024:
        return f"{size / (1024 * 1024):.1f} MB"
    else:
        return f"{size / (1024 * 1024 * 1024):.1f} GB"

def get_dashboard_summary(storage_dir, db_conn, user_id=None, is_admin=False):
    """
    Calculate detailed storage disk usage statistics, system vs family cloud breakdown,
    file category sizes, and per-user family member storage statistics.
    Extremely lightweight for 2 GB RAM hardware.
    """
    try:
        total_b, total_used_b, free_b = shutil.disk_usage(storage_dir)
    except Exception:
        total_b, total_used_b, free_b = 64 * 1024**3, 0, 64 * 1024**3

    cursor = db_conn.cursor()

    # Query total family cloud user files storage (sum of file_size in bytes)
    cursor.execute("SELECT COALESCE(SUM(file_size), 0) FROM files")
    total_cloud_files_b = cursor.fetchone()[0]

    # Non-cloud system & apps usage = total_used_b - total_cloud_files_b
    system_apps_b = max(0, total_used_b - total_cloud_files_b)

    # Calculate percentage breakdown of total device storage
    system_pct = round((system_apps_b / total_b) * 100, 1) if total_b > 0 else 0.0
    cloud_pct = round((total_cloud_files_b / total_b) * 100, 1) if total_b > 0 else 0.0
    free_pct = max(0.0, round(100.0 - system_pct - cloud_pct, 1))

    # Category size breakdown (photos, videos, files/documents)
    if is_admin:
        cursor.execute("""
            SELECT 
                COALESCE(SUM(CASE WHEN file_type IN ('photo', 'image') THEN file_size ELSE 0 END), 0) as photos_bytes,
                COALESCE(SUM(CASE WHEN file_type IN ('photo', 'image') THEN 1 ELSE 0 END), 0) as photos_count,
                COALESCE(SUM(CASE WHEN file_type = 'video' THEN file_size ELSE 0 END), 0) as videos_bytes,
                COALESCE(SUM(CASE WHEN file_type = 'video' THEN 1 ELSE 0 END), 0) as videos_count,
                COALESCE(SUM(CASE WHEN file_type NOT IN ('photo', 'image', 'video') THEN file_size ELSE 0 END), 0) as docs_bytes,
                COALESCE(SUM(CASE WHEN file_type NOT IN ('photo', 'image', 'video') THEN 1 ELSE 0 END), 0) as docs_count,
                COUNT(*) as total_count
            FROM files
        """)
    else:
        cursor.execute("""
            SELECT 
                COALESCE(SUM(CASE WHEN file_type IN ('photo', 'image') THEN file_size ELSE 0 END), 0) as photos_bytes,
                COALESCE(SUM(CASE WHEN file_type IN ('photo', 'image') THEN 1 ELSE 0 END), 0) as photos_count,
                COALESCE(SUM(CASE WHEN file_type = 'video' THEN file_size ELSE 0 END), 0) as videos_bytes,
                COALESCE(SUM(CASE WHEN file_type = 'video' THEN 1 ELSE 0 END), 0) as videos_count,
                COALESCE(SUM(CASE WHEN file_type NOT IN ('photo', 'image', 'video') THEN file_size ELSE 0 END), 0) as docs_bytes,
                COALESCE(SUM(CASE WHEN file_type NOT IN ('photo', 'image', 'video') THEN 1 ELSE 0 END), 0) as docs_count,
                COUNT(*) as total_count
            FROM files
            WHERE user_id = ? OR is_shared = 1
        """, (user_id,))

    cat_row = cursor.fetchone()

    photos_b = cat_row[0]
    photos_cnt = cat_row[1]
    videos_b = cat_row[2]
    videos_cnt = cat_row[3]
    docs_b = cat_row[4]
    docs_cnt = cat_row[5]
    total_files_count = cat_row[6]

    # Detailed per-user family member breakdown for admins
    user_breakdown = []
    if is_admin:
        cursor.execute("""
            SELECT u.id, u.username, u.display_name, u.is_admin, u.is_active,
                   COUNT(f.id) as total_files,
                   COALESCE(SUM(f.file_size), 0) as total_bytes,
                   COALESCE(SUM(CASE WHEN f.file_type IN ('photo', 'image') THEN 1 ELSE 0 END), 0) as photos_cnt,
                   COALESCE(SUM(CASE WHEN f.file_type = 'video' THEN 1 ELSE 0 END), 0) as videos_cnt,
                   COALESCE(SUM(CASE WHEN f.file_type NOT IN ('photo', 'image', 'video') THEN 1 ELSE 0 END), 0) as docs_cnt
            FROM users u
            LEFT JOIN files f ON u.id = f.user_id
            GROUP BY u.id
            ORDER BY total_bytes DESC, u.id ASC
        """)
        user_rows = cursor.fetchall()
        for row in user_rows:
            u_bytes = row['total_bytes']
            u_pct = round((u_bytes / total_cloud_files_b) * 100, 1) if total_cloud_files_b > 0 else 0.0
            user_breakdown.append({
                'id': row['id'],
                'username': row['username'],
                'display_name': row['display_name'],
                'is_admin': bool(row['is_admin']),
                'is_active': bool(row['is_active']),
                'total_files': row['total_files'],
                'total_bytes': u_bytes,
                'total_formatted': format_bytes_human(u_bytes),
                'photos_count': row['photos_cnt'],
                'videos_count': row['videos_cnt'],
                'docs_count': row['docs_cnt'],
                'percent_of_cloud': u_pct
            })

    return {
        'total_storage': format_bytes_human(total_b),
        'total_used_storage': format_bytes_human(total_used_b),
        'free_storage': format_bytes_human(free_b),
        'cloud_files_storage': format_bytes_human(total_cloud_files_b),
        'system_apps_storage': format_bytes_human(system_apps_b),
        'system_pct': system_pct,
        'cloud_pct': cloud_pct,
        'free_pct': free_pct,
        'files_count': total_files_count,
        'photos_count': photos_cnt,
        'photos_storage': format_bytes_human(photos_b),
        'videos_count': videos_cnt,
        'videos_storage': format_bytes_human(videos_b),
        'docs_count': docs_cnt,
        'docs_storage': format_bytes_human(docs_b),
        'user_breakdown': user_breakdown
    }
