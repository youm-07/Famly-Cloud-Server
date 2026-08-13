import os
import io
import tempfile
import unittest
import json

from user import create_user
from database import get_db, init_db
from security import _failed_login_attempts

class TestBatch8SecurityHardening(unittest.TestCase):
    def setUp(self):
        """Set up isolated test environment for security hardening tests."""
        self.db_fd, self.db_path = tempfile.mkstemp(suffix='.db')
        self.storage_dir = tempfile.mkdtemp(suffix='_storage')
        
        # Reset rate limiting dictionary
        _failed_login_attempts.clear()

        os.environ['FLASK_ENV'] = 'development'
        os.environ['SECRET_KEY'] = 'test-security-secret-key-32-chars-long'

        from app import create_app
        self.app = create_app('development')
        self.app.config['TESTING'] = True
        self.app.config['WTF_CSRF_ENABLED'] = True  # Explicitly enable CSRF testing
        self.app.config['DATABASE_PATH'] = self.db_path
        self.app.config['STORAGE_DIR'] = self.storage_dir
        self.app.config['ALLOWED_HOSTS'] = ['localhost', '127.0.0.1', '192.168.1.14', 'cloud.speakme.in']
        self.app.config['MAX_LOGIN_ATTEMPTS'] = 3
        self.app.config['LOGIN_LOCKOUT_SECONDS'] = 300

        init_db(self.app)
        self.client = self.app.test_client()

        with self.app.app_context():
            db = get_db()
            self.admin_id = create_user(db, "admin", "AdminPass123!", "Admin", is_admin=1, is_active=1)
            self.user_a_id = create_user(db, "user_a", "PassA123!", "User A", is_admin=0, is_active=1)
            self.user_b_id = create_user(db, "user_b", "PassB123!", "User B", is_admin=0, is_active=1)

    def tearDown(self):
        os.close(self.db_fd)
        if os.path.exists(self.db_path):
            try:
                os.unlink(self.db_path)
            except PermissionError:
                pass
        _failed_login_attempts.clear()

    def _get_csrf_token(self, client=None):
        """Helper to obtain a valid CSRF token from initial GET request session."""
        c = client or self.client
        res = c.get('/login')
        with c.session_transaction() as sess:
            return sess.get('csrf_token')

    # 1. SECRET KEY
    def test_production_secret_key_validation(self):
        """Verify production startup fails safely if strong SECRET_KEY is missing or insecure."""
        from config import ProductionConfig
        os.environ['SECRET_KEY'] = 'dev-secret-key-change-in-production'
        with self.assertRaises(RuntimeError):
            ProductionConfig()
        os.environ['SECRET_KEY'] = 'test-security-secret-key-32-chars-long'

    # 2. SECURE SESSION COOKIES
    def test_secure_session_cookie_config(self):
        """Verify session cookie security flags."""
        self.assertTrue(self.app.config['SESSION_COOKIE_HTTPONLY'])
        self.assertEqual(self.app.config['SESSION_COOKIE_SAMESITE'], 'Lax')
        self.assertFalse(self.app.config['SESSION_COOKIE_SECURE'])  # False in dev, configurable for HTTPS

    # 3. CSRF PROTECTION
    def test_csrf_valid_request(self):
        """Verify POST request with valid CSRF token is accepted."""
        token = self._get_csrf_token()
        res = self.client.post('/login', data={
            'csrf_token': token,
            'username': 'user_a',
            'password': 'PassA123!'
        }, follow_redirects=True)
        self.assertEqual(res.status_code, 200)
        self.assertIn(b'Welcome, User A', res.data)

    def test_csrf_missing_token_rejected(self):
        """Verify POST request without CSRF token is rejected with HTTP 400."""
        res = self.client.post('/login', data={
            'username': 'user_a',
            'password': 'PassA123!'
        })
        self.assertEqual(res.status_code, 400)
        self.assertIn(b'CSRF token missing or invalid', res.data)

    def test_csrf_invalid_token_rejected(self):
        """Verify POST request with bad CSRF token is rejected with HTTP 400."""
        self._get_csrf_token()
        res = self.client.post('/login', data={
            'csrf_token': 'invalid_bogus_token',
            'username': 'user_a',
            'password': 'PassA123!'
        })
        self.assertEqual(res.status_code, 400)
        self.assertIn(b'CSRF token missing or invalid', res.data)

    # 5. LOGIN RATE LIMITING
    def test_login_rate_limiting_lockout_and_reset(self):
        """Verify brute-force attempts trigger lockout (HTTP 429) and success clears lockout."""
        token = self._get_csrf_token()

        # 3 failed attempts (MAX_LOGIN_ATTEMPTS = 3)
        for _ in range(3):
            res = self.client.post('/login', data={
                'csrf_token': token,
                'username': 'user_a',
                'password': 'WrongPassword123!'
            })
            self.assertEqual(res.status_code, 200)

        # 4th attempt should be locked out (HTTP 429)
        res_locked = self.client.post('/login', data={
            'csrf_token': token,
            'username': 'user_a',
            'password': 'PassA123!'
        })
        self.assertEqual(res_locked.status_code, 429)
        self.assertIn(b'Too many failed login attempts', res_locked.data)

        # Clear failed logins manually to simulate lockout expiration and test successful reset
        _failed_login_attempts.clear()
        res_ok = self.client.post('/login', data={
            'csrf_token': token,
            'username': 'user_a',
            'password': 'PassA123!'
        }, follow_redirects=True)
        self.assertEqual(res_ok.status_code, 200)
        self.assertIn(b'Welcome, User A', res_ok.data)

    # 6 & 7. SECURITY HEADERS & CLICKJACKING
    def test_security_headers_present(self):
        """Verify security headers are set on HTTP responses."""
        res = self.client.get('/health')
        self.assertEqual(res.headers.get('X-Content-Type-Options'), 'nosniff')
        self.assertEqual(res.headers.get('X-Frame-Options'), 'SAMEORIGIN')
        self.assertEqual(res.headers.get('Referrer-Policy'), 'strict-origin-when-cross-origin')
        self.assertIn("frame-ancestors 'self'", res.headers.get('Content-Security-Policy', ''))

    # 8. PATH TRAVERSAL SAFETY
    def test_path_traversal_protection(self):
        """Verify validate_safe_path blocks path traversal attempts."""
        from storage import validate_safe_path
        base = os.path.join(self.storage_dir, "users", "1")
        os.makedirs(base, exist_ok=True)

        with self.assertRaises(PermissionError):
            validate_safe_path(base, "../../../etc/passwd")

        with self.assertRaises(PermissionError):
            validate_safe_path(base, "..\\..\\windows\\system32")

        with self.assertRaises(PermissionError):
            validate_safe_path(base, "files/\x00secret.txt")

    # 10. IDOR / FILE ACCESS AUTHORIZATION
    def test_idor_file_and_folder_isolation(self):
        """Verify User A cannot access, view, or modify User B's files or folders."""
        token = self._get_csrf_token()

        # Login as User B and upload a file
        self.client.post('/login', data={'csrf_token': token, 'username': 'user_b', 'password': 'PassB123!'})
        with self.client.session_transaction() as sess:
            token_b = sess.get('csrf_token')

        res_upload = self.client.post('/files/upload', data={
            'csrf_token': token_b,
            'files': (io.BytesIO(b'User B secret file content'), 'user_b_private.txt')
        }, follow_redirects=True)
        self.assertEqual(res_upload.status_code, 200)

        # Get User B's file ID
        with self.app.app_context():
            db = get_db()
            cursor = db.cursor()
            cursor.execute("SELECT id FROM files WHERE user_id = ?", (self.user_b_id,))
            user_b_file_id = cursor.fetchone()['id']

            cursor.execute("INSERT INTO folders (name, user_id) VALUES (?, ?)", ('User B Folder', self.user_b_id))
            db.commit()
            cursor.execute("SELECT id FROM folders WHERE user_id = ?", (self.user_b_id,))
            user_b_folder_id = cursor.fetchone()['id']

        # Logout User B
        self.client.get('/logout')

        # Login as User A
        token_a_init = self._get_csrf_token()
        self.client.post('/login', data={'csrf_token': token_a_init, 'username': 'user_a', 'password': 'PassA123!'})
        with self.client.session_transaction() as sess:
            token_a = sess.get('csrf_token')

        # User A attempts to download User B's file -> Should be denied/redirected with error
        res_dl = self.client.get(f'/files/download/{user_b_file_id}', follow_redirects=True)
        self.assertIn(b'File not found or access denied', res_dl.data)

        # User A attempts to view User B's media -> 404
        res_media = self.client.get(f'/media/view/{user_b_file_id}')
        self.assertEqual(res_media.status_code, 404)

        # User A attempts to delete User B's file -> Denied
        res_del = self.client.post(f'/files/delete/{user_b_file_id}', data={'csrf_token': token_a}, follow_redirects=True)
        self.assertIn(b'File not found or access denied', res_del.data)

        # User A attempts to view User B's folder ID -> Denied / Redirected to root
        res_fld = self.client.get(f'/files?folder_id={user_b_folder_id}', follow_redirects=True)
        self.assertIn(b'Folder not found or access denied', res_fld.data)

    # 11. ADMIN AUTHORIZATION
    def test_admin_route_protection(self):
        """Verify normal family members cannot access admin routes."""
        token = self._get_csrf_token()
        self.client.post('/login', data={'csrf_token': token, 'username': 'user_a', 'password': 'PassA123!'})

        res = self.client.get('/admin/family-members', follow_redirects=True)
        self.assertIn(b'Administrator access required', res.data)

    # 12. USER ENUMERATION
    def test_user_enumeration_generic_login_errors(self):
        """Verify login failure responses are generic and do not reveal username existence."""
        token = self._get_csrf_token()

        # Nonexistent user
        res1 = self.client.post('/login', data={'csrf_token': token, 'username': 'nonexistent_user', 'password': 'WrongPassword123!'}, follow_redirects=True)
        self.assertIn(b'Invalid username or password', res1.data)

        # Existing user, wrong password
        res2 = self.client.post('/login', data={'csrf_token': token, 'username': 'user_a', 'password': 'WrongPassword123!'}, follow_redirects=True)
        self.assertIn(b'Invalid username or password', res2.data)

    # 20. HEALTH ENDPOINT
    def test_health_endpoint_minimal_response(self):
        """Verify /health endpoint returns only minimal status without sensitive info."""
        res = self.client.get('/health')
        self.assertEqual(res.status_code, 200)
        data = res.get_json()
        self.assertEqual(data, {'status': 'ok'})
        self.assertNotIn('version', data)
        self.assertNotIn('app_name', data)

    # 21. HOST HEADER VALIDATION
    def test_host_header_validation(self):
        """Verify untrusted Host headers are rejected with HTTP 400."""
        res = self.client.get('/health', headers={'Host': 'evil-attacker.com'})
        self.assertEqual(res.status_code, 400)

        res_ok = self.client.get('/health', headers={'Host': 'cloud.speakme.in'})
        self.assertEqual(res_ok.status_code, 200)

    # 19. CACHE CONTROL
    def test_private_routes_cache_control(self):
        """Verify private routes set no-cache headers."""
        token = self._get_csrf_token()
        self.client.post('/login', data={'csrf_token': token, 'username': 'user_a', 'password': 'PassA123!'})

        res = self.client.get('/dashboard')
        self.assertIn('no-store', res.headers.get('Cache-Control', ''))

if __name__ == '__main__':
    unittest.main(verbosity=2)
