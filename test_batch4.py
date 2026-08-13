import os
import tempfile
import unittest

from user import create_user, get_user_by_username, get_user_by_id
from database import get_db, init_db

class TestBatch4FamilyManagement(unittest.TestCase):
    def setUp(self):
        """Set up test environment and Flask test client with a fresh temporary database."""
        self.db_fd, self.db_path = tempfile.mkstemp(suffix='.db')
        
        os.environ['FLASK_ENV'] = 'development'
        os.environ['SECRET_KEY'] = 'test-secret-key-batch4'

        from app import create_app
        self.app = create_app('development')
        self.app.config['TESTING'] = True
        self.app.config['WTF_CSRF_ENABLED'] = False
        self.app.config['DATABASE_PATH'] = self.db_path
        
        # Initialize DB schema on temporary database
        init_db(self.app)
        
        self.client = self.app.test_client()

        # Seed initial test users inside app context
        with self.app.app_context():
            db = get_db()
            self.admin_id = create_user(db, "admin", "AdminPass123!", "System Admin", is_admin=1, is_active=1)
            self.user_id = create_user(db, "john", "JohnPass123!", "John Doe", is_admin=0, is_active=1)
            self.deactivated_id = create_user(db, "inactive_guy", "Pass123!", "Inactive Guy", is_admin=0, is_active=0)

    def tearDown(self):
        os.close(self.db_fd)
        if os.path.exists(self.db_path):
            try:
                os.unlink(self.db_path)
            except PermissionError:
                pass

    def test_1_admin_route_requires_login(self):
        """Verify unauthenticated user redirected to login when accessing admin route."""
        res = self.client.get('/admin/family-members')
        self.assertEqual(res.status_code, 302)
        self.assertIn('/login', res.location)

    def test_2_normal_user_blocked_from_admin(self):
        """Verify normal family member cannot access admin routes."""
        # Log in as normal user
        self.client.post('/login', data={'username': 'john', 'password': 'JohnPass123!'})
        res = self.client.get('/admin/family-members', follow_redirects=True)
        self.assertEqual(res.status_code, 200)
        self.assertIn(b'Administrator access required', res.data)

    def test_3_admin_access_granted(self):
        """Verify admin user can access admin family management page."""
        self.client.post('/login', data={'username': 'admin', 'password': 'AdminPass123!'})
        res = self.client.get('/admin/family-members')
        self.assertEqual(res.status_code, 200)
        self.assertIn(b'Family Members Management', res.data)

    def test_4_admin_can_view_all_users(self):
        """Verify admin page displays all family accounts."""
        self.client.post('/login', data={'username': 'admin', 'password': 'AdminPass123!'})
        res = self.client.get('/admin/family-members')
        self.assertIn(b'@admin', res.data)
        self.assertIn(b'@john', res.data)

    def test_5_create_family_account(self):
        """Test admin creating a new family account."""
        self.client.post('/login', data={'username': 'admin', 'password': 'AdminPass123!'})
        res = self.client.post('/admin/family-members/create', data={
            'username': 'sister',
            'display_name': 'Sarah',
            'password': 'SarahPass123!',
            'confirm_password': 'SarahPass123!'
        }, follow_redirects=True)
        self.assertEqual(res.status_code, 200)
        self.assertIn(b'Family account created successfully', res.data)
        self.assertIn(b'@sister', res.data)

    def test_6_duplicate_username_rejected(self):
        """Test duplicate username creation is rejected."""
        self.client.post('/login', data={'username': 'admin', 'password': 'AdminPass123!'})
        res = self.client.post('/admin/family-members/create', data={
            'username': 'john',
            'display_name': 'John Duplicate',
            'password': 'Password123!',
            'confirm_password': 'Password123!'
        }, follow_redirects=True)
        self.assertEqual(res.status_code, 200)
        self.assertIn(b'already exists', res.data)

    def test_7_invalid_password_confirmation(self):
        """Test mismatching password confirmation is rejected."""
        self.client.post('/login', data={'username': 'admin', 'password': 'AdminPass123!'})
        res = self.client.post('/admin/family-members/create', data={
            'username': 'brother',
            'display_name': 'Mike',
            'password': 'Password123!',
            'confirm_password': 'Mismatch123!'
        }, follow_redirects=True)
        self.assertEqual(res.status_code, 200)
        self.assertIn(b'Passwords do not match', res.data)

    def test_8_9_10_deactivate_and_reactivate_account(self):
        """Test deactivating an active account, verifying login block, and reactivating."""
        # Deactivate john
        self.client.post('/login', data={'username': 'admin', 'password': 'AdminPass123!'})
        self.client.post('/admin/family-members/toggle', data={'user_id': self.user_id}, follow_redirects=True)

        # Logout admin
        self.client.get('/logout')

        # Try logging in as deactivated john -> should fail
        john_login = self.client.post('/login', data={'username': 'john', 'password': 'JohnPass123!'}, follow_redirects=True)
        self.assertIn(b'Invalid username or password', john_login.data)

        # Reactivate john
        self.client.post('/login', data={'username': 'admin', 'password': 'AdminPass123!'})
        self.client.post('/admin/family-members/toggle', data={'user_id': self.user_id}, follow_redirects=True)

        # Logout admin
        self.client.get('/logout')

        # Try logging in as reactivated john -> should succeed
        john_login2 = self.client.post('/login', data={'username': 'john', 'password': 'JohnPass123!'}, follow_redirects=True)
        self.assertIn(b'Welcome, John Doe', john_login2.data)

    def test_11_change_user_password(self):
        """Test user changing their own password on the account page."""
        self.client.post('/login', data={'username': 'john', 'password': 'JohnPass123!'})
        
        # Wrong current password fails
        res_fail = self.client.post('/account/change-password', data={
            'current_password': 'WrongCurrentPassword',
            'new_password': 'NewPassword123!',
            'confirm_new_password': 'NewPassword123!'
        }, follow_redirects=True)
        self.assertIn(b'Current password is incorrect', res_fail.data)

        # Valid password change
        res_ok = self.client.post('/account/change-password', data={
            'current_password': 'JohnPass123!',
            'new_password': 'NewPassword123!',
            'confirm_new_password': 'NewPassword123!'
        }, follow_redirects=True)
        self.assertIn(b'Password updated successfully', res_ok.data)

        # Log out and log in with new password
        self.client.get('/logout')
        new_login = self.client.post('/login', data={'username': 'john', 'password': 'NewPassword123!'}, follow_redirects=True)
        self.assertIn(b'Welcome, John Doe', new_login.data)

    def test_12_normal_user_cannot_access_admin_pages(self):
        """Verify normal user cannot access admin routes."""
        self.client.post('/login', data={'username': 'john', 'password': 'JohnPass123!'})
        
        res = self.client.get('/admin/family-members', follow_redirects=True)
        self.assertIn(b'Administrator access required', res.data)

    def test_13_admin_can_access_family_members(self):
        """Verify admin can access family members management page."""
        self.client.post('/login', data={'username': 'admin', 'password': 'AdminPass123!'})
        
        res = self.client.get('/admin/family-members')
        self.assertEqual(res.status_code, 200)
        self.assertIn(b'Family Members Management', res.data)

    def test_14_placeholder_navigation_routes(self):
        """Verify /files, /photos, and /videos navigation routes work cleanly."""
        self.client.post('/login', data={'username': 'john', 'password': 'JohnPass123!'})
        
        self.assertEqual(self.client.get('/files').status_code, 200)
        self.assertEqual(self.client.get('/photos').status_code, 200)
        self.assertEqual(self.client.get('/videos').status_code, 200)

if __name__ == '__main__':
    unittest.main(verbosity=2)
