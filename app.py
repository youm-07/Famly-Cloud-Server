import os
from flask import Flask, jsonify, render_template, request, redirect, url_for, session, flash, g
from config import config
from database import init_db, register_db_handlers, get_db
from user import (
    get_user_by_username,
    get_user_by_id,
    get_user_by_google_sub,
    verify_password,
    create_pending_google_user,
    get_all_users,
    activate_user,
    deactivate_user
)
from auth import (
    login_required,
    admin_required,
    generate_oauth_state,
    get_google_auth_url,
    exchange_code_for_tokens,
    get_google_user_info
)

def create_app(config_name=None):
    if config_name is None:
        config_name = os.environ.get('FLASK_ENV', 'development')

    app = Flask(__name__)
    app.config.from_object(config.get(config_name, config['default']))

    # Register DB teardown handler and init DB
    register_db_handlers(app)
    init_db(app)

    # Routes
    @app.route('/')
    def index():
        if session.get('user_id'):
            return redirect(url_for('dashboard'))
        return render_template(
            'index.html',
            app_name=app.config['APP_NAME'],
            app_version=app.config['APP_VERSION'],
            status='Server is running.'
        )

    @app.route('/health')
    def health():
        return jsonify({
            'status': 'ok',
            'app_name': app.config['APP_NAME'],
            'version': app.config['APP_VERSION']
        }), 200

    @app.route('/login', methods=['GET', 'POST'])
    def login():
        if session.get('user_id'):
            return redirect(url_for('dashboard'))

        if request.method == 'POST':
            username = request.form.get('username', '').strip()
            password = request.form.get('password', '')

            if not username or not password:
                flash("Username and password are required.", "error")
                return render_template('login.html', app_name=app.config['APP_NAME'])

            db = get_db()
            user = get_user_by_username(db, username)

            if not user or not user['password_hash'] or not verify_password(user['password_hash'], password):
                flash("Invalid username or password.", "error")
                return render_template('login.html', app_name=app.config['APP_NAME'])

            if not user['is_active']:
                flash("Your account is pending administrator approval or has been deactivated.", "warning")
                return render_template('login.html', app_name=app.config['APP_NAME'])

            # Log user in securely
            session.clear()
            session['user_id'] = user['id']
            session['login_method'] = 'local'
            
            next_page = request.args.get('next')
            if next_page and next_page.startswith('/'):
                return redirect(next_page)
            return redirect(url_for('dashboard'))

        return render_template('login.html', app_name=app.config['APP_NAME'])

    @app.route('/auth/google')
    def auth_google():
        client_id = app.config['GOOGLE_CLIENT_ID']
        if not client_id:
            flash("Google Login is not configured on this server. Contact the administrator.", "warning")
            return redirect(url_for('login'))

        state = generate_oauth_state()
        redirect_uri = app.config['GOOGLE_REDIRECT_URI']
        auth_url = get_google_auth_url(client_id, redirect_uri, state)
        return redirect(auth_url)

    @app.route('/auth/google/callback')
    def auth_google_callback():
        # Validate OAuth state to prevent CSRF attacks
        expected_state = session.pop('oauth_state', None)
        received_state = request.args.get('state')

        if not expected_state or expected_state != received_state:
            flash("Invalid OAuth state token. Authentication request timed out or was interrupted.", "error")
            return redirect(url_for('login'))

        error = request.args.get('error')
        if error:
            flash(f"Google authentication canceled or failed: {error}", "error")
            return redirect(url_for('login'))

        code = request.args.get('code')
        if not code:
            flash("Missing authorization code from Google.", "error")
            return redirect(url_for('login'))

        client_id = app.config['GOOGLE_CLIENT_ID']
        client_secret = app.config['GOOGLE_CLIENT_SECRET']
        redirect_uri = app.config['GOOGLE_REDIRECT_URI']

        tokens = exchange_code_for_tokens(client_id, client_secret, code, redirect_uri)
        if not tokens or 'access_token' not in tokens:
            flash("Failed to obtain authentication tokens from Google.", "error")
            return redirect(url_for('login'))

        userinfo = get_google_user_info(tokens['access_token'])
        if not userinfo or 'sub' not in userinfo:
            flash("Failed to retrieve Google profile identity.", "error")
            return redirect(url_for('login'))

        google_sub = userinfo['sub']
        email = userinfo.get('email', '')
        name = userinfo.get('name', email or 'Google User')
        picture = userinfo.get('picture', '')

        db = get_db()
        user = get_user_by_google_sub(db, google_sub)

        if user:
            if not user['is_active']:
                flash("Your Google account is pending administrator approval.", "warning")
                return redirect(url_for('login'))

            session.clear()
            session['user_id'] = user['id']
            session['login_method'] = 'google'
            return redirect(url_for('dashboard'))

        # If Google account is unknown, register as a pending user for admin approval
        base_username = (email.split('@')[0] if email else f"google_{google_sub[:8]}").lower()
        username = base_username
        counter = 1
        while get_user_by_username(db, username):
            username = f"{base_username}_{counter}"
            counter += 1

        try:
            create_pending_google_user(
                db_conn=db,
                username=username,
                display_name=name,
                google_sub=google_sub,
                email=email,
                picture=picture
            )
            flash("Google account registered! Access is pending administrator approval.", "warning")
        except Exception as e:
            app.logger.error(f"Error registering pending Google user: {e}")
            flash("Failed to process Google login request.", "error")

        return redirect(url_for('login'))

    @app.route('/dashboard')
    @login_required
    def dashboard():
        db = get_db()
        user = g.current_user
        login_method = session.get('login_method', 'local')
        all_users = get_all_users(db) if user['is_admin'] else []

        return render_template(
            'dashboard.html',
            app_name=app.config['APP_NAME'],
            user=user,
            login_method=login_method,
            all_users=all_users
        )

    @app.route('/admin/users/toggle', methods=['POST'])
    @admin_required
    def admin_toggle_user():
        user_id = request.form.get('user_id', type=int)
        if not user_id:
            flash("Invalid user request.", "error")
            return redirect(url_for('dashboard'))

        if user_id == g.current_user['id']:
            flash("You cannot change your own admin account status.", "error")
            return redirect(url_for('dashboard'))

        db = get_db()
        target_user = get_user_by_id(db, user_id)
        if not target_user:
            flash("User not found.", "error")
            return redirect(url_for('dashboard'))

        if target_user['is_active']:
            deactivate_user(db, user_id)
            flash(f"User '{target_user['username']}' deactivated.", "success")
        else:
            activate_user(db, user_id)
            flash(f"User '{target_user['username']}' approved and activated.", "success")

        return redirect(url_for('dashboard'))

    @app.route('/logout', methods=['GET', 'POST'])
    def logout():
        session.clear()
        flash("You have been logged out.", "success")
        return redirect(url_for('login'))

    # Error handlers
    @app.errorhandler(404)
    def page_not_found(e):
        return render_template('404.html', app_name=app.config['APP_NAME']), 404

    @app.errorhandler(500)
    def internal_server_error(e):
        return render_template('500.html', app_name=app.config['APP_NAME']), 500

    return app

app = create_app()

if __name__ == '__main__':
    port = int(os.environ.get('PORT', 5000))
    app.run(host='0.0.0.0', port=port)
