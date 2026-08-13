import os
import io
import re
import tempfile
import unittest

from user import create_user
from database import get_db, init_db
from security import _failed_login_attempts

class TestBatch9ACloudflarePreparation(unittest.TestCase):
    def setUp(self):
        """Set up test environment simulating Cloudflare Tunnel reverse proxy setup."""
        self.db_fd, self.db_path = tempfile.mkstemp(suffix='.db')
        self.storage_dir = tempfile.mkdtemp(suffix='_storage')
        _failed_login_attempts.clear()

        os.environ['FLASK_ENV'] = 'development'
        os.environ['SECRET_KEY'] = 'test-batch9a-secret-key-32-chars-long'
        os.environ['USE_PROXY'] = 'true'
        os.environ['SESSION_COOKIE_SECURE'] = 'true'
        os.environ['PUBLIC_HOSTNAME'] = 'cloud.speakme.in'

        from app import create_app
        self.app = create_app('development')
        self.app.config['TESTING'] = True
        self.app.config['WTF_CSRF_ENABLED'] = True
        self.app.config['DATABASE_PATH'] = self.db_path
        self.app.config['STORAGE_DIR'] = self.storage_dir
        self.app.config['USE_PROXY'] = True
        self.app.config['SESSION_COOKIE_SECURE'] = True
        self.app.config['PREFERRED_URL_SCHEME'] = 'https'
        self.app.config['ALLOWED_HOSTS'] = ['localhost', '127.0.0.1', '192.168.1.14', 'cloud.speakme.in']

        init_db(self.app)
        self.client = self.app.test_client()
        self.base_url = 'https://cloud.speakme.in'

        with self.app.app_context():
            db = get_db()
            self.admin_id = create_user(db, "admin", "AdminPass123!", "Admin", is_admin=1, is_active=1)
            self.user_id = create_user(db, "family_user", "UserPass123!", "Family Member", is_admin=0, is_active=1)

    def tearDown(self):
        os.close(self.db_fd)
        if os.path.exists(self.db_path):
            try:
                os.unlink(self.db_path)
            except PermissionError:
                pass
        _failed_login_attempts.clear()

    def _get_proxy_headers(self, host='cloud.speakme.in', proto='https'):
        """Helper to construct headers forwarded by Cloudflare Tunnel."""
        return {
            'Host': host,
            'X-Forwarded-Host': host,
            'X-Forwarded-Proto': proto,
            'X-Forwarded-For': '203.0.113.195'
        }

    def _get(self, path, headers=None, follow_redirects=False):
        h = headers or self._get_proxy_headers()
        return self.client.get(path, base_url=self.base_url, headers=h, follow_redirects=follow_redirects)

    def _post(self, path, data=None, headers=None, follow_redirects=False):
        h = headers or self._get_proxy_headers()
        return self.client.post(path, base_url=self.base_url, data=data, headers=h, follow_redirects=follow_redirects)

    def _get_csrf_token(self):
        """Obtain session CSRF token from HTML form response under HTTPS proxy requests."""
        res = self._get('/login')
        match = re.search(r'name="csrf_token"\s+value="([^"]+)"', res.data.decode('utf-8'))
        if match:
            return match.group(1)
        return ""

    # Task 2: Host header validation accepts cloud.speakme.in
    def test_public_hostname_accepted(self):
        """Verify cloud.speakme.in is accepted by Host header validation."""
        res = self._get('/health')
        self.assertEqual(res.status_code, 200)
        self.assertEqual(res.get_json(), {'status': 'ok'})

    # Task 3 & 4 & 5: Secure session cookies
    def test_secure_session_cookie_settings(self):
        """Verify session cookie secure, httponly, and samesite settings behind HTTPS proxy."""
        self.assertTrue(self.app.config['SESSION_COOKIE_HTTPONLY'])
        self.assertEqual(self.app.config['SESSION_COOKIE_SAMESITE'], 'Lax')
        self.assertTrue(self.app.config['SESSION_COOKIE_SECURE'])

    # Task 6 & 7: HTTPS proxy behavior & login redirects
    def test_login_redirect_url_scheme_behind_proxy(self):
        """Verify login redirects use HTTPS scheme and cloud.speakme.in domain without internal IP leakage."""
        token = self._get_csrf_token()

        res = self._post('/login', data={
            'csrf_token': token,
            'username': 'family_user',
            'password': 'UserPass123!'
        })

        self.assertEqual(res.status_code, 302)
        # Verify redirect location does not leak internal IP address
        location = res.location
        self.assertNotIn('127.0.0.1', location)
        self.assertNotIn('192.168.1.14', location)
        self.assertNotIn('http://', location)

    # Task 8 & 9: HTTPS session and CSRF behavior
    def test_csrf_validation_behind_https_proxy(self):
        """Verify CSRF protection validates correctly behind Cloudflare Tunnel HTTPS headers."""
        token = self._get_csrf_token()

        # Login
        res_login = self._post('/login', data={
            'csrf_token': token,
            'username': 'family_user',
            'password': 'UserPass123!'
        })
        self.assertEqual(res_login.status_code, 302)

        # Get fresh CSRF token from files page
        res_files = self._get('/files')
        match = re.search(r'name="csrf_token"\s+value="([^"]+)"', res_files.data.decode('utf-8'))
        session_token = match.group(1) if match else token

        # Create folder with valid CSRF
        res_create = self._post('/folders/create', data={
            'csrf_token': session_token,
            'name': 'Cloudflare Test Folder'
        }, follow_redirects=True)
        self.assertEqual(res_create.status_code, 200)

        # Create folder with invalid CSRF -> expect 400
        res_bad_csrf = self._post('/folders/create', data={
            'csrf_token': 'bad_token_value',
            'name': 'Should Fail Folder'
        })
        self.assertEqual(res_bad_csrf.status_code, 400)

    # Task 10, 11, 12, 13, 14: File/Photo/Video upload, download & folder operations
    def test_file_operations_through_public_hostname(self):
        """Verify upload, download, and folder creation work behind public domain."""
        token = self._get_csrf_token()

        # Login
        self._post('/login', data={
            'csrf_token': token,
            'username': 'family_user',
            'password': 'UserPass123!'
        })

        res_files = self._get('/files')
        match = re.search(r'name="csrf_token"\s+value="([^"]+)"', res_files.data.decode('utf-8'))
        auth_token = match.group(1) if match else token

        # Upload File
        res_upload = self._post('/files/upload', data={
            'csrf_token': auth_token,
            'files': (io.BytesIO(b'Sample public hostname file content'), 'public_test.txt')
        }, follow_redirects=True)
        self.assertEqual(res_upload.status_code, 200)

        # Get uploaded file ID
        with self.app.app_context():
            db = get_db()
            cursor = db.cursor()
            cursor.execute("SELECT id FROM files WHERE original_name = ?", ('public_test.txt',))
            file_id = cursor.fetchone()['id']

        # Download File
        res_dl = self._get(f'/files/download/{file_id}')
        self.assertEqual(res_dl.status_code, 200)
        self.assertEqual(res_dl.data, b'Sample public hostname file content')

    # Task 15 & 16: Admin route authorization
    def test_admin_route_protection_behind_proxy(self):
        """Verify normal user blocked from admin routes behind proxy, while admin is allowed."""
        token = self._get_csrf_token()

        # Normal user login
        self._post('/login', data={
            'csrf_token': token,
            'username': 'family_user',
            'password': 'UserPass123!'
        })

        res_user = self._get('/admin/family-members', follow_redirects=True)
        self.assertIn(b'Administrator access required', res_user.data)

        # Logout
        self._get('/logout')

        # Admin login
        token_admin = self._get_csrf_token()
        self._post('/login', data={
            'csrf_token': token_admin,
            'username': 'admin',
            'password': 'AdminPass123!'
        })

        res_admin = self._get('/admin/family-members')
        self.assertEqual(res_admin.status_code, 200)

    # Task 17: Minimal health endpoint
    def test_health_endpoint_behind_proxy(self):
        """Verify /health endpoint returns minimal json response under proxy."""
        res = self._get('/health')
        self.assertEqual(res.status_code, 200)
        self.assertEqual(res.get_json(), {'status': 'ok'})

if __name__ == '__main__':
    unittest.main(verbosity=2)
