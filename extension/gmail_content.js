(() => {
  const BAR_ID = "ins-extractor-gmail-bar";
  const FLOAT_ID = "ins-extractor-gmail-float";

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

  window.__insGmailHelpers = { showToast, getVisibleGmailRows: () => getVisibleGmailRows() };

  function safeSendMessage(msg, cb) {
    try {
      if (!chrome?.runtime?.id) {
        showToast("Extension was reloaded — press Ctrl+R to refresh Gmail once.", true);
        if (cb) cb(null);
        return;
      }
      chrome.runtime.sendMessage(msg, (resp) => {
        if (chrome.runtime.lastError && String(chrome.runtime.lastError.message || "").includes("invalidated")) {
          showToast("Extension was reloaded — press Ctrl+R to refresh Gmail once.", true);
        }
        if (cb) cb(resp);
      });
    } catch {
      showToast("Extension was reloaded — press Ctrl+R to refresh Gmail once.", true);
      if (cb) cb(null);
    }
  }

  function findSubjectElement() {
    const selectors = [
      "h2.hP",
      "div.ha h2",
      'div[role="main"] h2[data-thread-perm-id]',
      'div[role="main"] h2[data-legacy-thread-id]'
    ];
    for (const sel of selectors) {
      const els = Array.from(document.querySelectorAll(sel));
      for (const el of els) {
        if (el.closest('div[gh="tl"]')) continue;
        const txt = (el.innerText || el.textContent || "").trim();
        if (el.offsetParent !== null && txt.length >= 2) {
          return el;
        }
      }
    }
    return null;
  }

  function getOpenSubjectFast() {
    const subjEl = findSubjectElement();
    if (!subjEl) return null;
    const subject = (subjEl.textContent || "").trim();
    if (!subject) return null;
    const scopedThreadEl =
      subjEl.closest("[data-thread-perm-id], [data-legacy-thread-id], [data-thread-id]") ||
      subjEl.closest('div[role="main"]')?.querySelector("h2[data-thread-perm-id], [data-thread-perm-id][tabindex]");
    const domThread =
      subjEl.getAttribute("data-thread-perm-id") ||
      subjEl.getAttribute("data-legacy-thread-id") ||
      scopedThreadEl?.getAttribute("data-thread-perm-id") ||
      scopedThreadEl?.getAttribute("data-legacy-thread-id") ||
      scopedThreadEl?.getAttribute("data-thread-id") ||
      "";
    const hashParts = (window.location.hash || "").split("/").filter(Boolean);
    const rawHashId = hashParts.length > 1 ? hashParts[hashParts.length - 1].split("?")[0] : "";
    const hashId = rawHashId && rawHashId.length >= 8 ? rawHashId : "";
    const threadId = domThread || hashId || subject.replace(/\s+/g, " ").trim().toLowerCase().slice(0, 60);
    return { subjEl, subject, threadId };
  }

  function getOpenEmailInfo() {
    const fast = getOpenSubjectFast();
    if (!fast) return null;
    const { subjEl, subject, threadId } = fast;

    const dateEls = Array.from(document.querySelectorAll("span.g3, span[title][aria-label]"));
    const lastDateEl = dateEls[dateEls.length - 1];
    const mailDate = lastDateEl
      ? (lastDateEl.getAttribute("title") || lastDateEl.getAttribute("alt") || lastDateEl.textContent || "").trim()
      : "";

    // Scrape visible open message body text ONLY when user clicks Send / Batch runs (never during passive checks!)
    const mainScope = subjEl.closest('div[role="main"]') || document;
    const msgBlocks = mainScope.querySelectorAll("div.adn, div.kv, div.h7");
    const messageCount = Math.max(1, msgBlocks.length);
    const bodyEls = Array.from(mainScope.querySelectorAll("div.a3s.aiL, div.ii.gt div.a3s"))
      .filter((el) => el.offsetParent !== null);
    const bodyParts = [];
    for (const el of bodyEls) {
      const clone = el.cloneNode(true);
      clone.querySelectorAll(".gmail_quote, blockquote, .adm, .ajR").forEach((q) => q.remove());
      const txt = (clone.innerText || clone.textContent || "").trim();
      if (txt) bodyParts.push(txt);
    }
    const mailBody = bodyParts.join("\n").trim().slice(0, 4000);

    return { subject, mailDate, mailBody, threadId, subjEl, messageCount };
  }

  function isDownloadBtnReady(el) {
    if (!el || el.offsetParent === null) return false;
    if (el.disabled || el.hasAttribute("disabled")) return false;
    if (el.getAttribute("aria-disabled") === "true") return false;
    return true;
  }

  const threadDownloadLock = new Map();
  function triggerGmailAttachmentDownloads(info) {
    const scope = (info?.subjEl && info.subjEl.closest('div[role="main"]')) || document;
    const lockKey = info?.threadId || info?.subject || "default";
    const prevTs = threadDownloadLock.get(lockKey) || 0;
    if (Date.now() - prevTs < 5000) {
      return 0;
    }

    const dlAllBtns = Array.from(
      scope.querySelectorAll(
        'div[aria-label*="Download all attachments"], span[data-tooltip*="Download all attachments"], button[aria-label*="Download all attachments"], [data-tooltip*="Download all"]'
      )
    ).filter(isDownloadBtnReady);
    if (dlAllBtns.length > 0) {
      threadDownloadLock.set(lockKey, Date.now());
      dlAllBtns.forEach((btn, idx) => {
        setTimeout(() => btn.click(), idx * 600);
      });
      return dlAllBtns.length;
    }

    const rawBtns = Array.from(
      scope.querySelectorAll(
        'div.aZo [aria-label*="Download" i], div.aQy [aria-label*="Download" i], div.hq.gt [aria-label*="Download" i], [data-tooltip="Download" i], [data-tooltip*="Download attachment" i]'
      )
    ).filter(isDownloadBtnReady);
    // Deduplicate buttons inside the exact same attachment card so Gmail never fires 2x/3x downloads per file
    const seenCards = new Set();
    const uniqueBtns = [];
    for (const btn of rawBtns) {
      const card = btn.closest("div.aZo, div.aQy, span.aV3") || btn;
      if (!seenCards.has(card)) {
        seenCards.add(card);
        uniqueBtns.push(btn);
      }
    }
    if (uniqueBtns.length > 0) {
      threadDownloadLock.set(lockKey, Date.now());
      uniqueBtns.forEach((btn, idx) => {
        setTimeout(() => btn.click(), idx * 350);
      });
      return uniqueBtns.length;
    }

    // Fallback for single-attachment emails where Gmail hides the Download icon until hover
    const attachCards = Array.from(scope.querySelectorAll("div.aZo, div.aQy")).filter(
      (c) => c.offsetParent !== null
    );
    if (attachCards.length > 0) {
      let triggered = 0;
      attachCards.forEach((card, idx) => {
        card.dispatchEvent(new MouseEvent("mouseenter", { bubbles: true }));
        card.dispatchEvent(new MouseEvent("mouseover", { bubbles: true }));
        const hiddenBtn = card.querySelector(
          '[aria-label*="Download" i], [data-tooltip*="Download" i], button[aria-label*="Save" i]'
        );
        if (hiddenBtn && hiddenBtn.getAttribute("aria-disabled") !== "true") {
          triggered++;
          setTimeout(() => hiddenBtn.click(), idx * 350);
        }
      });
      if (triggered > 0) {
        threadDownloadLock.set(lockKey, Date.now());
        return triggered;
      }
    }
    return 0;
  }

  async function waitForAndTriggerGmailDownloads(info, maxWaitMs = 12000) {
    const scope = (info?.subjEl && info.subjEl.closest('div[role="main"]')) || document;
    // Expand collapsed sub-mails in thread so reply KYC/supporting attachments render
    const expandBtn = Array.from(
      scope.querySelectorAll('[aria-label*="Expand all" i], [data-tooltip*="Expand all" i], button[aria-label*="Expand all" i]')
    ).find((el) => el.getClientRects().length > 0);
    if (expandBtn) {
      expandBtn.click();
      await new Promise((r) => setTimeout(r, 450));
    }
    const start = Date.now();
    while (!inboxIngestBatchStop && Date.now() - start < maxWaitMs) {
      const cnt = triggerGmailAttachmentDownloads(info);
      if (cnt > 0) return cnt;

      const hasAttachmentArea = Boolean(
        scope.querySelector("div.aZo, div.aQy, span.aV3, div.hq.gt")
      );
      // If there are no attachment cards at all after 2.5s, don't stall 12s on a text-only email
      if (!hasAttachmentArea && Date.now() - start >= 2500) {
        return 0;
      }
      await new Promise((r) => setTimeout(r, 400));
    }
    return 0;
  }

  let lastSendTs = 0;
  function handleSendToExtractor() {
    if (Date.now() - lastSendTs < 1500) return;
    lastSendTs = Date.now();
    const info = getOpenEmailInfo();
    if (!info) {
      showToast("Open an email first (click into the email thread, not the Inbox list).", true);
      return;
    }

    safeSendMessage(
      {
        type: "SEND_MAIL_CASE",
        payload: {
          subject: info.subject,
          mail_body: info.mailBody || "",
          mail_date: info.mailDate,
          thread_id: info.threadId,
          mail_url: window.location.href || "",
          mail_message_count: info.messageCount || 1
        }
      },
      (resp) => {
        if (!resp?.ok) {
          showToast(
            `Workstation error: ${resp?.error || "Is app.py running on :5052?"}`,
            true
          );
          return;
        }
        const folder = resp.data?.attachment_folder || "case";
        const triggered = triggerGmailAttachmentDownloads(info);
        setTimeout(() => syncAskMissingVisibility(true), 800);
        showToast(
          triggered > 0
            ? `Sent subject! Downloading attachments into Downloads/insurance_cases/${folder}/`
            : `Sent subject to Extractor! Folder ready: insurance_cases/${folder}/`
        );
      }
    );
  }

  function findReplyButton(preferAll = true) {
    const scope = document.querySelector('div[role="main"]') || document;
    const isVis = (el) => Boolean(el && el.offsetParent !== null);
    if (preferAll) {
      const allSels = [
        'span[role="link"][data-tooltip*="Reply all" i]',
        'div[role="button"][aria-label*="Reply all" i]',
        'button[aria-label*="Reply all" i]',
        '[data-tooltip*="Reply to all" i]',
        '[aria-label*="Reply to all" i]'
      ];
      for (const sel of allSels) {
        const hit = Array.from(scope.querySelectorAll(sel)).find(isVis);
        if (hit) return { el: hit, isAll: true };
      }
      const txtHit = Array.from(scope.querySelectorAll('span[role="link"], button, div[role="button"]')).find((el) => {
        if (!isVis(el)) return false;
        const t = (el.innerText || el.textContent || "").trim().toLowerCase();
        return t === "reply all" || t === "reply to all";
      });
      if (txtHit) return { el: txtHit, isAll: true };
    }
    const singleSels = [
      'span[role="link"][data-tooltip="Reply" i]',
      'span[role="link"][data-tooltip*="Reply" i]',
      'div[aria-label="Reply"][role="button"]',
      'button[aria-label="Reply"]'
    ];
    for (const sel of singleSels) {
      const hit = Array.from(scope.querySelectorAll(sel)).find(isVis);
      if (hit) return { el: hit, isAll: false };
    }
    return null;
  }

  function findComposeSendButton(box) {
    const scope =
      box.closest("div.M9, div.AD, div.nH.Hd, table.iN, form")?.parentElement ||
      box.closest("div[role='dialog'], div.nH") ||
      document;
    const isVis = (el) => Boolean(el && el.offsetParent !== null);
    const cands = Array.from(
      scope.querySelectorAll('div[role="button"].aoO, div[role="button"][data-tooltip^="Send" i], div[role="button"][aria-label^="Send" i], button[aria-label^="Send" i]')
    ).filter(isVis);
    return (
      cands.find((el) => {
        const lbl = (el.getAttribute("aria-label") || el.getAttribute("data-tooltip") || el.innerText || "").trim().toLowerCase();
        return lbl === "send" || lbl.startsWith("send ") || lbl.includes("send ‪");
      }) || cands[cands.length - 1] || null
    );
  }

  function getRealComposeText(box) {
    if (!box) return "";
    const ghostPatterns = [
      /press\s*\/\s*for\s*help\s*me\s*write/gi,
      /help\s*me\s*write/gi,
    ];
    const clone = box.cloneNode(true);
    clone.querySelectorAll('[data-placeholder], [aria-hidden="true"], [role="presentation"], .bAu').forEach((el) => el.remove());
    let txt = (clone.innerText || clone.textContent || "").replace(/\u200b/g, "").trim();
    for (const pat of ghostPatterns) {
      txt = txt.replace(pat, "").trim();
    }
    return txt;
  }

  function openReplyAndPaste(textToPaste, okLabel, { autoSend = false, onSent = null } = {}) {
    try {
      navigator.clipboard.writeText(textToPaste);
    } catch {}

    const insertIntoBody = () => {
      const bodies = Array.from(
        document.querySelectorAll('div[aria-label="Message Body"][contenteditable="true"], div.Am.Al.editable[contenteditable="true"]')
      ).filter((el) => el.offsetParent !== null);
      const box = bodies[bodies.length - 1];
      if (!box) return null;
      box.focus();
      const existing = getRealComposeText(box);
      if (!existing) {
        let inserted = false;
        try {
          const sel = window.getSelection();
          if (sel) {
            const range = document.createRange();
            range.selectNodeContents(box);
            sel.removeAllRanges();
            sel.addRange(range);
            inserted = document.execCommand("insertText", false, textToPaste);
          }
        } catch {}
        if (!inserted) {
          box.innerText = textToPaste;
        }
      } else if (!existing.includes(textToPaste)) {
        box.innerText = `${textToPaste}\n${existing}`;
      }
      box.dispatchEvent(new Event("input", { bubbles: true }));
      return box;
    };

    const maybeAutoSend = (box, openedVia) => {
      if (!autoSend) {
        const prefix = openedVia ? `${openedVia} opened & pasted` : "Inserted";
        showToast(`${prefix} "${okLabel}" — review & click Send (Hold mode)!`);
        return;
      }
      setTimeout(() => {
        const sendBtn = findComposeSendButton(box);
        if (sendBtn) {
          sendBtn.click();
          showToast(`⚡ Sent "${okLabel}" automatically!`);
          if (typeof onSent === "function") onSent(true);
        } else {
          showToast(`Pasted "${okLabel}" — Send button not found, click Send manually.`, true);
          if (typeof onSent === "function") onSent(false);
        }
      }, 280);
    };

    const existingBox = insertIntoBody();
    if (existingBox) {
      maybeAutoSend(existingBox, "");
      return;
    }

    const btnHit = findReplyButton(true);
    if (btnHit?.el) {
      btnHit.el.click();
      let tries = 0;
      const poll = setInterval(() => {
        tries++;
        const box = insertIntoBody();
        if (box) {
          clearInterval(poll);
          maybeAutoSend(box, btnHit.isAll ? "Reply All" : "Reply");
        } else if (tries >= 18) {
          clearInterval(poll);
          showToast(`Copied "${okLabel}" to clipboard — paste in Reply box!`);
        }
      }, 150);
    } else {
      showToast(`Copied "${okLabel}" to clipboard — click Reply All & paste!`);
    }
  }

  function handleInsertUniqueIdReply(mode = "auto") {
    const info = getOpenEmailInfo();
    if (!info) {
      showToast("Open an email thread first.", true);
      return;
    }

    if (!chrome?.runtime?.id) {
      showToast("Extension was reloaded — press Ctrl+R to refresh Gmail once.", true);
      return;
    }
    chrome.storage.local.get({ autoSendUidReply: false, autoSendMissingReply: false }, (cfg) => {
      safeSendMessage(
        { type: "GET_THREAD_UNIQUE_ID", thread_id: info.threadId, subject: info.subject },
        (resp) => {
          if (!resp?.ok || !resp.data) {
            showToast("This email was not found in Extractor yet. Send it first before replying.", true);
            return;
          }
          const rawUid = String(resp.data.reply_text || resp.data.unique_id || "").trim();
          const replyText = rawUid.replace(/^[\s\-]+/, "").trim();
          const missingQuery = String(resp.data.missing_query || "").trim();

          if (mode === "query") {
            if (!missingQuery) {
              showToast("✅ Discount & Add-on details already present for this mail.");
              return;
            }
            const clearMissing = () => {
              if (resp.data?.file_id) {
                safeSendMessage({ type: "CLEAR_MISSING_QUERY", file_id: resp.data.file_id }, () => {});
              }
              document.querySelectorAll(".ins-ext-ask-btn").forEach((b) => {
                b.style.display = "none";
              });
            };
            openReplyAndPaste(missingQuery, missingQuery, {
              autoSend: Boolean(cfg?.autoSendMissingReply),
              onSent: () => clearMissing()
            });
            if (!cfg?.autoSendMissingReply) clearMissing();
            return;
          }

          if (!replyText) {
            if (missingQuery) {
              openReplyAndPaste(missingQuery, missingQuery, { autoSend: Boolean(cfg?.autoSendMissingReply) });
              return;
            }
            const who = resp.data.client_name ? ` for ${resp.data.client_name}` : "";
            showToast(`No Unique ID captured yet${who}. Capture it from mineinsu.com first.`, true);
            return;
          }

          const autoUid = Boolean(cfg?.autoSendUidReply);
          const allFileIds = Array.isArray(resp.data?.file_ids) && resp.data.file_ids.length
            ? resp.data.file_ids
            : (resp.data?.file_id ? [resp.data.file_id] : []);
          const markAllReplied = () => {
            allFileIds.forEach((fid) => {
              if (fid) markUidReplied(fid, resp.data?.unique_id || replyText);
            });
          };
          openReplyAndPaste(replyText, replyText, {
            autoSend: autoUid,
            onSent: (ok) => {
              if (ok) markAllReplied();
            }
          });
          if (!autoUid) {
            markAllReplied();
          }
        }
      );
    });
  }

  function makeButtonsGroup() {
    const wrap = document.createElement("span");
    wrap.className = "ins-ext-bar";

    const btnSend = document.createElement("button");
    btnSend.type = "button";
    btnSend.className = "ins-ext-btn";
    btnSend.textContent = "⚡ Send + Download Folder";
    btnSend.title = "Parse mail subject + body to localhost:5052 and save attachments into a named folder";
    btnSend.onclick = (e) => {
      e.stopPropagation();
      handleSendToExtractor();
    };

    const btnReply = document.createElement("button");
    btnReply.type = "button";
    btnReply.className = "ins-ext-btn green";
    btnReply.textContent = "↩️ Insert Unique ID";
    btnReply.title = "Reply All with pure Unique ID (or combined missing Discount/Add-on query if ID not yet captured)";
    btnReply.onclick = (e) => {
      e.stopPropagation();
      handleInsertUniqueIdReply("auto");
    };

    const btnAsk = document.createElement("button");
    btnAsk.type = "button";
    btnAsk.className = "ins-ext-btn gray ins-ext-ask-btn";
    btnAsk.textContent = "❓ Ask Missing";
    btnAsk.style.display = "none"; // Shown ONLY when Discount or With/Without Add-on is actually missing!
    btnAsk.title = "Reply All asking missing Discount % / Add-on in ONE combined message (for 4W Package/OD)";
    btnAsk.onclick = (e) => {
      e.stopPropagation();
      handleInsertUniqueIdReply("query");
    };

    const btnOpen = document.createElement("button");
    btnOpen.type = "button";
    btnOpen.className = "ins-ext-btn gray";
    btnOpen.textContent = "🛡️ Extractor";
    btnOpen.title = "Open local Extractor Workstation";
    btnOpen.onclick = (e) => {
      e.stopPropagation();
      safeSendMessage({ type: "OPEN_WORKSTATION" });
    };

    const btnBatch = document.createElement("button");
    btnBatch.type = "button";
    btnBatch.className = "ins-ext-btn ins-ext-batch-uid-btn";
    btnBatch.style.cssText = "background:linear-gradient(135deg,#059669,#10b981); display:inline-flex;";
    btnBatch.textContent = "📤 Batch IDs (0)";
    btnBatch.title = "Automatically open every completed email in this session and Reply All with its Unique ID";
    btnBatch.onclick = (e) => {
      e.stopPropagation();
      startBatchSendUniqueIds();
    };

    wrap.appendChild(btnSend);
    wrap.appendChild(btnReply);
    wrap.appendChild(btnAsk);
    wrap.appendChild(btnBatch);
    wrap.appendChild(btnOpen);
    return wrap;
  }

  let gmailBatchRunning = false;
  let lastBatchPollTs = 0;
  function normSubj(s) {
    return String(s || "").replace(/\s+/g, " ").trim().toLowerCase().slice(0, 60);
  }

  function extractThreadHashFromUrl(u) {
    const idx = String(u || "").indexOf("#");
    if (idx === -1) return "";
    return String(u).slice(idx);
  }

  async function markUidReplied(fileId, uid) {
    if (!fileId || !uid) return;
    try {
      const st = await chrome.storage.local.get({ repliedUidKeys: {} });
      const map = st.repliedUidKeys || {};
      map[`${fileId}::${uid}`] = Date.now();
      await chrome.storage.local.set({ repliedUidKeys: map });
      syncBatchSendButtonVisibility(true);
    } catch {}
  }

  function isUidAlreadyInOpenThread(uid) {
    const cleanUid = String(uid || "").trim();
    if (!cleanUid) return false;
    const esc = cleanUid.replace(/[.*+?^${}()|[\]\\]/g, "\\$&");
    const uidRe = new RegExp(`(?:^|\\D|\\b)${esc}(?:\\D|\\b|$)`);
    const mainScope = document.querySelector('div[role="main"]') || document;
    const bodies = Array.from(mainScope.querySelectorAll("div.a3s.aiL, div.ii.gt div.a3s, div[role='textbox'][g_editable='true']"));
    for (const el of bodies) {
      const clone = el.cloneNode(true);
      clone.querySelectorAll(".gmail_quote, blockquote").forEach((q) => q.remove());
      const txt = (clone.innerText || clone.textContent || "").trim();
      if (txt && uidRe.test(txt)) return true;
    }
    return false;
  }

  async function getPendingBatchReplyItems() {
    const sessResp = await new Promise((r) => safeSendMessage({ type: "GET_SESSION_CASES" }, r));
    if (!sessResp?.ok || !sessResp.data?.files) return [];
    const st = await chrome.storage.local.get({ repliedUidKeys: {} }).catch(() => ({ repliedUidKeys: {} }));
    const replied = st.repliedUidKeys || {};
    return sessResp.data.files.filter((rec) => {
      const uid = String(rec.unique_id || "").trim();
      if (!uid) return false;
      const key = `${rec.file_id}::${uid}`;
      return !replied[key] && (rec.mail_url || rec.mail_thread_id || rec.mail_subject);
    });
  }

  let lastPendingBatchCount = 0;
  async function syncBatchSendButtonVisibility(force = false) {
    if (!force && (document.hidden || Date.now() - lastBatchPollTs < 10000)) return;
    lastBatchPollTs = Date.now();
    try {
      const pending = await getPendingBatchReplyItems();
      const changed = pending.length !== lastPendingBatchCount;
      lastPendingBatchCount = pending.length;
      if (changed || force) {
        document.querySelectorAll(".ins-ext-batch-uid-btn").forEach((btn) => {
          btn.style.display = "inline-flex";
          btn.textContent = gmailBatchRunning ? "⏳ Sending IDs..." : `📤 Batch IDs (${pending.length})`;
          btn.style.opacity = pending.length > 0 ? "1" : "0.65";
        });
        renderInboxBatchBar();
      }
    } catch {}
  }

  function isMatchingThreadOpen(item) {
    const info = getOpenEmailInfo();
    if (!info) return false;
    const targetSubj = normSubj(item.mail_subject);
    if (item.mail_thread_id && info.threadId === item.mail_thread_id) return true;
    if (targetSubj && normSubj(info.subject) === targetSubj) return true;
    const h = extractThreadHashFromUrl(item.mail_url);
    const tok = h.split("/").filter(Boolean).pop() || "";
    if (tok.length >= 8 && window.location.hash.includes(tok)) return true;
    return false;
  }

  function navigateToEmailItem(item) {
    // 1. Try saved Gmail SPA hash first (#inbox/FMfcgz...)
    const savedHash = extractThreadHashFromUrl(item.mail_url);
    if (savedHash && savedHash.includes("/") && savedHash.split("/").pop().length >= 8) {
      window.location.hash = savedHash;
      return true;
    }
    // 2. Fallback: find thread row in visible Inbox/Sent table by threadId or subject
    const rows = Array.from(document.querySelectorAll("tr.zA")).filter((r) => r.getClientRects().length > 0);
    const tid = item.mail_thread_id || "";
    const targetSubj = normSubj(item.mail_subject);
    const hitRow =
      rows.find((r) => tid && (r.innerHTML.includes(tid) || r.getAttribute("data-legacy-thread-id") === tid)) ||
      rows.find((r) => targetSubj && normSubj(r.innerText).includes(targetSubj.slice(0, 28)));
    if (hitRow) {
      hitRow.scrollIntoView({ block: "center" });
      const clickEl = hitRow.querySelector("span.bog, span.bqe, td.xY.a4W") || hitRow;
      clickEl.click();
      return true;
    }
    return false;
  }

  async function startBatchSendUniqueIds() {
    if (gmailBatchRunning) return;
    const pending = await getPendingBatchReplyItems();
    if (pending.length === 0) {
      showToast("No pending Unique IDs left to reply! Capture IDs on mineinsu.com first.");
      return;
    }

    gmailBatchRunning = true;
    syncBatchSendButtonVisibility(true);
    let sent = 0;
    let skipped = 0;

    try {
      showToast(`📤 Starting Batch Unique ID replies for ${pending.length} email(s)...`);
      const st = await chrome.storage.local.get({ repliedUidKeys: {} }).catch(() => ({ repliedUidKeys: {} }));
      const repliedMap = st.repliedUidKeys || {};

      // Group pending records that share the same Gmail thread (e.g. N-ENTRY Travel)
      const groups = [];
      const groupMap = new Map();
      for (const item of pending) {
        const uid = String(item.unique_id || "").trim();
        if (!uid) continue;
        const tid = String(item.mail_thread_id || "").trim();
        const subjKey = normSubj(item.mail_subject || "");
        const gKey = tid ? `tid:${tid}` : (subjKey ? `subj:${subjKey}` : `fid:${item.file_id}`);
        if (!groupMap.has(gKey)) {
          const g = { key: gKey, lead: item, items: [] };
          groupMap.set(gKey, g);
          groups.push(g);
        }
        groupMap.get(gKey).items.push(item);
      }

      for (const group of groups) {
        const item = group.lead;
        const allUids = group.items.map((it) => String(it.unique_id || "").trim()).filter(Boolean);

        if (!isMatchingThreadOpen(item)) {
          let navOk = navigateToEmailItem(item);
          if (!navOk) {
            clickGmailBackToList("#inbox");
            for (let w = 0; w < 18; w++) {
              await new Promise((r) => setTimeout(r, 200));
              if (!getOpenEmailInfo() && document.querySelectorAll("tr.zA").length > 0) break;
            }
            await new Promise((r) => setTimeout(r, 250));
            navOk = navigateToEmailItem(item);
          }
          if (!navOk) {
            skipped += group.items.length;
            continue;
          }
          for (let i = 0; i < 22; i++) {
            await new Promise((r) => setTimeout(r, 250));
            if (isMatchingThreadOpen(item)) break;
          }
        }

        if (!isMatchingThreadOpen(item)) {
          skipped += group.items.length;
          continue;
        }

        await new Promise((r) => setTimeout(r, 350));
        if (allUids.length > 0 && allUids.every((u) => isUidAlreadyInOpenThread(u))) {
          for (const it of group.items) {
            repliedMap[`${it.file_id}::${String(it.unique_id || "").trim()}`] = Date.now();
          }
          await chrome.storage.local.set({ repliedUidKeys: repliedMap }).catch(() => {});
          skipped += group.items.length;
          continue;
        }

        let replyBody = "";
        let okLabel = "";
        if (group.items.length > 1) {
          const lines = [];
          const extras = [];
          for (const it of group.items) {
            const cname = String(it.client_name || "").trim() || `#${it.case_seq || ""}`;
            lines.push(`${cname} = ${String(it.unique_id || "").trim()}`);
            if (it.accept_co_diff) {
              const actualCo = String(it.comm_pre || (it.fields && it.fields.comm_pre) || "").trim();
              if (actualCo) {
                const coLine = `CO = ${actualCo}` + (cname ? ` (${cname})` : "");
                if (!extras.includes(coLine)) extras.push(coLine);
              }
            }
            const extraMsg = String(it.uid_extra_msg || "").trim();
            if (extraMsg && !extras.includes(extraMsg)) {
              extras.push(extraMsg);
            }
          }
          replyBody = lines.concat(extras).join("\n");
          okLabel = `${group.items.length} IDs (${allUids.join(", ")})`;
        } else {
          const uid = allUids[0];
          const extraMsg = String(item.uid_extra_msg || "").trim();
          replyBody = String(item.reply_text || uid).trim();
          if (item.accept_co_diff && !/\bCO\s*=/i.test(replyBody)) {
            const actualCo = String(item.comm_pre || (item.fields && item.fields.comm_pre) || "").trim();
            if (actualCo) replyBody = `${replyBody}\nCO = ${actualCo}`;
          }
          if (extraMsg && !replyBody.includes(extraMsg)) {
            replyBody = `${replyBody}\n${extraMsg}`;
          }
          okLabel = `#${item.case_seq || ""} ID ${uid}`;
        }

        const wasSent = await new Promise((resolve) => {
          let settled = false;
          const timer = setTimeout(() => {
            if (!settled) {
              settled = true;
              resolve(false);
            }
          }, 4500);
          openReplyAndPaste(replyBody, okLabel, {
            autoSend: true,
            onSent: (ok) => {
              if (!settled) {
                settled = true;
                clearTimeout(timer);
                resolve(Boolean(ok));
              }
            }
          });
        });

        if (wasSent) {
          sent += group.items.length;
          for (const it of group.items) {
            repliedMap[`${it.file_id}::${String(it.unique_id || "").trim()}`] = Date.now();
          }
          await chrome.storage.local.set({ repliedUidKeys: repliedMap }).catch(() => {});
          await new Promise((r) => setTimeout(r, 1500));
        } else {
          skipped += group.items.length;
        }
      }

      showToast(`✅ Batch Gmail finished: Sent ${sent} Unique ID(s)` + (skipped ? `, Skipped ${skipped}` : "!"), skipped > 0 && sent === 0);
    } finally {
      gmailBatchRunning = false;
      syncBatchSendButtonVisibility(true);
    }
  }

  // ── BATCH INBOX UNREAD / CHECKED EMAILS AUTO-DOWNLOAD & SEND ────────────
  let inboxIngestBatchRunning = false;
  let inboxIngestBatchStop = false;
  let inboxIngestBatchNote = "";
  let pendingIngestResolver = null;

  function waitForNextIngest(timeoutMs = 24000) {
    return new Promise((resolve) => {
      const timer = setTimeout(() => {
        if (pendingIngestResolver) {
          pendingIngestResolver = null;
          resolve({ ok: false, error: `Download/Extract timeout (${Math.round(timeoutMs / 1000)}s)` });
        }
      }, timeoutMs);
      pendingIngestResolver = (res) => {
        clearTimeout(timer);
        pendingIngestResolver = null;
        resolve(res);
      };
    });
  }

  function getVisibleGmailRows() {
    // Fast CSS query without layout-thrashing offsetParent checks on 100+ rows
    const std = document.querySelectorAll("div[role='main'] tr.zA");
    if (std.length > 0) return Array.from(std);
    return Array.from(document.querySelectorAll('div[role="main"] tr[role="row"], div[role="main"] div[role="row"]'))
      .filter((r) => Boolean(r.querySelector('[role="checkbox"]')));
  }

  function getFastRowCounts() {
    const main = document.querySelector('div[role="main"]');
    if (!main) return { total: 0, checked: 0, unread: 0 };
    const total = main.querySelectorAll("tr.zA").length;
    if (total === 0) return { total: 0, checked: 0, unread: 0 };
    const checked =
      main.querySelectorAll('tr.zA.x7, tr.zA[aria-selected="true"]').length ||
      main.querySelectorAll('tr.zA [role="checkbox"][aria-checked="true"]').length;
    const unread = main.querySelectorAll("tr.zA.zE").length;
    return { total, checked, unread };
  }

  function getRowSelectionStats() {
    const rows = getVisibleGmailRows();
    const checked = [];
    const unread = [];
    rows.forEach((tr) => {
      const cb = tr.querySelector('[role="checkbox"]');
      const chkInp = tr.querySelector('input[type="checkbox"]');
      const isChecked =
        tr.classList.contains("x7") ||
        tr.getAttribute("aria-selected") === "true" ||
        (cb && cb.getAttribute("aria-checked") === "true") ||
        (chkInp && chkInp.checked);
      const isUnread = tr.classList.contains("zE") || Boolean(tr.querySelector("span.zF"));
      if (isChecked) checked.push(tr);
      if (isUnread) unread.push(tr);
    });
    return { rows, checked, unread };
  }

  function snapshotGmailRow(tr, idx) {
    const subjEl = tr.querySelector("span.bog, span.bqe, .y6 span");
    const subj = (subjEl?.innerText || subjEl?.textContent || tr.innerText || "").split("\n")[0].trim();
    const tidEl = tr.matches("[data-legacy-thread-id], [data-thread-id]")
      ? tr
      : tr.querySelector("[data-legacy-thread-id], [data-thread-id]");
    const tid = tidEl?.getAttribute("data-legacy-thread-id") || tidEl?.getAttribute("data-thread-id") || "";
    return { idx, subj, tid, normS: normSubj(subj) };
  }

  function findMatchingInboxRow(snap) {
    const rows = getVisibleGmailRows();
    if (snap.tid) {
      const byTid = rows.find((r) => r.innerHTML.includes(snap.tid) || r.getAttribute("data-legacy-thread-id") === snap.tid);
      if (byTid) return byTid;
    }
    if (snap.normS) {
      const prefix = snap.normS.slice(0, 32);
      const bySubj = rows.find((r) => {
        const s = normSubj(r.querySelector("span.bog, span.bqe, .y6 span")?.textContent || r.innerText);
        return s === snap.normS || (prefix.length >= 10 && s.includes(prefix));
      });
      if (bySubj) return bySubj;
    }
    return rows[snap.idx] || null;
  }

  function clickGmailBackToList(fallbackHash = "#inbox") {
    const backBtn = Array.from(
      document.querySelectorAll('div[aria-label^="Back to "], button[aria-label^="Back to "], [data-tooltip^="Back to "], div[act="19"]')
    ).find((el) => el.offsetParent !== null);
    if (backBtn) {
      backBtn.dispatchEvent(new MouseEvent("mousedown", { bubbles: true, cancelable: true }));
      backBtn.dispatchEvent(new MouseEvent("mouseup", { bubbles: true, cancelable: true }));
      backBtn.click();
      return true;
    }
    if (window.location.hash.includes("/")) {
      window.location.hash = window.location.hash.split("/")[0] || fallbackHash;
      return true;
    }
    if (fallbackHash && window.location.hash !== fallbackHash) {
      window.location.hash = fallbackHash;
      return true;
    }
    return false;
  }

  let lastInboxBarKey = "";
  function renderInboxBatchBar() {
    const existing = document.getElementById("ins-gmail-inbox-batch-bar");
    const counts = getFastRowCounts();
    const hasList = counts.total > 0;
    const isThreadOpen = Boolean(getOpenSubjectFast());
    const isThreadOnly = isThreadOpen && !hasList;
    const shouldShow = inboxIngestBatchRunning || (!isThreadOnly && hasList);

    if (!shouldShow) {
      lastInboxBarKey = "";
      if (existing) existing.remove();
      return;
    }

    const stateKey = `${hasList}|${isThreadOpen}|${counts.checked}|${counts.unread}|${lastPendingBatchCount}|${inboxIngestBatchRunning}|${inboxIngestBatchNote}|${gmailBatchRunning}`;
    if (existing && stateKey === lastInboxBarKey) {
      return; // ZERO DOM work when nothing changed!
    }
    lastInboxBarKey = stateKey;

    let bar = existing;
    if (!bar) {
      bar = document.createElement("div");
      bar.id = "ins-gmail-inbox-batch-bar";
      bar.style.cssText =
        "position:fixed;bottom:18px;left:50%;transform:translateX(-50%);z-index:999999;" +
        "background:#0f172a;padding:7px 12px;border-radius:10px;border:1px solid #334155;" +
        "box-shadow:0 8px 24px rgba(0,0,0,0.45);display:flex;align-items:center;gap:8px;color:#e2e8f0;font-size:12px;";
      document.body.appendChild(bar);
    }
    const targetBottom = isThreadOpen ? "64px" : "18px";
    if (bar.style.bottom !== targetBottom) bar.style.bottom = targetBottom;

    bar.innerHTML = "";
    if (inboxIngestBatchRunning) {
      const lbl = document.createElement("span");
      lbl.textContent = inboxIngestBatchNote || "⏳ Processing selected mails one by one...";
      lbl.style.fontWeight = "700";
      const stopBtn = document.createElement("button");
      stopBtn.type = "button";
      stopBtn.className = "ins-ext-btn gray";
      stopBtn.textContent = "⏹ Stop";
      stopBtn.onclick = () => {
        inboxIngestBatchStop = true;
        inboxIngestBatchNote = "⏹ Stopping after current mail...";
        renderInboxBatchBar();
      };
      bar.appendChild(lbl);
      bar.appendChild(stopBtn);
      return;
    }

    const btnChecked = document.createElement("button");
    btnChecked.type = "button";
    btnChecked.className = "ins-ext-btn";
    btnChecked.textContent = `⚡ Send Checked (${counts.checked})`;
    btnChecked.style.opacity = counts.checked > 0 ? "1" : "0.6";
    btnChecked.title = "Tick checkboxes next to Gmail rows, then click to open, download & extract each one";
    btnChecked.onclick = () => {
      const stats = getRowSelectionStats();
      if (stats.checked.length === 0) {
        showToast("Tick 1 or more checkboxes in Gmail Inbox first!", true);
        return;
      }
      startInboxBatchProcess("checked");
    };
    bar.appendChild(btnChecked);

    const btnUnread = document.createElement("button");
    btnUnread.type = "button";
    btnUnread.className = "ins-ext-btn";
    btnUnread.style.background = counts.checked > 0 ? "#1e293b" : "";
    btnUnread.style.opacity = counts.unread > 0 ? "1" : "0.6";
    btnUnread.textContent = `📬 All Unread (${counts.unread})`;
    btnUnread.title = "Open every visible Unread email one by one, download attachments & extract into Workstation";
    btnUnread.onclick = () => {
      const stats = getRowSelectionStats();
      if (stats.unread.length === 0) {
        showToast("No unread emails visible on this Gmail page.", true);
        return;
      }
      startInboxBatchProcess("unread");
    };
    bar.appendChild(btnUnread);

    const btnBatchIds = document.createElement("button");
    btnBatchIds.type = "button";
    btnBatchIds.className = "ins-ext-btn ins-ext-batch-uid-btn";
    btnBatchIds.style.cssText = `background:linear-gradient(135deg,#059669,#10b981); opacity:${lastPendingBatchCount > 0 ? "1" : "0.65"};`;
    btnBatchIds.textContent = gmailBatchRunning ? "⏳ Sending IDs..." : `📤 Batch IDs (${lastPendingBatchCount})`;
    btnBatchIds.title = "Reply All with captured Unique IDs for all completed policies in this session";
    btnBatchIds.onclick = startBatchSendUniqueIds;
    bar.appendChild(btnBatchIds);

    const btnAudit = document.createElement("button");
    btnAudit.type = "button";
    btnAudit.className = "ins-ext-btn";
    btnAudit.style.cssText = "background:linear-gradient(135deg,#4f46e5,#7c3aed);";
    btnAudit.textContent = "🔍 Audit IDs";
    btnAudit.title = "Check custom date range emails for missing Unique ID replies (100% read-only)";
    btnAudit.onclick = () => window.__insGmailAudit?.openModal?.();
    bar.appendChild(btnAudit);
  }

  function clickGmailMarkAsUnread() {
    const unreadBtn = Array.from(
      document.querySelectorAll(
        '[aria-label*="Mark as unread" i], [data-tooltip*="Mark as unread" i], div[act="2"]'
      )
    ).find((el) => el.getClientRects().length > 0);
    if (unreadBtn) {
      unreadBtn.dispatchEvent(new MouseEvent("mousedown", { bubbles: true, cancelable: true }));
      unreadBtn.dispatchEvent(new MouseEvent("mouseup", { bubbles: true, cancelable: true }));
      unreadBtn.click();
      return true;
    }
    // Fallback: Gmail Shift+U keyboard shortcut
    document.dispatchEvent(
      new KeyboardEvent("keydown", { key: "U", code: "KeyU", keyCode: 85, which: 85, shiftKey: true, bubbles: true })
    );
    return false;
  }

  async function getAlreadyDownloadedKeys() {
    const keys = new Set();
    try {
      const sessResp = await new Promise((r) => safeSendMessage({ type: "GET_SESSION_CASES" }, r));
      if (sessResp?.ok && Array.isArray(sessResp.data?.files)) {
        sessResp.data.files.forEach((rec) => {
          if (rec.mail_thread_id) keys.add(`tid:${rec.mail_thread_id}`);
          if (rec.mail_subject) keys.add(`subj:${normSubj(rec.mail_subject).slice(0, 40)}`);
        });
      }
    } catch {}
    return keys;
  }

  async function markBatchDownloadedKey(threadId, subject) {
    try {
      const st = await chrome.storage.local.get({ downloadedBatchKeys: {} });
      const map = st.downloadedBatchKeys || {};
      if (threadId) map[`tid:${threadId}`] = Date.now();
      if (subject) map[`subj:${normSubj(subject).slice(0, 40)}`] = Date.now();
      await chrome.storage.local.set({ downloadedBatchKeys: map });
    } catch {}
  }

  async function startInboxBatchProcess(mode = "unread") {
    if (inboxIngestBatchRunning) return;
    const { rows: allRows, checked, unread } = getRowSelectionStats();
    const visibleChecked = checked.filter((tr) => tr.offsetParent !== null);
    const visibleUnread = unread.filter((tr) => tr.offsetParent !== null);
    let chosenRows = mode === "checked" ? [...visibleChecked].reverse() : [...visibleUnread].reverse();
    if (!chosenRows || chosenRows.length === 0) {
      showToast(`No ${mode} emails visible to process.`, true);
      return;
    }

    const listHash = window.location.hash || "#inbox";
    let snapshots = chosenRows.map((tr) => {
      const origIdx = allRows.indexOf(tr);
      return snapshotGmailRow(tr, origIdx >= 0 ? origIdx : 0);
    });

    if (mode === "unread") {
      const seenKeys = await getAlreadyDownloadedKeys();
      const filtered = snapshots.filter((s) => {
        if (s.tid && seenKeys.has(`tid:${s.tid}`)) return false;
        if (s.normS && seenKeys.has(`subj:${s.normS.slice(0, 40)}`)) return false;
        return true;
      });
      if (filtered.length === 0) {
        showToast("All visible unread emails are already downloaded.", true);
        return;
      }
      snapshots = filtered;
    }

    inboxIngestBatchRunning = true;
    inboxIngestBatchStop = false;
    let done = 0;
    let skipped = 0;

    try {
      for (let i = 0; i < snapshots.length; i++) {
        if (inboxIngestBatchStop) break;
        const snap = snapshots[i];
        inboxIngestBatchNote = `📬 Mail ${i + 1}/${snapshots.length}: ${snap.subj.slice(0, 34)}...`;
        renderInboxBatchBar();

        // Ensure we are back on the Inbox/list view
        if (getOpenEmailInfo() || window.location.hash !== listHash) {
          clickGmailBackToList(listHash);
          for (let w = 0; w < 20; w++) {
            await new Promise((r) => setTimeout(r, 200));
            const visRows = getVisibleGmailRows().filter((r) => r.offsetParent !== null);
            if (!getOpenEmailInfo() && visRows.length > 0) break;
            if (w === 6 && window.location.hash !== listHash) {
              window.location.hash = listHash;
            }
          }
          await new Promise((r) => setTimeout(r, 300));
        }

        const targetRow = findMatchingInboxRow(snap);
        if (!targetRow || targetRow.offsetParent === null) {
          skipped++;
          continue;
        }
        targetRow.scrollIntoView({ block: "center" });
        const clickTarget = targetRow.querySelector("span.bog, span.bqe, td.xY.a4W") || targetRow;
        clickTarget.click();

        // Wait for matching thread to open & attachments to render
        let openInfo = null;
        for (let w = 0; w < 24; w++) {
          await new Promise((r) => setTimeout(r, 250));
          const cur = getOpenEmailInfo();
          if (cur && (!snap.normS || normSubj(cur.subject).includes(snap.normS.slice(0, 20)))) {
            openInfo = cur;
            break;
          }
        }
        if (!openInfo) openInfo = getOpenEmailInfo();
        if (!openInfo) {
          skipped++;
          continue;
        }

        await new Promise((r) => setTimeout(r, 500));

        // Trigger SEND_MAIL_CASE and download attachments cleanly, then wait for INGEST_COMPLETE
        const sendResp = await new Promise((resolve) => {
          safeSendMessage(
            {
              type: "SEND_MAIL_CASE",
              payload: {
                subject: openInfo.subject,
                mail_body: openInfo.mailBody || "",
                mail_date: openInfo.mailDate,
                thread_id: openInfo.threadId,
                mail_url: window.location.href || "",
                mail_message_count: openInfo.messageCount || 1
              }
            },
            resolve
          );
        });

        if (!sendResp?.ok) {
          skipped++;
          showToast(`Mail ${i + 1} error: ${sendResp?.error || "Server offline?"}`, true);
          continue;
        }

        inboxIngestBatchNote = `⏳ Waiting for attachment scan/download button #${i + 1}/${snapshots.length}...`;
        renderInboxBatchBar();
        const ingestPromise = waitForNextIngest(65000);
        const dlTriggered = await waitForAndTriggerGmailDownloads(openInfo, 12000);
        if (dlTriggered > 0) {
          inboxIngestBatchNote = `⏳ Downloading & extracting #${i + 1}/${snapshots.length}...`;
          renderInboxBatchBar();
          const ing = await ingestPromise;
          if (ing?.ok) {
            done++;
            clickGmailMarkAsUnread();
            await new Promise((r) => setTimeout(r, 600));
          } else {
            skipped++;
          }
        } else {
          // No attachment download button detected on this email
          if (pendingIngestResolver) {
            pendingIngestResolver({ ok: false, error: "No attachment button" });
          }
          skipped++;
        }
        await new Promise((r) => setTimeout(r, 450));
      }

      if (getOpenEmailInfo()) {
        clickGmailBackToList(listHash);
      } else if (window.location.hash !== listHash) {
        window.location.hash = listHash;
      }
      showToast(`✅ Batch Download finished: ${done} extracted` + (skipped ? `, ${skipped} skipped/no-attach` : "!"));
    } finally {
      inboxIngestBatchRunning = false;
      inboxIngestBatchStop = false;
      inboxIngestBatchNote = "";
      renderInboxBatchBar();
    }
  }

  let lastAskCheckKey = "";
  let lastAskCheckTs = 0;
  function syncAskMissingVisibility(force = false) {
    const info = getOpenSubjectFast();
    const askBtns = Array.from(document.querySelectorAll(".ins-ext-ask-btn"));
    if (!info || askBtns.length === 0) return;

    const key = `${info.threadId}::${info.subject}`;
    if (!force && key === lastAskCheckKey && Date.now() - lastAskCheckTs < 12000) return;
    lastAskCheckKey = key;
    lastAskCheckTs = Date.now();

    if (!chrome?.runtime?.id) return;
    safeSendMessage(
      { type: "GET_THREAD_UNIQUE_ID", thread_id: info.threadId, subject: info.subject },
      (resp) => {
        const missingQ = String(resp?.data?.missing_query || "").trim();
        askBtns.forEach((btn) => {
          btn.style.display = missingQ ? "inline-flex" : "none";
          if (missingQ) btn.title = missingQ;
        });
      }
    );
  }

  function injectButtons() {
    if (document.hidden) return;
    const info = getOpenSubjectFast();

    // Always ensure a subtle floating corner bar exists when inside an open email thread
    let floatBar = document.getElementById(FLOAT_ID);
    if (info) {
      if (!floatBar) {
        floatBar = document.createElement("div");
        floatBar.id = FLOAT_ID;
        floatBar.style.cssText =
          "position:fixed;bottom:18px;left:50%;transform:translateX(-50%);z-index:999999;" +
          "background:#0f172a;padding:7px 12px;border-radius:10px;border:1px solid #334155;" +
          "box-shadow:0 8px 24px rgba(0,0,0,0.4);display:flex;align-items:center;gap:8px;";
        floatBar.appendChild(makeButtonsGroup());
        document.body.appendChild(floatBar);
      }

      // Also attach inline next to subject heading if not already there
      if (!document.getElementById(BAR_ID) && info.subjEl.parentElement) {
        const inlineBar = makeButtonsGroup();
        inlineBar.id = BAR_ID;
        info.subjEl.parentElement.appendChild(inlineBar);
      }
      syncAskMissingVisibility(false);
    } else if (floatBar) {
      floatBar.remove();
    }
    syncBatchSendButtonVisibility(false);
    renderInboxBatchBar();
  }

  chrome.runtime.onMessage.addListener((msg) => {
    if (msg.type === "START_GMAIL_BATCH_REPLY") {
      startBatchSendUniqueIds();
      return;
    }
    if (msg.type === "INGEST_COMPLETE" && msg.data) {
      if (pendingIngestResolver) {
        pendingIngestResolver({ ok: true, data: msg.data });
      }
      const sel = msg.data.selected_pdf || "Policy PDF";
      const seqPrefix = msg.data.record?.case_seq ? `#${msg.data.record.case_seq} ` : "";
      const extraCount = (msg.data.other_documents || []).length;
      setTimeout(() => syncAskMissingVisibility(true), 250);
      showToast(
        `✅ ${seqPrefix}Extracted Policy PDF: ${sel}` +
          (extraCount > 0 ? ` (+${extraCount} other doc${extraCount > 1 ? "s" : ""} unpacked in folder)` : "")
      );
    } else if (msg.type === "INGEST_ERROR") {
      if (pendingIngestResolver) {
        pendingIngestResolver({ ok: false, error: msg.error });
      }
      showToast(`⚠️ Auto-extract after download failed: ${msg.error}`, true);
    }
  });

  let injectTimer = null;
  function scheduleInject(delayMs = 1200) {
    if (injectTimer) return;
    injectTimer = setTimeout(() => {
      injectTimer = null;
      injectButtons();
    }, delayMs);
  }

  const obs = new MutationObserver((mutations) => {
    if (document.hidden) return;
    // Ignore attribute-only & our own UI bar mutations so Gmail loads at full speed!
    const hasRelevantAdd = mutations.some((m) => {
      if (!m.addedNodes || m.addedNodes.length === 0) return false;
      const t = m.target;
      return !(t && t.closest && t.closest("#ins-gmail-inbox-batch-bar, #ins-extractor-gmail-float, #ins-extractor-gmail-bar, #ins-ext-toast, #ins-uid-audit-modal"));
    });
    if (hasRelevantAdd) scheduleInject(1200);
  });
  obs.observe(document.body, { childList: true, subtree: true });
  document.addEventListener("click", (e) => {
    if (e.target && e.target.closest && e.target.closest('[role="checkbox"], tr.zA')) {
      setTimeout(renderInboxBatchBar, 120);
    }
  }, true);
  window.addEventListener("hashchange", () => scheduleInject(450));
  setInterval(() => {
    if (!document.hidden) injectButtons();
  }, 15000);
  setTimeout(injectButtons, 1500);
})();
