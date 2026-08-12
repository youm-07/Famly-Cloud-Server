import json
import secrets
import urllib.parse
import urllib.request
from functools import wraps
from flask import session, redirect, url_for, request, current_app, flash, g
from database import get_db
from user import get_user_by_id

def login_required(f):
    """Decorator to enforce authenticated session and active account status."""
    @wraps(f)
    def decorated_function(*args, **kwargs):
        user_id = session.get('user_id')
        if not user_id:
            return redirect(url_for('login', next=request.url))
            
        db = get_db()
        user = get_user_by_id(db, user_id)
        if not user or not user['is_active']:
            session.clear()
            flash("Your session has expired or your account is deactivated.", "error")
            return redirect(url_for('login'))
            
        g.current_user = user
        return f(*args, **kwargs)
    return decorated_function

def admin_required(f):
    """Decorator to enforce administrator privileges."""
    @wraps(f)
    def decorated_function(*args, **kwargs):
        user_id = session.get('user_id')
        if not user_id:
            return redirect(url_for('login'))
            
        db = get_db()
        user = get_user_by_id(db, user_id)
        if not user or not user['is_admin'] or not user['is_active']:
            flash("Administrator access required.", "error")
            return redirect(url_for('dashboard'))
            
        g.current_user = user
        return f(*args, **kwargs)
    return decorated_function

def generate_oauth_state():
    """Generate a secure, cryptographically random OAuth state token for CSRF protection."""
    state = secrets.token_urlsafe(32)
    session['oauth_state'] = state
    return state

def get_google_auth_url(client_id, redirect_uri, state):
    """Build the official Google OAuth 2.0 authorization URL."""
    base_url = "https://accounts.google.com/o/oauth2/v2/auth"
    params = {
        'client_id': client_id,
        'redirect_uri': redirect_uri,
        'response_type': 'code',
        'scope': 'openid email profile',
        'state': state,
        'prompt': 'select_account'
    }
    return f"{base_url}?{urllib.parse.urlencode(params)}"

def exchange_code_for_tokens(client_id, client_secret, code, redirect_uri):
    """
    Exchanges authorization code for Google tokens.
    Uses pure Python standard library (urllib.request) - zero heavy external dependencies.
    """
    token_url = "https://oauth2.googleapis.com/token"
    payload = urllib.parse.urlencode({
        'code': code,
        'client_id': client_id,
        'client_secret': client_secret,
        'redirect_uri': redirect_uri,
        'grant_type': 'authorization_code'
    }).encode('utf-8')

    req = urllib.request.Request(
        token_url,
        data=payload,
        headers={'Content-Type': 'application/x-www-form-urlencoded'}
    )

    try:
        with urllib.request.urlopen(req, timeout=10) as response:
            res_data = response.read().decode('utf-8')
            return json.loads(res_data)
    except Exception as e:
        current_app.logger.error(f"Error exchanging OAuth code: {e}")
        return None

def get_google_user_info(access_token):
    """
    Fetches verified user identity from Google UserInfo endpoint using access token.
    Returns dict with keys: sub, email, name, picture.
    """
    userinfo_url = "https://www.googleapis.com/oauth2/v3/userinfo"
    req = urllib.request.Request(
        userinfo_url,
        headers={'Authorization': f'Bearer {access_token}'}
    )

    try:
        with urllib.request.urlopen(req, timeout=10) as response:
            res_data = response.read().decode('utf-8')
            return json.loads(res_data)
    except Exception as e:
        current_app.logger.error(f"Error fetching Google userinfo: {e}")
        return None
