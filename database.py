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
        # Enable foreign key constraints
        g.db.execute("PRAGMA foreign_keys = ON;")
    return g.db

def close_db(e=None):
    """Close the database connection at the end of request context."""
    db = g.pop('db', None)
    if db is not None:
        db.close()

def init_db(app):
    """Initialize database, apply schema, migration columns, and ensure storage directories exist."""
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

            # Ensure new columns exist for existing tables (migration support)
            cursor = db.cursor()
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

        db.commit()
        db.close()

def register_db_handlers(app):
    """Register teardown context handler for DB."""
    app.teardown_appcontext(close_db)
