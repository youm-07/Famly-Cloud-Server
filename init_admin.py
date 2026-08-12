import sys
import os
import getpass
import sqlite3
from config import config
from user import create_user, username_exists

def init_admin():
    """
    Safely creates the initial administrator user account.
    Supports interactive prompts, environment variables, or CLI arguments.
    No hard-coded credentials.
    """
    cfg = config['default']
    db_path = cfg.DATABASE_PATH
    
    if not os.path.exists(db_path):
        print("[-] Database file does not exist. Running 'init_db' first...")
        from init_db import init_db
        init_db()

    conn = sqlite3.connect(db_path)
    conn.row_factory = sqlite3.Row

    print("=== Initial Admin Creation Utility ===")

    # Check if admin username provided via CLI argument or env var
    if len(sys.argv) >= 2:
        username = sys.argv[1].strip()
    else:
        username = os.environ.get('ADMIN_USERNAME', '').strip()

    if not username:
        try:
            username = input("Enter admin username: ").strip()
        except EOFError:
            username = ""

    if not username:
        print("[-] Error: Admin username cannot be empty.")
        conn.close()
        sys.exit(1)

    if username_exists(conn, username):
        print(f"[*] Notice: User '{username}' already exists. No changes made.")
        conn.close()
        sys.exit(0)

    # Check display name
    if len(sys.argv) >= 3:
        display_name = sys.argv[2].strip()
    else:
        display_name = os.environ.get('ADMIN_DISPLAY_NAME', '').strip()

    if not display_name:
        try:
            display_name = input(f"Enter display name [{username}]: ").strip() or username
        except EOFError:
            display_name = username

    # Check password
    if len(sys.argv) >= 4:
        password = sys.argv[3]
    else:
        password = os.environ.get('ADMIN_PASSWORD', '')

    if not password:
        try:
            password = getpass.getpass("Enter admin password: ")
            password_confirm = getpass.getpass("Confirm admin password: ")
            if password != password_confirm:
                print("[-] Error: Passwords do not match.")
                conn.close()
                sys.exit(1)
        except EOFError:
            password = ""

    if not password:
        print("[-] Error: Password cannot be empty.")
        conn.close()
        sys.exit(1)

    try:
        user_id = create_user(conn, username, password, display_name, is_admin=1)
        print(f"[+] Successfully created admin account '{username}' (ID: {user_id}).")
    except Exception as e:
        print(f"[-] Error creating admin user: {e}")
    finally:
        conn.close()

if __name__ == '__main__':
    init_admin()
