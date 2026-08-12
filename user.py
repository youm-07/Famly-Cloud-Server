import sqlite3
from werkzeug.security import generate_password_hash, check_password_hash

def create_user(db_conn, username, password=None, display_name=None, is_admin=0, google_sub=None, email=None, picture=None, is_active=1):
    """
    Creates a new user account (Local, Google-linked, or both).
    Returns the newly created user ID.
    """
    username = username.strip().lower()
    if not username:
        raise ValueError("Username cannot be empty")
    
    password_hash = generate_password_hash(password) if password else None
    display_name = display_name.strip() if display_name else username

    try:
        cursor = db_conn.cursor()
        cursor.execute(
            """INSERT INTO users (username, password_hash, display_name, email, google_sub, picture, is_admin, is_active)
               VALUES (?, ?, ?, ?, ?, ?, ?, ?)""",
            (username, password_hash, display_name, email, google_sub, picture, 1 if is_admin else 0, 1 if is_active else 0)
        )
        db_conn.commit()
        return cursor.lastrowid
    except sqlite3.IntegrityError as e:
        db_conn.rollback()
        if "google_sub" in str(e):
            raise ValueError(f"Google account is already linked to another user.")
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

def get_user_by_google_sub(db_conn, google_sub):
    """Fetch user record by Google subject ID (permanent unique identifier)."""
    if not google_sub:
        return None
    cursor = db_conn.cursor()
    cursor.execute("SELECT * FROM users WHERE google_sub = ?", (str(google_sub),))
    return cursor.fetchone()

def username_exists(db_conn, username):
    """Check if username exists in database."""
    return get_user_by_username(db_conn, username) is not None

def verify_password(stored_hash, raw_password):
    """Safely verify raw password against stored Werkzeug password hash."""
    if not stored_hash or not raw_password:
        return False
    return check_password_hash(stored_hash, raw_password)

def link_google_account(db_conn, user_id, google_sub, email=None, picture=None):
    """Link an existing local user account to a Google account subject ID."""
    cursor = db_conn.cursor()
    cursor.execute(
        """UPDATE users 
           SET google_sub = ?, email = COALESCE(?, email), picture = COALESCE(?, picture)
           WHERE id = ?""",
        (str(google_sub), email, picture, user_id)
    )
    db_conn.commit()
    return cursor.rowcount > 0

def create_pending_google_user(db_conn, username, display_name, google_sub, email=None, picture=None):
    """
    Creates an inactive (is_active = 0) user record when an unknown Google account attempts login.
    Requires administrator approval before access is granted.
    """
    return create_user(
        db_conn=db_conn,
        username=username,
        password=None,
        display_name=display_name,
        is_admin=0,
        google_sub=google_sub,
        email=email,
        picture=picture,
        is_active=0  # Pending admin activation
    )

def update_user(db_conn, user_id, display_name=None, password=None, email=None, picture=None):
    """Update user's profile information or password."""
    updates = []
    params = []
    
    if display_name is not None and display_name.strip() != "":
        updates.append("display_name = ?")
        params.append(display_name.strip())
        
    if password is not None and password != "":
        updates.append("password_hash = ?")
        params.append(generate_password_hash(password))

    if email is not None:
        updates.append("email = ?")
        params.append(email)

    if picture is not None:
        updates.append("picture = ?")
        params.append(picture)
        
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
    """Retrieve all users (for admin management)."""
    cursor = db_conn.cursor()
    cursor.execute("SELECT id, username, display_name, email, google_sub, picture, is_active, is_admin, created_at FROM users ORDER BY id ASC")
    return cursor.fetchall()
