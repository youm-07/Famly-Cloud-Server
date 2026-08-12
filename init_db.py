import os
import sqlite3
from config import config

def init_db(config_name=None):
    """
    Safely initializes SQLite database tables and storage structure.
    Uses CREATE TABLE IF NOT EXISTS and column migrations to prevent data loss.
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
            
        # Ensure new columns exist for existing tables (safe column migrations)
        cursor = conn.cursor()
        cursor.execute("PRAGMA table_info(users);")
        columns = [row[1] for row in cursor.fetchall()]
        
        if 'display_name' not in columns:
            cursor.execute("ALTER TABLE users ADD COLUMN display_name TEXT NOT NULL DEFAULT '';")
        if 'is_active' not in columns:
            cursor.execute("ALTER TABLE users ADD COLUMN is_active INTEGER DEFAULT 1;")
        if 'google_sub' not in columns:
            cursor.execute("ALTER TABLE users ADD COLUMN google_sub TEXT;")
        if 'email' not in columns:
            cursor.execute("ALTER TABLE users ADD COLUMN email TEXT;")
        if 'picture' not in columns:
            cursor.execute("ALTER TABLE users ADD COLUMN picture TEXT;")

        # Create unique index for google_sub if not exists
        cursor.execute("CREATE UNIQUE INDEX IF NOT EXISTS idx_users_google_sub ON users(google_sub) WHERE google_sub IS NOT NULL;")

        conn.commit()
        print("[+] Database schema verified and applied safely. Existing data preserved.")
    else:
        print(f"[-] Error: Schema file not found at {schema_path}")
    
    conn.close()

if __name__ == '__main__':
    init_db()
