from flask import Blueprint

payments_bp = Blueprint("payments", __name__, url_prefix="/payments")

from app.modules.payments import routes  # noqa: E402, F401
