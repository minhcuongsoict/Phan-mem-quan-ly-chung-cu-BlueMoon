"""API của Trợ lý BlueMoon (chỉ đọc, dành cho người đã đăng nhập)."""

from flask import jsonify, request

from app.decorators import get_current_user, login_required
from app.modules.assistant import assistant_bp
from app.modules.assistant.knowledge import SUGGESTIONS
from app.modules.assistant.service import MAX_QUESTION_CHARS, ai_enabled, allow_request, answer_question


@assistant_bp.app_context_processor
def inject_assistant():
    user = get_current_user()
    return {
        "assistant_suggestions": SUGGESTIONS.get(user.role, ()) if user else (),
        "assistant_ai_enabled": ai_enabled(),
    }


@assistant_bp.route("/ask", methods=["POST"])
@login_required
def ask():
    user = get_current_user()
    payload = request.get_json(silent=True)
    question = payload.get("question") if isinstance(payload, dict) else None
    if not isinstance(question, str) or not question.strip():
        return jsonify({"error": "Vui lòng nhập câu hỏi."}), 400
    question = question.strip()
    if len(question) > MAX_QUESTION_CHARS:
        return jsonify({"error": f"Câu hỏi quá dài (tối đa {MAX_QUESTION_CHARS} ký tự)."}), 400
    if not allow_request(user.id):
        return jsonify({"error": "Bạn hỏi hơi nhanh, vui lòng chờ một phút rồi thử lại."}), 429
    return jsonify(answer_question(question, payload.get("history"), user))
