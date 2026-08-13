import os
try:
    from dotenv import load_dotenv
    load_dotenv()
except ImportError:
    pass

from flask import Flask, jsonify, render_template, request, redirect, url_for, session, flash, g, send_from_directory, abort
from werkzeug.middleware.proxy_fix import ProxyFix
from config import config
from database import init_db, register_db_handlers, get_db
from security import (
    generate_csrf_token,
    validate_csrf,
    get_client_ip,
    is_ip_locked_out,
    record_failed_login,
    clear_failed_logins,
    validate_host_header
)
from user import (
    create_user,
    get_user_by_username,
    get_user_by_id,
    verify_password,
    update_user,
    change_user_password,
    get_all_users,
    activate_user,
    deactivate_user,
    delete_user,
    get_dashboard_summary
)
from auth import (
    login_required,
    admin_required
)
from storage import (
    save_uploaded_file,
    create_folder,
    rename_folder,
    delete_folder,
    delete_file,
    rename_file,
    get_file_record,
    get_folder_contents,
    get_breadcrumbs,
    get_user_photos,
    get_user_videos,
    format_bytes,
    get_user_base_dir,
    validate_safe_path
)

def create_app(config_name=None):
    if config_name is None:
        config_name = os.environ.get('FLASK_ENV', 'development')

    app = Flask(__name__)
    app.config.from_object(config.get(config_name, config['default']))

    if app.config.get('USE_PROXY'):
        app.wsgi_app = ProxyFix(app.wsgi_app, x_for=1, x_proto=1, x_host=1, x_port=1, x_prefix=1)

    # Register DB teardown handler and init DB
    register_db_handlers(app)
    init_db(app)

    @app.context_processor
    def inject_csrf_token():
        return dict(csrf_token=generate_csrf_token)

    @app.before_request
    def security_before_request():
        if not validate_host_header(request):
            return "Invalid Host header.", 400

        if not validate_csrf(request):
            return "CSRF token missing or invalid.", 400

    @app.after_request
    def security_after_request(response):
        # HTTP Security Headers
        response.headers['X-Content-Type-Options'] = 'nosniff'
        response.headers['X-Frame-Options'] = 'SAMEORIGIN'
        response.headers['Referrer-Policy'] = 'strict-origin-when-cross-origin'
        response.headers['Content-Security-Policy'] = (
            "default-src 'self'; "
            "script-src 'self' 'unsafe-inline'; "
            "style-src 'self' 'unsafe-inline'; "
            "img-src 'self' data: blob:; "
            "media-src 'self' blob:; "
            "object-src 'none'; "
            "frame-ancestors 'self';"
        )
        
        # Cache-Control for private/authenticated routes
        private_paths = ('/dashboard', '/files', '/photos', '/videos', '/account', '/admin', '/folders', '/media')
        if session.get('user_id') or any(request.path.startswith(p) for p in private_paths):
            response.headers['Cache-Control'] = 'no-store, no-cache, must-revalidate, max-age=0'
            response.headers['Pragma'] = 'no-cache'

        return response

    # Routes
    @app.route('/')
    def index():
        if session.get('user_id'):
            return redirect(url_for('dashboard'))
        return render_template(
            'login.html',
            app_name=app.config['APP_NAME'],
            app_version=app.config['APP_VERSION']
        )

    @app.route('/health')
    def health():
        return jsonify({
            'status': 'ok'
        }), 200

    @app.route('/login', methods=['GET', 'POST'])
    def login():
        if session.get('user_id'):
            return redirect(url_for('dashboard'))

        client_ip = get_client_ip(request)

        if request.method == 'POST':
            if is_ip_locked_out(client_ip):
                flash("Too many failed login attempts. Please try again later.", "error")
                return render_template('login.html', app_name=app.config['APP_NAME']), 429

            username = request.form.get('username', '').strip()
            password = request.form.get('password', '')

            if not username or not password:
                record_failed_login(client_ip)
                flash("Please enter username and password.", "error")
                return render_template('login.html', app_name=app.config['APP_NAME'])

            db = get_db()
            user = get_user_by_username(db, username)

            if not user or not user['password_hash'] or not verify_password(user['password_hash'], password) or not user['is_active']:
                record_failed_login(client_ip)
                flash("Invalid username or password.", "error")
                return render_template('login.html', app_name=app.config['APP_NAME'])

            # Successful login clears failed-attempt counter
            clear_failed_logins(client_ip)

            # Log user in securely
            session.clear()
            session['user_id'] = user['id']
            generate_csrf_token()
            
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
        stats = get_dashboard_summary(
            storage_dir=app.config['STORAGE_DIR'],
            db_conn=db,
            user_id=user['id'],
            is_admin=bool(user['is_admin'])
        )

        return render_template(
            'dashboard.html',
            app_name=app.config['APP_NAME'],
            app_version=app.config['APP_VERSION'],
            user=user,
            stats=stats
        )

    # File Storage System Routes (Batch 5)
    @app.route('/files')
    @login_required
    def files_view():
        folder_id = request.args.get('folder_id', type=int)
        db = get_db()
        user_id = g.current_user['id']

        if folder_id is not None:
            cursor = db.cursor()
            cursor.execute("SELECT id FROM folders WHERE id = ? AND user_id = ?", (folder_id, user_id))
            if not cursor.fetchone():
                flash("Folder not found or access denied.", "error")
                return redirect(url_for('files_view'))

        subfolders, files = get_folder_contents(db, user_id, folder_id=folder_id)
        breadcrumbs = get_breadcrumbs(db, user_id, folder_id=folder_id)

        return render_template(
            'files.html',
            app_name=app.config['APP_NAME'],
            app_version=app.config['APP_VERSION'],
            subfolders=subfolders,
            files=files,
            breadcrumbs=breadcrumbs,
            current_folder_id=folder_id,
            format_bytes=format_bytes
        )

    @app.route('/files/upload', methods=['POST'])
    @login_required
    def upload_file_route():
        uploaded_files = request.files.getlist('files')
        folder_id = request.form.get('folder_id', type=int)
        user_id = g.current_user['id']

        if not uploaded_files or not any(f.filename for f in uploaded_files):
            flash("No file selected for upload.", "error")
            return redirect(url_for('files_view', folder_id=folder_id))

        db = get_db()
        success_count = 0

        for file_obj in uploaded_files:
            if file_obj and file_obj.filename:
                try:
                    save_uploaded_file(
                        db_conn=db,
                        storage_dir=app.config['STORAGE_DIR'],
                        user_id=user_id,
                        file_obj=file_obj,
                        folder_id=folder_id
                    )
                    success_count += 1
                except Exception as e:
                    app.logger.error(f"Upload error for {file_obj.filename}: {e}")
                    flash(f"Failed to upload {file_obj.filename}: {e}", "error")

        if success_count > 0:
            flash(f"{success_count} file(s) uploaded successfully.", "success")

        return redirect(url_for('files_view', folder_id=folder_id))

    @app.route('/files/download/<int:file_id>')
    @login_required
    def download_file_route(file_id):
        db = get_db()
        user_id = g.current_user['id']
        file_record = get_file_record(db, user_id, file_id)

        if not file_record:
            flash("File not found or access denied.", "error")
            return redirect(url_for('files_view'))

        user_base = get_user_base_dir(app.config['STORAGE_DIR'], user_id)
        try:
            full_path = validate_safe_path(user_base, file_record['file_path'])
            directory, stored_filename = os.path.split(full_path)

            return send_from_directory(
                directory=directory,
                path=stored_filename,
                as_attachment=True,
                download_name=file_record['original_name']
            )
        except Exception as e:
            app.logger.error(f"Download error for file_id {file_id}: {e}")
            flash("Access denied or file missing from disk.", "error")
            return redirect(url_for('files_view'))

    @app.route('/files/rename/<int:file_id>', methods=['POST'])
    @login_required
    def rename_file_route(file_id):
        new_name = request.form.get('new_name', '').strip()
        if not new_name:
            flash("File name cannot be empty.", "error")
            return redirect(url_for('files_view'))

        db = get_db()
        user_id = g.current_user['id']
        if rename_file(db, user_id, file_id, new_name):
            flash("File renamed successfully.", "success")
        else:
            flash("File not found or access denied.", "error")

        return redirect(request.referrer or url_for('files_view'))

    @app.route('/files/delete/<int:file_id>', methods=['POST'])
    @login_required
    def delete_file_route(file_id):
        db = get_db()
        user_id = g.current_user['id']
        try:
            delete_file(db, app.config['STORAGE_DIR'], user_id, file_id)
            flash("File deleted successfully.", "success")
        except ValueError as e:
            flash(str(e), "error")
        except Exception as e:
            app.logger.error(f"Delete file error: {e}")
            flash("Failed to delete file.", "error")

        return redirect(request.referrer or url_for('files_view'))

    @app.route('/folders/create', methods=['POST'])
    @login_required
    def create_folder_route():
        name = request.form.get('name', '').strip()
        parent_id = request.form.get('parent_id', type=int)
        user_id = g.current_user['id']

        if not name:
            flash("Folder name cannot be empty.", "error")
            return redirect(url_for('files_view', folder_id=parent_id))

        db = get_db()
        try:
            create_folder(db, user_id, name, parent_id=parent_id)
            flash(f"Folder '{name}' created successfully.", "success")
        except ValueError as e:
            flash(str(e), "error")
        except Exception as e:
            app.logger.error(f"Create folder error: {e}")
            flash("Failed to create folder.", "error")

        return redirect(url_for('files_view', folder_id=parent_id))

    @app.route('/folders/rename/<int:folder_id>', methods=['POST'])
    @login_required
    def rename_folder_route(folder_id):
        new_name = request.form.get('name', '').strip()
        user_id = g.current_user['id']

        if not new_name:
            flash("Folder name cannot be empty.", "error")
            return redirect(url_for('files_view'))

        db = get_db()
        try:
            rename_folder(db, user_id, folder_id, new_name)
            flash("Folder renamed successfully.", "success")
        except Exception as e:
            app.logger.error(f"Rename folder error: {e}")
            flash("Failed to rename folder.", "error")

        return redirect(request.referrer or url_for('files_view'))

    @app.route('/folders/delete/<int:folder_id>', methods=['POST'])
    @login_required
    def delete_folder_route(folder_id):
        db = get_db()
        user_id = g.current_user['id']

        try:
            delete_folder(db, user_id, folder_id)
            flash("Folder deleted successfully.", "success")
        except ValueError as e:
            flash(str(e), "error")
        except Exception as e:
            app.logger.error(f"Delete folder error: {e}")
            flash("Failed to delete folder.", "error")

        return redirect(request.referrer or url_for('files_view'))

    # Photos & Videos Routes (Batch 6)
    @app.route('/photos')
    @login_required
    def photos_view():
        db = get_db()
        user_id = g.current_user['id']
        photos = get_user_photos(db, user_id)
        return render_template(
            'photos.html',
            app_name=app.config['APP_NAME'],
            app_version=app.config['APP_VERSION'],
            photos=photos
        )

    @app.route('/photos/upload', methods=['POST'])
    @login_required
    def photos_upload_route():
        uploaded_files = request.files.getlist('files')
        user_id = g.current_user['id']

        if not uploaded_files or not any(f.filename for f in uploaded_files):
            flash("No photo selected for upload.", "error")
            return redirect(url_for('photos_view'))

        db = get_db()
        success_count = 0

        for file_obj in uploaded_files:
            if file_obj and file_obj.filename:
                try:
                    save_uploaded_file(
                        db_conn=db,
                        storage_dir=app.config['STORAGE_DIR'],
                        user_id=user_id,
                        file_obj=file_obj
                    )
                    success_count += 1
                except Exception as e:
                    app.logger.error(f"Photo upload error for {file_obj.filename}: {e}")
                    flash(f"Failed to upload {file_obj.filename}: {e}", "error")

        if success_count > 0:
            flash(f"{success_count} photo(s) uploaded successfully.", "success")

        return redirect(url_for('photos_view'))

    @app.route('/videos')
    @login_required
    def videos_view():
        db = get_db()
        user_id = g.current_user['id']
        videos = get_user_videos(db, user_id)
        return render_template(
            'videos.html',
            app_name=app.config['APP_NAME'],
            app_version=app.config['APP_VERSION'],
            videos=videos,
            format_bytes=format_bytes
        )

    @app.route('/videos/upload', methods=['POST'])
    @login_required
    def videos_upload_route():
        uploaded_files = request.files.getlist('files')
        user_id = g.current_user['id']

        if not uploaded_files or not any(f.filename for f in uploaded_files):
            flash("No video selected for upload.", "error")
            return redirect(url_for('videos_view'))

        db = get_db()
        success_count = 0

        for file_obj in uploaded_files:
            if file_obj and file_obj.filename:
                try:
                    save_uploaded_file(
                        db_conn=db,
                        storage_dir=app.config['STORAGE_DIR'],
                        user_id=user_id,
                        file_obj=file_obj
                    )
                    success_count += 1
                except Exception as e:
                    app.logger.error(f"Video upload error for {file_obj.filename}: {e}")
                    flash(f"Failed to upload {file_obj.filename}: {e}", "error")

        if success_count > 0:
            flash(f"{success_count} video(s) uploaded successfully.", "success")

        return redirect(url_for('videos_view'))

    @app.route('/media/view/<int:file_id>')
    @login_required
    def media_view_route(file_id):
        db = get_db()
        user_id = g.current_user['id']
        file_record = get_file_record(db, user_id, file_id)

        if not file_record:
            return jsonify({'error': 'File not found or access denied'}), 404

        user_base = get_user_base_dir(app.config['STORAGE_DIR'], user_id)
        try:
            full_path = validate_safe_path(user_base, file_record['file_path'])
            directory, stored_filename = os.path.split(full_path)

            # conditional=True enables HTTP Range headers for video seeking and image caching
            return send_from_directory(
                directory=directory,
                path=stored_filename,
                mimetype=file_record['mime_type'],
                conditional=True
            )
        except Exception as e:
            app.logger.error(f"Media view error for file_id {file_id}: {e}")
            return jsonify({'error': 'Access denied or media missing'}), 403

    @app.route('/account')
    @login_required
    def account():
        return render_template(
            'account.html',
            app_name=app.config['APP_NAME'],
            app_version=app.config['APP_VERSION'],
            user=g.current_user
        )

    @app.route('/account/update-profile', methods=['POST'])
    @login_required
    def update_profile():
        display_name = request.form.get('display_name', '').strip()
        if not display_name:
            flash("Display name cannot be empty.", "error")
            return redirect(url_for('account'))

        db = get_db()
        update_user(db, g.current_user['id'], display_name=display_name)
        flash("Display name updated successfully.", "success")
        return redirect(url_for('account'))

    @app.route('/account/change-password', methods=['POST'])
    @login_required
    def change_password_route():
        current_password = request.form.get('current_password', '')
        new_password = request.form.get('new_password', '')
        confirm_new_password = request.form.get('confirm_new_password', '')

        if not current_password or not new_password or not confirm_new_password:
            flash("All password fields are required.", "error")
            return redirect(url_for('account'))

        if new_password != confirm_new_password:
            flash("New passwords do not match.", "error")
            return redirect(url_for('account'))

        db = get_db()
        try:
            change_user_password(db, g.current_user['id'], current_password, new_password)
            flash("Password updated successfully.", "success")
        except ValueError as e:
            flash(str(e), "error")
        except Exception as e:
            app.logger.error(f"Error changing password: {e}")
            flash("Failed to change password.", "error")

        return redirect(url_for('account'))

    # Admin Family Member Management Routes
    @app.route('/admin/family-members')
    @admin_required
    def admin_family_members():
        db = get_db()
        users = get_all_users(db)
        return render_template(
            'admin_family.html',
            app_name=app.config['APP_NAME'],
            app_version=app.config['APP_VERSION'],
            users=users
        )

    @app.route('/admin/family-members/create', methods=['GET', 'POST'])
    @admin_required
    def admin_create_family_account():
        if request.method == 'POST':
            username = request.form.get('username', '').strip().lower()
            display_name = request.form.get('display_name', '').strip()
            password = request.form.get('password', '')
            confirm_password = request.form.get('confirm_password', '')

            if not username:
                flash("Username is required.", "error")
                return render_template('admin_create_user.html', app_name=app.config['APP_NAME'])

            if not display_name:
                flash("Display name is required.", "error")
                return render_template('admin_create_user.html', app_name=app.config['APP_NAME'])

            if not password:
                flash("Password is required.", "error")
                return render_template('admin_create_user.html', app_name=app.config['APP_NAME'])

            if password != confirm_password:
                flash("Passwords do not match.", "error")
                return render_template('admin_create_user.html', app_name=app.config['APP_NAME'])

            db = get_db()
            try:
                create_user(
                    db_conn=db,
                    username=username,
                    password=password,
                    display_name=display_name,
                    is_admin=0,
                    is_active=1
                )
                flash("Family account created successfully.", "success")
                return redirect(url_for('admin_family_members'))
            except ValueError as e:
                flash(str(e), "error")
            except Exception as e:
                app.logger.error(f"Error creating family account: {e}")
                flash("Failed to create family account.", "error")

        return render_template('admin_create_user.html', app_name=app.config['APP_NAME'])

    @app.route('/admin/family-members/edit/<int:user_id>', methods=['GET', 'POST'])
    @admin_required
    def admin_edit_family_member(user_id):
        db = get_db()
        target_user = get_user_by_id(db, user_id)
        if not target_user:
            flash("Family member not found.", "error")
            return redirect(url_for('admin_family_members'))

        if request.method == 'POST':
            display_name = request.form.get('display_name', '').strip()
            new_password = request.form.get('new_password', '')
            is_active_val = request.form.get('is_active')

            is_active = (is_active_val == '1') if (user_id != g.current_user['id']) else None

            try:
                update_user(
                    db_conn=db,
                    user_id=user_id,
                    display_name=display_name,
                    password=new_password if new_password else None,
                    is_active=is_active
                )
                flash("Family member account updated successfully.", "success")
                return redirect(url_for('admin_family_members'))
            except Exception as e:
                app.logger.error(f"Error updating user: {e}")
                flash("Failed to update user account.", "error")

        return render_template('admin_edit_user.html', app_name=app.config['APP_NAME'], target_user=target_user)

    @app.route('/admin/family-members/toggle', methods=['POST'])
    @admin_required
    def admin_toggle_user():
        user_id = request.form.get('user_id', type=int)
        if not user_id:
            flash("Invalid user request.", "error")
            return redirect(url_for('admin_family_members'))

        if user_id == g.current_user['id']:
            flash("You cannot change your own active status.", "error")
            return redirect(url_for('admin_family_members'))

        db = get_db()
        target_user = get_user_by_id(db, user_id)
        if not target_user:
            flash("User not found.", "error")
            return redirect(url_for('admin_family_members'))

        if target_user['is_active']:
            deactivate_user(db, user_id)
            flash(f"User '@{target_user['username']}' deactivated.", "warning")
        else:
            activate_user(db, user_id)
            flash(f"User '@{target_user['username']}' activated.", "success")

        return redirect(url_for('admin_family_members'))

    @app.route('/admin/family-members/delete/<int:user_id>', methods=['POST'])
    @admin_required
    def admin_delete_user_route(user_id):
        db = get_db()
        try:
            delete_user(db, user_id, requesting_user_id=g.current_user['id'])
            flash("User account deleted successfully.", "success")
        except ValueError as e:
            flash(str(e), "error")
        except Exception as e:
            app.logger.error(f"Error deleting user: {e}")
            flash("Failed to delete user account.", "error")

        return redirect(url_for('admin_family_members'))

    @app.route('/logout', methods=['GET', 'POST'])
    def logout():
        session.clear()
        flash("You have been logged out.", "info")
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
