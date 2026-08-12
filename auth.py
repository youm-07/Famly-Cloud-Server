from functools import wraps
from flask import session, redirect, url_for, request, flash, g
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
