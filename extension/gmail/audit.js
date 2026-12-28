(() => {
  const showToast = (...args) => window.__insGmailHelpers?.showToast?.(...args);
  const getVisibleGmailRows = () => window.__insGmailHelpers?.getVisibleGmailRows?.() || [];

  // ── OPTION B: FAST READ-ONLY GMAIL UNIQUE-ID AUDIT (VIEW=PT + CACHE) ─────
  let uidAuditAbort = false;
  let uidAuditRunning = false;

  function toGmailQueryDate(isoDate, addDays = 0) {
    const d = new Date(`${isoDate}T00:00:00`);
    if (Number.isNaN(d.getTime())) return "";
    if (addDays) d.setDate(d.getDate() + addDays);
    const y = d.getFullYear();
    const m = String(d.getMonth() + 1).padStart(2, "0");
    const day = String(d.getDate()).padStart(2, "0");
    return `${y}/${m}/${day}`;
  }

  function getGmailAccountPrefix() {
    const m = (window.location.pathname || "").match(/^\/mail\/u\/(\d+)/);
    return m ? `/mail/u/${m[1]}` : "/mail/u/0";
  }

  function getMyGmailIdentities() {
    const ids = new Set();
    const titleMatch = (document.title || "").match(/([a-z0-9._%+-]+@[a-z0-9.-]+\.[a-z]{2,})/i);
    if (titleMatch) ids.add(titleMatch[1].toLowerCase());
    document.querySelectorAll('a[aria-label*="@"], [data-email], div[aria-label*="Google Account" i]').forEach((el) => {
      const txt = `${el.getAttribute("aria-label") || ""} ${el.getAttribute("data-email") || ""}`;
      const m = txt.match(/([a-z0-9._%+-]+@[a-z0-9.-]+\.[a-z]{2,})/i);
      if (m) ids.add(m[1].toLowerCase());
    });
    return Array.from(ids);
  }

  function stripQuotedAttribution(rawText) {
    return String(rawText || "")
      .replace(/\r/g, "")
      // Strip inline Gmail reply quote header ("On Fri, Nov 13, 2026 at 11:43 AM ... wrote: ...")
      .replace(/\bOn\s+(?:Mon|Tue|Wed|Thu|Fri|Sat|Sun),\s+[A-Za-z]+\s+\d{1,2},\s+\d{4}[\s\S]*$/i, "")
      .replace(/\bOn\s+\d{1,2}[\/\-]\d{1,2}[\/\-]\d{2,4}[\s\S]*$/i, "")
      .trim();
  }

  const NON_UID_KEYS_RE = /^(?:co|comm|comm\s*pre|rs|inr|idv|ncb|dis|discount|od|tp|net|total|gross|prem|premium|amt|amount|gst|cc|age|sum|si|sum\s*insured|policy|pol|policy\s*no|chq|cheque|utr|ref|mob|mobile|phone|ph|tel|pin|year|mfg|gv|gvw|pcv|gcv|quote|rate)$/i;

  function getExpectedEntryCount(subject) {
    const m = String(subject || "").match(/(\d{1,2})\s*(?:ENTR(?:Y|IES)|POLIC(?:Y|IES)|MEMBERS?)\b/i);
    if (!m) return 1;
    const n = parseInt(m[1], 10);
    return (n >= 2 && n <= 50) ? n : 1;
  }

  function isTravelOrMultiEntrySubject(subject) {
    return getExpectedEntryCount(subject) >= 2 || /\b(?:TRAVEL|TARVEL|TRAVL|TRVEL)\b/i.test(String(subject || ""));
  }

  function extractUniqueIdsFromMessageText(rawText, customRe = null) {
    const text = stripQuotedAttribution(rawText);
    if (!text) return [];
    const uidSet = new Set();
    const addUid = (val) => {
      const clean = String(val || "").trim();
      if (!clean || /^(not|nil|na|none|pending)$/i.test(clean)) return;
      const digits = clean.replace(/\D+/g, "");
      if (digits.length >= 4 && digits.length <= 12) uidSet.add(digits);
      else if (/^[A-Z0-9]{4,14}$/i.test(clean)) uidSet.add(clean);
    };

    if (customRe) {
      const flags = customRe.flags.includes("g") ? customRe.flags : `${customRe.flags}g`;
      const gRe = new RegExp(customRe.source, flags);
      let cm;
      while ((cm = gRe.exec(text)) !== null) {
        addUid(cm[1] || cm[0]);
        if (cm[0].length === 0) gRe.lastIndex++;
      }
    }

    // Explicit "Unique ID: 13211, 13212 / 13213"
    const labelRe = /\bunique\s*id\s*[:#\-]?\s*([A-Z0-9\-\/,\s]{4,120})/gi;
    let lm;
    while ((lm = labelRe.exec(text)) !== null) {
      const chunk = lm[1].split(/\n/)[0];
      const parts = chunk.split(/[,;/\s]+/).map((s) => s.trim()).filter(Boolean);
      for (const p of parts) {
        if (/^\d{4,12}$/.test(p) || /^(?:UID|ID)[A-Z0-9]{3,12}$/i.test(p)) addUid(p);
        else break;
      }
    }

    const lines = text.split("\n").map((l) => l.trim()).filter(Boolean);
    const maxScan = Math.min(50, lines.length);
    for (let i = 0; i < maxScan; i++) {
      const line = lines[i];

      // Multi-entry Travel reply rule: "CLIENT NAME = 13211", "1. MEENA SHAH - 13212", "NAME : 13213"
      const mPair = line.match(/^(?:\d{1,2}[.)]\s*)?([A-Za-z][A-Za-z0-9\s.,/&()'-]{1,70}?)\s*[=:\-–]\s*(\d{4,12})(?:\b|$)/);
      if (mPair) {
        const left = mPair[1].trim();
        const num = mPair[2];
        const hasMoneyNear = /₹|\brs\.?\s*\d|\d\s*%/i.test(line);
        if (!hasMoneyNear && !NON_UID_KEYS_RE.test(left) && !/^(?:co|dis|ncb)\s+/i.test(left)) {
          addUid(num);
          continue;
        }
      }

      // Standalone Unique ID lines (ignore financial/subject/greeting lines)
      if (/[=₹]|(?:\bco\b|\brs\b|\bidv\b|\bpremium\b|\bamt\b|\bdis\b|\btpa\d|\bfresh\b|\brenewal\b)/i.test(line)) continue;
      if (/^(thanks|thank you|regards|ok|okay|done|noted|please|pls|attach|ncb|fresh|renewal|hi|hello|sent|from|to|cc|subject|date)/i.test(line)) continue;
      const mStart = line.match(/^(\d{4,12})(?:\s|$)/);
      if (mStart) {
        addUid(mStart[1]);
        continue;
      }
      if (/^(?:uid|id)[:#\-\s]*([A-Z0-9]{4,14})$/i.test(line)) {
        addUid(line.replace(/^(?:uid|id)[:#\-\s]*/i, ""));
      }
    }
    return Array.from(uidSet);
  }

  function extractUniqueIdFromMessageText(rawText, customRe = null) {
    return extractUniqueIdsFromMessageText(rawText, customRe)[0] || "";
  }

  async function fetchThreadViaPrintView(tid, customRe = null, myEmails = []) {
    const prefix = getGmailAccountPrefix();
    const url = `${window.location.origin}${prefix}/?ui=2&view=pt&search=all&th=${encodeURIComponent(tid)}`;
    const resp = await fetch(url, { credentials: "include" });
    if (!resp.ok) throw new Error(`HTTP ${resp.status}`);
    const html = await resp.text();
    const doc = new DOMParser().parseFromString(html, "text/html");
    // In Print View, top-right header also shows user's email
    const ptAccountTxt = (doc.querySelector("table font[size='-1'], body > div:first-child")?.textContent || "").toLowerCase();
    const ptAccMatch = ptAccountTxt.match(/([a-z0-9._%+-]+@[a-z0-9.-]+\.[a-z]{2,})/i);
    const allMyEmails = ptAccMatch && !myEmails.includes(ptAccMatch[1]) ? [...myEmails, ptAccMatch[1]] : myEmails;

    const msgTables = Array.from(doc.querySelectorAll("table.message, div.message"));
    const hasMsgTables = msgTables.length > 0;
    const msgCount = msgTables.length || 1;
    const foundUidSet = new Set();
    let isAlreadyDone = false;
    let lastSender = "";
    let lastDate = "";
    let lastPreview = "";
    const blocks = hasMsgTables ? msgTables : [doc.body];
    for (const blk of blocks) {
      const hdrTxt = hasMsgTables ? (blk.querySelector("tr:first-child")?.textContent || "").trim() : "";
      const hdrLower = hdrTxt.toLowerCase();
      if (hdrTxt) lastSender = hdrTxt.slice(0, 60);
      const dtEl = hasMsgTables ? blk.querySelector("td[align='right'], .date") : null;
      if (dtEl?.textContent?.trim()) lastDate = dtEl.textContent.trim();

      const isFromMe = !hasMsgTables || allMyEmails.length === 0
        ? true
        : allMyEmails.some((em) => hdrLower.includes(em));
      const bodyTarget = hasMsgTables
        ? (blk.querySelector("tbody > tr:last-child td, tr:last-child td[colspan]") || blk)
        : blk;
      const clone = bodyTarget.cloneNode(true);
      clone.querySelectorAll(".gmail_quote, blockquote, style, script, .recipient").forEach((q) => q.remove());
      clone.querySelectorAll("br").forEach((br) => br.replaceWith("\n"));
      clone.querySelectorAll("p, div, tr").forEach((el) => el.append("\n"));
      const rawClean = (clone.textContent || "").replace(/[ \t]+\n/g, "\n").replace(/\n{2,}/g, "\n").trim();
      const cleanText = stripQuotedAttribution(rawClean) || rawClean;

      if (/already\s*done.*ignore|ignore\s*(?:this\s*)?(?:entry|pls|please)/i.test(cleanText)) {
        isAlreadyDone = true;
      }
      // Unique IDs are ALWAYS sent by me; scan EVERY reply block (multi-entry Travel may reply in chunks)
      if (isFromMe) {
        const uids = extractUniqueIdsFromMessageText(cleanText, customRe);
        for (const u of uids) foundUidSet.add(u);
      }
      if (cleanText) lastPreview = cleanText.replace(/\s+/g, " ").slice(0, 110);
    }
    const foundUids = Array.from(foundUidSet);
    return {
      foundUids,
      foundUid: foundUids[0] || (isAlreadyDone ? "ALREADY_DONE" : ""),
      isAlreadyDone,
      msgCount,
      lastSender,
      lastDate,
      lastPreview
    };
  }

  function editDistance(a, b) {
    const m = a.length, n = b.length;
    if (Math.abs(m - n) > 3) return 99;
    const dp = Array.from({ length: m + 1 }, (_, i) => [i]);
    for (let j = 1; j <= n; j++) dp[0][j] = j;
    for (let i = 1; i <= m; i++) {
      for (let j = 1; j <= n; j++) {
        dp[i][j] = a[i - 1] === b[j - 1]
          ? dp[i - 1][j - 1]
          : 1 + Math.min(dp[i - 1][j - 1], dp[i - 1][j], dp[i][j - 1]);
      }
    }
    return dp[m][n];
  }

  function isInwardSheetSubject(subj) {
    const clean = String(subj || "").toLowerCase().replace(/[^a-z0-9\s]/g, " ").replace(/\s+/g, " ").trim();
    if (!clean) return false;
    if (/\binw[a-z]{1,4}\s*sh[a-z]{1,4}\b/.test(clean)) return true;
    const compact = clean.replace(/\s+/g, "");
    if (compact.includes("inwardsheet") || compact.includes("inwordsheet") || compact.includes("inwrdsheet")) return true;
    const words = clean.split(" ").filter(Boolean);
    for (let i = 0; i < words.length - 1; i++) {
      if (editDistance(words[i], "inward") <= 2 && editDistance(words[i + 1], "sheet") <= 2) {
        return true;
      }
    }
    return false;
  }

  function isSelfInwardSheetMail(snap) {
    return Boolean((snap?.hasMe || snap?.isOnlyMe) && isInwardSheetSubject(snap.subj));
  }

  function isElementActuallyVisible(el) {
    if (!el || el.getClientRects().length === 0) return false;
    const r = el.getBoundingClientRect();
    if (r.width <= 0 || r.height <= 0) return false;
    const cs = window.getComputedStyle(el);
    return cs.display !== "none" && cs.visibility !== "hidden" && cs.opacity !== "0";
  }

  function getActiveAuditRows() {
    const mains = Array.from(document.querySelectorAll('div[role="main"]')).filter(isElementActuallyVisible);
    const scope = mains[mains.length - 1] || document;
    const rows = Array.from(scope.querySelectorAll("tr.zA")).filter(isElementActuallyVisible);
    return rows.length > 0 ? rows : getVisibleGmailRows();
  }

  function snapshotAuditRow(tr) {
    const tidEl = tr.matches("[data-legacy-thread-id], [data-thread-id]")
      ? tr
      : tr.querySelector("[data-legacy-thread-id], [data-thread-id]");
    const legacyTid = tidEl?.getAttribute("data-legacy-thread-id") || "";
    const rawTid = legacyTid || tidEl?.getAttribute("data-thread-id") || "";
    const tid = rawTid.replace(/^#?thread-[fa]:/i, "");
    const subj = (tr.querySelector("span.bog, span.bqe, .y6 span")?.textContent || "").trim() || "(No Subject)";
    const rawSenderCell = (tr.querySelector(".yX .yW")?.textContent || "").replace(/\s+/g, " ").trim();
    const sender = (tr.querySelector(".yX .yW span, .zF, .yP")?.textContent || rawSenderCell || "").trim();
    const isOnlyMe = /^(?:me(?:\s*\(\d+\))?|to:\s*.+)$/i.test(rawSenderCell);
    const hasMe =
      isOnlyMe ||
      /\bme\b/i.test(rawSenderCell) ||
      Array.from(tr.querySelectorAll(".yX .yW span")).some((s) => /^me$/i.test((s.textContent || "").trim()));
    const dateEl = tr.querySelector(".xW span[title], .xW span");
    const dateStr = (dateEl?.getAttribute("title") || dateEl?.textContent || "").trim();
    const snippet = (tr.querySelector(".y2")?.textContent || "").replace(/^\s*-\s*/, "").trim();
    const isUnread = tr.classList.contains("zE") || Boolean(tr.querySelector("span.zF"));
    return { tid, rawTid, subj, sender, isOnlyMe, hasMe, dateStr, snippet, isUnread };
  }

  async function waitForGmailRowsChange(prevFirstTid, timeoutMs = 6000) {
    const deadline = Date.now() + timeoutMs;
    while (Date.now() < deadline) {
      if (uidAuditAbort) return false;
      const rows = getActiveAuditRows();
      const firstTid = rows[0] ? snapshotAuditRow(rows[0]).tid : "";
      if (rows.length > 0 && firstTid && firstTid !== prevFirstTid) return true;
      await new Promise((r) => setTimeout(r, 220));
    }
    return false;
  }

  function findVisibleOlderButton() {
    const candidates = Array.from(
      document.querySelectorAll(
        '[aria-label*="Older" i], [data-tooltip*="Older" i], [aria-label="Next" i], [data-tooltip="Next" i], div.amD[role="button"]'
      )
    ).filter(isElementActuallyVisible);
    return candidates.find(
      (el) => el.getAttribute("aria-disabled") !== "true" && !el.classList.contains("T-I-JE")
    ) || null;
  }

  function parseRowDateIso(dateStr) {
    const s = String(dateStr || "").replace(/\s+at\s+/i, " ").trim();
    if (!s) return "";
    const d = new Date(s);
    if (Number.isNaN(d.getTime())) return "";
    const y = d.getFullYear();
    const m = String(d.getMonth() + 1).padStart(2, "0");
    const day = String(d.getDate()).padStart(2, "0");
    return `${y}-${m}-${day}`;
  }

  async function collectDateRangeThreads(fromDate, toDate, scope, onProgress) {
    const afterQ = toGmailQueryDate(fromDate, 0);
    let curBeforeDate = toDate;
    const byTid = new Map();

    for (let chunk = 1; chunk <= 15; chunk++) {
      if (uidAuditAbort || byTid.size >= 2000) break;
      const beforeQ = toGmailQueryDate(curBeforeDate, 1);
      const parts = [`after:${afterQ}`, `before:${beforeQ}`];
      if (scope) parts.push(scope);
      const q = parts.join(" ");

      const prevFirst = getActiveAuditRows()[0] ? snapshotAuditRow(getActiveAuditRows()[0]).tid : "";
      window.location.hash = `#search/${encodeURIComponent(q)}`;
      await waitForGmailRowsChange(prevFirst, 7000);
      await new Promise((r) => setTimeout(r, 450));

      let lastPageRowsCount = 0;
      let chunkAdded = 0;
      let oldestRowIso = "";
      let hitEndCleanly = false;

      for (let page = 1; page <= 20; page++) {
        if (uidAuditAbort || byTid.size >= 2000) break;
        const rows = getActiveAuditRows();
        lastPageRowsCount = rows.length;
        let addedOnPage = 0;
        rows.forEach((tr) => {
          const snap = snapshotAuditRow(tr);
          const iso = parseRowDateIso(snap.dateStr);
          if (iso && (!oldestRowIso || iso < oldestRowIso)) oldestRowIso = iso;
          if (snap.tid && !byTid.has(snap.tid)) {
            byTid.set(snap.tid, snap);
            addedOnPage++;
            chunkAdded++;
          }
        });
        onProgress(`Scanning chunk ${chunk}, page ${page}... (${byTid.size} threads found)`);
        if (rows.length < 40) { hitEndCleanly = true; break; }
        if (page > 1 && addedOnPage === 0) break;

        const curFirst = rows[0] ? snapshotAuditRow(rows[0]).tid : "";
        let changed = false;
        const nextBtn = findVisibleOlderButton();
        if (nextBtn) {
          nextBtn.dispatchEvent(new MouseEvent("mousedown", { bubbles: true, cancelable: true }));
          nextBtn.dispatchEvent(new MouseEvent("mouseup", { bubbles: true, cancelable: true }));
          nextBtn.click();
          changed = await waitForGmailRowsChange(curFirst, 5000);
        }
        if (!changed && !uidAuditAbort) {
          window.location.hash = `#search/${encodeURIComponent(q)}/p${page + 1}`;
          changed = await waitForGmailRowsChange(curFirst, 6000);
        }
        if (!changed) break;
        await new Promise((r) => setTimeout(r, 400));
      }

      if (hitEndCleanly || lastPageRowsCount < 40 || chunkAdded === 0 || !oldestRowIso || oldestRowIso <= fromDate) {
        break;
      }
      // Step window backward cleanly if Gmail pagination stopped early while more dates remain
      if (oldestRowIso >= curBeforeDate) {
        const d = new Date(`${curBeforeDate}T00:00:00`);
        d.setDate(d.getDate() - 1);
        curBeforeDate = d.toISOString().slice(0, 10);
      } else {
        curBeforeDate = oldestRowIso;
      }
      if (curBeforeDate < fromDate) break;
    }
    return Array.from(byTid.values());
  }

  async function getAuditCache() {
    try {
      if (chrome?.storage?.local) {
        const st = await chrome.storage.local.get({ uidAuditVerifiedCache: {} });
        return st.uidAuditVerifiedCache || {};
      }
    } catch {}
    try {
      return JSON.parse(localStorage.getItem("ins_uid_audit_cache") || "{}");
    } catch {}
    return {};
  }

  async function setAuditCache(cache) {
    try {
      if (chrome?.storage?.local) {
        await chrome.storage.local.set({ uidAuditVerifiedCache: cache });
        return;
      }
    } catch {}
    try {
      localStorage.setItem("ins_uid_audit_cache", JSON.stringify(cache));
    } catch {}
  }

  function exportAuditCsv(rows, fromDate, toDate) {
    const esc = (v) => `"${String(v ?? "").replace(/"/g, '""')}"`;
    const header = ["Date/Time", "Sender", "Subject", "Replies", "Unread", "Last Preview", "Thread Link"];
    const lines = [header.map(esc).join(",")];
    rows.forEach((r) => {
      lines.push([r.dateStr, r.sender, r.subj, r.msgCount || 1, r.isUnread ? "Yes" : "No", r.lastPreview || r.snippet, r.link].map(esc).join(","));
    });
    const blob = new Blob([lines.join("\n")], { type: "text/csv;charset=utf-8;" });
    const a = document.createElement("a");
    a.href = URL.createObjectURL(blob);
    a.download = `missing_unique_ids_${fromDate}_to_${toDate}.csv`;
    a.click();
    setTimeout(() => URL.revokeObjectURL(a.href), 2000);
  }

  function openUidAuditModal() {
    let modal = document.getElementById("ins-uid-audit-modal");
    if (modal) { modal.style.display = "flex"; return; }

    const today = new Date();
    const weekAgo = new Date(today.getTime() - 7 * 86400000);
    const fmt = (d) => d.toISOString().slice(0, 10);

    modal = document.createElement("div");
    modal.id = "ins-uid-audit-modal";
    modal.style.cssText =
      "position:fixed;inset:0;z-index:1000000;background:rgba(2,6,23,0.78);display:flex;align-items:center;justify-content:center;padding:16px;font-family:system-ui,-apple-system,sans-serif;";
    modal.innerHTML = `
      <div style="width:min(980px,96vw);max-height:90vh;display:flex;flex-direction:column;background:#0f172a;color:#f8fafc;border:1px solid #334155;border-radius:14px;box-shadow:0 24px 60px rgba(0,0,0,0.65);overflow:hidden;">
        <div style="display:flex;justify-content:space-between;align-items:center;padding:12px 16px;background:#1e293b;border-bottom:1px solid #334155;">
          <div>
            <div style="font-weight:800;font-size:15px;">🔍 Gmail Unique-ID Audit (100% Read-Only)</div>
            <div style="font-size:11px;color:#94a3b8;">Ignores chat/NCB/attach replies • Never clicks or marks unread mails as read • Uses Print View + Cache</div>
          </div>
          <button type="button" id="ins-audit-close" style="background:#334155;color:#f8fafc;border:none;border-radius:8px;padding:5px 10px;cursor:pointer;font-weight:700;">✕</button>
        </div>
        <div style="display:flex;flex-wrap:wrap;gap:10px;align-items:end;padding:12px 16px;background:#0b1222;border-bottom:1px solid #1e293b;font-size:12px;">
          <label style="display:flex;flex-direction:column;gap:3px;color:#cbd5e1;">From Date<input id="ins-audit-from" type="date" value="${fmt(weekAgo)}" style="background:#1e293b;color:#f8fafc;border:1px solid #475569;border-radius:6px;padding:5px 8px;"></label>
          <label style="display:flex;flex-direction:column;gap:3px;color:#cbd5e1;">To Date<input id="ins-audit-to" type="date" value="${fmt(today)}" style="background:#1e293b;color:#f8fafc;border:1px solid #475569;border-radius:6px;padding:5px 8px;"></label>
          <label style="display:flex;flex-direction:column;gap:3px;color:#cbd5e1;">Scope<select id="ins-audit-scope" style="background:#1e293b;color:#f8fafc;border:1px solid #475569;border-radius:6px;padding:5px 8px;"><option value="">All Mail</option><option value="in:inbox">Inbox Only</option><option value="in:sent">Sent Only</option></select></label>
          <label style="display:flex;flex-direction:column;gap:3px;color:#cbd5e1;flex:1;min-width:170px;">Custom UID Regex (optional)<input id="ins-audit-regex" type="text" placeholder="e.g. (?:unique\\s*id|\\b\\d{7,12}\\b)" style="background:#1e293b;color:#f8fafc;border:1px solid #475569;border-radius:6px;padding:5px 8px;"></label>
          <button type="button" id="ins-audit-run" style="background:linear-gradient(135deg,#4f46e5,#7c3aed);color:#fff;border:none;border-radius:8px;padding:7px 14px;font-weight:700;cursor:pointer;">▶ Run Audit</button>
          <button type="button" id="ins-audit-stop" style="display:none;background:#dc2626;color:#fff;border:none;border-radius:8px;padding:7px 12px;font-weight:700;cursor:pointer;">⏹ Stop</button>
          <button type="button" id="ins-audit-csv" style="display:none;background:#059669;color:#fff;border:none;border-radius:8px;padding:7px 12px;font-weight:700;cursor:pointer;">⬇ CSV</button>
          <button type="button" id="ins-audit-clear-cache" style="background:#1e293b;color:#94a3b8;border:1px solid #334155;border-radius:8px;padding:7px 10px;cursor:pointer;" title="Clear verified thread cache">🗑 Cache</button>
        </div>
        <div id="ins-audit-status" style="padding:8px 16px;font-size:12px;color:#93c5fd;background:#0f172a;border-bottom:1px solid #1e293b;">Select date range and click Run Audit.</div>
        <div id="ins-audit-results" style="flex:1;overflow:auto;padding:12px 16px;font-size:12px;"></div>
      </div>
    `;
    document.body.appendChild(modal);

    let lastMissingRows = [];
    const statusEl = modal.querySelector("#ins-audit-status");
    const resEl = modal.querySelector("#ins-audit-results");
    const runBtn = modal.querySelector("#ins-audit-run");
    const stopBtn = modal.querySelector("#ins-audit-stop");
    const csvBtn = modal.querySelector("#ins-audit-csv");

    modal.querySelector("#ins-audit-close").onclick = () => {
      uidAuditAbort = true;
      modal.style.display = "none";
    };
    modal.querySelector("#ins-audit-clear-cache").onclick = async () => {
      await setAuditCache({});
      showToast("Cleared verified Unique ID cache.");
    };
    stopBtn.onclick = () => { uidAuditAbort = true; };
    csvBtn.onclick = () => {
      exportAuditCsv(lastMissingRows, modal.querySelector("#ins-audit-from").value, modal.querySelector("#ins-audit-to").value);
    };

    runBtn.onclick = async () => {
      if (uidAuditRunning) return;
      const fromDate = modal.querySelector("#ins-audit-from").value;
      const toDate = modal.querySelector("#ins-audit-to").value;
      const scope = modal.querySelector("#ins-audit-scope").value;
      const regexRaw = modal.querySelector("#ins-audit-regex").value.trim();
      let customRe = null;
      if (regexRaw) {
        try { customRe = new RegExp(regexRaw, "i"); } catch { showToast("Invalid custom regex", true); return; }
      }
      if (!fromDate || !toDate) { showToast("Select both From and To dates.", true); return; }

      uidAuditRunning = true;
      uidAuditAbort = false;
      runBtn.style.display = "none";
      stopBtn.style.display = "inline-block";
      csvBtn.style.display = "none";
      resEl.innerHTML = "";
      lastMissingRows = [];

      const origHash = window.location.hash || "#inbox";
      try {
        const t0 = Date.now();
        const threads = await collectDateRangeThreads(fromDate, toDate, scope, (txt) => { statusEl.textContent = txt; });
        const cache = await getAuditCache();

        let verifiedCount = 0;
        let cachedSkip = 0;
        let ignoredSelfInward = 0;
        let errCount = 0;
        const toFetch = [];
        const prefix = getGmailAccountPrefix();

        const myEmails = getMyGmailIdentities();
        const matchedUidMap = {};
        const recordMatchedUids = (uids, snap, extra = {}) => {
          const rawList = Array.isArray(uids) ? uids : (uids ? [uids] : []);
          const cleanUids = Array.from(new Set(
            rawList
              .filter((u) => u && u !== "ALREADY_DONE")
              .map((u) => String(u).replace(/\D+/g, ""))
              .filter(Boolean)
          ));
          if (cleanUids.length === 0) return;
          const expectedCnt = getExpectedEntryCount(snap.subj);
          for (const cleanUid of cleanUids) {
            matchedUidMap[cleanUid] = {
              uid: cleanUid,
              tid: snap.tid,
              subject: snap.subj || "",
              sender: snap.sender || "",
              dateStr: extra.dateStr || snap.dateStr || "",
              link: `${window.location.origin}${prefix}/#all/${encodeURIComponent(snap.tid)}`,
              lastPreview: extra.lastPreview || snap.snippet || "",
              msgCount: Number(extra.msgCount) || 1,
              multi_entry_count: cleanUids.length,
              expected_entry_count: expectedCnt,
              sibling_uids: cleanUids.slice(0, 50)
            };
          }
        };

        for (const t of threads) {
          if (isSelfInwardSheetMail(t)) { ignoredSelfInward++; continue; }
          if (/already\s*done.*ignore|ignore\s*(?:this\s*)?(?:entry|pls|please)/i.test(t.snippet || "")) {
            cache[t.tid] = "ALREADY_DONE";
            verifiedCount++;
            continue;
          }
          const expectedCnt = getExpectedEntryCount(t.subj);
          const isMulti = isTravelOrMultiEntrySubject(t.subj);
          const cachedRaw = cache[t.tid];
          const cachedUids = Array.isArray(cachedRaw)
            ? cachedRaw
            : (cachedRaw && cachedRaw !== "ALREADY_DONE" ? [cachedRaw] : []);

          // Never shortcut on truncated Gmail snippet for multi-entry / Travel threads
          if (t.hasMe && !isMulti && expectedCnt <= 1) {
            const snipUids = extractUniqueIdsFromMessageText(t.snippet, customRe);
            if (snipUids.length >= 1) {
              cache[t.tid] = snipUids;
              recordMatchedUids(snipUids, t);
              verifiedCount++;
              continue;
            }
          }
          if (cachedRaw === "ALREADY_DONE") {
            cachedSkip++;
            verifiedCount++;
            continue;
          }
          if (cachedUids.length > 0 && (!isMulti || cachedUids.length >= expectedCnt)) {
            recordMatchedUids(cachedUids, t);
            cachedSkip++;
            verifiedCount++;
            continue;
          }
          toFetch.push(t);
        }

        let doneFetch = 0;
        const CONCURRENCY = 6;
        let cursor = 0;
        const missing = [];

        async function worker() {
          while (!uidAuditAbort) {
            const idx = cursor++;
            if (idx >= toFetch.length) break;
            const item = toFetch[idx];
            try {
              const parsed = await fetchThreadViaPrintView(item.tid, customRe, myEmails);
              const expectedCnt = getExpectedEntryCount(item.subj);
              const foundUids = Array.isArray(parsed.foundUids) ? parsed.foundUids : (parsed.foundUid && parsed.foundUid !== "ALREADY_DONE" ? [parsed.foundUid] : []);
              if (foundUids.length > 0) {
                cache[item.tid] = foundUids;
                recordMatchedUids(foundUids, item, {
                  dateStr: parsed.lastDate || item.dateStr,
                  lastPreview: parsed.lastPreview || item.snippet,
                  msgCount: parsed.msgCount
                });
                verifiedCount++;
                if (expectedCnt >= 2 && foundUids.length < expectedCnt) {
                  missing.push({
                    ...item,
                    msgCount: parsed.msgCount,
                    dateStr: parsed.lastDate || item.dateStr,
                    lastPreview: `[Partial Multi-Entry: Found ${foundUids.length}/${expectedCnt} UIDs: ${foundUids.join(", ")}] ${parsed.lastPreview || item.snippet}`,
                    link: `${window.location.origin}${prefix}/#all/${encodeURIComponent(item.tid)}`
                  });
                }
              } else if (parsed.isAlreadyDone) {
                cache[item.tid] = "ALREADY_DONE";
                verifiedCount++;
              } else {
                missing.push({
                  ...item,
                  msgCount: parsed.msgCount,
                  dateStr: parsed.lastDate || item.dateStr,
                  lastPreview: parsed.lastPreview || item.snippet,
                  link: `${window.location.origin}${prefix}/#all/${encodeURIComponent(item.tid)}`
                });
              }
            } catch {
              errCount++;
              missing.push({
                ...item,
                msgCount: 1,
                lastPreview: `[Fetch failed — check manually] ${item.snippet}`,
                link: `${window.location.origin}${prefix}/#all/${encodeURIComponent(item.tid)}`
              });
            }
            doneFetch++;
            if (doneFetch % 5 === 0 || doneFetch === toFetch.length) {
              statusEl.textContent = `Checking threads: ${doneFetch}/${toFetch.length} fetched (${cachedSkip} cached) • Verified: ${verifiedCount} • Missing: ${missing.length}`;
            }
          }
        }

        await Promise.all(Array.from({ length: Math.min(CONCURRENCY, Math.max(1, toFetch.length)) }, worker));

        // Keep cache bounded at 15,000 entries
        const cacheKeys = Object.keys(cache);
        if (cacheKeys.length > 15000) {
          cacheKeys.slice(0, cacheKeys.length - 15000).forEach((k) => delete cache[k]);
        }
        await setAuditCache(cache);

        lastMissingRows = missing;
        const sec = ((Date.now() - t0) / 1000).toFixed(1);
        statusEl.textContent = `✅ Done in ${sec}s — Scanned ${threads.length} threads (${cachedSkip} cached${ignoredSelfInward ? `, ${ignoredSelfInward} self-Inward skipped` : ""}) • Verified: ${verifiedCount} • Missing Unique ID: ${missing.length}` + (errCount ? ` • Errors: ${errCount}` : "");

        if (missing.length === 0) {
          resEl.innerHTML = `<div style="padding:24px;text-align:center;color:#4ade80;font-weight:700;">🎉 Sabhi ${threads.length} threads me Unique ID present hai!</div>`;
        } else {
          csvBtn.style.display = "inline-block";
          resEl.innerHTML = `
            <table style="width:100%;border-collapse:collapse;font-size:12px;">
              <thead>
                <tr style="text-align:left;border-bottom:1px solid #334155;color:#94a3b8;">
                  <th style="padding:6px;">Date / Time</th>
                  <th style="padding:6px;">Sender</th>
                  <th style="padding:6px;">Subject &amp; Preview</th>
                  <th style="padding:6px;">Replies</th>
                  <th style="padding:6px;">Thread</th>
                </tr>
              </thead>
              <tbody>
                ${missing.map((m) => {
                  const esc = (v) => String(v ?? "").replace(/&/g, "&amp;").replace(/</g, "&lt;").replace(/>/g, "&gt;").replace(/"/g, "&quot;");
                  const safeHref = /^https?:\/\//i.test(String(m.link || "")) ? esc(m.link) : "#";
                  const safeCount = Number.isFinite(Number(m.msgCount)) ? Math.max(1, Number(m.msgCount)) : 1;
                  return `
                  <tr style="border-bottom:1px solid #1e293b;">
                    <td style="padding:6px;white-space:nowrap;color:#cbd5e1;">${esc(m.dateStr || "-")}</td>
                    <td style="padding:6px;max-width:160px;overflow:hidden;text-overflow:ellipsis;white-space:nowrap;">${m.isUnread ? "🔵 " : ""}${esc(m.sender || "")}</td>
                    <td style="padding:6px;">
                      <div style="font-weight:700;color:#f8fafc;">${esc(m.subj || "")}</div>
                      <div style="color:#94a3b8;font-size:11px;">${esc(m.lastPreview || "")}</div>
                    </td>
                    <td style="padding:6px;text-align:center;">${safeCount}</td>
                    <td style="padding:6px;white-space:nowrap;"><a href="${safeHref}" target="_blank" rel="noopener noreferrer" style="color:#60a5fa;font-weight:700;text-decoration:none;">Open ↗</a></td>
                  </tr>`;
                }).join("")}
              </tbody>
            </table>`;
          const sendBtn = document.createElement("button");
          sendBtn.type = "button";
          sendBtn.textContent = "📤 Send Missing UIDs to Workstation";
          sendBtn.style.cssText = "margin-top:8px;padding:6px 10px;border-radius:6px;border:1px solid #38bdf8;background:#0f172a;color:#38bdf8;font-size:11px;font-weight:700;cursor:pointer;";
          sendBtn.onclick = async () => {
            sendBtn.disabled = true;
            sendBtn.textContent = "Sending...";
            try {
              const payload = missing.map((m) => ({
                dateStr: m.dateStr || "",
                sender: m.sender || "",
                subj: m.subj || "",
                link: m.link || "",
                msgCount: Number(m.msgCount) || 1,
              }));
              const r = await fetch("http://127.0.0.1:5052/api/day-end/gmail-audit", {
                method: "POST",
                headers: { "Content-Type": "application/json" },
                body: JSON.stringify({ missing_uids: payload }),
              });
              const d = await r.json().catch(() => ({}));
              if (!r.ok || !d.ok) throw new Error(d.error || "Workstation not reachable");
              sendBtn.textContent = `✅ Sent ${d.count} Missing UIDs to Day-End Verifier`;
            } catch (err) {
              sendBtn.disabled = false;
              sendBtn.textContent = "⚠️ Failed — Retry Send to Workstation";
            }
          };
          resEl.appendChild(sendBtn);
        }

        const matchedCount = Object.keys(matchedUidMap).length;
        const syncAuditBtn = document.createElement("button");
        syncAuditBtn.type = "button";
        syncAuditBtn.textContent = `⚡ Sync ${matchedCount} Gmail Subjects to AI Audit (:5052)`;
        syncAuditBtn.style.cssText = "margin-top:8px;margin-left:8px;padding:6px 10px;border-radius:6px;border:1px solid #818cf8;background:#1e1b4b;color:#e0e7ff;font-size:11px;font-weight:700;cursor:pointer;";
        syncAuditBtn.onclick = async () => {
          syncAuditBtn.disabled = true;
          syncAuditBtn.textContent = "Syncing...";
          const syncPayload = {
            uid_map: matchedUidMap,
            from_date: fromDate,
            to_date: toDate,
            synced_at: new Date().toISOString()
          };
          try {
            let d = null;
            if (typeof chrome !== "undefined" && chrome.runtime && chrome.runtime.sendMessage) {
              const swRes = await new Promise((resolve) => {
                chrome.runtime.sendMessage({ type: "AI_AUDIT_GMAIL_SYNC", payload: syncPayload }, (resp) => {
                  if (chrome.runtime.lastError) resolve(null);
                  else resolve(resp);
                });
              });
              if (swRes?.ok && swRes.data?.ok) d = swRes.data;
            }
            if (!d) {
              const r = await fetch("http://127.0.0.1:5052/api/ai-audit/gmail-sync", {
                method: "POST",
                headers: { "Content-Type": "application/json" },
                body: JSON.stringify(syncPayload),
              });
              const jd = await r.json().catch(() => ({}));
              if (!r.ok || !jd.ok) throw new Error(jd.error || "Workstation not reachable");
              d = jd;
            }
            syncAuditBtn.textContent = `✅ Synced ${d.added_or_updated ?? matchedCount} Gmail UIDs & Subjects to AI Audit (total: ${d.total_indexed ?? matchedCount})`;
          } catch (err) {
            syncAuditBtn.disabled = false;
            syncAuditBtn.textContent = `⚠️ Sync Failed — Retry (${matchedCount} UIDs)`;
          }
        };
        resEl.appendChild(syncAuditBtn);
      } finally {
        if (window.location.hash !== origHash) window.location.hash = origHash;
        uidAuditRunning = false;
        runBtn.style.display = "inline-block";
        stopBtn.style.display = "none";
      }
    };
  }


  window.__insGmailAudit = { openModal: openUidAuditModal };
})();
