(() => {
  function showToast(text, isError = false) {
    const prev = document.getElementById("ins-ext-toast");
    if (prev) prev.remove();
    const el = document.createElement("div");
    el.id = "ins-ext-toast";
    el.className = "ins-toast";
    if (isError) el.style.borderColor = "#ef4444";
    el.textContent = text;
    document.body.appendChild(el);
    setTimeout(() => el.remove(), 4500);
  }

  function safeSendMessage(msg, cb) {
    try {
      if (!chrome?.runtime?.id) {
        showToast("Extension was reloaded — press Ctrl+R to refresh page once.", true);
        if (cb) cb(null);
        return;
      }
      chrome.runtime.sendMessage(msg, (resp) => {
        if (chrome.runtime.lastError && String(chrome.runtime.lastError.message || "").includes("invalidated")) {
          showToast("Extension was reloaded — press Ctrl+R to refresh page once.", true);
        }
        if (cb) cb(resp);
      });
    } catch {
      showToast("Extension was reloaded — press Ctrl+R to refresh page once.", true);
      if (cb) cb(null);
    }
  }

  window.__insExtShared = { showToast, safeSendMessage };
})();
