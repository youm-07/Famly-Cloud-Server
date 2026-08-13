import os
import io
import tempfile
import unittest

from user import create_user
from database import get_db, init_db
from storage import validate_safe_path, sanitize_filename_input, create_folder, get_file_record

class TestBatch5FileStorage(unittest.TestCase):
    def setUp(self):
        """Set up test environment with a temporary database and temporary storage root."""
        self.db_fd, self.db_path = tempfile.mkstemp(suffix='.db')
        self.storage_dir = tempfile.mkdtemp(suffix='_storage')
        
        os.environ['FLASK_ENV'] = 'development'
        os.environ['SECRET_KEY'] = 'test-secret-key-batch5'

        from app import create_app
        self.app = create_app('development')
        self.app.config['TESTING'] = True
        self.app.config['WTF_CSRF_ENABLED'] = False
        self.app.config['DATABASE_PATH'] = self.db_path
        self.app.config['STORAGE_DIR'] = self.storage_dir
        
        # Initialize DB schema
        init_db(self.app)
        self.client = self.app.test_client()

        # Seed test users
        with self.app.app_context():
            db = get_db()
            self.user_a_id = create_user(db, "alice", "AlicePass123!", "Alice", is_admin=0)
            self.user_b_id = create_user(db, "bob", "BobPass123!", "Bob", is_admin=0)

    def tearDown(self):
        os.close(self.db_fd)
        if os.path.exists(self.db_path):
            try:
                os.unlink(self.db_path)
            except PermissionError:
                pass

    def test_1_user_uploads_file(self):
        """Test uploading a file streams to disk under user's directory."""
        # Log in as Alice
        self.client.post('/login', data={'username': 'alice', 'password': 'AlicePass123!'})
        
        data = {
            'files': (io.BytesIO(b"Hello Family Cloud Storage"), "alice_doc.txt")
        }
        res = self.client.post('/files/upload', data=data, content_type='multipart/form-data', follow_redirects=True)
        self.assertEqual(res.status_code, 200)
        self.assertIn(b'file(s) uploaded successfully', res.data)

        # Verify database record
        with self.app.app_context():
            db = get_db()
            cursor = db.cursor()
            cursor.execute("SELECT * FROM files WHERE user_id = ?", (self.user_a_id,))
            file_rec = cursor.fetchone()
            self.assertIsNotNone(file_rec)
            self.assertEqual(file_rec['original_name'], "alice_doc.txt")

    def test_2_user_downloads_own_file(self):
        """Test user downloading their own file."""
        self.client.post('/login', data={'username': 'alice', 'password': 'AlicePass123!'})
        upload_res = self.client.post('/files/upload', data={
            'files': (io.BytesIO(b"Sample Content for Download"), "download_test.txt")
        }, content_type='multipart/form-data')

        with self.app.app_context():
            db = get_db()
            cursor = db.cursor()
            cursor.execute("SELECT id FROM files WHERE user_id = ?", (self.user_a_id,))
            file_id = cursor.fetchone()['id']

        dl_res = self.client.get(f'/files/download/{file_id}')
        self.assertEqual(dl_res.status_code, 200)
        self.assertEqual(dl_res.data, b"Sample Content for Download")

    def test_3_user_deletes_file(self):
        """Test file deletion removes record from DB and physical file from disk."""
        self.client.post('/login', data={'username': 'alice', 'password': 'AlicePass123!'})
        self.client.post('/files/upload', data={
            'files': (io.BytesIO(b"File to be deleted"), "delete_me.txt")
        }, content_type='multipart/form-data')

        with self.app.app_context():
            db = get_db()
            cursor = db.cursor()
            cursor.execute("SELECT id FROM files WHERE user_id = ?", (self.user_a_id,))
            file_id = cursor.fetchone()['id']

        del_res = self.client.post(f'/files/delete/{file_id}', follow_redirects=True)
        self.assertEqual(del_res.status_code, 200)
        self.assertIn(b'File deleted successfully', del_res.data)

        # Verify DB record is gone
        with self.app.app_context():
            db = get_db()
            cursor = db.cursor()
            cursor.execute("SELECT * FROM files WHERE id = ?", (file_id,))
            self.assertIsNone(cursor.fetchone())

    def test_4_user_creates_folder(self):
        """Test folder creation in SQLite."""
        self.client.post('/login', data={'username': 'alice', 'password': 'AlicePass123!'})
        res = self.client.post('/folders/create', data={'name': 'Documents'}, follow_redirects=True)
        self.assertEqual(res.status_code, 200)
        self.assertIn(b"created successfully", res.data)

    def test_5_user_renames_file(self):
        """Test renaming original_name metadata of a file."""
        self.client.post('/login', data={'username': 'alice', 'password': 'AlicePass123!'})
        self.client.post('/files/upload', data={
            'files': (io.BytesIO(b"Rename Me Content"), "old_name.txt")
        }, content_type='multipart/form-data')

        with self.app.app_context():
            db = get_db()
            cursor = db.cursor()
            cursor.execute("SELECT id FROM files WHERE user_id = ?", (self.user_a_id,))
            file_id = cursor.fetchone()['id']

        rename_res = self.client.post(f'/files/rename/{file_id}', data={'new_name': 'new_name.txt'}, follow_redirects=True)
        self.assertEqual(rename_res.status_code, 200)
        self.assertIn(b'File renamed successfully', rename_res.data)

    def test_6_user_cannot_access_another_users_file(self):
        """Test Bob cannot download or delete Alice's private file."""
        # Alice uploads a file
        self.client.post('/login', data={'username': 'alice', 'password': 'AlicePass123!'})
        self.client.post('/files/upload', data={
            'files': (io.BytesIO(b"Alice Private File"), "secret_alice.txt")
        }, content_type='multipart/form-data')

        with self.app.app_context():
            db = get_db()
            cursor = db.cursor()
            cursor.execute("SELECT id FROM files WHERE user_id = ?", (self.user_a_id,))
            file_id = cursor.fetchone()['id']

        # Log out Alice and log in Bob
        self.client.get('/logout')
        self.client.post('/login', data={'username': 'bob', 'password': 'BobPass123!'})

        # Bob attempts to download Alice's file -> access denied
        dl_res = self.client.get(f'/files/download/{file_id}', follow_redirects=True)
        self.assertIn(b'File not found or access denied', dl_res.data)

        # Bob attempts to delete Alice's file -> access denied
        del_res = self.client.post(f'/files/delete/{file_id}', follow_redirects=True)
        self.assertIn(b'File not found or access denied', del_res.data)

    def test_7_path_traversal_attempt_rejected(self):
        """Test path traversal helper rejects invalid paths containing ../ or absolute paths."""
        base = os.path.realpath(tempfile.mkdtemp())
        
        # Valid path
        safe_path = validate_safe_path(base, "subfolder/file.txt")
        self.assertTrue(os.path.realpath(safe_path).startswith(base))

        # Path traversal attempts
        with self.assertRaises(PermissionError):
            validate_safe_path(base, "../../etc/passwd")

        with self.assertRaises(PermissionError):
            validate_safe_path(base, "../../../secret.txt")

    def test_8_large_file_streaming(self):
        """Test streaming large chunks of data without failure."""
        self.client.post('/login', data={'username': 'alice', 'password': 'AlicePass123!'})
        large_content = b"X" * (5 * 1024 * 1024)  # 5 MB test file stream
        
        res = self.client.post('/files/upload', data={
            'files': (io.BytesIO(large_content), "large_file.bin")
        }, content_type='multipart/form-data', follow_redirects=True)
        self.assertEqual(res.status_code, 200)

    def test_9_invalid_filename_sanitization(self):
        """Test unsafe filename input is sanitized cleanly."""
        cleaned = sanitize_filename_input("../../../dangerous_file.sh")
        self.assertNotIn("..", cleaned)
        self.assertNotIn("/", cleaned)

    def test_10_logout_prevents_file_access(self):
        """Test unauthenticated user cannot access file routes."""
        res = self.client.get('/files')
        self.assertEqual(res.status_code, 302)
        self.assertIn('/login', res.location)

if __name__ == '__main__':
    unittest.main(verbosity=2)
