"""Khởi tạo ứng dụng Flask BlueMoon v2.0 (tích hợp CSRFProtect & Flask-Migrate)."""

from datetime import date
import tempfile
from flask import Flask, jsonify, render_template
from flask_migrate import Migrate
from flask_wtf.csrf import CSRFError, CSRFProtect
from sqlalchemy import text
from app.config import Config
from app.decorators import get_current_user, login_required
from app.models import (
    APT_OCCUPIED,
    Apartment,
    BillingPeriod,
    Campaign,
    INV_PARTIAL,
    INV_UNPAID,
    Invoice,
    Payment,
    RES_PERMANENT,
    RES_TEMP_ABSENCE,
    RES_TEMP_RESIDENCE,
    Resident,
    STATUS_ACTIVE,
    TempResidence,
    UtilityBill,
    VEHICLE_CAR,
    VEHICLE_MOTORBIKE,
    Vehicle,
    db,
    ensure_apt_sep_schema,
)
from app.utils import (
    amount_to_words_vn,
    format_date_vn,
    format_datetime_vn,
    format_period_vn,
    format_vnd,
    status_label,
)

csrf = CSRFProtect()
migrate = Migrate()


def create_app(test_config: dict | None = None) -> Flask:
    app = Flask(__name__)
    app.config.from_object(Config)
    if test_config:
        app.config.update(test_config)
    if app.config.get("TESTING") and (not test_config or "TEMP_SECRET_DIR" not in test_config):
        app.config["TEMP_SECRET_DIR"] = tempfile.mkdtemp(prefix="bluemoon_test_secrets_")

    db.init_app(app)
    csrf.init_app(app)
    migrate.init_app(app, db)
    with app.app_context():
        ensure_apt_sep_schema()

    # Đăng ký Jinja2 filters
    app.jinja_env.filters["vnd"] = format_vnd
    app.jinja_env.filters["date_vn"] = format_date_vn
    app.jinja_env.filters["datetime_vn"] = format_datetime_vn
    app.jinja_env.filters["period_vn"] = format_period_vn
    app.jinja_env.filters["status_label"] = status_label
    app.jinja_env.filters["money_words"] = amount_to_words_vn

    @app.context_processor
    def inject_globals():
        return {
            "current_user": get_current_user(),
            "today_vn": format_date_vn(date.today()),
        }

    # Đăng ký 6 Blueprint phân hệ
    from app.modules.auth import auth_bp
    from app.modules.residents import residents_bp
    from app.modules.fees import fees_bp
    from app.modules.payments import payments_bp
    from app.modules.reports import reports_bp
    from app.modules.assistant import assistant_bp

    app.register_blueprint(auth_bp)
    app.register_blueprint(residents_bp)
    app.register_blueprint(fees_bp)
    app.register_blueprint(payments_bp)
    app.register_blueprint(reports_bp)
    app.register_blueprint(assistant_bp)

    @app.route("/")
    @login_required
    def dashboard():
        total_apts = Apartment.query.count()
        occupied_apts = Apartment.query.filter_by(status=APT_OCCUPIED).count()
        active_residents = Resident.query.filter(
            Resident.status.in_([RES_PERMANENT, RES_TEMP_RESIDENCE, RES_TEMP_ABSENCE])
        ).count()
        unpaid_invoices = Invoice.query.filter(Invoice.status.in_([INV_UNPAID, INV_PARTIAL])).all()
        total_debt = sum(i.remaining_amount for i in unpaid_invoices)
        debt_apts_count = len({i.apartment_id for i in unpaid_invoices})

        latest_period = BillingPeriod.query.order_by(BillingPeriod.period_month.desc()).first()
        period_due = 0
        period_paid = 0
        period_rate = 0
        if latest_period:
            p_invs = Invoice.query.filter_by(billing_period_id=latest_period.id).all()
            period_due = sum(i.amount_due for i in p_invs)
            period_paid = sum(i.amount_paid for i in p_invs)
            period_rate = round(period_paid * 100 / period_due, 1) if period_due > 0 else 0

        expiring_temps = [
            tr for tr in TempResidence.query.filter_by(status=STATUS_ACTIVE).all() if tr.is_expiring_soon
        ]
        recent_payments = Payment.query.order_by(Payment.paid_at.desc()).limit(6).all()
        active_campaigns = Campaign.currently_open()
        active_motorbikes = Vehicle.query.filter(Vehicle.effective_status == STATUS_ACTIVE, Vehicle.vehicle_type == VEHICLE_MOTORBIKE).count()
        active_cars = Vehicle.query.filter(Vehicle.effective_status == STATUS_ACTIVE, Vehicle.vehicle_type == VEHICLE_CAR).count()
        unpaid_utilities_count = UtilityBill.query.filter(UtilityBill.status.in_([INV_UNPAID, INV_PARTIAL])).count()

        return render_template(
            "dashboard.html",
            total_apts=total_apts,
            occupied_apts=occupied_apts,
            active_residents=active_residents,
            total_debt=total_debt,
            debt_apts_count=debt_apts_count,
            latest_period=latest_period,
            period_due=period_due,
            period_paid=period_paid,
            period_rate=period_rate,
            expiring_temps=expiring_temps,
            recent_payments=recent_payments,
            active_campaigns=active_campaigns,
            active_motorbikes=active_motorbikes,
            active_cars=active_cars,
            unpaid_utilities_count=unpaid_utilities_count,
        )

    @app.route("/health")
    def health():
        fk = db.session.execute(text("PRAGMA foreign_keys")).scalar()
        return jsonify({"status": "ok", "foreign_keys": fk})

    @app.errorhandler(CSRFError)
    def handle_csrf_error(err):
        return render_template("errors/400.html", reason=err.description), 400

    @app.errorhandler(403)
    def forbidden(_err):
        return render_template("errors/403.html"), 403

    @app.errorhandler(404)
    def not_found(_err):
        return render_template("errors/404.html"), 404

    @app.errorhandler(500)
    def internal_error(_err):
        db.session.rollback()
        return render_template("errors/500.html"), 500

    return app
