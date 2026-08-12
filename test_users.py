import os
import sqlite3
import tempfile
import unittest
from werkzeug.security import check_password_hash

from user import (
    create_user,
    get_user_by_username,
    get_user_by_id,
    username_exists,
    verify_password,
    update_user,
    deactivate_user
)

class TestUserDatabase(unittest.TestCase):
    def setUp(self):
        """Set up an in-memory SQLite database for testing."""
        self.conn = sqlite3.connect(":memory:")
        self.conn.row_factory = sqlite3.Row
        
        # Load schema
        schema_path = os.path.join(os.path.dirname(__file__), 'schema.sql')
        with open(schema_path, 'r', encoding='utf-8') as f:
            self.conn.executescript(f.read())
        self.conn.commit()

    def tearDown(self):
        self.conn.close()

    def test_database_initializes(self):
        """Verify database tables exist after schema load."""
        cursor = self.conn.cursor()
        cursor.execute("SELECT name FROM sqlite_master WHERE type='table' AND name='users';")
        row = cursor.fetchone()
        self.assertIsNotNone(row, "Users table should exist")

    def test_create_user_and_password_hashing(self):
        """Verify user creation, password hashing, and raw password verification."""
        user_id = create_user(self.conn, "alice", "Secret123!", "Alice Smith", is_admin=0)
        self.assertIsNotNone(user_id)
        
        user = get_user_by_id(self.conn, user_id)
        self.assertEqual(user['username'], "alice")
        self.assertEqual(user['display_name'], "Alice Smith")
        self.assertEqual(user['is_admin'], 0)
        self.assertEqual(user['is_active'], 1)

        # Ensure password is NOT stored as plaintext
        self.assertNotEqual(user['password_hash'], "Secret123!")
        self.assertTrue(user['password_hash'].startswith("scrypt:") or user['password_hash'].startswith("pbkdf2:"))

        # Verify correct password succeeds
        self.assertTrue(verify_password(user['password_hash'], "Secret123!"))
        
        # Verify incorrect password fails
        self.assertFalse(verify_password(user['password_hash'], "WrongPass"))

    def test_duplicate_usernames_rejected(self):
        """Verify that duplicate usernames are rejected."""
        create_user(self.conn, "bob", "password123", "Bob")
        
        # Attempt to create bob again
        with self.assertRaises(ValueError):
            create_user(self.conn, "bob", "newpassword", "Bob Two")

        # Test case insensitivity
        with self.assertRaises(ValueError):
            create_user(self.conn, "BOB", "newpassword", "Bob Caps")

    def test_username_exists(self):
        """Verify username_exists function."""
        self.assertFalse(username_exists(self.conn, "charlie"))
        create_user(self.conn, "charlie", "password123")
        self.assertTrue(username_exists(self.conn, "charlie"))

    def test_update_user(self):
        """Verify user information updates."""
        user_id = create_user(self.conn, "dave", "oldpass", "Dave")
        
        # Update display name and password
        updated = update_user(self.conn, user_id, display_name="Dave Updated", password="newpass")
        self.assertTrue(updated)

        user = get_user_by_id(self.conn, user_id)
        self.assertEqual(user['display_name'], "Dave Updated")
        self.assertTrue(verify_password(user['password_hash'], "newpass"))
        self.assertFalse(verify_password(user['password_hash'], "oldpass"))

    def test_deactivate_user(self):
        """Verify user account deactivation."""
        user_id = create_user(self.conn, "eve", "evepass")
        deactivated = deactivate_user(self.conn, user_id)
        self.assertTrue(deactivated)

        user = get_user_by_id(self.conn, user_id)
        self.assertEqual(user['is_active'], 0)

if __name__ == '__main__':
    unittest.main(verbosity=2)
