import os
import tempfile
import unittest

from user import create_user, get_user_by_username
from database import get_db, init_db

class TestLocalAuthentication(unittest.TestCase):
    def setUp(self):
        """Set up test environment and Flask test client with a fresh temporary database."""
        self.db_fd, self.db_path = tempfile.mkstemp(suffix='.db')
        
        # Ensure NO Google environment variables exist
        for k in ['GOOGLE_CLIENT_ID', 'GOOGLE_CLIENT_SECRET', 'GOOGLE_REDIRECT_URI']:
            os.environ.pop(k, None)

        os.environ['FLASK_ENV'] = 'development'
        os.environ['SECRET_KEY'] = 'test-secret-key-123'

        from app import create_app
        self.app = create_app('development')
        self.app.config['TESTING'] = True
        self.app.config['WTF_CSRF_ENABLED'] = False
        self.app.config['DATABASE_PATH'] = self.db_path
        
        # Initialize DB schema on the temporary test database path
        init_db(self.app)
        
        self.client = self.app.test_client()

        # Seed initial test users inside app context
        with self.app.app_context():
            db = get_db()
            # Admin user
            self.admin_id = create_user(db, "admin", "AdminPass123!", "System Admin", is_admin=1, is_active=1)
            # Regular active user
            self.user_id = create_user(db, "john", "JohnPass123!", "John Doe", is_admin=0, is_active=1)
            # Inactive user
            self.inactive_id = create_user(db, "inactive_user", "Pass123!", "Inactive", is_admin=0, is_active=0)

    def tearDown(self):
        os.close(self.db_fd)
        if os.path.exists(self.db_path):
            try:
                os.unlink(self.db_path)
            except PermissionError:
                pass

    def test_1_app_starts_without_google_credentials(self):
        """Verify application starts and responds cleanly without Google credentials."""
        res = self.client.get('/health')
        self.assertEqual(res.status_code, 200)
        self.assertEqual(res.get_json()['status'], 'ok')

    def test_2_local_login_succeeds(self):
        """Test local login with correct credentials."""
        res = self.client.post('/login', data={'username': 'john', 'password': 'JohnPass123!'}, follow_redirects=True)
        self.assertEqual(res.status_code, 200)
        self.assertIn(b'Welcome, John Doe', res.data)

    def test_3_wrong_password_rejected(self):
        """Test local login with wrong password is rejected."""
        res = self.client.post('/login', data={'username': 'john', 'password': 'WrongPassword'}, follow_redirects=True)
        self.assertEqual(res.status_code, 200)
        self.assertIn(b'Invalid username or password', res.data)

    def test_4_logout_clears_session(self):
        """Test logout clears session and protects routes."""
        # Log in
        self.client.post('/login', data={'username': 'john', 'password': 'JohnPass123!'})
        # Log out
        res = self.client.get('/logout', follow_redirects=True)
        self.assertEqual(res.status_code, 200)
        self.assertIn(b'logged out', res.data)
        # Verify access to dashboard is blocked
        dash_res = self.client.get('/dashboard')
        self.assertEqual(dash_res.status_code, 302)
        self.assertIn('/login', dash_res.location)

    def test_5_inactive_user_cannot_login(self):
        """Verify inactive users are rejected during login."""
        res = self.client.post('/login', data={'username': 'inactive_user', 'password': 'Pass123!'}, follow_redirects=True)
        self.assertEqual(res.status_code, 200)
        self.assertIn(b'Invalid username or password', res.data)

    def test_6_admin_authentication_and_protection(self):
        """Test admin login and verification that non-admins cannot access admin endpoints."""
        # Non-admin john attempts admin toggle
        self.client.post('/login', data={'username': 'john', 'password': 'JohnPass123!'})
        toggle_res = self.client.post('/admin/family-members/toggle', data={'user_id': self.inactive_id}, follow_redirects=True)
        self.assertIn(b'Administrator access required', toggle_res.data)

    def test_7_admin_can_create_family_account(self):
        """Test administrator creating a new family member account."""
        # Log in as admin
        self.client.post('/login', data={'username': 'admin', 'password': 'AdminPass123!'})
        
        # Create new user 'mom'
        create_res = self.client.post('/admin/family-members/create', data={
            'username': 'mom',
            'display_name': 'Mom',
            'password': 'MomPassword123!',
            'confirm_password': 'MomPassword123!'
        }, follow_redirects=True)
        self.assertEqual(create_res.status_code, 200)
        self.assertIn(b"created successfully", create_res.data)

        # Verify created user can now log in
        self.client.get('/logout')
        mom_login = self.client.post('/login', data={'username': 'mom', 'password': 'MomPassword123!'}, follow_redirects=True)
        self.assertEqual(mom_login.status_code, 200)
        self.assertIn(b'Welcome, Mom', mom_login.data)

    def test_8_existing_users_preserved(self):
        """Verify database user records remain intact."""
        with self.app.app_context():
            db = get_db()
            admin = get_user_by_username(db, "admin")
            john = get_user_by_username(db, "john")
            self.assertIsNotNone(admin)
            self.assertIsNotNone(john)
            self.assertEqual(admin['is_admin'], 1)

if __name__ == '__main__':
    unittest.main(verbosity=2)
