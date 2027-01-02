"""
Initialize the OverAchiever application.
"""

from dotenv import load_dotenv
from flask import Flask
from flask_login import LoginManager

from .config import configure
from .helpers import (
    cookie_notice,
    cross_site,
    csrf,
    deleted_rows,
    error_pages,
    persistent_login,
    platform_icons,
    profile_expiry,
    security_headers,
    url_converters,
)

load_dotenv()

app = Flask(__name__, static_folder=None)
configure(app)
cross_site.init_app(app)
csrf.init_app(app)
persistent_login.init_app(app)
cookie_notice.init_app(app)
deleted_rows.init_app(app)
error_pages.init_app(app)
platform_icons.init_app(app)
profile_expiry.init_app(app)
security_headers.init_app(app)
url_converters.init_app(app)

login_manager = LoginManager()
login_manager.init_app(app)
login_manager.login_view = "login"
login_manager.login_message = "Please log in to access this page."
login_manager.login_message_category = "error"

# Import sub-modules AFTER app and login_manager are created.
# Each module uses `from . import app` / `from . import login_manager`
# to register route decorators and callbacks on the already-created
# instances, avoiding circular-import issues.
from . import db, routes  # noqa: E402, F401

db.init_app(app)
