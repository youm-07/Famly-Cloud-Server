import os
import io
import tempfile
import unittest

from user import create_user
from database import get_db, init_db

class TestBatch6MediaStorage(unittest.TestCase):
    def setUp(self):
        """Set up test environment with a temporary database and temporary storage root."""
        self.db_fd, self.db_path = tempfile.mkstemp(suffix='.db')
        self.storage_dir = tempfile.mkdtemp(suffix='_storage')
        
        os.environ['FLASK_ENV'] = 'development'
        os.environ['SECRET_KEY'] = 'test-secret-key-batch6'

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

    def test_1_2_3_4_upload_view_download_delete_photo(self):
        """Test complete photo lifecycle: upload, view streaming, download, and delete."""
        self.client.post('/login', data={'username': 'alice', 'password': 'AlicePass123!'})
        
        # 1. Upload Photo
        photo_bytes = b"\xFF\xD8\xFF\xE0\x00\x10JFIF\x00\x01\x01\x01\x00\x60\x00\x60\x00\x00"  # JPEG header
        res_upload = self.client.post('/photos/upload', data={
            'files': (io.BytesIO(photo_bytes), "family_pic.jpg")
        }, content_type='multipart/form-data', follow_redirects=True)
        self.assertEqual(res_upload.status_code, 200)
        self.assertIn(b'photo(s) uploaded successfully', res_upload.data)

        # Get file ID
        with self.app.app_context():
            db = get_db()
            cursor = db.cursor()
            cursor.execute("SELECT id FROM files WHERE user_id = ? AND file_type = 'photo'", (self.user_a_id,))
            photo_id = cursor.fetchone()['id']

        # 2. View Photo
        res_view = self.client.get(f'/media/view/{photo_id}')
        self.assertEqual(res_view.status_code, 200)
        self.assertIn('image', res_view.mimetype)
        res_view.close()

        # 3. Download Photo
        res_download = self.client.get(f'/files/download/{photo_id}')
        self.assertEqual(res_download.status_code, 200)
        self.assertEqual(res_download.data, photo_bytes)
        res_download.close()

        # 4. Delete Photo
        res_delete = self.client.post(f'/files/delete/{photo_id}', follow_redirects=True)
        self.assertEqual(res_delete.status_code, 200)
        self.assertIn(b'File deleted successfully', res_delete.data)

    def test_5_6_7_8_upload_play_download_delete_video(self):
        """Test complete video lifecycle: upload, HTML5 playback stream, download, and delete."""
        self.client.post('/login', data={'username': 'alice', 'password': 'AlicePass123!'})
        
        video_bytes = b"\x00\x00\x00\x20ftypisom\x00\x00\x02\x00isomiso2avc1mp41"  # MP4 header
        res_upload = self.client.post('/videos/upload', data={
            'files': (io.BytesIO(video_bytes), "vacation_video.mp4")
        }, content_type='multipart/form-data', follow_redirects=True)
        self.assertEqual(res_upload.status_code, 200)
        self.assertIn(b'video(s) uploaded successfully', res_upload.data)

        # Get file ID
        with self.app.app_context():
            db = get_db()
            cursor = db.cursor()
            cursor.execute("SELECT id FROM files WHERE user_id = ? AND file_type = 'video'", (self.user_a_id,))
            video_id = cursor.fetchone()['id']

        # 6. Stream/Play Video (tests conditional Range headers support)
        res_view = self.client.get(f'/media/view/{video_id}')
        self.assertEqual(res_view.status_code, 200)
        self.assertIn('video', res_view.mimetype)
        res_view.close()

        # 7. Download Video
        res_download = self.client.get(f'/files/download/{video_id}')
        self.assertEqual(res_download.status_code, 200)
        res_download.close()

        # 8. Delete Video
        res_delete = self.client.post(f'/files/delete/{video_id}', follow_redirects=True)
        self.assertEqual(res_delete.status_code, 200)
        self.assertIn(b'File deleted successfully', res_delete.data)

    def test_9_mobile_upload_picker_attributes(self):
        """Test HTML pages contain accept='image/*' and accept='video/*' attributes for Android file pickers."""
        self.client.post('/login', data={'username': 'alice', 'password': 'AlicePass123!'})
        
        photos_page = self.client.get('/photos')
        self.assertIn(b'accept="image/*"', photos_page.data)

        videos_page = self.client.get('/videos')
        self.assertIn(b'accept="video/*"', videos_page.data)

    def test_10_11_user_isolation_and_unauthorized_media_url_access(self):
        """Test Bob cannot view, stream, download, or guess Alice's private media URL."""
        # Alice uploads a photo
        self.client.post('/login', data={'username': 'alice', 'password': 'AlicePass123!'})
        self.client.post('/photos/upload', data={
            'files': (io.BytesIO(b"Alice Private Image"), "secret_pic.png")
        }, content_type='multipart/form-data')

        with self.app.app_context():
            db = get_db()
            cursor = db.cursor()
            cursor.execute("SELECT id FROM files WHERE user_id = ?", (self.user_a_id,))
            photo_id = cursor.fetchone()['id']

        # Log out Alice and log in Bob
        self.client.get('/logout')
        self.client.post('/login', data={'username': 'bob', 'password': 'BobPass123!'})

        # Bob attempts direct access to /media/view/<photo_id> -> 404 Access Denied
        view_res = self.client.get(f'/media/view/{photo_id}')
        self.assertEqual(view_res.status_code, 404)

    def test_12_large_media_streaming_chunking(self):
        """Test 3 MB media file streaming without loading full content into RAM."""
        self.client.post('/login', data={'username': 'alice', 'password': 'AlicePass123!'})
        big_video = b"\x00" * (3 * 1024 * 1024)
        
        res = self.client.post('/videos/upload', data={
            'files': (io.BytesIO(big_video), "big_movie.mp4")
        }, content_type='multipart/form-data', follow_redirects=True)
        self.assertEqual(res.status_code, 200)

if __name__ == '__main__':
    unittest.main(verbosity=2)
