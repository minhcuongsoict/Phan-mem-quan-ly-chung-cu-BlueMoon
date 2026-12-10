from flask import Blueprint

fees_bp = Blueprint("fees", __name__, url_prefix="/fees")

from app.modules.fees import routes  # noqa: E402, F401
