"""Kiểm tra đăng nhập và phân quyền RBAC 4 vai trò."""

from functools import wraps
from flask import abort, flash, redirect, session, url_for
from app.models import AuditLog, User, db


def get_current_user() -> User | None:
    user_id = session.get("user_id")
    if not user_id:
        return None
    user = db.session.get(User, user_id)
    if not user or not user.is_active:
        session.clear()
        return None
    return user


def login_required(view_func):
    @wraps(view_func)
    def wrapped(*args, **kwargs):
        user = get_current_user()
        if not user:
            flash("Vui lòng đăng nhập để tiếp tục.", "warning")
            return redirect(url_for("auth.login"))
        if user.must_change_password and not kwargs.get("_allow_password_change"):
            from flask import request
            if request.endpoint not in ("auth.profile", "auth.logout"):
                flash("Bạn cần đổi mật khẩu lần đầu trước khi sử dụng hệ thống.", "info")
                return redirect(url_for("auth.profile"))
        return view_func(*args, **kwargs)
    return wrapped


def role_required(*allowed_roles: str):
    def decorator(view_func):
        @wraps(view_func)
        @login_required
        def wrapped(*args, **kwargs):
            user = get_current_user()
            if user.role not in allowed_roles:
                from flask import request
                db.session.add(
                    AuditLog(
                        actor_id=user.id,
                        action="ACCESS_DENIED",
                        target_table="route",
                        old_value=user.role,
                        new_value=request.path,
                        reason=f"Truy cập trái phép chức năng yêu cầu {','.join(allowed_roles)}",
                    )
                )
                db.session.commit()
                abort(403)
            return view_func(*args, **kwargs)
        return wrapped
    return decorator
