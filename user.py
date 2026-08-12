import sqlite3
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

def update_user(db_conn, user_id, display_name=None, password=None):
    """Update user's display name or password."""
    updates = []
    params = []
    
    if display_name is not None and display_name.strip() != "":
        updates.append("display_name = ?")
        params.append(display_name.strip())
        
    if password is not None and password != "":
        updates.append("password_hash = ?")
        params.append(generate_password_hash(password))

    if not updates:
        return False
        
    params.append(user_id)
    query = f"UPDATE users SET {', '.join(updates)} WHERE id = ?"
    
    cursor = db_conn.cursor()
    cursor.execute(query, tuple(params))
    db_conn.commit()
    return cursor.rowcount > 0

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

def get_all_users(db_conn):
    """Retrieve all family users (for admin management)."""
    cursor = db_conn.cursor()
    cursor.execute("SELECT id, username, display_name, is_active, is_admin, created_at FROM users ORDER BY id ASC")
    return cursor.fetchall()
