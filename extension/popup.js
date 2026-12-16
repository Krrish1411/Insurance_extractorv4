const connPill = document.getElementById("conn-pill");
const progressSub = document.getElementById("progress-sub");
const excelStrip = document.getElementById("excel-strip");
const excelNameEl = document.getElementById("excel-name");
const excelMetaEl = document.getElementById("excel-meta");
const syncExcelBtn = document.getElementById("sync-excel-btn");
const casesHead = document.getElementById("cases-head");
const doneCountPill = document.getElementById("done-count-pill");
const statusBox = document.getElementById("status-box");
const caseListEl = document.getElementById("case-list");
const copyGridEl = document.getElementById("copy-grid");
const toastEl = document.getElementById("toast");

const EXT_SETTING_KEYS = {
  autoSaveClient: false,
  autoBatchAllClients: false,
  autoNextPage1: false,
  autoNextPage2: false,
  autoUploadPage3: false,
  autoSavePolicy: false,
  autoCaptureUidAfterSave: false,
  autoSendUidReply: false,
  autoSendMissingReply: false
};

const EXT_SETTING_LABELS = {
  autoSaveClient: "Client Auto-Save",
  autoBatchAllClients: "Batch Auto-Clients (1..N)",
  autoNextPage1: "Page 1 Auto-Next",
  autoNextPage2: "Page 2 Auto-Next",
  autoUploadPage3: "Page 3 Auto-Upload",
  autoSavePolicy: "Page 3 Auto-SAVE",
  autoCaptureUidAfterSave: "Top 50 Auto-Capture ID",
  autoSendUidReply: "Gmail Auto-Send ID",
  autoSendMissingReply: "Gmail Auto-Send Query"
};

let currentSessionId = "";

chrome.storage.local.get(EXT_SETTING_KEYS, (res) => {
  Object.keys(EXT_SETTING_KEYS).forEach((k) => {
    const el = document.getElementById(`opt-${k}`);
    if (el) {
      el.checked = Boolean(res[k]);
      el.onchange = () => {
        const enabled = Boolean(el.checked);
        chrome.storage.local.set({ [k]: enabled }, () => {
          showPopupToast(`${EXT_SETTING_LABELS[k]}: ${enabled ? "⚡ Direct Click" : "✋ Hold"}`);
        });
      };
    }
  });
});

document.getElementById("open-btn").onclick = () => {
  chrome.runtime.sendMessage({ type: "OPEN_WORKSTATION" });
};

const batchGmailBtn = document.getElementById("batch-gmail-btn");
if (batchGmailBtn) {
  batchGmailBtn.onclick = () => {
    chrome.runtime.sendMessage({ type: "TRIGGER_GMAIL_BATCH_REPLY" }, (resp) => {
      if (resp?.ok) {
        showPopupToast("📤 Started Batch Unique ID replies in Gmail!");
      } else {
        showPopupToast(resp?.error || "Open Gmail tab first!", true);
      }
    });
  };
}

if (syncExcelBtn) {
  syncExcelBtn.onclick = () => {
    syncExcelBtn.disabled = true;
    syncExcelBtn.textContent = "⏳ Syncing...";
    chrome.runtime.sendMessage(
      { type: "SYNC_EXCEL_SESSION", payload: { session_id: currentSessionId } },
      (resp) => {
        syncExcelBtn.disabled = false;
        syncExcelBtn.textContent = "📊 Sync All";
        if (resp?.ok && resp.data?.success) {
          showPopupToast(`✅ Saved ${resp.data.total_synced} row(s) to ${resp.data.filename}`);
          loadSessionCases();
        } else {
          showPopupToast("❌ Excel sync failed");
        }
      }
    );
  };
}

function esc(s) {
  return String(s || "")
    .replace(/&/g, "&amp;")
    .replace(/</g, "&lt;")
    .replace(/>/g, "&gt;")
    .replace(/"/g, "&quot;");
}

function showPopupToast(msg) {
  toastEl.textContent = msg;
  setTimeout(() => {
    if (toastEl.textContent === msg) toastEl.textContent = "";
  }, 2200);
}

function renderCopyGrid(rec) {
  if (!rec) {
    copyGridEl.style.display = "none";
    return;
  }
  const f = rec.fields || {};
  const ag = rec.agent_info || {};
  const chips = [
    { label: "📋 Client", val: f.client_name || "" },
    { label: "📋 TPA", val: rec.tpa_code || "" },
    { label: "📋 Mobile", val: ag.phone || "" },
    { label: "📋 Email", val: ag.email || "" },
    { label: "📋 Group", val: rec.client_group_code || "" },
    { label: "📄 Pol PDF", val: rec.filename || "" },
    { label: "📁 Folder", val: rec.attachment_folder || "" }
  ];
  copyGridEl.style.display = "grid";
  copyGridEl.innerHTML = "";
  chips.forEach((c) => {
    const btn = document.createElement("button");
    btn.className = "mini-btn";
    btn.textContent = c.val ? c.label : `${c.label} (-)`;
    btn.disabled = !c.val;
    btn.style.opacity = c.val ? "1" : "0.45";
    btn.title = c.val || "Not set";
    btn.onclick = () => {
      navigator.clipboard.writeText(c.val).then(() => {
        showPopupToast(`Copied ${c.label.replace("📋 ", "").replace("📁 ", "")}: ${c.val}`);
      });
    };
    copyGridEl.appendChild(btn);
  });
}

function loadSessionCases() {
  chrome.runtime.sendMessage({ type: "GET_SESSION_CASES" }, (resp) => {
    if (chrome.runtime.lastError || !resp?.ok) {
      connPill.textContent = "Offline";
      connPill.className = "pill err";
      progressSub.textContent = "Server disconnected";
      excelStrip.style.display = "none";
      casesHead.style.display = "none";
      statusBox.innerHTML =
        `<div class="case-card"><div class="case-sub">❌ Server not running.<br/>Run: <code>./venv/bin/python app.py</code></div></div>`;
      caseListEl.innerHTML = "";
      copyGridEl.style.display = "none";
      return;
    }

    const data = resp.data || {};
    currentSessionId = data.session_id || "";
    const files = data.files || [];
    const activeId = data.active_file_id || (files[0]?.file_id || "");
    const wb = data.workbook || {};
    const cfg = data.settings || {};

    connPill.textContent = `Online • ${files.length} PDF${files.length === 1 ? "" : "s"}`;
    connPill.className = "pill ok";

    if (wb.filename) {
      excelStrip.style.display = "flex";
      excelNameEl.textContent = `📊 ${wb.filename}`;
      const modeLbl = cfg.excel_mode === "per_session" ? "Per-Session File" : "Single Master File";
      excelMetaEl.textContent = `${modeLbl} • ${wb.row_count || 0} row(s)`;
    }

    if (files.length === 0) {
      casesHead.style.display = "none";
      progressSub.textContent = "Ready • Waiting for Gmail case";
      statusBox.innerHTML =
        `<div class="case-card"><div class="case-sub">No policies extracted yet.<br/>Open an email in Gmail &amp; click <b>⚡ Send + Download Folder</b>.</div></div>`;
      caseListEl.innerHTML = "";
      copyGridEl.style.display = "none";
      return;
    }

    const doneCount = files.filter((r) => r.completed || r.unique_id).length;
    progressSub.textContent = `${doneCount} of ${files.length} completed on mineinsu.com`;
    casesHead.style.display = "flex";
    doneCountPill.textContent = `${doneCount} / ${files.length} Done`;
    if (batchGmailBtn) {
      batchGmailBtn.style.display = doneCount > 0 ? "block" : "none";
      batchGmailBtn.textContent = `📤 Batch Send IDs (${doneCount})`;
    }

    statusBox.innerHTML = "";
    caseListEl.innerHTML = "";
    let activeRec = null;

    files.forEach((rec, idx) => {
      const f = rec.fields || {};
      const seq = rec.case_seq || idx + 1;
      const isAct = rec.file_id === activeId;
      if (isAct) activeRec = rec;

      const valStatus = rec.validation?.status || "OK";
      const valBadge =
        valStatus === "ERROR"
          ? "🔴 Check"
          : valStatus === "WARN"
          ? "🟡 Warn"
          : "🟢 OK";

      const isDone = Boolean(rec.completed || rec.unique_id);
      const chipCls = isDone ? "done" : isAct ? "active" : "";
      const badgeText = isDone
        ? (isAct ? "🏁 Done • Active" : "✅ Completed")
        : (isAct ? "🎯 Active" : valBadge);

      const extraDocs = Array.isArray(rec.other_documents) ? rec.other_documents : [];
      const card = document.createElement("div");
      card.className = `case-card ${isAct ? "active" : ""}`;
      card.innerHTML = `
        <div class="case-top">
          <span><span class="seq-badge">#${seq}</span> ${esc(f.client_name || rec.filename)}</span>
          <span class="status-chip ${chipCls}">${badgeText}</span>
        </div>
        <div class="case-sub">
          <b>Pol:</b> ${esc(f.policy_no || "Pending")} &bull; <b>TPA:</b> ${esc(rec.tpa_code || "-")} &bull; <b>Grp:</b> ${esc(rec.client_group_code || "-")} &bull; <b>ID:</b> ${esc(rec.unique_id || "-")}
        </div>
        ${rec.filename ? `<div class="folder-line" style="color:#6ee7b7; background:rgba(16,185,129,0.12);">📄 <b>Policy PDF:</b> ${esc(rec.filename)}${extraDocs.length ? ` &bull; 📎 +${extraDocs.length} other` : ""}</div>` : ""}
        ${rec.attachment_folder ? `<div class="folder-line">📁 ${esc(rec.attachment_folder)}</div>` : ""}
      `;
      card.onclick = () => {
        chrome.runtime.sendMessage(
          { type: "SWITCH_ACTIVE_FILE", session_id: data.session_id, file_id: rec.file_id },
          () => {
            showPopupToast(`Active Policy switched to #${seq}`);
            loadSessionCases();
          }
        );
      };
      caseListEl.appendChild(card);
    });

    renderCopyGrid(activeRec || files[0]);
  });
}

loadSessionCases();
