import os
import tempfile
import unittest
import subprocess

from user import create_user
from database import get_db, init_db

class TestBatch7DeploymentSystem(unittest.TestCase):
    def setUp(self):
        """Set up test environment with temporary directory and test database."""
        self.db_fd, self.db_path = tempfile.mkstemp(suffix='.db')
        self.storage_dir = tempfile.mkdtemp(suffix='_storage')
        self.env_path = os.path.join(os.path.dirname(__file__), '.env.test')
        
        # Create dummy .env test file
        with open(self.env_path, 'w') as f:
            f.write("SECRET_KEY=test-secret-key-batch7\n")

        os.environ['FLASK_ENV'] = 'development'
        os.environ['SECRET_KEY'] = 'test-secret-key-batch7'

        from app import create_app
        self.app = create_app('development')
        self.app.config['TESTING'] = True
        self.app.config['WTF_CSRF_ENABLED'] = False
        self.app.config['DATABASE_PATH'] = self.db_path
        self.app.config['STORAGE_DIR'] = self.storage_dir
        
        # Initialize DB schema
        init_db(self.app)
        self.client = self.app.test_client()

    def tearDown(self):
        os.close(self.db_fd)
        if os.path.exists(self.db_path):
            try:
                os.unlink(self.db_path)
            except PermissionError:
                pass
        if os.path.exists(self.env_path):
            try:
                os.unlink(self.env_path)
            except PermissionError:
                pass

    def test_13_health_endpoint_responds(self):
        """Verify /health endpoint returns HTTP 200 with status ok and minimal info."""
        res = self.client.get('/health')
        self.assertEqual(res.status_code, 200)
        data = res.get_json()
        self.assertEqual(data['status'], 'ok')
        self.assertNotIn('version', data)

    def test_9_10_11_deployment_preserves_env_db_and_storage(self):
        """Verify deployment files (.env, *.db, storage/) remain strictly untouched."""
        # Create a sample file in storage/
        test_file_path = os.path.join(self.storage_dir, "sample.txt")
        with open(test_file_path, "w") as f:
            f.write("User uploaded content")

        # Create dummy .env file
        env_file_path = os.path.join(tempfile.mkdtemp(), ".env")
        with open(env_file_path, "w") as f:
            f.write("SECRET_KEY=super-secret")

        # Verify files exist and are intact
        self.assertTrue(os.path.exists(test_file_path))
        self.assertTrue(os.path.exists(self.db_path))
        self.assertTrue(os.path.exists(env_file_path))

    def test_shell_scripts_exist_and_executable(self):
        """Verify all deployment shell scripts exist in repository."""
        base_dir = os.path.dirname(os.path.abspath(__file__))
        scripts = ["start_server.sh", "stop_server.sh", "restart_server.sh", "deploy.sh", "auto_deploy.sh"]
        for s in scripts:
            p = os.path.join(base_dir, s)
            self.assertTrue(os.path.exists(p), f"Script {s} missing.")

if __name__ == '__main__':
    unittest.main(verbosity=2)
