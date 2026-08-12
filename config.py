import os

class Config:
    """Base Configuration class with low-resource defaults."""
    APP_NAME = os.environ.get('APP_NAME', 'Family Cloud')
    APP_VERSION = os.environ.get('APP_VERSION', '1.0.0')
    SECRET_KEY = os.environ.get('SECRET_KEY', 'dev-secret-key-change-in-production')
    
    # Base directory of project
    BASE_DIR = os.path.abspath(os.path.dirname(__file__))
    
    # SQLite Database Configuration
    DB_NAME = os.environ.get('DB_NAME', 'family_cloud.db')
    DATABASE_PATH = os.path.join(BASE_DIR, DB_NAME)
    
    # Storage Directory
    STORAGE_DIR = os.environ.get('STORAGE_DIR', os.path.join(BASE_DIR, 'storage'))
    
    # Max Upload Size (500 MB)
    MAX_CONTENT_LENGTH = 500 * 1024 * 1024

    # Google OAuth 2.0 Credentials
    GOOGLE_CLIENT_ID = os.environ.get('GOOGLE_CLIENT_ID', '')
    GOOGLE_CLIENT_SECRET = os.environ.get('GOOGLE_CLIENT_SECRET', '')
    GOOGLE_REDIRECT_URI = os.environ.get('GOOGLE_REDIRECT_URI', 'http://127.0.0.1:5000/auth/google/callback')
    GOOGLE_DISCOVERY_URL = "https://accounts.google.com/.well-known/openid-configuration"

class DevelopmentConfig(Config):
    DEBUG = True

class ProductionConfig(Config):
    DEBUG = False

config = {
    'development': DevelopmentConfig,
    'production': ProductionConfig,
    'default': DevelopmentConfig
}
