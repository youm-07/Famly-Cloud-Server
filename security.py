import secrets
import hmac
import time
from flask import session, request, current_app

# In-memory dictionary for login rate limiting (lightweight for 2 GB RAM)
# Format: { client_ip: {'count': int, 'last_attempt': float} }
_failed_login_attempts = {}

def generate_csrf_token():
    """Generate or retrieve a CSRF token for the current user session."""
    if 'csrf_token' not in session:
        session['csrf_token'] = secrets.token_hex(32)
    return session['csrf_token']

def validate_csrf(req):
    """
    Validate CSRF token for state-changing HTTP requests.
    Returns True if request is safe or contains a valid token, False otherwise.
    """
    if req.method in ('GET', 'HEAD', 'OPTIONS', 'TRACE'):
        return True

    if current_app.config.get('TESTING') and not current_app.config.get('WTF_CSRF_ENABLED', True):
        return True

    expected_token = session.get('csrf_token')
    if not expected_token:
        return False

    received_token = req.form.get('csrf_token') or req.headers.get('X-CSRF-Token')
    if not received_token:
        return False

    return hmac.compare_digest(str(received_token), str(expected_token))

def get_client_ip(req):
    """Extract client IP address, handling proxy headers if configured."""
    if current_app.config.get('USE_PROXY'):
        forwarded = req.headers.get('X-Forwarded-For')
        if forwarded:
            return forwarded.split(',')[0].strip()
    return req.remote_addr or '127.0.0.1'

def is_ip_locked_out(ip, max_attempts=None, lockout_seconds=None):
    """Check if the client IP is currently locked out from login attempts."""
    if max_attempts is None:
        max_attempts = current_app.config.get('MAX_LOGIN_ATTEMPTS', 5)
    if lockout_seconds is None:
        lockout_seconds = current_app.config.get('LOGIN_LOCKOUT_SECONDS', 300)

    now = time.time()
    record = _failed_login_attempts.get(ip)
    if not record:
        return False

    # Check if lockout period has expired
    if now - record['last_attempt'] > lockout_seconds:
        _failed_login_attempts.pop(ip, None)
        return False

    return record['count'] >= max_attempts

def record_failed_login(ip):
    """Increment failed login count for client IP and update last attempt timestamp."""
    now = time.time()
    record = _failed_login_attempts.get(ip)
    if record:
        record['count'] += 1
        record['last_attempt'] = now
    else:
        _failed_login_attempts[ip] = {'count': 1, 'last_attempt': now}

    # Lightweight memory cleanup if dict grows large
    if len(_failed_login_attempts) > 500:
        lockout_seconds = current_app.config.get('LOGIN_LOCKOUT_SECONDS', 300)
        expired = [k for k, v in _failed_login_attempts.items() if now - v['last_attempt'] > lockout_seconds]
        for k in expired:
            _failed_login_attempts.pop(k, None)

def clear_failed_logins(ip):
    """Clear failed login counter upon successful authentication."""
    _failed_login_attempts.pop(ip, None)

def validate_host_header(req, allowed_hosts=None):
    """
    Verify host header against allowed_hosts.
    Strips port numbers before matching.
    """
    if allowed_hosts is None:
        allowed_hosts = current_app.config.get('ALLOWED_HOSTS', [])

    if not allowed_hosts or '*' in allowed_hosts:
        return True

    host = req.host.split(':')[0].strip().lower()
    allowed_normalized = [h.split(':')[0].strip().lower() for h in allowed_hosts]

    return host in allowed_normalized
