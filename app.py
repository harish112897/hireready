import logging
import os

from flask import Flask, jsonify, request, send_from_directory
from werkzeug.exceptions import HTTPException
from werkzeug.security import generate_password_hash

from config import Config
from extensions import db

FRONTEND_DIR = os.path.abspath(os.path.join(os.path.dirname(__file__), "..", "frontend"))


def create_app(config_object=Config):
    app = Flask(__name__, static_folder=FRONTEND_DIR, static_url_path="")
    app.config.from_object(config_object)
    logging.basicConfig(level=logging.INFO)
    os.makedirs(app.config["UPLOAD_DIR"], exist_ok=True)
    db.init_app(app)

    from routes_admin import bp as admin_bp
    from routes_auth import bp as auth_bp
    from routes_user import bp as user_bp
    app.register_blueprint(auth_bp)
    app.register_blueprint(user_bp)
    app.register_blueprint(admin_bp)

    @app.get("/")
    def index():
        return send_from_directory(FRONTEND_DIR, "index.html")

    @app.get("/admin")
    def admin_page():
        return send_from_directory(FRONTEND_DIR, "admin.html")

    @app.errorhandler(HTTPException)
    def http_error(e):
        if request.path.startswith("/api/"):
            msg = "File is too large (max 10 MB)." if e.code == 413 else e.description
            return jsonify(error=msg), e.code
        return e

    @app.errorhandler(Exception)
    def unhandled(e):
        db.session.rollback()
        app.logger.exception("Unhandled error")
        return jsonify(error="Something went wrong. Please try again."), 500

    @app.after_request
    def security_headers(resp):
        resp.headers.setdefault("X-Content-Type-Options", "nosniff")
        resp.headers.setdefault("X-Frame-Options", "DENY")
        resp.headers.setdefault("Referrer-Policy", "strict-origin-when-cross-origin")
        return resp

    with app.app_context():
        import models  # noqa: F401  (register tables)
        db.create_all()
        _seed_admin(app)
    return app


def _seed_admin(app):
    from models import User
    if User.query.filter_by(role="admin").first():
        return
    cfg = app.config
    db.session.add(User(username=cfg["ADMIN_USERNAME"], email=cfg["ADMIN_EMAIL"], role="admin",
                        password_hash=generate_password_hash(cfg["ADMIN_PASSWORD"])))
    db.session.commit()
    app.logger.warning("Created admin user '%s' – change the password via ADMIN_PASSWORD before going live.",
                       cfg["ADMIN_USERNAME"])


app = create_app()

if __name__ == "__main__":
    app.run(host="0.0.0.0", port=int(os.getenv("PORT", "5000")), debug=os.getenv("FLASK_DEBUG") == "1")
