"""Xử lý câu hỏi cho Trợ lý BlueMoon.

Có khóa GEMINI_API_KEY: gửi câu hỏi kèm kho bài hướng dẫn tới Google Gemini.
Không có khóa, hoặc lời gọi bị lỗi: tìm bài hướng dẫn phù hợp nhất ngay trên máy chủ.

Trợ lý không truy cập CSDL và không thực hiện thao tác nào. CCCD, số điện thoại, email
trong câu hỏi được che trước khi gửi ra ngoài.
"""

import re
import threading
import time
from collections import deque
from datetime import date

from flask import current_app, url_for

from app.models import ROLE_LABELS, ROLE_TREASURER, User
from app.modules.assistant.knowledge import ARTICLES, ARTICLES_BY_ID, SHORT_ROLE, Article
from app.utils import strip_accents

MAX_QUESTION_CHARS = 1000
MAX_HISTORY_TURNS = 8
MAX_HISTORY_CHARS = 2000
MAX_LINKS = 3

_LINK_MARK = re.compile(r"\[\[\s*([a-z0-9\-]+)\s*\]\]")

# ------------------------------------------------------------------ Che dữ liệu cá nhân

_REDACTIONS = (
    (re.compile(r"[\w.+\-]+@[\w\-]+(?:\.[\w\-]+)+"), "[email đã ẩn]"),
    (re.compile(r"(?<!\d)\d(?:[ .\-]?\d){11}(?!\d)"), "[CCCD đã ẩn]"),
    (re.compile(r"(?<!\d)(?:\+?84|0)(?:[ .\-]?\d){9}(?!\d)"), "[SĐT đã ẩn]"),
)


def redact(text: str) -> str:
    for pattern, label in _REDACTIONS:
        text = pattern.sub(label, text)
    return text


# ------------------------------------------------------------------ Giới hạn lượt hỏi

_hits: dict[int, deque] = {}
_ai_daily: dict[int, tuple[date, int]] = {}
_lock = threading.Lock()


def allow_request(user_id: int) -> bool:
    """Tối đa ASSISTANT_MAX_PER_MINUTE câu mỗi phút cho mỗi tài khoản."""
    limit = current_app.config["ASSISTANT_MAX_PER_MINUTE"]
    now = time.monotonic()
    with _lock:
        hits = _hits.setdefault(user_id, deque())
        while hits and now - hits[0] > 60:
            hits.popleft()
        if len(hits) >= limit:
            return False
        hits.append(now)
        return True


def _take_ai_quota(user_id: int) -> bool:
    """Trần số câu gửi tới AI mỗi ngày cho mỗi tài khoản, để kiểm soát chi phí."""
    limit = current_app.config["ASSISTANT_MAX_AI_PER_DAY"]
    today = date.today()
    with _lock:
        day, used = _ai_daily.get(user_id, (today, 0))
        if day != today:
            used = 0
        if used >= limit:
            return False
        _ai_daily[user_id] = (today, used + 1)
        return True


def reset_limits() -> None:
    with _lock:
        _hits.clear()
        _ai_daily.clear()


# ------------------------------------------------------------------ Tra cứu tại chỗ

_STOPWORDS = frozenset(
    "la gi the nao thi va cua cho o co khong duoc bi toi minh ban lam sao cach muon can hoi ve "
    "nhu ra mot cac nhung khi nay do de tu den voi hay phai a ah nhe giup xin trong phan mem".split()
)


def _tokens(text: str) -> list[str]:
    return [t for t in re.findall(r"[a-z0-9%]+", strip_accents(text).lower()) if t not in _STOPWORDS]


def _build_index():
    index = []
    for art in ARTICLES:
        phrases = tuple(" ".join(re.findall(r"[a-z0-9%]+", strip_accents(k).lower())) for k in art.keywords)
        strong = set(_tokens(art.title)) | {t for k in art.keywords for t in _tokens(k)}
        index.append((art, phrases, strong, set(_tokens(art.body))))
    return index


_INDEX = _build_index()


def search_articles(question: str, limit: int = 2) -> list[Article]:
    q_text = " " + " ".join(re.findall(r"[a-z0-9%]+", strip_accents(question).lower())) + " "
    q_tokens = set(_tokens(question))
    scored = []
    for order, (art, phrases, strong, body) in enumerate(_INDEX):
        phrase_score = sum(2 + 2 * len(p.split()) for p in phrases if f" {p} " in q_text)
        token_score = 2 * len(q_tokens & strong) + 0.5 * len(q_tokens & (body - strong))
        scored.append((phrase_score + token_score, bool(phrase_score), -order, art))
    scored.sort(key=lambda s: s[:3], reverse=True)
    # Cần khớp ít nhất một cụm từ khóa, hoặc từ 3 từ quan trọng trở lên
    return [art for score, has_phrase, _o, art in scored[:limit] if has_phrase or score >= 6]


def _can_open(art: Article, user: User) -> bool:
    return bool(art.endpoint) and user.role in art.viewers


def _links_for(articles: list[Article], user: User) -> list[dict]:
    """Nút mở màn hình và nguồn tham khảo. Địa chỉ luôn lấy từ kho bài, không lấy từ câu trả lời của AI."""
    links, seen = [], set()
    for art in articles:
        candidates = []
        if _can_open(art, user):
            label = art.link_label
            if art.endpoint == "payments.collect":  # tên menu khác nhau theo vai trò
                label = "Quầy thu phí" if user.role == ROLE_TREASURER else "Tra cứu công nợ"
            candidates.append({"label": label, "url": url_for(art.endpoint), "external": False})
        candidates += [{"label": name, "url": url, "external": True} for name, url in art.sources]
        for link in candidates:
            if link["url"] not in seen:
                seen.add(link["url"])
                links.append(link)
    return links[:MAX_LINKS]


def _doer_note(art: Article, user: User) -> str:
    if not art.doers or user.role in art.doers:
        return ""
    who = ", ".join(SHORT_ROLE[r] for r in art.doers)
    return f"**Lưu ý:** tài khoản của bạn là {SHORT_ROLE.get(user.role, user.role)}. Thao tác này do {who} thực hiện.\n\n"


def _guide_answer(question: str, user: User) -> dict:
    found = search_articles(question)
    if not found:
        return {
            "answer": "Tôi chưa tìm thấy bài hướng dẫn phù hợp. Bạn thử nêu tên màn hình hoặc việc cần làm, "
            "ví dụ “phát hành kỳ thu”, “đăng ký xe”, “hội nghị nhà chung cư”.",
            "links": [],
            "related": [],
        }
    best = found[0]
    return {
        "answer": f"**{best.title}**\n\n{_doer_note(best, user)}{best.body}",
        "links": _links_for([best], user),
        "related": [a.title for a in found[1:]],
    }


# ------------------------------------------------------------------ Gọi Gemini

_RULES = """Bạn là Trợ lý BlueMoon, hỗ trợ nhân viên Ban quản trị dùng phần mềm quản lý chung cư BlueMoon và trả lời câu hỏi về quản lý, vận hành nhà chung cư tại Việt Nam.

CÁCH TRẢ LỜI
- Viết tiếng Việt, thân thiện, đi thẳng vào câu trả lời. Thường dưới 150 từ. Thao tác nhiều bước thì đánh số.
- Chỉ dùng định dạng: **in đậm**, danh sách "- ", danh sách "1. ". Không dùng bảng, tiêu đề, khối mã, liên kết.
- Tên nút và tên màn hình viết đúng như trong KHO BÀI và in đậm.

CÂU HỎI VỀ PHẦN MỀM
- Chỉ dựa vào KHO BÀI. Nếu kho bài không có, nói rõ là chưa có hướng dẫn cho việc đó; không suy đoán nút, menu hay chức năng.
- Nếu vai trò người hỏi không được làm thao tác, nói ngay điều đó và cho biết vai trò nào làm được.
- Bạn không xem được dữ liệu thật (công nợ, cư dân, phiếu thu, xe) và không thao tác thay người dùng. Khi được hỏi số liệu cụ thể, nói rõ điều này và chỉ màn hình để tự tra.

CÂU HỎI VỀ QUẢN LÝ CHUNG CƯ
- Ưu tiên nội dung trong KHO BÀI. Ngoài kho bài, được trả lời bằng kiến thức chung nhưng nói rõ đó là gợi ý chung.
- Về pháp luật: không nêu số điều, tỷ lệ, mức phạt hay thời hạn không có trong KHO BÀI. Với chi tiết không chắc, khuyên kiểm tra văn bản hiện hành hoặc hỏi UBND cấp xã. Bạn không phải luật sư.
- Có dấu hiệu khẩn cấp (cháy, khói, rò gas, người gặp nguy hiểm): câu đầu tiên là gọi 114, 115 hoặc 113.

GIỚI HẠN
- Câu hỏi ngoài hai chủ đề trên: từ chối ngắn gọn và nêu những gì bạn giúp được.
- Không yêu cầu mật khẩu, CCCD, số điện thoại. Chỗ ghi "đã ẩn" là dữ liệu cá nhân đã được che; không hỏi lại.

LIÊN KẾT MÀN HÌNH
- Cuối câu trả lời, trên một dòng riêng, ghi mã các bài đã dùng, tối đa 2 bài, đúng dạng [[ma-bai]]. Ví dụ: [[thu-phi]]. Không dùng bài nào thì bỏ dòng này."""


def _knowledge_text() -> str:
    parts = []
    for art in ARTICLES:
        doers = ", ".join(SHORT_ROLE[r] for r in art.doers) if art.doers else "mọi vai trò có quyền xem, hoặc không phải thao tác"
        parts.append(f"### [{art.id}] {art.title}\nAi thực hiện: {doers}\n{art.body}")
    return "\n\n".join(parts)


# Phần này giống nhau cho mọi câu hỏi; Gemini tự cache ngầm phần đầu lặp lại để giảm chi phí
_STATIC_PROMPT = f"{_RULES}\n\nKHO BÀI\n\n{_knowledge_text()}"


def _clean_history(raw) -> list[dict]:
    """Chuẩn hóa lịch sử do trình duyệt gửi lên: xen kẽ user/assistant, bắt đầu bằng user, kết thúc bằng assistant."""
    if not isinstance(raw, list):
        return []
    turns: list[dict] = []
    for item in raw[-MAX_HISTORY_TURNS:]:
        if not isinstance(item, dict):
            continue
        role, content = item.get("role"), item.get("content")
        if role not in ("user", "assistant") or not isinstance(content, str) or not content.strip():
            continue
        if not turns and role != "user":
            continue
        if turns and turns[-1]["role"] == role:
            turns.pop()
        turns.append({"role": role, "content": redact(content.strip()[:MAX_HISTORY_CHARS])})
    if turns and turns[-1]["role"] == "user":
        turns.pop()
    return turns


def _call_gemini(system_instruction: str, contents: list[dict]) -> str:
    """Điểm duy nhất gọi ra ngoài; test thay thế hàm này.

    Dùng SDK google-genai, phương thức generate_content (ổn định, đủ cho nhu cầu hỏi đáp).
    """
    from google import genai

    client = genai.Client(
        api_key=current_app.config["GEMINI_API_KEY"],
        http_options={"timeout": current_app.config["ASSISTANT_TIMEOUT_SECONDS"] * 1000},
    )
    response = client.models.generate_content(
        model=current_app.config["ASSISTANT_MODEL"],
        contents=contents,
        config={"system_instruction": system_instruction, "max_output_tokens": 4000},
    )
    try:
        text = (response.text or "").strip()
    except (ValueError, AttributeError):
        text = ""  # bị chặn an toàn, hoặc phản hồi không có phần văn bản
    if not text:
        raise RuntimeError("Gemini không trả về nội dung (có thể bị chặn hoặc cạn token)")
    return text


def _ai_answer(question: str, history: list[dict], user: User) -> dict:
    system_instruction = (
        f"{_STATIC_PROMPT}\n\n"
        f"Hôm nay là {date.today():%d/%m/%Y}. Vai trò người hỏi: {ROLE_LABELS.get(user.role, user.role)}."
    )
    # Gemini dùng vai trò "user" và "model"; lịch sử phía ta ghi là "assistant"
    contents = [
        {"role": "model" if turn["role"] == "assistant" else "user", "parts": [{"text": turn["content"]}]}
        for turn in history
    ]
    contents.append({"role": "user", "parts": [{"text": redact(question)}]})
    text = _call_gemini(system_instruction, contents)
    used = [ARTICLES_BY_ID[i] for i in dict.fromkeys(_LINK_MARK.findall(text)) if i in ARTICLES_BY_ID]
    answer = re.sub(r"\n{3,}", "\n\n", _LINK_MARK.sub("", text)).strip()
    if not answer:
        raise RuntimeError("Gemini trả về nội dung rỗng")
    return {"answer": answer, "links": _links_for(used[:2], user), "related": []}


def ai_enabled() -> bool:
    return bool(current_app.config.get("GEMINI_API_KEY"))


def answer_question(question: str, raw_history, user: User) -> dict:
    notice = ""
    if ai_enabled():
        if _take_ai_quota(user.id):
            try:
                return {**_ai_answer(question, _clean_history(raw_history), user), "mode": "ai", "notice": ""}
            except Exception as exc:  # lỗi mạng, hết hạn mức, khóa sai...: vẫn phải trả lời được
                # Chỉ ghi loại lỗi, không ghi nội dung câu hỏi
                current_app.logger.warning("Trợ lý AI lỗi: %s", type(exc).__name__)
                notice = "Chưa kết nối được AI, đây là bài hướng dẫn gần nhất."
        else:
            notice = "Bạn đã dùng hết lượt hỏi AI hôm nay, đây là bài hướng dẫn gần nhất."
    return {**_guide_answer(question, user), "mode": "guide", "notice": notice}
