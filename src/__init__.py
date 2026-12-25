"""
Initialize the OverAchiever application.
"""

import os

from dotenv import load_dotenv
from flask import Flask
from flask_login import LoginManager

from .helpers.trusted_hosts import get_trusted_hosts

load_dotenv()

app = Flask(__name__, static_folder=None)
app.secret_key = os.environ.get("SECRET_KEY") or os.urandom(24)
app.config["TRUSTED_HOSTS"] = get_trusted_hosts()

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
