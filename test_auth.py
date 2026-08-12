import os
import tempfile
import unittest
from unittest.mock import patch

from user import create_user, link_google_account, activate_user, get_user_by_username
from database import get_db, init_db

class TestAuthentication(unittest.TestCase):
    def setUp(self):
        """Set up test environment and Flask test client with a fresh temporary SQLite database."""
        self.db_fd, self.db_path = tempfile.mkstemp(suffix='.db')
        
        os.environ['FLASK_ENV'] = 'development'
        os.environ['SECRET_KEY'] = 'test-secret-key-123'
        os.environ['GOOGLE_CLIENT_ID'] = 'test-google-client-id.apps.googleusercontent.com'
        os.environ['GOOGLE_CLIENT_SECRET'] = 'test-google-client-secret'
        os.environ['GOOGLE_REDIRECT_URI'] = 'http://127.0.0.1:5000/auth/google/callback'

        from app import create_app
        self.app = create_app('development')
        self.app.config['DATABASE_PATH'] = self.db_path
        
        # Explicitly initialize DB schema on the temporary test database path
        init_db(self.app)
        
        self.client = self.app.test_client()

        # Seed initial test users inside app context
        with self.app.app_context():
            db = get_db()
            # Admin user
            self.admin_id = create_user(db, "admin", "AdminPass123!", "System Admin", is_admin=1, is_active=1)
            # Regular active user
            self.user_id = create_user(db, "john", "JohnPass123!", "John Doe", is_admin=0, is_active=1)
            # User linked to Google account (approved)
            self.google_user_id = create_user(
                db, "guser", None, "Google User", is_admin=0,
                google_sub="google-sub-12345", email="guser@example.com", is_active=1
            )

    def tearDown(self):
        os.close(self.db_fd)
        if os.path.exists(self.db_path):
            try:
                os.unlink(self.db_path)
            except PermissionError:
                pass

    def test_1_local_login_succeeds(self):
        """Test local login with correct credentials."""
        res = self.client.post('/login', data={'username': 'john', 'password': 'JohnPass123!'}, follow_redirects=True)
        self.assertEqual(res.status_code, 200)
        self.assertIn(b'Welcome, John Doe', res.data)
        self.assertIn(b'Local Account', res.data)

    def test_2_local_login_wrong_password_fails(self):
        """Test local login with wrong password fails."""
        res = self.client.post('/login', data={'username': 'john', 'password': 'WrongPassword'}, follow_redirects=True)
        self.assertEqual(res.status_code, 200)
        self.assertIn(b'Invalid username or password', res.data)

    def test_3_logout_works(self):
        """Test logout clears session and redirects to login."""
        # Log in first
        self.client.post('/login', data={'username': 'john', 'password': 'JohnPass123!'})
        # Log out
        res = self.client.get('/logout', follow_redirects=True)
        self.assertEqual(res.status_code, 200)
        self.assertIn(b'You have been logged out', res.data)
        # Attempt to access dashboard after logout -> redirected to login
        dash_res = self.client.get('/dashboard')
        self.assertEqual(dash_res.status_code, 302)
        self.assertIn('/login', dash_res.location)

    def test_4_google_login_starts_correctly(self):
        """Test starting Google login redirects to Google OAuth endpoint with state."""
        res = self.client.get('/auth/google')
        self.assertEqual(res.status_code, 302)
        self.assertIn('accounts.google.com', res.location)
        self.assertIn('client_id=test-google-client-id', res.location)

    @patch('app.get_google_user_info')
    @patch('app.exchange_code_for_tokens')
    def test_5_6_approved_google_user_logs_in(self, mock_exchange, mock_user_info):
        """Test callback for an approved linked Google user."""
        mock_exchange.return_value = {'access_token': 'fake-access-token'}
        mock_user_info.return_value = {
            'sub': 'google-sub-12345',
            'email': 'guser@example.com',
            'name': 'Google User',
            'picture': 'http://example.com/avatar.jpg'
        }

        # Initiate Google login to set state token in session
        self.client.get('/auth/google')
        with self.client.session_transaction() as sess:
            state = sess.get('oauth_state')

        # Trigger callback with matching state
        res = self.client.get(f'/auth/google/callback?code=fake-code&state={state}', follow_redirects=True)
        self.assertEqual(res.status_code, 200)
        self.assertIn(b'Welcome, Google User', res.data)
        self.assertIn(b'Google Account', res.data)

    @patch('app.get_google_user_info')
    @patch('app.exchange_code_for_tokens')
    def test_7_unknown_google_account_is_pending_and_blocked(self, mock_exchange, mock_user_info):
        """Test unknown Google account is registered as pending and denied access until admin approves."""
        mock_exchange.return_value = {'access_token': 'fake-access-token'}
        mock_user_info.return_value = {
            'sub': 'unknown-google-sub-999',
            'email': 'stranger@example.com',
            'name': 'Stranger Danger'
        }

        self.client.get('/auth/google')
        with self.client.session_transaction() as sess:
            state = sess.get('oauth_state')

        res = self.client.get(f'/auth/google/callback?code=fake-code&state={state}', follow_redirects=True)
        self.assertEqual(res.status_code, 200)
        self.assertIn(b'Access is pending administrator approval', res.data)

        # Verify user record was created as pending (is_active = 0)
        with self.app.app_context():
            db = get_db()
            pending_user = get_user_by_username(db, "stranger")
            self.assertIsNotNone(pending_user)
            self.assertEqual(pending_user['is_active'], 0)

    def test_8_9_existing_local_users_and_db_records_intact(self):
        """Verify local user data is untouched."""
        with self.app.app_context():
            db = get_db()
            admin = get_user_by_username(db, "admin")
            john = get_user_by_username(db, "john")
            self.assertIsNotNone(admin)
            self.assertIsNotNone(john)
            self.assertEqual(admin['is_admin'], 1)

    def test_10_admin_can_approve_pending_user(self):
        """Test administrator approving a pending user via dashboard action."""
        # Log in as admin
        self.client.post('/login', data={'username': 'admin', 'password': 'AdminPass123!'})
        
        # Create a pending user
        with self.app.app_context():
            db = get_db()
            pending_id = create_user(db, "pendinguser", None, "Pending", is_active=0)

        res = self.client.post('/admin/users/toggle', data={'user_id': pending_id}, follow_redirects=True)
        self.assertEqual(res.status_code, 200)
        self.assertIn(b'approved and activated', res.data)

if __name__ == '__main__':
    unittest.main(verbosity=2)
