import sqlite3
import os
from flask import g, current_app

def get_db():
    """Connect to SQLite database or return existing connection in Flask request context."""
    if 'db' not in g:
        db_path = current_app.config['DATABASE_PATH']
        g.db = sqlite3.connect(
            db_path,
            detect_types=sqlite3.PARSE_DECLTYPES
        )
        g.db.row_factory = sqlite3.Row
        # Enable foreign key constraints and SQLite concurrency settings suitable for low-resource environment
        g.db.execute("PRAGMA foreign_keys = ON;")
        g.db.execute("PRAGMA busy_timeout = 5000;")
        try:
            g.db.execute("PRAGMA journal_mode = WAL;")
        except Exception:
            pass
    return g.db

def close_db(e=None):
    """Close the database connection at the end of request context."""
    db = g.pop('db', None)
    if db is not None:
        db.close()

def init_db(app):
    """Initialize database, apply schema, ensure migration columns, and create storage directories."""
    db_path = app.config['DATABASE_PATH']
    storage_dir = app.config['STORAGE_DIR']

    # Ensure storage directory structure exists
    os.makedirs(storage_dir, exist_ok=True)
    os.makedirs(os.path.join(storage_dir, 'users'), exist_ok=True)
    os.makedirs(os.path.join(storage_dir, 'shared'), exist_ok=True)

    with app.app_context():
        db = sqlite3.connect(db_path)
        db.execute("PRAGMA foreign_keys = ON;")
        schema_path = os.path.join(app.config['BASE_DIR'], 'schema.sql')
        if os.path.exists(schema_path):
            with open(schema_path, mode='r', encoding='utf-8') as f:
                db.executescript(f.read())

            # Ensure required columns exist for existing tables (users, folders, files)
            cursor = db.cursor()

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

        db.commit()
        db.close()

def register_db_handlers(app):
    """Register teardown context handler for DB."""
    app.teardown_appcontext(close_db)
