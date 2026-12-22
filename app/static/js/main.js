// =============================================================================
// BlueMoon UI/UX Core Scripts
// =============================================================================

(function () {
  "use strict";
  // Thoát ký tự HTML để chống XSS khi chèn dữ liệu người dùng vào innerHTML
  function bmEscapeHtml(value) {
    return String(value == null ? "" : value)
      .replace(/&/g, "&amp;")
      .replace(/</g, "&lt;")
      .replace(/>/g, "&gt;")
      .replace(/"/g, "&quot;")
      .replace(/'/g, "&#39;");
  }
  // 1. Phím tắt Ctrl+K hoặc / để focus ô tìm kiếm nhanh
  document.addEventListener("keydown", function (e) {
    const activeTag = document.activeElement ? document.activeElement.tagName : "";
    const isTyping = ["INPUT", "TEXTAREA", "SELECT"].includes(activeTag);
    if ((e.ctrlKey && e.key.toLowerCase() === "k") || (!isTyping && e.key === "/")) {
      const searchInput = document.getElementById("globalSearchInput");
      if (searchInput && searchInput.offsetParent !== null) {
        e.preventDefault();
        searchInput.focus();
        searchInput.select();
      }
    }
  });

  // 2. Chế độ chữ lớn >= 14pt
  if (localStorage.getItem("bmLargeFont") === "1") {
    document.body.classList.add("bm-large-font");
  }
  window.toggleLargeFont = function () {
    const enabled = document.body.classList.toggle("bm-large-font");
    localStorage.setItem("bmLargeFont", enabled ? "1" : "0");
    const btn = document.getElementById("btnLargeFont");
    if (btn) {
      btn.setAttribute("aria-pressed", enabled ? "true" : "false");
      btn.classList.toggle("btn-primary", enabled);
      btn.classList.toggle("btn-light", !enabled);
    }
  };

  // 3. Tiện ích định dạng tiền VNĐ
  function formatVnd(num) {
    const n = Math.round(Number(num) || 0);
    return n.toLocaleString("vi-VN") + " đ";
  }

  function parseVndInt(raw) {
    if (raw === null || raw === undefined) return NaN;
    const cleaned = String(raw).trim().replace(/[\s.,]/g, "");
    if (!/^\d+$/.test(cleaned)) return NaN;
    return parseInt(cleaned, 10);
  }

  // 4. Toast động cho phản hồi tức thì (sao chép, xuất file...)
  window.bmShowToast = function (message, variant) {
    const stack = document.getElementById("bmToastStack");
    if (!stack || typeof bootstrap === "undefined") return;
    const type = variant || "info";
    const icons = {
      success: "bi-check-circle-fill text-success",
      danger: "bi-exclamation-octagon-fill text-danger",
      warning: "bi-exclamation-triangle-fill text-warning",
      info: "bi-info-circle-fill text-primary",
    };
    const el = document.createElement("div");
    el.className = "toast bm-toast bm-toast-" + type + " align-items-center";
    el.setAttribute("role", "alert");
    el.setAttribute("aria-live", "polite");
    el.setAttribute("aria-atomic", "true");
    el.innerHTML =
      '<div class="d-flex align-items-start p-3 gap-2">' +
      '<i class="bi ' + (icons[type] || icons.info) + ' fs-5 lh-1 mt-1"></i>' +
      '<div class="flex-grow-1 small fw-medium"></div>' +
      '<button type="button" class="btn-close ms-2" data-bs-dismiss="toast" aria-label="Đóng"></button>' +
      "</div>";
    el.querySelector(".flex-grow-1").textContent = message;
    stack.appendChild(el);
    const toast = new bootstrap.Toast(el, { delay: type === "danger" ? 7000 : 3500 });
    el.addEventListener("hidden.bs.toast", function () {
      el.remove();
    });
    toast.show();
  };

  // 5. Thanh tiến trình tải trang (GET)
  function startTopLoader() {
    const bar = document.getElementById("bmTopLoader");
    if (bar) bar.classList.add("is-active");
  }
  function stopTopLoader() {
    const bar = document.getElementById("bmTopLoader");
    if (bar) bar.classList.remove("is-active");
  }

  // 6. Khóa nút submit & hiện spinner (chống double-submit)
  function lockFormSubmit(form, submitter) {
    form.dataset.bmSubmitting = "1";
    const buttons = form.querySelectorAll('button[type="submit"], button:not([type]), input[type="submit"]');
    buttons.forEach(function (btn) {
      if (btn.disabled) return;
      btn.dataset.bmWasEnabled = "1";
      if (btn.tagName === "BUTTON") {
        btn.dataset.bmOrigHtml = btn.innerHTML;
        if (!submitter || btn === submitter) {
          btn.style.minWidth = btn.offsetWidth ? btn.offsetWidth + "px" : "";
          const loadingText = btn.dataset.bmLoadingText || "Đang xử lý...";
          btn.innerHTML =
            '<span class="spinner-border spinner-border-sm me-1" role="status" aria-hidden="true"></span>' +
            loadingText;
        }
      }
      btn.disabled = true;
    });
    startTopLoader();
  }

  function resetAllLockedForms() {
    stopTopLoader();
    document.querySelectorAll('form[data-bm-submitting="1"]').forEach(function (form) {
      delete form.dataset.bmSubmitting;
      form.querySelectorAll('[data-bm-was-enabled="1"]').forEach(function (btn) {
        btn.disabled = false;
        if (btn.dataset.bmOrigHtml !== undefined) {
          btn.innerHTML = btn.dataset.bmOrigHtml;
          delete btn.dataset.bmOrigHtml;
        }
        btn.style.minWidth = "";
        delete btn.dataset.bmWasEnabled;
      });
    });
    document.querySelectorAll('select[data-bm-auto-submitting="1"]').forEach(function (sel) {
      sel.disabled = false;
      delete sel.dataset.bmAutoSubmitting;
    });
  }

  window.addEventListener("pageshow", resetAllLockedForms);

  document.addEventListener("DOMContentLoaded", function () {
    // Cập nhật trạng thái nút A+
    const btnFont = document.getElementById("btnLargeFont");
    if (btnFont && document.body.classList.contains("bm-large-font")) {
      btnFont.setAttribute("aria-pressed", "true");
      btnFont.classList.remove("btn-light");
      btnFont.classList.add("btn-primary");
    }

    // Khởi chạy toàn bộ Toast từ Flask flash
    if (typeof bootstrap !== "undefined") {
      document.querySelectorAll("#bmToastStack .toast").forEach(function (el) {
        const isDanger = el.classList.contains("bm-toast-danger");
        const delay = isDanger ? 8000 : 4500;
        const instance = new bootstrap.Toast(el, { delay: delay, autohide: true });
        instance.show();
      });
    }

    // Hộp thoại xác nhận dùng chung (#bmConfirmModal)
    const confirmModalEl = document.getElementById("bmConfirmModal");
    let pendingConfirmAction = null;
    const confirmModal =
      confirmModalEl && typeof bootstrap !== "undefined" ? new bootstrap.Modal(confirmModalEl) : null;
    const confirmOkBtn = document.getElementById("bmConfirmOk");

    function openConfirmModal(opts, onConfirm) {
      if (!confirmModal) {
        onConfirm();
        return;
      }
      const titleEl = document.getElementById("bmConfirmTitle");
      const msgEl = document.getElementById("bmConfirmMessage");
      const detailEl = document.getElementById("bmConfirmDetails");
      const variant = opts.variant || "primary";

      if (titleEl) titleEl.textContent = opts.title || "Xác nhận thao tác";
      if (msgEl) msgEl.textContent = opts.message || "Bạn có chắc muốn thực hiện thao tác này?";
      if (detailEl) {
        if (opts.detailsHtml) {
          detailEl.innerHTML = opts.detailsHtml;
          detailEl.classList.remove("d-none");
        } else {
          detailEl.innerHTML = "";
          detailEl.classList.add("d-none");
        }
      }
      if (confirmOkBtn) {
        confirmOkBtn.textContent = opts.okLabel || "Xác nhận";
        confirmOkBtn.className =
          "btn " +
          (variant === "danger"
            ? "btn-danger"
            : variant === "warning"
            ? "btn-warning"
            : "btn-bm-primary");
      }
      pendingConfirmAction = onConfirm;
      confirmModal.show();
    }

    if (confirmOkBtn) {
      confirmOkBtn.addEventListener("click", function () {
        if (typeof pendingConfirmAction === "function") {
          const fn = pendingConfirmAction;
          pendingConfirmAction = null;
          if (confirmModal) confirmModal.hide();
          fn();
        }
      });
    }

    // Chặn double-submit toàn cục & hỗ trợ xác nhận qua data-bm-confirm
    document.addEventListener("submit", function (e) {
      const form = e.target;
      if (!form || form.tagName !== "FORM") return;
      const method = (form.getAttribute("method") || "get").toLowerCase();
      const submitter = e.submitter || null;

      if (form.dataset.bmSubmitting === "1") {
        e.preventDefault();
        return;
      }

      if (method === "get") {
        startTopLoader();
        return;
      }

      if (form.dataset.noLock === "1") return;

      // Kiểm tra validation HTML5 trước
      if (typeof form.checkValidity === "function" && !form.checkValidity()) {
        return;
      }

      // Kiểm tra xác nhận từ nút bấm hoặc form
      const confirmSource =
        (submitter && submitter.dataset.bmConfirm ? submitter : null) ||
        (form.dataset.bmConfirm ? form : null);

      if (confirmSource && form.dataset.bmConfirmed !== "1") {
        e.preventDefault();
        openConfirmModal(
          {
            title: confirmSource.dataset.bmConfirmTitle || "Xác nhận thao tác",
            message: confirmSource.dataset.bmConfirm,
            variant: confirmSource.dataset.bmConfirmVariant || "primary",
            okLabel: confirmSource.dataset.bmConfirmLabel || "Xác nhận",
            detailsHtml: form.dataset.bmConfirmDetailsHtml || "",
          },
          function () {
            // Giữ lại name/value của submitter nếu có
            if (submitter && submitter.name) {
              const hidden = document.createElement("input");
              hidden.type = "hidden";
              hidden.name = submitter.name;
              hidden.value = submitter.value;
              form.appendChild(hidden);
            }
            form.dataset.bmConfirmed = "1";
            lockFormSubmit(form, submitter);
            form.submit();
          }
        );
        return;
      }

      delete form.dataset.bmConfirmed;
      lockFormSubmit(form, submitter);
    });

    // Guard cho select tự submit (đổi vai trò, đổi kỳ)
    document.querySelectorAll('select[data-bm-auto-submit="1"]').forEach(function (sel) {
      sel.addEventListener("change", function () {
        const form = sel.closest("form");
        if (!form || sel.dataset.bmAutoSubmitting === "1") return;
        sel.dataset.bmAutoSubmitting = "1";
        startTopLoader();
        form.submit();
      });
    });

    // Phản hồi nhẹ cho liên kết tải tệp Excel / sao lưu
    document.querySelectorAll("[data-bm-download]").forEach(function (link) {
      link.addEventListener("click", function () {
        window.bmShowToast(link.dataset.bmDownload || "Đang chuẩn bị tệp tải xuống...", "info");
      });
    });

    // Thanh tiến trình cho các liên kết phân trang & sắp xếp
    document.querySelectorAll(".bm-pagination-bar a.page-link, a.bm-sort-link").forEach(function (a) {
      a.addEventListener("click", startTopLoader);
    });

    // 7. Hiện / Ẩn mật khẩu dùng chung
    document.addEventListener("click", function (e) {
      const btn = e.target.closest("[data-bm-toggle-pw]");
      if (!btn) return;
      const targetId = btn.dataset.bmTogglePw;
      const input = document.getElementById(targetId);
      if (!input) return;
      const isHidden = input.type === "password";
      input.type = isHidden ? "text" : "password";
      const icon = btn.querySelector("i");
      if (icon) {
        icon.classList.toggle("bi-eye", !isHidden);
        icon.classList.toggle("bi-eye-slash", isHidden);
      }
      const label = btn.querySelector("[data-bm-pw-label]");
      if (label) {
        label.textContent = isHidden ? "Ẩn" : "Hiện";
      }
    });

    // 8. Nút sao chép nhanh (mật khẩu tạm, mã tham chiếu...)
    document.addEventListener("click", function (e) {
      const btn = e.target.closest("[data-bm-copy]");
      if (!btn) return;
      const input = document.getElementById(btn.dataset.bmCopy);
      if (!input) return;
      const val = input.value;
      if (navigator.clipboard && navigator.clipboard.writeText) {
        navigator.clipboard.writeText(val).then(function () {
          window.bmShowToast("Đã sao chép vào bộ nhớ tạm.", "success");
        });
      } else {
        const prevType = input.type;
        input.type = "text";
        input.select();
        document.execCommand("copy");
        input.type = prevType;
        window.bmShowToast("Đã sao chép vào bộ nhớ tạm.", "success");
      }
    });

    // 9. Đồng bộ chế độ sinh mật khẩu tạm (auto / manual) trong trang Quản lý tài khoản
    document.querySelectorAll("[data-bm-pw-mode-select]").forEach(function (sel) {
      function sync() {
        const target = document.getElementById(sel.dataset.bmPwModeSelect);
        if (!target) return;
        const isManual = sel.value === "manual";
        target.classList.toggle("d-none", !isManual);
        target.querySelectorAll("input").forEach(function (inp) {
          inp.required = isManual;
          if (!isManual) inp.value = "";
        });
      }
      sel.addEventListener("change", sync);
      sync();
    });

    // 10. Bộ sắp xếp & phân trang client-side cho các bảng chi tiết trong Báo cáo
    document.querySelectorAll("table[data-bm-datatable]").forEach(function (table) {
      const perPage = parseInt(table.dataset.bmPageSize || "10", 10);
      const tbody = table.querySelector("tbody");
      if (!tbody) return;
      const allRows = Array.from(tbody.querySelectorAll("tr")).filter(function (tr) {
        return !tr.hasAttribute("data-bm-empty-row");
      });
      if (allRows.length === 0) return;

      let currentPage = 1;
      let sortCol = -1;
      let sortDir = "asc";

      const wrap = table.closest(".table-responsive") || table.parentElement;
      const pager = document.createElement("div");
      pager.className = "bm-pagination-bar no-print";
      if (wrap && wrap.parentElement) {
        wrap.parentElement.insertBefore(pager, wrap.nextSibling);
      }

      function render() {
        const total = allRows.length;
        const totalPages = Math.max(1, Math.ceil(total / perPage));
        currentPage = Math.max(1, Math.min(currentPage, totalPages));
        const start = (currentPage - 1) * perPage;
        const end = start + perPage;

        allRows.forEach(function (tr, idx) {
          const hidden = idx < start || idx >= end;
          tr.style.display = hidden ? "none" : "";
          tr.setAttribute("data-bm-dt-hidden", hidden ? "1" : "0");
        });

        if (total <= perPage) {
          pager.style.display = "none";
          return;
        }
        pager.style.display = "flex";
        pager.innerHTML =
          "<div>Hiển thị <strong>" +
          (start + 1) +
          "–" +
          Math.min(end, total) +
          "</strong> / <strong>" +
          total +
          "</strong> dòng</div>" +
          '<nav><ul class="pagination pagination-sm">' +
          '<li class="page-item ' + (currentPage <= 1 ? "disabled" : "") + '"><button type="button" class="page-link" data-dt-page="' + (currentPage - 1) + '">Trước</button></li>' +
          '<li class="page-item disabled"><span class="page-link">' + currentPage + " / " + totalPages + "</span></li>" +
          '<li class="page-item ' + (currentPage >= totalPages ? "disabled" : "") + '"><button type="button" class="page-link" data-dt-page="' + (currentPage + 1) + '">Sau</button></li>' +
          "</ul></nav>";

        pager.querySelectorAll("[data-dt-page]").forEach(function (btn) {
          btn.addEventListener("click", function () {
            currentPage = parseInt(btn.dataset.dtPage, 10);
            render();
          });
        });
      }

      const headers = table.querySelectorAll("thead th[data-bm-sort]");
      headers.forEach(function (th) {
        const colIdx = Array.from(th.parentElement.children).indexOf(th);
        const type = th.dataset.bmSort;
        th.style.cursor = "pointer";
        const icon = document.createElement("i");
        icon.className = "bi bi-arrow-down-up ms-1 text-muted";
        icon.style.fontSize = "11px";
        th.appendChild(icon);

        th.addEventListener("click", function () {
          if (sortCol === colIdx) {
            sortDir = sortDir === "asc" ? "desc" : "asc";
          } else {
            sortCol = colIdx;
            sortDir = "asc";
          }
          allRows.sort(function (a, b) {
            const cellA = a.children[colIdx];
            const cellB = b.children[colIdx];
            const rawA = cellA ? (cellA.dataset.sortVal || cellA.textContent || "").trim() : "";
            const rawB = cellB ? (cellB.dataset.sortVal || cellB.textContent || "").trim() : "";
            let cmp = 0;
            if (type === "num") {
              const na = parseVndInt(rawA) || 0;
              const nb = parseVndInt(rawB) || 0;
              cmp = na - nb;
            } else {
              cmp = rawA.localeCompare(rawB, "vi", { numeric: true });
            }
            return sortDir === "asc" ? cmp : -cmp;
          });
          allRows.forEach(function (tr) {
            tbody.appendChild(tr);
          });
          headers.forEach(function (h) {
            const ic = h.querySelector("i.bi");
            if (ic) ic.className = "bi bi-arrow-down-up ms-1 text-muted";
          });
          icon.className = "bi " + (sortDir === "asc" ? "bi-sort-up" : "bi-sort-down") + " ms-1 text-primary";
          currentPage = 1;
          render();
        });
      });

      render();
    });

    // 11. Đồng bộ URL khi chuyển tab Báo cáo / Điều chỉnh
    document.querySelectorAll('[data-bm-tab-param]').forEach(function (btn) {
      btn.addEventListener("shown.bs.tab", function () {
        const paramName = btn.dataset.bmTabParam || "tab";
        const tabVal = btn.dataset.bmTabValue;
        if (!tabVal || !window.history || !window.history.replaceState) return;
        const url = new URL(window.location.href);
        url.searchParams.set(paramName, tabVal);
        window.history.replaceState({}, "", url.toString());
      });
    });

    // 12. Cải tiến Quầy thu phí (collect.html)
    const collectDesk = document.getElementById("bmCollectDesk");
    if (collectDesk) {
      // Tự kích hoạt tab Đóng góp tự nguyện khi URL có #voluntary
      if (window.location.hash === "#voluntary" && typeof bootstrap !== "undefined") {
        const volTabBtn = document.getElementById("btnTabVoluntary");
        if (volTabBtn) new bootstrap.Tab(volTabBtn).show();
      }

      // Lọc nhanh danh sách căn hộ theo trạng thái nợ (Tất cả / Còn nợ / Đã đủ)
      const aptItems = collectDesk.querySelectorAll("[data-bm-apt-item]");
      const aptFilterBtns = collectDesk.querySelectorAll("[data-bm-apt-filter]");
      const aptCountBadge = document.getElementById("bmAptVisibleCount");
      aptFilterBtns.forEach(function (btn) {
        btn.addEventListener("click", function () {
          const filter = btn.dataset.bmAptFilter;
          aptFilterBtns.forEach(function (b) {
            b.classList.toggle("active", b === btn);
          });
          let visible = 0;
          aptItems.forEach(function (item) {
            const debt = parseInt(item.dataset.bmAptDebt || "0", 10);
            const show =
              filter === "all" || (filter === "debt" && debt > 0) || (filter === "paid" && debt === 0);
            item.classList.toggle("d-none", !show);
            if (show) visible += 1;
          });
          if (aptCountBadge) aptCountBadge.textContent = String(visible);
        });
      });

      // Đồng bộ hình thức thanh toán <-> bắt buộc mã giao dịch (cả 2 tab)
      collectDesk.querySelectorAll("[data-bm-method-select]").forEach(function (sel) {
        const bankInput = document.getElementById(sel.dataset.bmMethodSelect);
        const starEl = document.getElementById(sel.dataset.bmMethodSelect + "Req");
        function syncMethod() {
          if (!bankInput) return;
          const isTransfer = sel.value === "TRANSFER";
          bankInput.required = isTransfer;
          bankInput.disabled = !isTransfer;
          if (!isTransfer) bankInput.value = "";
          if (starEl) starEl.classList.toggle("d-none", !isTransfer);
        }
        sel.addEventListener("change", syncMethod);
        syncMethod();
      });

      // Thu theo các khoản được tích chọn (mỗi khoản thu đủ phần còn thiếu)
      const mandatoryForm = document.getElementById("bmMandatoryPayForm");
      const previewBox = document.getElementById("bmFifoPreview");
      const submitBtn = document.getElementById("bmMandatorySubmitBtn");
      const totalBox = document.getElementById("bmSelectedTotal");
      if (mandatoryForm) {
        const aptCode = mandatoryForm.dataset.aptCode || "";
        const payItems = Array.prototype.slice.call(
          document.querySelectorAll('.bm-pay-item[form="bmMandatoryPayForm"]')
        );
        const selectAll = document.getElementById("bmPayAll");

        function updateSelectedPreview() {
          let total = 0;
          let count = 0;
          payItems.forEach(function (cb) {
            if (cb.checked) {
              total += parseInt(cb.dataset.remaining || "0", 10) || 0;
              count += 1;
            }
          });
          if (totalBox) {
            totalBox.textContent = formatVnd(total);
            totalBox.dataset.total = String(total);
          }
          if (previewBox) {
            previewBox.innerHTML =
              count === 0
                ? '<span class="text-danger"><i class="bi bi-exclamation-circle me-1"></i>Vui lòng tích chọn ít nhất một khoản cần thu.</span>'
                : '<div class="d-flex flex-wrap justify-content-between gap-2"><span>Số khoản đã chọn: <strong>' +
                  count +
                  '</strong></span><span>Tổng thu: <strong class="text-primary">' +
                  formatVnd(total) +
                  "</strong></span></div>";
          }
          if (submitBtn) submitBtn.disabled = count === 0;
          if (selectAll) selectAll.checked = payItems.length > 0 && count === payItems.length;

          // Cập nhật nội dung hộp thoại xác nhận trước khi lập phiếu thu
          const payer = (mandatoryForm.querySelector('[name="payer_name"]')?.value || "").trim();
          const methodSel = mandatoryForm.querySelector('[name="method"]');
          const methodLabel = methodSel && methodSel.value === "TRANSFER" ? "Chuyển khoản" : "Tiền mặt";
          const bankRef = (mandatoryForm.querySelector('[name="bank_ref"]')?.value || "").trim();
          mandatoryForm.dataset.bmConfirmDetailsHtml =
            '<div class="p-3 bg-light rounded-3 border small">' +
            '<div class="d-flex justify-content-between py-1"><span class="text-muted">Căn hộ:</span><strong>' + bmEscapeHtml(aptCode) + "</strong></div>" +
            '<div class="d-flex justify-content-between py-1"><span class="text-muted">Người nộp:</span><strong>' + (payer ? bmEscapeHtml(payer) : "—") + "</strong></div>" +
            '<div class="d-flex justify-content-between py-1"><span class="text-muted">Số khoản thu:</span><strong>' + count + "</strong></div>" +
            '<div class="d-flex justify-content-between py-1"><span class="text-muted">Tổng tiền thu:</span><strong class="text-primary fs-6">' + formatVnd(total) + "</strong></div>" +
            '<div class="d-flex justify-content-between py-1"><span class="text-muted">Hình thức:</span><strong>' + methodLabel + (bankRef ? " (" + bmEscapeHtml(bankRef) + ")" : "") + "</strong></div>" +
            "</div>";
        }

        payItems.forEach(function (cb) {
          cb.addEventListener("change", updateSelectedPreview);
        });
        mandatoryForm.querySelectorAll('[name="payer_name"], [name="method"], [name="bank_ref"]').forEach(function (el) {
          el.addEventListener("change", updateSelectedPreview);
          el.addEventListener("input", updateSelectedPreview);
        });
        if (selectAll) {
          selectAll.addEventListener("change", function () {
            payItems.forEach(function (cb) { cb.checked = selectAll.checked; });
            updateSelectedPreview();
          });
        }
        const selAllBtn = document.getElementById("bmSelectAllBtn");
        const selNoneBtn = document.getElementById("bmSelectNoneBtn");
        if (selAllBtn)
          selAllBtn.addEventListener("click", function () {
            payItems.forEach(function (cb) { cb.checked = true; });
            updateSelectedPreview();
          });
        if (selNoneBtn)
          selNoneBtn.addEventListener("click", function () {
            payItems.forEach(function (cb) { cb.checked = false; });
            updateSelectedPreview();
          });
        updateSelectedPreview();
      }
    }
  });
})();