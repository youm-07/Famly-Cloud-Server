import os
from flask import Flask, jsonify, render_template, request, redirect, url_for, session, flash, g
from config import config
from database import init_db, register_db_handlers, get_db
from user import (
    create_user,
    get_user_by_username,
    get_user_by_id,
    verify_password,
    get_all_users,
    activate_user,
    deactivate_user
)
from auth import (
    login_required,
    admin_required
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
                flash("Your account is deactivated. Contact the administrator.", "warning")
                return render_template('login.html', app_name=app.config['APP_NAME'])

            # Log user in securely
            session.clear()
            session['user_id'] = user['id']
            
            next_page = request.args.get('next')
            if next_page and next_page.startswith('/'):
                return redirect(next_page)
            return redirect(url_for('dashboard'))

        return render_template('login.html', app_name=app.config['APP_NAME'])

    @app.route('/dashboard')
    @login_required
    def dashboard():
        db = get_db()
        user = g.current_user
        all_users = get_all_users(db) if user['is_admin'] else []

        return render_template(
            'dashboard.html',
            app_name=app.config['APP_NAME'],
            user=user,
            all_users=all_users
        )

    @app.route('/admin/users/create', methods=['POST'])
    @admin_required
    def admin_create_user():
        username = request.form.get('username', '').strip()
        display_name = request.form.get('display_name', '').strip()
        password = request.form.get('password', '')

        if not username or not password:
            flash("Username and password are required.", "error")
            return redirect(url_for('dashboard'))

        db = get_db()
        try:
            new_id = create_user(
                db_conn=db,
                username=username,
                password=password,
                display_name=display_name,
                is_admin=0,
                is_active=1
            )
            flash(f"Family member account '{username}' created successfully (ID: #{new_id}).", "success")
        except ValueError as e:
            flash(str(e), "error")
        except Exception as e:
            app.logger.error(f"Error creating family user: {e}")
            flash("Failed to create user account.", "error")

        return redirect(url_for('dashboard'))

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
            flash(f"User '{target_user['username']}' activated.", "success")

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
