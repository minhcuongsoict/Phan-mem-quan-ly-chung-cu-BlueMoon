/* Trợ lý BlueMoon: khung chat. Nội dung trả lời luôn dựng bằng textContent, không dùng innerHTML. */
(function () {
  "use strict";

  const root = document.getElementById("bmAssistant");
  if (!root) return;

  const toggleBtn = document.getElementById("bmAssistantToggle");
  const panel = document.getElementById("bmAssistantPanel");
  const log = document.getElementById("bmAssistantLog");
  const form = document.getElementById("bmAssistantForm");
  const input = document.getElementById("bmAssistantInput");
  const sendBtn = document.getElementById("bmAssistantSend");
  const intro = log.querySelector(".bm-assistant-intro");

  const STORE_KEY = "bmAssistant:" + root.dataset.user;
  const MAX_STORED = 30;
  let state = { open: false, turns: [] };
  let busy = false;
  let generation = 0;

  function load() {
    try {
      const saved = JSON.parse(sessionStorage.getItem(STORE_KEY) || "null");
      if (saved && Array.isArray(saved.turns)) state = { open: !!saved.open, turns: saved.turns };
    } catch (_e) { /* trình duyệt chặn lưu trữ: vẫn dùng được trong trang hiện tại */ }
  }

  function save() {
    try {
      state.turns = state.turns.slice(-MAX_STORED);
      sessionStorage.setItem(STORE_KEY, JSON.stringify(state));
    } catch (_e) { /* bỏ qua */ }
  }

  function el(tag, className, text) {
    const node = document.createElement(tag);
    if (className) node.className = className;
    if (text !== undefined) node.textContent = text;
    return node;
  }

  // **đậm** và *nghiêng* -> strong / em
  function appendInline(parent, text) {
    text.split(/(\*\*[^*]+\*\*|\*[^*\s][^*]*\*)/).forEach(function (part) {
      if (part.length > 4 && part.startsWith("**") && part.endsWith("**")) {
        parent.appendChild(el("strong", "", part.slice(2, -2)));
      } else if (part.length > 2 && part.startsWith("*") && part.endsWith("*")) {
        parent.appendChild(el("em", "", part.slice(1, -1)));
      } else if (part) {
        parent.appendChild(document.createTextNode(part));
      }
    });
  }

  function renderText(parent, text) {
    let list = null;
    let para = null;
    text.split("\n").forEach(function (raw) {
      const line = raw.trim();
      const item = line.match(/^(?:[-•]|(\d+)[.)])\s+(.*)$/);
      if (!line) {
        para = null;
        // Giữ danh sách qua dòng trống để số thứ tự không bị đếm lại
        return;
      }
      if (item) {
        const tag = item[1] ? "OL" : "UL";
        if (!list || list.tagName !== tag) {
          list = document.createElement(tag);
          if (item[1]) list.start = parseInt(item[1], 10);
          parent.appendChild(list);
        }
        const li = document.createElement("li");
        appendInline(li, item[2]);
        list.appendChild(li);
        para = null;
        return;
      }
      list = null;
      if (para) {
        para.appendChild(document.createElement("br"));
      } else {
        para = document.createElement("p");
        parent.appendChild(para);
      }
      appendInline(para, line);
    });
  }

  function safeUrl(link) {
    if (link.external) return /^https:\/\//.test(link.url) ? link.url : null;
    return /^\/(?![\/\\])/.test(link.url) ? link.url : null;
  }

  function renderTurn(turn) {
    const bubble = el("div", "bm-assistant-msg is-" + turn.role);
    bubble.appendChild(el("span", "visually-hidden", turn.role === "user" ? "Bạn hỏi:" : "Trợ lý trả lời:"));
    if (turn.role === "user") {
      bubble.appendChild(el("p", "", turn.content));
      log.appendChild(bubble);
      return bubble;
    }
    if (turn.notice) bubble.appendChild(el("p", "bm-assistant-notice", turn.notice));
    renderText(bubble, turn.content);

    const actions = el("div", "bm-assistant-links");
    (turn.links || []).forEach(function (link) {
      const url = safeUrl(link);
      if (!url) return;
      const a = el("a", link.external ? "is-source" : "is-screen", link.external ? "Nguồn: " + link.label : "Mở " + link.label);
      a.href = url;
      if (link.external) {
        a.target = "_blank";
        a.rel = "noopener noreferrer";
      }
      actions.appendChild(a);
    });
    (turn.related || []).forEach(function (title) {
      const b = el("button", "bm-assistant-chip", title);
      b.type = "button";
      actions.appendChild(b);
    });
    if (actions.childNodes.length) bubble.appendChild(actions);
    log.appendChild(bubble);
    return bubble;
  }

  function renderAll() {
    log.querySelectorAll(".bm-assistant-msg").forEach(function (n) { n.remove(); });
    intro.hidden = state.turns.length > 0;
    state.turns.forEach(renderTurn);
    log.scrollTop = log.scrollHeight;
  }

  function setOpen(open, moveFocus) {
    state.open = open;
    panel.hidden = !open;
    toggleBtn.hidden = open;
    toggleBtn.setAttribute("aria-expanded", String(open));
    if (open) log.scrollTop = log.scrollHeight;
    if (moveFocus) (open ? input : toggleBtn).focus();
    save();
  }

  function setBusy(value) {
    busy = value;
    sendBtn.disabled = value;
    log.setAttribute("aria-busy", String(value));
  }

  function showError(message) {
    const bubble = el("div", "bm-assistant-msg is-error");
    bubble.appendChild(el("p", "", message));
    log.appendChild(bubble);
    log.scrollTop = log.scrollHeight;
  }

  async function request(question, history) {
    let res;
    try {
      res = await fetch(root.dataset.url, {
        method: "POST",
        credentials: "same-origin",
        headers: { "Content-Type": "application/json", "X-CSRFToken": root.dataset.csrf },
        body: JSON.stringify({ question: question, history: history }),
      });
    } catch (_e) {
      throw new Error("Không kết nối được máy chủ. Kiểm tra mạng rồi thử lại.");
    }
    const isJson = (res.headers.get("Content-Type") || "").includes("application/json");
    if (res.redirected || !isJson) {
      throw new Error("Phiên làm việc đã hết hạn. Vui lòng tải lại trang và đăng nhập lại.");
    }
    const data = await res.json();
    if (!res.ok) throw new Error(data.error || "Có lỗi xảy ra, vui lòng thử lại.");
    return data;
  }

  async function ask(question) {
    question = question.trim();
    if (!question || busy) return;
    const mine = generation;
    const history = state.turns.slice(-8).map(function (t) {
      return { role: t.role, content: t.content };
    });

    log.querySelectorAll(".is-error").forEach(function (n) { n.remove(); });
    intro.hidden = true;
    const userTurn = { role: "user", content: question };
    const userBubble = renderTurn(userTurn);
    const waiting = el("div", "bm-assistant-msg is-assistant is-waiting");
    waiting.appendChild(el("p", "", "Đang tìm câu trả lời..."));
    log.appendChild(waiting);
    log.scrollTop = log.scrollHeight;
    input.value = "";
    resize();
    setBusy(true);

    try {
      const data = await request(question, history);
      if (mine !== generation) return;
      const turn = {
        role: "assistant",
        content: data.answer,
        links: data.links,
        related: data.related,
        notice: data.notice,
      };
      waiting.remove();
      state.turns.push(userTurn, turn);
      save();
      renderTurn(turn);
      // Cuộn tới đầu câu hỏi để đọc câu trả lời từ trên xuống
      log.scrollTop = userBubble.offsetTop - log.offsetTop - 8;
    } catch (err) {
      if (mine !== generation) return;
      waiting.remove();
      userBubble.remove();
      if (!input.value) input.value = question;
      resize();
      showError(err.message);
    } finally {
      if (mine === generation) setBusy(false);
    }
  }

  function resize() {
    input.style.height = "auto";
    input.style.height = Math.min(input.scrollHeight + 2, 120) + "px";
  }

  toggleBtn.addEventListener("click", function () { setOpen(true, true); });
  document.getElementById("bmAssistantClose").addEventListener("click", function () { setOpen(false, true); });
  document.getElementById("bmAssistantClear").addEventListener("click", function () {
    generation += 1;
    setBusy(false);
    state.turns = [];
    save();
    renderAll();
    input.focus();
  });
  panel.addEventListener("keydown", function (e) {
    if (e.key === "Escape") setOpen(false, true);
  });
  form.addEventListener("submit", function (e) {
    e.preventDefault();
    e.stopPropagation(); // không kích hoạt thanh tải trang và khóa nút của main.js
    ask(input.value);
  });
  input.addEventListener("input", resize);
  input.addEventListener("keydown", function (e) {
    // isComposing: đang gõ dấu tiếng Việt bằng bộ gõ, Enter là để chốt chữ
    if (e.key === "Enter" && !e.shiftKey && !e.isComposing) {
      e.preventDefault();
      ask(input.value);
    }
  });
  log.addEventListener("click", function (e) {
    const chip = e.target.closest(".bm-assistant-chip");
    if (chip) ask(chip.textContent);
  });

  // Máy dùng chung: xóa nội dung trao đổi khi đăng xuất
  document.querySelectorAll('form[action$="/auth/logout"]').forEach(function (f) {
    f.addEventListener("submit", function () {
      try { sessionStorage.removeItem(STORE_KEY); } catch (_e) { /* bỏ qua */ }
    });
  });

  load();
  renderAll();
  setOpen(state.open, false);
})();
