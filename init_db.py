import os
import sqlite3
from config import config

def init_db(config_name=None):
    """
    Safely initializes SQLite database tables and storage structure.
    Uses CREATE TABLE IF NOT EXISTS to prevent data loss.
    """
    if config_name is None:
        config_name = os.environ.get('FLASK_ENV', 'development')
        
    cfg = config.get(config_name, config['default'])
    db_path = cfg.DATABASE_PATH
    storage_dir = cfg.STORAGE_DIR

    print(f"[*] Initializing database at: {db_path}")
    os.makedirs(os.path.dirname(db_path), exist_ok=True)
    os.makedirs(storage_dir, exist_ok=True)
    os.makedirs(os.path.join(storage_dir, 'users'), exist_ok=True)
    os.makedirs(os.path.join(storage_dir, 'shared'), exist_ok=True)

    conn = sqlite3.connect(db_path)
    conn.execute("PRAGMA foreign_keys = ON;")
    schema_path = os.path.join(cfg.BASE_DIR, 'schema.sql')
    
    if os.path.exists(schema_path):
        with open(schema_path, mode='r', encoding='utf-8') as f:
            conn.executescript(f.read())
            
        cursor = conn.cursor()

        # Migrate 'users' table
        cursor.execute("PRAGMA table_info(users);")
        user_cols = [row[1] for row in cursor.fetchall()]
        if 'display_name' not in user_cols:
            cursor.execute("ALTER TABLE users ADD COLUMN display_name TEXT NOT NULL DEFAULT '';")
        if 'is_active' not in user_cols:
            cursor.execute("ALTER TABLE users ADD COLUMN is_active INTEGER DEFAULT 1;")
        if 'is_admin' not in user_cols:
            cursor.execute("ALTER TABLE users ADD COLUMN is_admin INTEGER DEFAULT 0;")
        if 'created_at' not in user_cols:
            cursor.execute("ALTER TABLE users ADD COLUMN created_at TIMESTAMP DEFAULT CURRENT_TIMESTAMP;")

        # Migrate 'folders' table
        cursor.execute("PRAGMA table_info(folders);")
        folder_cols = [row[1] for row in cursor.fetchall()]
        if folder_cols:
            if 'parent_id' not in folder_cols:
                cursor.execute("ALTER TABLE folders ADD COLUMN parent_id INTEGER;")
            if 'is_shared' not in folder_cols:
                cursor.execute("ALTER TABLE folders ADD COLUMN is_shared INTEGER DEFAULT 0;")
            if 'created_at' not in folder_cols:
                cursor.execute("ALTER TABLE folders ADD COLUMN created_at TIMESTAMP DEFAULT CURRENT_TIMESTAMP;")

        # Migrate 'files' table
        cursor.execute("PRAGMA table_info(files);")
        file_cols = [row[1] for row in cursor.fetchall()]
        if file_cols:
            if 'stored_name' not in file_cols:
                cursor.execute("ALTER TABLE files ADD COLUMN stored_name TEXT NOT NULL DEFAULT '';")
            if 'file_path' not in file_cols:
                cursor.execute("ALTER TABLE files ADD COLUMN file_path TEXT NOT NULL DEFAULT '';")
            if 'file_size' not in file_cols:
                cursor.execute("ALTER TABLE files ADD COLUMN file_size INTEGER NOT NULL DEFAULT 0;")
            if 'file_type' not in file_cols:
                cursor.execute("ALTER TABLE files ADD COLUMN file_type TEXT NOT NULL DEFAULT 'file';")
            if 'mime_type' not in file_cols:
                cursor.execute("ALTER TABLE files ADD COLUMN mime_type TEXT NOT NULL DEFAULT 'application/octet-stream';")
            if 'folder_id' not in file_cols:
                cursor.execute("ALTER TABLE files ADD COLUMN folder_id INTEGER;")
            if 'is_shared' not in file_cols:
                cursor.execute("ALTER TABLE files ADD COLUMN is_shared INTEGER DEFAULT 0;")
            if 'created_at' not in file_cols:
                cursor.execute("ALTER TABLE files ADD COLUMN created_at TIMESTAMP DEFAULT CURRENT_TIMESTAMP;")
            if 'updated_at' not in file_cols:
                cursor.execute("ALTER TABLE files ADD COLUMN updated_at TIMESTAMP DEFAULT CURRENT_TIMESTAMP;")

        conn.commit()
        print("[+] Database schema verified and applied safely. Existing data preserved.")
    else:
        print(f"[-] Error: Schema file not found at {schema_path}")
    
    conn.close()

if __name__ == '__main__':
    init_db()
