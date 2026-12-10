from flask import Blueprint

residents_bp = Blueprint("residents", __name__, url_prefix="/residents")

from app.modules.residents import routes  # noqa: E402, F401
