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

    # Security & Session Settings
    SESSION_COOKIE_HTTPONLY = True
    SESSION_COOKIE_SAMESITE = 'Lax'
    SESSION_COOKIE_SECURE = os.environ.get('SESSION_COOKIE_SECURE', 'false').lower() in ('true', '1', 'yes')

    # Cloudflare Tunnel / Public Hostname Configuration
    PUBLIC_HOSTNAME = os.environ.get('PUBLIC_HOSTNAME', 'cloud.speakme.in').strip()

    # Allowed Host headers
    raw_allowed = os.environ.get('ALLOWED_HOSTS', 'localhost,127.0.0.1,192.168.1.14,cloud.speakme.in')
    allowed_list = [h.strip() for h in raw_allowed.split(',') if h.strip()]
    if PUBLIC_HOSTNAME and PUBLIC_HOSTNAME not in allowed_list:
        allowed_list.append(PUBLIC_HOSTNAME)
    ALLOWED_HOSTS = allowed_list

    # Preferred URL scheme for generated URLs (https behind Cloudflare Tunnel)
    PREFERRED_URL_SCHEME = os.environ.get('PREFERRED_URL_SCHEME', 'https' if os.environ.get('USE_PROXY', 'false').lower() in ('true', '1', 'yes') else 'http')

    # Login Rate Limiting (in-memory, lightweight)
    MAX_LOGIN_ATTEMPTS = int(os.environ.get('MAX_LOGIN_ATTEMPTS', 5))
    LOGIN_LOCKOUT_SECONDS = int(os.environ.get('LOGIN_LOCKOUT_SECONDS', 300))

    # Reverse Proxy / Cloudflare Tunnel flag
    USE_PROXY = os.environ.get('USE_PROXY', 'false').lower() in ('true', '1', 'yes')

class DevelopmentConfig(Config):
    DEBUG = True

class ProductionConfig(Config):
    DEBUG = False

    def __init__(self):
        super().__init__()
        secret = os.environ.get('SECRET_KEY')
        insecure_defaults = [
            'dev-secret-key-change-in-production',
            'change-this-to-a-secure-random-secret-key',
            'change-this-to-a-long-random-secret'
        ]
        if not secret or secret in insecure_defaults or len(secret) < 16:
            raise RuntimeError("Production environment requires a strong SECRET_KEY environment variable (at least 16 random characters).")

config = {
    'development': DevelopmentConfig,
    'production': ProductionConfig,
    'default': DevelopmentConfig
}

