"""Phân hệ Tài khoản, Đăng nhập, Khóa 15 phút, RBAC & Sao lưu/Khôi phục CSDL (SCR-01..03, SCR-12)."""

import io
import os
import re
import sqlite3
from datetime import datetime, timedelta, timezone
from flask import abort, current_app, flash, redirect, render_template, request, send_file, session, url_for
from app.decorators import get_current_user, login_required, role_required
from app.models import ROLE_ACCOUNTANT, ROLE_ADMIN, ROLE_LABELS, User, db, utc_now
from app.modules.auth import auth_bp
from app.utils import log_audit, parse_int
from scripts.backup_db import create_sqlite_backup, validate_sqlite_backup_file

USERNAME_RE = re.compile(r"^[a-z0-9_]{4,30}$")
PHONE_RE = re.compile(r"^0\d{9}$")
EMAIL_RE = re.compile(r"^[^@\s]+@[^@\s]+\.[^@\s]+$")


def _is_valid_password(pw: str) -> bool:
    return len(pw) >= 8 and any(c.isalpha() for c in pw) and any(c.isdigit() for c in pw)


@auth_bp.route("/login", methods=["GET", "POST"])
def login():
    if get_current_user():
        return redirect(url_for("dashboard"))

    if request.method == "POST":
        username = request.form.get("username", "").strip()
        password = request.form.get("password", "")
        user = User.query.filter_by(username=username).first()

        if not user:
            flash("Tên đăng nhập hoặc mật khẩu không đúng.", "danger")
            return render_template("auth/login.html")

        if not user.is_active:
            flash("Tài khoản đã bị khóa, vui lòng liên hệ Trưởng BQT.", "danger")
            return render_template("auth/login.html")

        if user.is_locked:
            mins_left = max(1, int((user.locked_until - utc_now()).total_seconds() // 60) + 1)
            local_unlock = user.locked_until.replace(tzinfo=timezone.utc).astimezone().strftime("%H:%M")
            flash(
                f"Tài khoản đang bị tạm khóa 15 phút (mở lại lúc ~{local_unlock}, còn khoảng {mins_left} phút).",
                "danger",
            )
            return render_template("auth/login.html")

        if not user.check_password(password):
            user.failed_attempts += 1
            if user.failed_attempts >= 5:
                user.locked_until = utc_now() + timedelta(minutes=15)
                log_audit(user.id, "ACCOUNT_LOCKED", "users", user.id, reason="Nhập sai mật khẩu 5 lần liên tiếp")
                flash("Tài khoản đã bị tạm khóa 15 phút do nhập sai 5 lần liên tiếp.", "danger")
            else:
                flash("Tên đăng nhập hoặc mật khẩu không đúng.", "danger")
            db.session.commit()
            return render_template("auth/login.html")

        user.failed_attempts = 0
        user.locked_until = None
        log_audit(user.id, "LOGIN", "users", user.id, new_value=user.role, reason="Đăng nhập hệ thống thành công")
        db.session.commit()

        session.clear()
        session.permanent = True
        session["user_id"] = user.id

        if user.must_change_password:
            flash("Vui lòng đổi mật khẩu tạm trong lần đăng nhập đầu tiên.", "info")
            return redirect(url_for("auth.profile"))

        return redirect(url_for("dashboard"))

    return render_template("auth/login.html")


@auth_bp.route("/logout", methods=["POST"])
@login_required
def logout():
    session.clear()
    flash("Đã đăng xuất an toàn.", "success")
    return redirect(url_for("auth.login"))


@auth_bp.route("/profile", methods=["GET", "POST"])
@login_required
def profile():
    user = get_current_user()
    if request.method == "POST":
        action = request.form.get("action")
        if action == "update_info":
            full_name = request.form.get("full_name", "").strip()
            phone = request.form.get("phone", "").strip()
            email = request.form.get("email", "").strip()

            if not full_name:
                flash("Họ và tên không được để trống.", "danger")
            elif phone and not PHONE_RE.match(phone):
                flash("Số điện thoại phải gồm đúng 10 chữ số và bắt đầu bằng số 0 (VD: 0912345678).", "danger")
            elif email and not EMAIL_RE.match(email):
                flash("Định dạng email không hợp lệ.", "danger")
            else:
                old_info = f"{user.full_name} | {user.phone} | {user.email}"
                user.full_name = full_name
                user.phone = phone
                user.email = email
                log_audit(
                    user.id,
                    "UPDATE_PROFILE",
                    "users",
                    user.id,
                    old_value=old_info,
                    new_value=f"{full_name} | {phone} | {email}",
                )
                db.session.commit()
                flash("Đã cập nhật thông tin cá nhân thành công.", "success")

        elif action == "change_password":
            old_pw = request.form.get("old_password", "")
            new_pw = request.form.get("new_password", "")
            confirm_pw = request.form.get("confirm_password", "")
            if not user.check_password(old_pw):
                flash("Mật khẩu hiện tại không đúng.", "danger")
            elif not _is_valid_password(new_pw):
                flash("Mật khẩu mới phải từ 8 ký tự trở lên và bao gồm cả chữ cái lẫn chữ số.", "danger")
            elif new_pw != confirm_pw:
                flash("Xác nhận mật khẩu mới không khớp.", "danger")
            elif user.check_password(new_pw):
                flash("Mật khẩu mới không được trùng với mật khẩu hiện tại.", "danger")
            else:
                user.set_password(new_pw)
                user.must_change_password = False
                log_audit(user.id, "CHANGE_PASSWORD", "users", user.id, reason="Người dùng tự đổi mật khẩu")
                db.session.commit()
                flash("Đổi mật khẩu thành công.", "success")
        return redirect(url_for("auth.profile"))

    return render_template("auth/profile.html", user=user)


@auth_bp.route("/users", methods=["GET", "POST"])
@role_required(ROLE_ADMIN)
def users_list():
    admin = get_current_user()
    if request.method == "POST":
        action = request.form.get("action")
        target_id = parse_int(request.form.get("user_id"), 0)

        if action == "create":
            username = request.form.get("username", "").strip().lower()
            full_name = request.form.get("full_name", "").strip()
            role = request.form.get("role", "")
            phone = request.form.get("phone", "").strip()
            email = request.form.get("email", "").strip()
            temp_pw = request.form.get("temp_password", "BlueMoon@2026")

            if not USERNAME_RE.match(username):
                flash("Tên đăng nhập phải từ 4–30 ký tự (chữ thường a-z, số 0-9 hoặc dấu gạch dưới _).", "danger")
            elif not full_name or role not in ROLE_LABELS:
                flash("Vui lòng nhập đầy đủ họ tên và vai trò.", "danger")
            elif User.query.filter_by(username=username).first():
                flash("Tên đăng nhập đã tồn tại.", "danger")
            elif phone and not PHONE_RE.match(phone):
                flash("Số điện thoại không hợp lệ (phải gồm 10 chữ số bắt đầu bằng 0).", "danger")
            elif email and not EMAIL_RE.match(email):
                flash("Email không đúng định dạng.", "danger")
            elif not _is_valid_password(temp_pw):
                flash("Mật khẩu tạm phải từ 8 ký tự trở lên, gồm cả chữ và số.", "danger")
            else:
                new_u = User(
                    username=username,
                    full_name=full_name,
                    phone=phone,
                    email=email,
                    role=role,
                    must_change_password=True,
                )
                new_u.set_password(temp_pw)
                db.session.add(new_u)
                db.session.flush()
                log_audit(admin.id, "CREATE_USER", "users", new_u.id, new_value=f"{username} ({role})")
                db.session.commit()
                flash(f"Đã cấp tài khoản '{username}' (bắt buộc đổi mật khẩu lần đầu).", "success")

        elif action == "change_role":
            target = db.session.get(User, target_id) if target_id else None
            new_role = request.form.get("new_role", "")
            if target and new_role in ROLE_LABELS and target.role != new_role:
                if target.role == ROLE_ADMIN and target.is_active:
                    active_admins = User.query.filter_by(role=ROLE_ADMIN, is_active=True).count()
                    if active_admins <= 1:
                        flash("Không thể chuyển vai trò của Trưởng BQT hoạt động cuối cùng.", "danger")
                        return redirect(url_for("auth.users_list"))
                old_role = target.role
                target.role = new_role
                log_audit(
                    admin.id,
                    "CHANGE_ROLE",
                    "users",
                    target.id,
                    old_value=old_role,
                    new_value=new_role,
                    reason=f"Đổi vai trò tài khoản {target.username}",
                )
                db.session.commit()
                flash(f"Đã đổi vai trò của '{target.username}' sang {ROLE_LABELS[new_role]}.", "success")

        elif action == "toggle_active":
            target = db.session.get(User, target_id) if target_id else None
            if target:
                if target.role == ROLE_ADMIN and target.is_active:
                    active_admins = User.query.filter_by(role=ROLE_ADMIN, is_active=True).count()
                    if active_admins <= 1:
                        flash("Không thể khóa tài khoản Trưởng BQT hoạt động cuối cùng.", "danger")
                        return redirect(url_for("auth.users_list"))
                target.is_active = not target.is_active
                log_audit(admin.id, "TOGGLE_USER_ACTIVE", "users", target.id, new_value=str(target.is_active))
                db.session.commit()
                flash(f"Đã cập nhật trạng thái tài khoản '{target.username}'.", "success")

        elif action == "unlock":
            target = db.session.get(User, target_id) if target_id else None
            if target:
                target.failed_attempts = 0
                target.locked_until = None
                log_audit(admin.id, "UNLOCK_USER", "users", target.id, reason="Trưởng BQT mở khóa sớm")
                db.session.commit()
                flash(f"Đã mở khóa sớm cho '{target.username}'.", "success")

        elif action == "reset_password":
            target = db.session.get(User, target_id) if target_id else None
            if target:
                target.set_password("BlueMoon@2026")
                target.must_change_password = True
                target.failed_attempts = 0
                target.locked_until = None
                log_audit(admin.id, "RESET_PASSWORD", "users", target.id, reason="Đặt lại mật khẩu tạm")
                db.session.commit()
                flash(f"Đã đặt lại mật khẩu tạm (BlueMoon@2026) cho '{target.username}'.", "success")

        return redirect(url_for("auth.users_list"))

    users = User.query.order_by(User.created_at.asc()).all()
    return render_template("auth/users.html", users=users, role_labels=ROLE_LABELS)


# ==============================================================================
# SCR-12 / UC-19: SAO LƯU & KHÔI PHỤC CSDL (BẢO VỆ DỮ LIỆU CCCD NĐ 13/2023)
# ==============================================================================

def _get_backup_dir() -> str:
    bdir = os.path.join(current_app.config["INSTANCE_DIR"], "backups")
    os.makedirs(bdir, exist_ok=True)
    return bdir


def _get_db_file_path() -> str:
    uri = current_app.config["SQLALCHEMY_DATABASE_URI"]
    if uri.startswith("sqlite:///"):
        return uri.replace("sqlite:///", "", 1)
    return current_app.config["DEFAULT_DB_PATH"]


def _perform_safe_restore(src_file: str, db_path: str, backup_dir: str) -> None:
    """Thực hiện sao lưu an toàn pre_restore rồi mới khôi phục ghi đè từ tệp đã qua kiểm định."""
    create_sqlite_backup(db_path=db_path, backup_dir=backup_dir, prefix="pre_restore", keep_min=30)
    db.session.remove()
    db.engine.dispose()
    src_conn = sqlite3.connect(src_file)
    dst_conn = sqlite3.connect(db_path)
    try:
        with dst_conn:
            src_conn.backup(dst_conn)
    finally:
        dst_conn.close()
        src_conn.close()


@auth_bp.route("/backups", methods=["GET", "POST"])
@role_required(ROLE_ADMIN, ROLE_ACCOUNTANT)
def backups():
    user = get_current_user()
    backup_dir = _get_backup_dir()
    db_path = _get_db_file_path()

    if request.method == "POST":
        action = request.form.get("action")
        if action == "create_backup":
            dest = create_sqlite_backup(db_path=db_path, backup_dir=backup_dir, prefix="bluemoon_manual", keep_min=30)
            fname = os.path.basename(dest)
            log_audit(user.id, "BACKUP_DATABASE", "system", new_value=fname, reason="Tạo bản sao lưu trên máy chủ")
            db.session.commit()
            flash(f"Đã tạo bản sao lưu an toàn trên máy chủ: {fname}", "success")

        elif action == "restore_existing":
            if user.role != ROLE_ADMIN:
                log_audit(user.id, "ACCESS_DENIED", "backups", reason="Chỉ Trưởng BQT được khôi phục CSDL")
                db.session.commit()
                abort(403)
            fname = os.path.basename(request.form.get("filename", ""))
            src_file = os.path.join(backup_dir, fname)
            is_valid, err_msg = validate_sqlite_backup_file(src_file)
            if not is_valid:
                flash(f"Không thể khôi phục: {err_msg}", "danger")
            else:
                _perform_safe_restore(src_file, db_path, backup_dir)
                log_audit(user.id, "RESTORE_DATABASE", "system", new_value=fname, reason="Khôi phục CSDL từ bản lưu")
                db.session.commit()
                flash(f"Đã khôi phục CSDL từ '{fname}' thành công.", "success")

        elif action == "restore_upload":
            if user.role != ROLE_ADMIN:
                log_audit(user.id, "ACCESS_DENIED", "backups", reason="Chỉ Trưởng BQT được khôi phục CSDL từ tệp")
                db.session.commit()
                abort(403)
            up = request.files.get("backup_file")
            if not up or not up.filename or not up.filename.lower().endswith(".db"):
                flash("Vui lòng chọn tệp sao lưu định dạng .db.", "danger")
            else:
                ts = datetime.now().strftime("%Y%m%d_%H%M%S_%f")
                temp_path = os.path.join(backup_dir, f"tmp_validate_{ts}.db")
                up.save(temp_path)
                is_valid, err_msg = validate_sqlite_backup_file(temp_path)
                if not is_valid:
                    try:
                        os.remove(temp_path)
                    except OSError:
                        pass
                    flash(f"Tệp tải lên bị từ chối: {err_msg}", "danger")
                else:
                    final_uploaded = os.path.join(backup_dir, f"uploaded_{ts}.db")
                    os.replace(temp_path, final_uploaded)
                    _perform_safe_restore(final_uploaded, db_path, backup_dir)
                    log_audit(user.id, "RESTORE_DATABASE_UPLOAD", "system", new_value=os.path.basename(final_uploaded))
                    db.session.commit()
                    flash("Đã kiểm định và khôi phục CSDL từ tệp tải lên thành công.", "success")

        return redirect(url_for("auth.backups"))

    files = []
    for f in os.listdir(backup_dir):
        if f.endswith(".db") and not f.startswith("tmp_validate_"):
            full = os.path.join(backup_dir, f)
            stat = os.stat(full)
            files.append(
                {
                    "name": f,
                    "size_kb": round(stat.st_size / 1024, 1),
                    "mtime": datetime.fromtimestamp(stat.st_mtime),
                }
            )
    files.sort(key=lambda x: x["mtime"], reverse=True)
    return render_template("auth/backups.html", backups=files)


@auth_bp.route("/backups/download/<path:filename>")
@role_required(ROLE_ADMIN)
def download_backup(filename: str):
    """Chỉ Trưởng BQT (ADMIN) được tải tệp CSDL thô vì chứa dữ liệu CCCD cư dân (NĐ 13/2023/NĐ-CP)."""
    user = get_current_user()
    safe_name = os.path.basename(filename)
    full = os.path.join(_get_backup_dir(), safe_name)
    if not os.path.isfile(full):
        flash("Tệp sao lưu không tồn tại.", "danger")
        return redirect(url_for("auth.backups"))
    log_audit(user.id, "DOWNLOAD_BACKUP_DB", "system", new_value=safe_name)
    db.session.commit()
    return send_file(full, as_attachment=True, download_name=safe_name)


@auth_bp.route("/backups/export.sql")
@role_required(ROLE_ADMIN)
def export_sql_dump():
    """Chỉ Trưởng BQT (ADMIN) được tải bản .sql đầy đủ vì chứa bảng nhân khẩu/CCCD."""
    user = get_current_user()
    db_path = _get_db_file_path()
    conn = sqlite3.connect(db_path)
    try:
        sql_text = "\n".join(conn.iterdump())
    finally:
        conn.close()
    log_audit(user.id, "EXPORT_SQL_DUMP", "system", reason="Tải tệp .sql sao lưu toàn bộ CSDL")
    db.session.commit()
    buf = io.BytesIO(sql_text.encode("utf-8"))
    ts = datetime.now().strftime("%Y%m%d_%H%M%S")
    return send_file(buf, as_attachment=True, download_name=f"bluemoon_dump_{ts}.sql", mimetype="application/sql")
