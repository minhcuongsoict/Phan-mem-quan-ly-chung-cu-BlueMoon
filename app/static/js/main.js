// Phím tắt Ctrl+K hoặc / để focus ô tìm kiếm nhanh
document.addEventListener("keydown", function (e) {
  const activeTag = document.activeElement ? document.activeElement.tagName : "";
  const isTyping = ["INPUT", "TEXTAREA", "SELECT"].includes(activeTag);

  if ((e.ctrlKey && e.key.toLowerCase() === "k") || (!isTyping && e.key === "/")) {
    const searchInput = document.getElementById("globalSearchInput");
    if (searchInput) {
      e.preventDefault();
      searchInput.focus();
      searchInput.select();
    }
  }
});

// Chế độ chữ lớn >= 14pt (NFR-009)
(function () {
  if (localStorage.getItem("bmLargeFont") === "1") {
    document.body.classList.add("bm-large-font");
  }
  window.toggleLargeFont = function () {
    const enabled = document.body.classList.toggle("bm-large-font");
    localStorage.setItem("bmLargeFont", enabled ? "1" : "0");
  };
})();
