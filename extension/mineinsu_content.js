(() => {
  const PANEL_ID = "ins-mineinsu-panel";
  let activeCase = null;
  let allCases = [];
  let activeSessionId = "";
  let selectedStepTab = ""; // "" means auto-follow detected page
  let autoSaveClient = false;
  let extSettings = {
    autoSaveClient: false,
    autoBatchAllClients: false,
    autoNextPage1: false,
    autoNextPage2: false,
    autoUploadPage3: false,
    autoSavePolicy: false,
    autoCaptureUidAfterSave: false,
    autoSendUidReply: false,
    autoSendMissingReply: false,
    amountGuardEnabled: true,
    amountGuardMaxDiff: 3,
    autoStartNextIfGroupCode: false
  };
  let page3UploadRunning = false;
  let lastAutoUploadedPage3Key = "";

  // Beta v4 Pro: Excel Benchmark Runner state
  let benchmarkRunning = false;
  let benchmarkStopRequested = false;
  let benchmarkMode = "phase1_4w_pkg";
  let benchmarkCompany = "";
  let benchmarkMinUid = "";
  let benchmarkMaxUid = "";
  let benchmarkProgress = {
    total: 0,
    cached: 0,
    done: 0,
    passed: 0,
    failed: 0,
    skipped: 0,
    currentUid: "",
    lastNote: "Ready on Policy List page (Batch 1 compares all company x sub-product formats)."
  };
  let pendingBenchmarkWait = null;

  // AI Audit Suite UI state (kept separate from Regression Benchmark Lab)
  const _nowDt = new Date();
  const _defaultAuditRunId = `${_nowDt.getFullYear()}-${String(_nowDt.getMonth() + 1).padStart(2, "0")}`;
  let labActiveTab = "AUDIT"; // "AUDIT" | "BENCHMARK"
  let auditRunId = _defaultAuditRunId;
  let auditRangeMode = "ALL"; // "ALL" | "RANGE"
  let auditMinUid = "";
  let auditMaxUid = "";
  let auditUidList = "";
  let auditBatchSize = 12;
  let auditBatchCount = 0;

  try {
    chrome.runtime.onMessage.addListener((msg) => {
      if (!msg || !pendingBenchmarkWait) return;
      if (
        (msg.type === "BENCHMARK_FILE_INGESTED" || msg.type === "AUDIT_FILE_INGESTED") &&
        String(msg.unique_id) === String(pendingBenchmarkWait.uid)
      ) {
        const resolveFn = pendingBenchmarkWait.resolve;
        pendingBenchmarkWait = null;
        resolveFn({ ok: true, data: msg.data });
      } else if (
        (msg.type === "BENCHMARK_FILE_ERROR" || msg.type === "AUDIT_FILE_ERROR") &&
        String(msg.unique_id) === String(pendingBenchmarkWait.uid)
      ) {
        const resolveFn = pendingBenchmarkWait.resolve;
        pendingBenchmarkWait = null;
        resolveFn({ ok: false, error: msg.error || "Ingest error" });
      }
    });
  } catch {}

  function syncSettingsFromObj(cfg) {
    if (!cfg) return;
    Object.keys(extSettings).forEach((k) => {
      if (cfg[k] !== undefined) {
        if (typeof extSettings[k] === "number") {
          const n = Number(cfg[k]);
          if (!Number.isNaN(n)) extSettings[k] = Math.max(0, n);
        } else {
          extSettings[k] = Boolean(cfg[k]);
        }
      }
    });
    autoSaveClient = Boolean(extSettings.autoSaveClient);
  }

  // Sync global amount_tolerance_rs from backend /api/settings so mineinsu.com uses the exact global tolerance
  try {
    chrome.runtime.sendMessage({ type: "GET_SETTINGS" }, (resp) => {
      const tol = resp?.data?.settings?.amount_tolerance_rs;
      if (tol !== undefined && tol !== null && !Number.isNaN(Number(tol))) {
        extSettings.amountGuardMaxDiff = Math.max(0, Number(tol));
      }
    });
  } catch {}

  const MONTH_NAMES = ["Jan", "Feb", "Mar", "Apr", "May", "Jun", "Jul", "Aug", "Sep", "Oct", "Nov", "Dec"];

  const KNOWN_BIKES = [
    "splendor", "passion", "glamour", "hf deluxe", "cd deluxe", "shine", "unicorn",
    "sp 125", "sp125", "livo", "hornet", "pulsar", "platina", "ct 100", "ct100",
    "avenger", "dominar", "apache", "raider", "radeon", "star city", "sport",
    "fz", "r15", "mt 15", "bullet", "classic", "meteor", "hunter", "himalayan",
    "duke", "xpulse", "gixxer", "cbz", "karizma", "dream"
  ];

  const INSURER_ALIASES = [
    { key: "bajaj", aliases: ["Bajaj Allianz General Insurance", "Bajaj Allianz", "Bajaj General Insurance", "Bajaj"] },
    { key: "godigit", aliases: ["Go Digit General Insurance", "Go Digit", "Digit"] },
    { key: "digit", aliases: ["Go Digit General Insurance", "Go Digit", "Digit"] },
    { key: "tata", aliases: ["Tata AIG General Insurance", "Tata AIG", "Tata"] },
    { key: "icici", aliases: ["ICICI Lombard General Insurance", "ICICI Lombard", "ICICI"] },
    { key: "zuno", aliases: ["Zuno General Insurance", "Zuno", "Edelweiss"] },
    { key: "sbi", aliases: ["SBI General Insurance", "SBI General", "SBI"] },
    { key: "hdfc", aliases: ["HDFC ERGO General Insurance", "HDFC ERGO", "HDFC"] },
    { key: "chola", aliases: ["Cholamandalam MS General Insurance", "Cholamandalam", "Chola MS"] },
    { key: "universalsompo", aliases: ["Universal Sompo General Insurance", "Universal Sompo"] },
    { key: "kotak", aliases: ["Zurich Kotak General Insurance", "Kotak Mahindra General Insurance", "Kotak"] },
    { key: "royalsundaram", aliases: ["Royal Sundaram General Insurance", "Royal Sundaram"] },
    { key: "liberty", aliases: ["Liberty General Insurance", "Liberty"] },
    { key: "oriental", aliases: ["The Oriental Insurance", "Oriental Insurance", "Oriental"] },
    { key: "newindia", aliases: ["The New India Assurance", "New India Assurance", "New India"] },
    { key: "unitedindia", aliases: ["United India Insurance", "United India"] },
    { key: "national", aliases: ["National Insurance", "National"] },
    { key: "reliance", aliases: ["Reliance General Insurance", "Reliance"] },
    { key: "future", aliases: ["Future Generali India Insurance", "Future Generali"] },
    { key: "iffco", aliases: ["IFFCO TOKIO General Insurance", "IFFCO TOKIO", "IFFCO"] },
    { key: "shriram", aliases: ["Shriram General Insurance", "Shriram"] },
    { key: "magma", aliases: ["Magma HDI General Insurance", "Magma HDI", "Magma"] },
    { key: "acko", aliases: ["Acko General Insurance", "Acko"] },
    { key: "navi", aliases: ["Navi General Insurance", "Navi"] }
  ];

  function escHtml(s) {
    return String(s || "")
      .replace(/&/g, "&amp;")
      .replace(/</g, "&lt;")
      .replace(/>/g, "&gt;")
      .replace(/"/g, "&quot;");
  }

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
        showToast("Extension was reloaded — press Ctrl+R to refresh this tab once.", true);
        if (cb) cb(null);
        return;
      }
      chrome.runtime.sendMessage(msg, (resp) => {
        if (chrome.runtime.lastError && String(chrome.runtime.lastError.message || "").includes("invalidated")) {
          showToast("Extension was reloaded — press Ctrl+R to refresh this tab once.", true);
        }
        if (cb) cb(resp);
      });
    } catch {
      showToast("Extension was reloaded — press Ctrl+R to refresh this tab once.", true);
      if (cb) cb(null);
    }
  }

  function norm(s) {
    return String(s || "").toLowerCase().replace(/[^a-z0-9]/g, "");
  }

  function wait(ms) {
    return new Promise((r) => setTimeout(r, ms));
  }

  function isVisible(el) {
    if (!el) return false;
    const style = window.getComputedStyle(el);
    return style.display !== "none" && style.visibility !== "hidden" && el.getClientRects().length > 0;
  }

  function setStatus(msg) {
    const st = document.getElementById("ins-portal-status");
    if (st) st.textContent = msg;
  }

  // Always parse Indian DD/MM/YYYY or DD-MM-YYYY (Day first!) into { portalStr: "04-Dec-2026", day: 4, month: 12, year: 2026 }
  function parseIndianDateParts(val) {
    const raw = String(val || "").trim();
    if (!raw || raw.toLowerCase() === "pending") return null;

    let d = 0, m = 0, y = 0;
    const mNum = raw.match(/^(\d{1,2})[\/\-](\d{1,2})[\/\-](\d{2,4})$/);
    if (mNum) {
      d = parseInt(mNum[1], 10);
      m = parseInt(mNum[2], 10);
      y = parseInt(mNum[3], 10);
      if (y < 100) y += 2000;
    } else {
      const mTxt = raw.match(/^(\d{1,2})[\s\-]([A-Za-z]{3,9})[\s\-](\d{2,4})$/);
      if (mTxt) {
        d = parseInt(mTxt[1], 10);
        const monIdx = MONTH_NAMES.findIndex((mn) => mn.toLowerCase() === mTxt[2].slice(0, 3).toLowerCase());
        if (monIdx >= 0) m = monIdx + 1;
        y = parseInt(mTxt[3], 10);
        if (y < 100) y += 2000;
      } else {
        const mIso = raw.match(/^(\d{4})[\/\-](\d{1,2})[\/\-](\d{1,2})$/);
        if (mIso) {
          y = parseInt(mIso[1], 10);
          m = parseInt(mIso[2], 10);
          d = parseInt(mIso[3], 10);
        }
      }
    }

    if (d >= 1 && d <= 31 && m >= 1 && m <= 12 && y >= 1900) {
      return {
        portalStr: `${String(d).padStart(2, "0")}-${MONTH_NAMES[m - 1]}-${y}`,
        day: d,
        month: m,
        year: y
      };
    }
    return { portalStr: raw, day: 0, month: 0, year: 0 };
  }

  function formatPortalDate(val) {
    return parseIndianDateParts(val)?.portalStr || "";
  }

  function todayPortalDate() {
    const now = new Date();
    const dd = String(now.getDate()).padStart(2, "0");
    const mm = MONTH_NAMES[now.getMonth()];
    const yyyy = now.getFullYear();
    return `${dd}-${mm}-${yyyy}`;
  }

  function setInputVal(el, val) {
    if (!el || val === undefined || val === null || String(val).trim() === "") return false;
    el.focus();
    el.value = String(val);
    el.dispatchEvent(new Event("input", { bubbles: true }));
    el.dispatchEvent(new Event("change", { bubbles: true }));
    el.dispatchEvent(new KeyboardEvent("keyup", { bubbles: true, key: " " }));
    el.dispatchEvent(new Event("blur", { bubbles: true }));
    return true;
  }

  async function setPortalDateSmart(el, rawIndianDate) {
    const parts = parseIndianDateParts(rawIndianDate);
    if (!el || !parts || !parts.portalStr) return false;
    const { portalStr, day, month, year } = parts;

    el.setAttribute("data-ins-date-target", "1");
    const mainRes = await new Promise((resolve) => {
      safeSendMessage(
        { type: "MAIN_WORLD_SET_DATE", portalStr, day, month, year },
        (resp) => resolve(resp?.result || null)
      );
    });
    await wait(90);

    if (!mainRes?.ok || el.value !== portalStr) {
      el.focus();
      el.click();
      el.value = portalStr;
      el.dispatchEvent(new Event("input", { bubbles: true }));
      el.dispatchEvent(new KeyboardEvent("keydown", { bubbles: true, cancelable: true, key: "Enter", code: "Enter", keyCode: 13, which: 13 }));
      el.dispatchEvent(new KeyboardEvent("keypress", { bubbles: true, cancelable: true, key: "Enter", code: "Enter", keyCode: 13, which: 13 }));
      el.dispatchEvent(new KeyboardEvent("keyup", { bubbles: true, cancelable: true, key: "Enter", code: "Enter", keyCode: 13, which: 13 }));
      el.dispatchEvent(new Event("change", { bubbles: true }));
      el.dispatchEvent(new Event("blur", { bubbles: true }));
    }
    return true;
  }

  function findClickableByNorm(normNeedles, { preferBottom = false, root = document } = {}) {
    const candidates = Array.from(
      root.querySelectorAll("button, a, input[type='button'], input[type='submit'], [role='button']")
    ).filter((el) => isVisible(el) && !el.closest("#ins-mineinsu-panel"));

    const exactHits = [];
    const partialHits = [];
    for (const el of candidates) {
      const n = norm(el.value || el.innerText || el.textContent || el.title || "");
      if (!n) continue;
      if (normNeedles.some((k) => n === k)) {
        exactHits.push(el);
      } else if (normNeedles.some((k) => n.includes(k))) {
        partialHits.push(el);
      }
    }
    const hits = exactHits.length > 0 ? exactHits : partialHits;
    if (hits.length === 0) return null;
    return preferBottom ? hits[hits.length - 1] : hits[0];
  }

  // Execute clicks in page MAIN world so ASP.NET LinkButtons (<a href="javascript:__doPostBack(...)">) never hit MV3 CSP errors!
  async function mainWorldClickByNorm(normNeedles, { preferBottom = false } = {}) {
    if (!document.querySelector('[data-ins-main-click="1"]')) {
      const localHit = findClickableByNorm(normNeedles, { preferBottom });
      if (localHit) localHit.setAttribute("data-ins-main-click", "1");
    }
    return new Promise((resolve) => {
      safeSendMessage(
        { type: "MAIN_WORLD_CLICK", needles: normNeedles, preferBottom },
        (resp) => {
          if (resp?.ok && resp.result?.clicked) {
            resolve(true);
            return;
          }
          // Safe fallback only if NOT a javascript: URL (avoid CSP block)
          const el = findClickableByNorm(normNeedles, { preferBottom });
          const href = (el?.getAttribute?.("href") || "").trim().toLowerCase();
          if (el && !href.startsWith("javascript:")) {
            el.click();
            resolve(true);
            return;
          }
          resolve(false);
        }
      );
    });
  }

  async function savePendingTask(action) {
    try {
      await chrome.storage.local.set({
        pendingPortalTask: {
          action,
          file_id: activeCase?.file_id || "",
          expiresAt: Date.now() + 20000
        }
      });
    } catch {}
  }

  async function clearPendingTask() {
    try {
      await chrome.storage.local.remove(["pendingPortalTask"]);
    } catch {}
  }

  function getCompanyCandidates(insCom) {
    const raw = String(insCom || "").trim();
    if (!raw) return [];
    const n = norm(raw);
    const out = [raw];
    for (const entry of INSURER_ALIASES) {
      if (n.includes(entry.key)) {
        out.push(...entry.aliases);
      }
    }
    return out;
  }

  function scoreOptionMatch(optText, optVal, candidates) {
    const ot = norm(optText);
    const ov = norm(optVal);
    if (!ot || ot === "select" || ot === "pleaseselect") return 0;

    let best = 0;
    candidates.forEach((cand, idx) => {
      const cn = norm(cand);
      if (!cn) return;
      const priorityBonus = Math.max(0, 12 - idx * 3);
      if (ot === cn || ov === cn) {
        best = Math.max(best, 100 + priorityBonus);
        return;
      }
      if (ot.includes(cn) || cn.includes(ot)) {
        const diffPen = Math.abs(ot.length - cn.length) * 0.15;
        best = Math.max(best, 80 + priorityBonus - diffPen);
        return;
      }
      // Match joined PDF names (e.g. "KIRANPUVAR") against full portal names with middle name ("KIRAN GHANSHYAMSINHJI PUVAR")
      if (cn.length >= 8 && ot.length > cn.length && ot.startsWith(cn.slice(0, 4)) && ot.endsWith(cn.slice(-4))) {
        best = Math.max(best, 82 + priorityBonus);
        return;
      }
      const words = String(cand)
        .toLowerCase()
        .replace(/[^a-z0-9\s]/g, " ")
        .split(/\s+/)
        .filter((w) => w.length >= 3 && !["limited", "ltd", "company", "insurance", "general", "co", "india"].includes(w));
      if (words.length > 0) {
        const lowOpt = optText.toLowerCase();
        const hits = words.filter((w) => lowOpt.includes(w)).length;
        if (hits > 0) {
          best = Math.max(best, (hits / words.length) * 70 + priorityBonus * 0.5);
        }
      }
    });
    return best;
  }

  function selectOptionFuzzy(sel, candidates, minScore = 35) {
    if (!sel) return null;
    const candList = Array.isArray(candidates) ? candidates : [candidates];
    const cleanList = candList.filter((x) => x && String(x).trim() !== "");
    if (cleanList.length === 0) return null;

    const opts = Array.from(sel.options || []);
    let bestOpt = null;
    let bestScore = 0;

    for (const o of opts) {
      const sc = scoreOptionMatch(o.textContent || "", o.value || "", cleanList);
      if (sc > bestScore) {
        bestScore = sc;
        bestOpt = o;
      }
    }

    if (bestOpt && bestScore >= minScore) {
      sel.value = bestOpt.value;
      sel.dispatchEvent(new Event("change", { bubbles: true }));
      const s2Container = sel.nextElementSibling?.classList?.contains("select2")
        ? sel.nextElementSibling
        : sel.parentElement?.querySelector(".select2-container");
      const rendered = s2Container?.querySelector(".select2-selection__rendered");
      if (rendered) {
        rendered.textContent = bestOpt.textContent.trim();
        rendered.title = bestOpt.textContent.trim();
      }
      return bestOpt;
    }
    return null;
  }

  // Click-open Select2 dropdowns, type search query, and actually PICK the option from dropdown results
  async function selectDropdownSmart(el, candidates, searchText = "", minScore = 35) {
    if (!el) return false;
    const candList = (Array.isArray(candidates) ? candidates : [candidates]).filter((x) => x && String(x).trim());
    if (candList.length === 0) return false;

    let bestLi = null;
    if (el.tagName !== "SELECT") {
      return setInputVal(el, candList[0]);
    }

    const directOpt = selectOptionFuzzy(el, candList, minScore);
    const s2 = el.nextElementSibling?.classList?.contains("select2")
      ? el.nextElementSibling
      : el.parentElement?.querySelector(".select2-container");
    const selBtn = s2?.querySelector(".select2-selection");

    if (selBtn) {
      // Progressive dynamic typing: type first short query -> if 1 match, pick it; else narrow or pick final match
      selBtn.dispatchEvent(new MouseEvent("mousedown", { bubbles: true }));
      selBtn.click();
      await wait(180);

      const getVisibleChoices = () =>
        Array.from(
          document.querySelectorAll(".select2-container--open .select2-results__option, .select2-results__option")
        ).filter((li) => {
          if (!isVisible(li)) return false;
          const txt = (li.textContent || "").trim().toLowerCase();
          return txt && txt !== "-select-" && !txt.includes("searching") && !txt.includes("no results");
        });

      // Read visible choices immediately BEFORE checking for .select2-search__field
      // (short Select2 dropdowns with minimumResultsForSearch: Infinity have no search box)
      let choices = getVisibleChoices();
      const searchBoxInit = document.querySelector(".select2-container--open .select2-search__field");

      if (searchBoxInit) {
        const rawQueries = [
          directOpt ? directOpt.textContent.trim() : "",
          ...(Array.isArray(searchText) ? searchText : [searchText]),
          ...candList
        ];
        const queries = [];
        const seenQ = new Set();
        for (const rq of rawQueries) {
          const t = String(rq || "").trim();
          const k = t.toLowerCase();
          if (t && !seenQ.has(k)) {
            seenQ.add(k);
            queries.push(t);
          }
        }

        for (const q of queries) {
          const searchBox = document.querySelector(".select2-container--open .select2-search__field");
          if (!searchBox) break;
          searchBox.focus();
          searchBox.value = q;
          searchBox.dispatchEvent(new Event("input", { bubbles: true }));
          searchBox.dispatchEvent(new KeyboardEvent("keyup", { bubbles: true }));
          await wait(260);

          const found = getVisibleChoices();
          if (found.length === 0) continue;
          choices = found;
          if (choices.length === 1) {
            const singleSc = scoreOptionMatch(choices[0].textContent || "", "", candList);
            if (minScore <= 35 || singleSc >= minScore) {
              bestLi = choices[0];
              break;
            }
          }
          // Check if narrowing further by non-Life General Insurance choices gives 1 match
          const giOnly = choices.filter((li) => !li.textContent.toLowerCase().includes("life"));
          if (giOnly.length === 1) {
            const giSc = scoreOptionMatch(giOnly[0].textContent || "", "", candList);
            if (minScore <= 35 || giSc >= minScore) {
              bestLi = giOnly[0];
              break;
            }
          }
        }
      }

      if (!bestLi && choices.length > 0) {
        const giPool = choices.filter((li) => !li.textContent.toLowerCase().includes("life"));
        const pool = giPool.length > 0 ? giPool : choices;
        let bestScore = 0;
        for (const li of pool) {
          const sc = scoreOptionMatch(li.textContent || "", "", candList);
          // >= prefers the final matching entry on ties, but never pick below minScore
          if (sc >= minScore && sc >= bestScore) {
            bestScore = sc;
            bestLi = li;
          }
        }
        if (!bestLi && minScore <= 35) bestLi = pool[pool.length - 1];
      }

      if (bestLi) {
        bestLi.dispatchEvent(new MouseEvent("mousedown", { bubbles: true }));
        bestLi.dispatchEvent(new MouseEvent("mouseup", { bubbles: true }));
        bestLi.click();
        await wait(120);
        return true;
      }
      // Close Select2 if still open
      selBtn.dispatchEvent(new MouseEvent("mousedown", { bubbles: true }));
    }

    return Boolean(directOpt);
  }

  function findVisibleAutocompleteItems(nearInput = null) {
    const cssHits = Array.from(
      document.querySelectorAll(
        "ul.ui-autocomplete li, ul.ui-autocomplete a, .ui-menu-item, .ui-menu-item-wrapper, .ac_results li, [id*='AutoComplete'] li, [id*='AutoComplete'] div, [id*='completionList'] li, [id*='completionList'] div, [class*='autocomplete'] li, ul.typeahead li, .autocomplete-suggestions .autocomplete-suggestion, ul.dropdown-menu li, [role='listbox'] [role='option'], span.select2-results li"
      )
    ).filter((el) => {
      if (!isVisible(el) || el.closest("#ins-mineinsu-panel")) return false;
      const t = (el.textContent || "").trim();
      if (!t) return false;
      // Avoid outer wrapper elements when finer child items exist inside
      return el.querySelectorAll("li, .ui-menu-item, .autocomplete-suggestion").length === 0;
    });
    if (cssHits.length > 0) return cssHits;

    // Geometric fallback: find floating dropdown lists rendered right below the input regardless of class name
    if (nearInput) {
      const inpRect = nearInput.getBoundingClientRect();
      const containers = Array.from(document.querySelectorAll("ul, div, table")).filter((c) => {
        if (!isVisible(c) || c.closest("#ins-mineinsu-panel")) return false;
        const st = window.getComputedStyle(c);
        if (st.position !== "absolute" && st.position !== "fixed") return false;
        const r = c.getBoundingClientRect();
        return r.height >= 18 && r.height <= 420 && r.width >= 80 && r.top >= inpRect.top - 10 && r.top <= inpRect.bottom + 140;
      });
      for (const box of containers) {
        const rows = Array.from(box.querySelectorAll("li, tr, div, a")).filter((row) => {
          if (!isVisible(row)) return false;
          const t = (row.innerText || row.textContent || "").trim();
          return t.length >= 2 && row.children.length <= 2;
        });
        if (rows.length > 0) return rows;
      }
    }
    return [];
  }

  async function mainWorldTypeVal(val, lastKey, triggerAutocomplete = false) {
    return new Promise((resolve) => {
      safeSendMessage(
        { type: "MAIN_WORLD_TYPE_KEY", value: val, key: lastKey, triggerAutocomplete },
        (resp) => resolve(resp?.result || { ok: false })
      );
    });
  }

  // Type Group Code / Client Name 1 char at a time in MAIN world;
  // wait ~3.2s -> erase LAST char & re-type LAST char -> wait ~3s again!
  // If dropdown still doesn't appear, return false so Page 1 fills remaining fields & alerts user.
  async function fillAndPickClientAutocomplete(inp, groupCode, clientName) {
    if (!inp) return false;
    const query = String(groupCode || clientName || "").trim();
    if (!query) return false;

    const waitAc = async (maxMs) => {
      const steps = Math.ceil(maxMs / 200);
      for (let i = 0; i < steps; i++) {
        await wait(200);
        const found = findVisibleAutocompleteItems(inp);
        if (found.length > 0) return found;
      }
      return [];
    };

    setStatus(`⌨️ Typing Group Code "${query}" character by character...`);
    inp.setAttribute("data-ins-type-target", "1");
    inp.focus();
    inp.click();
    await mainWorldTypeVal("", "", false);

    let typed = "";
    for (let idx = 0; idx < query.length; idx++) {
      const ch = query[idx];
      typed += ch;
      const isLast = idx === query.length - 1;
      await mainWorldTypeVal(typed, ch, isLast);
      await wait(75);
    }

    let items = await waitAc(3200);

    // Website bug recovery: erase LAST char cleanly, pause 200ms, re-type LAST char & wait 3s again!
    if (items.length === 0 && query.length >= 2) {
      const withoutLast = query.slice(0, -1);
      const lastCh = query.slice(-1);
      setStatus(`⌨️ Retyping last digit "${lastCh}" so portal dropdown triggers...`);
      await mainWorldTypeVal(withoutLast, "Backspace", false);
      await wait(220);
      await mainWorldTypeVal(query, lastCh, true);
      items = await waitAc(3000);
    }

    inp.removeAttribute("data-ins-type-target");

    if (items.length === 0) {
      return false;
    }

    let chosen = null;
    if (groupCode) {
      chosen = items.find((li) => norm(li.textContent).includes(norm(groupCode)));
    }
    if (!chosen && clientName) {
      const targetWords = String(clientName)
        .toLowerCase()
        .split(/\s+/)
        .filter((w) => w.length >= 3);
      const matching = items.filter((li) => {
        const lt = (li.textContent || "").toLowerCase();
        return targetWords.every((w) => lt.includes(w)) || lt.includes(targetWords[0] || "");
      });
      const pool = matching.length > 0 ? matching : items;

      // Pick the item with the HIGHEST client code number (tie-break: LAST matching item!)
      let bestCode = -1;
      for (const li of pool) {
        const nums = (li.textContent || "").match(/\b(\d{3,8})\b/g) || [];
        const codeNum = nums.length > 0 ? parseInt(nums[nums.length - 1], 10) : 0;
        if (codeNum >= bestCode) {
          bestCode = codeNum;
          chosen = li;
        }
      }
      if (!chosen) chosen = pool[pool.length - 1];
    }
    if (!chosen) chosen = items[items.length - 1];

    const clickTarget = chosen.querySelector("a, div, span") || chosen;
    clickTarget.scrollIntoView({ block: "nearest" });
    clickTarget.setAttribute("data-ins-main-click", "1");
    await mainWorldClickByNorm([norm(clickTarget.textContent || "")]);
    await wait(220);

    // If dropdown is still open (jQuery UI / Typeahead needed keyboard ArrowDown+Enter), finish via keys!
    if (findVisibleAutocompleteItems(inp).length > 0) {
      chosen.setAttribute("data-ins-main-click", "1");
      await mainWorldClickByNorm([norm(chosen.textContent || "")]);
      inp.focus();
      inp.dispatchEvent(new KeyboardEvent("keydown", { bubbles: true, key: "ArrowDown", keyCode: 40, which: 40 }));
      inp.dispatchEvent(new KeyboardEvent("keydown", { bubbles: true, key: "Enter", keyCode: 13, which: 13 }));
      await wait(160);
    }
    return true;
  }

  function getActiveScopeRoot() {
    const modal = Array.from(document.querySelectorAll(".modal.show, .modal.in, [role='dialog']")).find((m) =>
      isVisible(m)
    );
    if (modal) return { root: modal, isModal: true };
    const activeTab = document.querySelector(".tab-pane.active.show, .tab-pane.active");
    if (activeTab && isVisible(activeTab)) return { root: activeTab, isModal: false };
    return { root: document, isModal: false };
  }

  function findFieldByLabel(labelKeywords, tagFilter = "input,select,textarea", root = document) {
    const kws = Array.isArray(labelKeywords) ? labelKeywords : [labelKeywords];
    const labels = Array.from(root.querySelectorAll("label, span, td, th, div")).filter((lbl) => {
      if (lbl.children.length > 3) return false;
      const txt = (lbl.textContent || "").trim();
      return Boolean(txt && txt.length <= 60);
    });

    const resolveCtrl = (lbl) => {
      if (lbl.tagName === "LABEL" && lbl.getAttribute("for")) {
        const byFor = root.querySelector(`#${CSS.escape(lbl.getAttribute("for"))}`) || document.getElementById(lbl.getAttribute("for"));
        if (byFor && byFor.matches(tagFilter)) return byFor;
      }
      const parentBox = lbl.closest("div.form-group, div[class*='col'], td, tr") || lbl.parentElement;
      if (parentBox) {
        const ctrls = Array.from(parentBox.querySelectorAll(tagFilter));
        const vis = ctrls.find((c) => isVisible(c) || (c.tagName === "SELECT" && c.classList.contains("select2-hidden-accessible")));
        if (vis) return vis;
      }
      return null;
    };

    // Pass 1: exact normalized label match (handles "Period From*" vs "Period To*")
    for (const kw of kws) {
      const kwNorm = norm(kw);
      for (const lbl of labels) {
        if (norm(lbl.textContent) !== kwNorm) continue;
        const c = resolveCtrl(lbl);
        if (c) return c;
      }
    }
    // Pass 2: substring label match
    for (const kw of kws) {
      const kwNorm = norm(kw);
      for (const lbl of labels) {
        if (!norm(lbl.textContent).includes(kwNorm)) continue;
        const c = resolveCtrl(lbl);
        if (c) return c;
      }
    }
    for (const kw of kws) {
      const kwNorm = norm(kw);
      for (const el of root.querySelectorAll(tagFilter)) {
        if (!isVisible(el) && !(el.tagName === "SELECT" && el.classList.contains("select2-hidden-accessible"))) continue;
        const sig = norm(`${el.id} ${el.name} ${el.placeholder || ""}`);
        if (sig.includes(kwNorm)) return el;
      }
    }
    return null;
  }

  function getPageTextAndButtons() {
    const clone = document.body ? document.body.cloneNode(true) : null;
    if (clone) {
      const own = clone.querySelector("#ins-mineinsu-panel");
      if (own) own.remove();
    }
    const bodyText = ((clone || document.body)?.innerText || "").toLowerCase();
    const inputVals = Array.from(document.querySelectorAll("input[type='button'], input[type='submit'], button, a"))
      .filter((el) => !el.closest("#ins-mineinsu-panel"))
      .map((el) => (el.value || el.textContent || "").trim().toLowerCase())
      .join(" | ");
    return `${bodyText}\n${inputVals}`;
  }

  function isPage3Visible() {
    if (isPage2Visible()) return false;
    if (findPage3Radio("policy") && findPage3Radio("other")) return true;
    const scope = getActiveScopeRoot();
    const activeTabText = scope.root !== document ? (scope.root.innerText || "").toLowerCase() : "";
    if (activeTabText.includes("document type") && activeTabText.includes("other documents")) return true;
    const combined = getPageTextAndButtons();
    return combined.includes("document type") && combined.includes("other documents");
  }

  function detectPortalContext() {
    const url = window.location.href.toLowerCase();
    const combined = getPageTextAndButtons();

    if (isPage2Visible()) return "PAGE2";
    if (isPage3Visible()) return "PAGE3";
    if (isTop50ListPage()) return "TOP50";
    if (combined.includes("basic/od premium") || combined.includes("period from")) {
      return "PAGE1";
    }
    if (combined.includes("view top 50 records") || (combined.includes("unique id") && combined.includes("policy no"))) {
      return "TOP50";
    }
    if (combined.includes("client basic information") || url.includes("client") || combined.includes("add new client basic information")) {
      return "CLIENT";
    }
    if (url.includes("adminaddeditpolicydetail") || combined.includes("general insurance policy purchase")) {
      return "PAGE1";
    }
    return "PAGE1";
  }

  // Determine exact Insurance Type & Product Name on mineinsu.com (based on user's 2W/4W rules)
  function resolvePortalProductRule(caseObj) {
    const f = caseObj.fields || {};
    const prod = String(f.prod || "").trim();
    const sub = String(f.sub_product || "").toLowerCase();
    const twType = String(f.tw_type || "").trim().toUpperCase();
    const modelLow = String(f.model || "").toLowerCase();
    const pm = caseObj.portal_mapping || {};

    if (prod !== "Motor") {
      if (prod === "SME" && sub.includes("wc")) {
        return {
          insuranceType: pm.insurance_type || "WC",
          productName: pm.product_name || "Workmen Compensation Insurance",
          is2W: false
        };
      }
      if (prod === "Commercial") {
        // 3W stays manual (rare); handle GCV Public & Misc-D (spelling/spacing tolerant)
        if (sub.includes("3w")) {
          return {
            insuranceType: pm.insurance_type || "",
            productName: pm.product_name || "",
            is2W: false
          };
        }
        const isTp = sub.includes("tp") || sub.includes("liability");
        if (/\bmis[c\s\-]*d\b/i.test(sub)) {
          return {
            insuranceType: pm.insurance_type || "Motor - Mis D",
            productName: pm.product_name || (isTp ? "Misc D - Liability" : "Misc D - Package"),
            is2W: false
          };
        }
        return {
          insuranceType: pm.insurance_type || "Motor - GCV",
          productName: pm.product_name || (isTp ? "GCV - Public - Liability" : "GCV - Public - Package"),
          isGcvTp: isTp,
          is2W: false
        };
      }
      if (prod === "Health") {
        const memCount = Array.isArray(f.health_members) ? f.health_members.length : 0;
        const explicitInd = sub.includes("individual") || sub.includes("indvidual");
        const explicitFam = sub.includes("family") || sub.includes("floater");
        let isFloater;
        if (explicitInd && memCount <= 1) {
          isFloater = false;
        } else if (memCount > 1) {
          isFloater = true;
        } else if (memCount === 1) {
          isFloater = false;
        } else {
          isFloater = explicitFam;
        }
        const isTravel = sub.includes("travel");
        const defaultSub = isTravel
          ? (isFloater ? "Floater" : "Individual")
          : (isFloater ? "Family Floater" : "Individual");
        const pmSub = String(pm.insurance_sub_type || "").trim();
        const pmMatchesIntent = pmSub && (
          isFloater ? /floater|family/i.test(pmSub) && !/individual/i.test(pmSub) : /individual/i.test(pmSub)
        );
        const subType = pmMatchesIntent ? pmSub : defaultSub;
        if (sub.includes("travel")) {
          return {
            insuranceType: pm.insurance_type || "Travel Insurance",
            insuranceSubType: subType,
            productName: pm.product_name || "",
            isHealthOrTravel: true,
            is2W: false
          };
        }
        if (/\bpa\b/.test(sub)) {
          return {
            insuranceType: pm.insurance_type || "PA",
            productName: pm.product_name || "",
            isHealthOrTravel: true,
            is2W: false
          };
        }
        if (
          sub.includes("family") ||
          sub.includes("individual") ||
          sub.includes("indvidual") ||
          sub.includes("medicare") ||
          sub.includes("top") ||
          sub.includes("hospital")
        ) {
          return {
            insuranceType: pm.insurance_type || "Health Insurance",
            insuranceSubType: subType,
            productName: pm.product_name || "",
            isHealthOrTravel: true,
            is2W: false
          };
        }
        return {
          insuranceType: pm.insurance_type || "Health Insurance",
          insuranceSubType: subType,
          productName: pm.product_name || "",
          isHealthOrTravel: true,
          is2W: false
        };
      }
      return {
        insuranceType: pm.insurance_type || "",
        insuranceSubType: pm.insurance_sub_type || "",
        productName: pm.product_name || "",
        is2W: false
      };
    }

    const is2W =
      sub.includes("2w") ||
      sub.includes("tw") ||
      twType === "SCOOTER" ||
      twType === "BIKE" ||
      twType === "ELECTRIC";

    const cover =
      sub.includes("tp") || sub.includes("liability")
        ? "TP"
        : sub.includes("sa od") || sub.includes("od only")
        ? "OD"
        : "PKG";

    if (is2W) {
      // Always use Two Wheeler ("Two Wheeler ...") products on mineinsu.com (never "Bike ..." variants)
      const productName =
        cover === "OD"
          ? "Two Wheeler - Only OD"
          : cover === "TP"
          ? "Two Wheeler Liability"
          : "Two Wheeler Package";
      return { insuranceType: "Motor - TW", productName, is2W: true };
    }

    // 4W Private Car
    const productName =
      cover === "TP"
        ? "Pvt Car - Liability"
        : cover === "OD"
        ? "Pvt Car - OD Only"
        : "Private Car Package";
    return { insuranceType: "Motor - PVT", productName, is2W: false };
  }

  async function loadAllAndActive() {
    return new Promise((resolve) => {
      safeSendMessage({ type: "GET_SESSION_CASES" }, (sessResp) => {
        if (sessResp?.ok && sessResp.data) {
          activeSessionId = sessResp.data.session_id || "";
          allCases = sessResp.data.files || [];
        }
        safeSendMessage({ type: "FETCH_ACTIVE_CASE" }, async (resp) => {
          if (!resp?.ok || resp.data?.has_active === false) {
            activeCase = null;
          } else {
            activeCase = resp.data;
          }
          renderPanelBody();
          await runPendingTaskIfReady();
          resolve(activeCase);
        });
      });
    });
  }

  async function runPendingTaskIfReady() {
    if (!activeCase) return;
    try {
      const stored = await chrome.storage.local.get(["pendingPortalTask"]);
      const task = stored.pendingPortalTask;
      if (!task || Date.now() > (task.expiresAt || 0)) return;
      if (task.action === "FILL_CLIENT" && (findAddClientContainer() || detectPortalContext() === "CLIENT" || findClickableByNorm(["addnewclientbasicinformation", "addnewclient", "addclient"]))) {
        await clearPendingTask();
        await wait(250);
        await fillClientMaster({ forceAutoSave: Boolean(task.forceAutoSave) });
      } else if (task.action === "AUTO_CAPTURE_GROUP_CODE") {
        await clearPendingTask();
        await wait(350);
        await waitAndCaptureClientCodeAfterSave();
      } else if (task.action === "AUTO_CAPTURE_GROUP_CODE_AFTER_SEARCH") {
        await clearPendingTask();
        await wait(350);
        captureClientGroupCode();
      } else if (task.action === "FILL_PAGE1" && findFieldByLabel(["Policy Number"], "input")) {
        await clearPendingTask();
        selectedStepTab = "PAGE1";
        renderPanelBody();
        await wait(250);
        await fillPolicyPage1();
      } else if (task.action === "FILL_PAGE2" && isPage2Visible()) {
        await clearPendingTask();
        selectedStepTab = "PAGE2";
        renderPanelBody();
        await wait(250);
        await fillPolicyPage2();
      } else if (task.action === "UPLOAD_PAGE3" && isPage3Visible()) {
        await clearPendingTask();
        selectedStepTab = "PAGE3";
        renderPanelBody();
        await wait(350);
        await uploadPage3Documents();
      } else if (task.action === "SAVE_PAGE3_AND_TOP50") {
        await clearPendingTask();
        await wait(300);
        if (isPage3Visible()) {
          await savePolicyOnlyOnPage3();
        }
      } else if (task.action === "WAIT_POST_SAVE_TOP50") {
        await clearPendingTask();
        if (isTop50ListPage()) {
          selectedStepTab = "TOP50";
          renderPanelBody();
          setStatus("📋 List page opened! Settling 500ms, then clicking View Top 50...");
          await wait(500);
          await captureUniqueIdFromTable({ autoTriggerTop50: true });
        } else {
          setStatus("⚠️ Returned to form instead of Policy List — check required fields/documents before SAVE.");
          showToast("⚠️ Stayed on form — check required fields/documents before SAVE.", true);
        }
      } else if (task.action === "WAIT_POST_SAVE_LIST_ONLY") {
        await clearPendingTask();
        if (isTop50ListPage()) {
          selectedStepTab = "TOP50";
          renderPanelBody();
          setStatus("✅ Policy Saved! Click '🏆 Capture Unique ID' when ready.");
          showToast("✅ Policy Saved! Click Capture Unique ID on Top 50.");
        }
      } else if (task.action === "CAPTURE_UNIQUE_ID" || task.action === "AUTO_TOP50_CAPTURE") {
        await clearPendingTask();
        if (isTop50ListPage() || detectPortalContext() === "TOP50") {
          await wait(450);
          await captureUniqueIdFromTable({ autoTriggerTop50: true });
        } else {
          setStatus("⚠️ Returned to form instead of Top 50 — check required fields/documents before SAVE.");
          showToast("⚠️ Stayed on form — check required fields/documents before SAVE.", true);
        }
      }
    } catch {}
    await resumeBatchClientsIfRunning();
  }

  function isTop50ListPage() {
    if (isPage3Visible() || isPage2Visible()) return false;
    if (findFieldByLabel(["Basic/OD Premium", "Period From"], "input")) return false;
    const bodyTxt = (document.body?.innerText || "").toLowerCase();
    return (
      Boolean(findClickableByNorm(["viewtop50records", "viewtop50", "top50records", "viewlast50records", "viewlast50"])) ||
      bodyTxt.includes("view top 50 records") ||
      bodyTxt.includes("view last 50 records") ||
      (bodyTxt.includes("show result") && bodyTxt.includes("unique id"))
    );
  }

  function isPage2Visible() {
    const el = findFieldByLabel(["Vehicle Value", "TOTAL IDV / SA", "Total SA / IDV", "Registration No", "Member Name"], "input");
    return Boolean(el && isVisible(el));
  }

  function findAddClientContainer() {
    const modal = Array.from(document.querySelectorAll(".modal.show, .modal.in, [role='dialog']")).find((m) => {
      if (!isVisible(m)) return false;
      const t = (m.innerText || "").toLowerCase();
      return t.includes("client") || t.includes("insured") || t.includes("mobile");
    });
    if (modal) return modal;

    const saveBtns = Array.from(document.querySelectorAll("button, input[type='submit'], input[type='button'], a")).filter(
      (b) => {
        if (!isVisible(b)) return false;
        const txt = (b.value || b.textContent || "").trim().toLowerCase();
        return txt === "save" || txt === "submit" || txt.includes("save client");
      }
    );
    for (const btn of saveBtns) {
      const container = btn.closest("div.card, div.panel, div.modal-content, form, section") || btn.parentElement?.parentElement;
      if (container) {
        const txt = (container.innerText || "").toLowerCase();
        if (!txt.includes("show result") && (txt.includes("mobile") || txt.includes("email"))) {
          return container;
        }
      }
    }
    return null;
  }

  function findClientSaveButton(formRoot) {
    if (!formRoot) return null;
    const btns = Array.from(formRoot.querySelectorAll("button, input[type='submit'], input[type='button'], a")).filter((el) =>
      isVisible(el)
    );
    return (
      btns.find((el) => {
        const txt = (el.value || el.innerText || el.textContent || "").trim().toLowerCase();
        if (!txt || txt.includes("cancel") || txt.includes("close") || txt.includes("reset") || txt.includes("back") || txt.includes("show result")) {
          return false;
        }
        return txt === "save" || txt === "submit" || txt.includes("save client") || txt.includes("save basic");
      }) || null
    );
  }

  async function waitAndCaptureClientCodeAfterSave() {
    if (!activeCase) return false;
    setStatus("⏳ Saving client & auto-fetching Group Code...");
    for (let i = 0; i < 14; i++) {
      await wait(450);
      if (captureClientGroupCode({ quiet: true })) {
        await clearPendingTask();
        return true;
      }
    }
    // If table wasn't auto-filtered to the newly saved client yet, search by Insured Name once
    if (!findAddClientContainer()) {
      const filterNameEl = findFieldByLabel(["Insured Name", "Client Name"], "input");
      const showBtn = findClickableByNorm(["showresult", "search"]);
      if (filterNameEl && showBtn && activeCase.fields?.client_name) {
        setInputVal(filterNameEl, activeCase.fields.client_name);
        await wait(120);
        await savePendingTask("AUTO_CAPTURE_GROUP_CODE_AFTER_SEARCH");
        showBtn.setAttribute("data-ins-main-click", "1");
        await mainWorldClickByNorm(["showresult", "search"]);
        for (let i = 0; i < 10; i++) {
          await wait(400);
          if (captureClientGroupCode({ quiet: true })) {
            await clearPendingTask();
            return true;
          }
        }
      }
    }
    setStatus("Client Save triggered — if row appeared or validation error shows, click 'Capture Group Code'.");
    return false;
  }

  // ── STEP 1: CLIENT MASTER (SINGLE & BATCH 1..N) ──────────────────────────
  let batchClientLoopBusy = false;
  async function getBatchClientState() {
    try {
      const st = await chrome.storage.local.get(["batchClientRunState"]);
      const s = st.batchClientRunState;
      if (s && s.active && Date.now() < (s.expiresAt || 0)) return s;
    } catch {}
    return null;
  }

  async function setBatchClientState(state) {
    try {
      if (state) await chrome.storage.local.set({ batchClientRunState: state });
      else await chrome.storage.local.remove(["batchClientRunState"]);
    } catch {}
  }

  function getPendingClientCases(cases) {
    return (cases || []).filter((r) => !r.client_group_code || r.client_group_code === "Pending");
  }

  async function startBatchAllClients() {
    if (batchClientLoopBusy) return;
    await new Promise((r) => {
      safeSendMessage({ type: "GET_SESSION_CASES" }, (resp) => {
        if (resp?.ok && resp.data?.files) {
          activeSessionId = resp.data.session_id || activeSessionId;
          allCases = resp.data.files || [];
        }
        r();
      });
    });
    const pending = getPendingClientCases(allCases);
    if (pending.length === 0) {
      await setBatchClientState(null);
      showToast("✅ All extracted policies already have Client Group Codes!");
      return;
    }
    const nextRec = pending[0];
    await setBatchClientState({
      active: true,
      total: pending.length,
      done: 0,
      currentFileId: nextRec.file_id,
      expiresAt: Date.now() + 1_800_000
    });
    if (!activeCase || activeCase.file_id !== nextRec.file_id) {
      await new Promise((resolve) => {
        safeSendMessage({ type: "SWITCH_ACTIVE_FILE", session_id: activeSessionId, file_id: nextRec.file_id }, (resp) => {
          if (resp?.ok && resp.data) activeCase = resp.data;
          resolve();
        });
      });
    }
    selectedStepTab = "CLIENT";
    renderPanelBody();
    await fillClientMaster({ forceAutoSave: true });
  }

  async function resumeBatchClientsIfRunning() {
    if (batchClientLoopBusy) return;
    const bState = await getBatchClientState();
    if (!bState) return;
    if (detectPortalContext() !== "CLIENT" && !findAddClientContainer()) return;
    await advanceBatchClientLoop(bState);
  }

  async function advanceBatchClientLoop(bState) {
    if (batchClientLoopBusy || !bState?.active) return;
    batchClientLoopBusy = true;
    try {
      await new Promise((r) => {
        safeSendMessage({ type: "GET_SESSION_CASES" }, (resp) => {
          if (resp?.ok && resp.data?.files) {
            activeSessionId = resp.data.session_id || activeSessionId;
            allCases = resp.data.files || [];
          }
          r();
        });
      });
      const pending = getPendingClientCases(allCases);
      if (pending.length === 0) {
        await setBatchClientState(null);
        const firstRec = allCases.find((r) => !r.completed && !r.unique_id) || allCases[0];
        if (firstRec) {
          await new Promise((resolve) => {
            safeSendMessage({ type: "SWITCH_ACTIVE_FILE", session_id: activeSessionId, file_id: firstRec.file_id }, (resp) => {
              if (resp?.ok && resp.data) activeCase = resp.data;
              resolve();
            });
          });
        }
        selectedStepTab = "";
        renderPanelBody();
        const doneMsg = `✅ All ${bState.total || allCases.length} Clients created & Group Codes captured! Opening Policy Add page...`;
        setStatus(doneMsg);
        showToast(doneMsg);
        await savePendingTask("FILL_PAGE1");
        await wait(500);
        window.location.href = "https://mineinsu.com/backend/AdminAddEditPolicyDetail.aspx";
        return;
      }

      const nextRec = pending[0];
      bState.currentFileId = nextRec.file_id;
      await setBatchClientState(bState);
      if (!activeCase || activeCase.file_id !== nextRec.file_id) {
        await new Promise((resolve) => {
          safeSendMessage({ type: "SWITCH_ACTIVE_FILE", session_id: activeSessionId, file_id: nextRec.file_id }, (resp) => {
            if (resp?.ok && resp.data) activeCase = resp.data;
            resolve();
          });
        });
      }
      selectedStepTab = "CLIENT";
      renderPanelBody();
      setStatus(`👥 Batch Client (${bState.done + 1}/${bState.total}): #${nextRec.case_seq || 1} ${nextRec.fields?.client_name || ""}...`);
      await wait(350);
      await fillClientMaster({ forceAutoSave: true });
    } finally {
      batchClientLoopBusy = false;
    }
  }

  async function fillClientMaster({ forceAutoSave = false } = {}) {
    if (!activeCase) return showToast("No active policy loaded.", true);
    const f = activeCase.fields || {};
    const ag = activeCase.agent_info || {};
    try {
      const cfg = await chrome.storage.local.get({ autoSaveClient, autoBatchAllClients: false });
      autoSaveClient = Boolean(cfg.autoSaveClient);
      extSettings.autoBatchAllClients = Boolean(cfg.autoBatchAllClients);
    } catch {}

    if (extSettings.autoBatchAllClients && (autoSaveClient || forceAutoSave) && !(await getBatchClientState())) {
      const pending = getPendingClientCases(allCases);
      if (pending.length >= 1) {
        await setBatchClientState({
          active: true,
          total: pending.length,
          done: 0,
          currentFileId: activeCase.file_id,
          expiresAt: Date.now() + 1_800_000
        });
      }
    }

    let formRoot = findAddClientContainer();
    if (!formRoot) {
      const addBtn = findClickableByNorm(["addnewclientbasicinformation", "addnewclient", "addclient"]);
      if (addBtn) {
        setStatus("Opening '+ ADD NEW CLIENT BASIC INFORMATION'...");
        await savePendingTask("FILL_CLIENT");
        addBtn.setAttribute("data-ins-main-click", "1");
        const clicked = await mainWorldClickByNorm(["addnewclientbasicinformation", "addnewclient", "addclient"]);
        if (!clicked) addBtn.click();
        for (let i = 0; i < 14; i++) {
          await wait(250);
          formRoot = findAddClientContainer();
          if (formRoot) {
            await clearPendingTask();
            break;
          }
        }
      } else if (!window.location.href.includes("AdminClientBasicInformation.aspx")) {
        setStatus("Navigating to Client Master page...");
        showToast("Opening Client Master page...");
        await savePendingTask("FILL_CLIENT");
        window.location.href = "https://mineinsu.com/backend/AdminClientBasicInformation.aspx";
        return;
      }
    }

    if (!formRoot) {
      showToast("Opening New Client page / popup — skipped search filter boxes.");
      setStatus("Click '+ ADD NEW CLIENT BASIC INFORMATION' to open form (will auto-fill if open).");
      return;
    }

    let filled = 0;
    const isNaPlaceholder = (v) => /^(?:n\/?a|not\s*applicable|nil|none|-+|\s*)$/i.test(String(v || "").trim());
    const cleanPhone = isNaPlaceholder(ag.phone) ? "" : String(ag.phone || "").trim();
    const cleanEmail = isNaPlaceholder(ag.email) ? "" : String(ag.email || "").trim();
    const clNameEl = findFieldByLabel(["Insured Name", "Client Name"], "input", formRoot);
    const clMobEl = findFieldByLabel(["Mobile Number", "Mobile No"], "input", formRoot);
    const clMailEl = findFieldByLabel(["Email Id", "Email"], "input", formRoot);
    if (setInputVal(clNameEl, f.client_name)) filled++;
    if (cleanPhone && setInputVal(clMobEl, cleanPhone)) filled++;
    if (cleanEmail && setInputVal(clMailEl, cleanEmail)) filled++;

    if ((autoSaveClient || forceAutoSave) && filled >= 1) {
      const missingClient = [];
      const nv = String(clNameEl?.value || "").trim();
      if (!nv || nv.length < 3 || /^pending$/i.test(nv)) missingClient.push({ el: clNameEl, name: "Client Name" });
      if (missingClient.length > 0) {
        const first = missingClient[0];
        if (first.el) {
          first.el.scrollIntoView({ behavior: "smooth", block: "center" });
          first.el.style.outline = "2px solid #f59e0b";
          first.el.focus();
        }
        const names = missingClient.map((m) => m.name).join(", ");
        setStatus(`🛡️ Client Verify Guard held Save — missing/invalid: ${names}`);
        showToast(`🛡️ Client Save blocked: ${names}`, true);
        return;
      }
      await wait(280);
      const saveBtn = findClientSaveButton(formRoot);
      if (saveBtn) {
        setStatus(`Filled ${filled}/3 fields! Verified ✅ Auto-saving client & fetching Group Code...`);
        await savePendingTask("AUTO_CAPTURE_GROUP_CODE");
        saveBtn.setAttribute("data-ins-main-click", "1");
        await mainWorldClickByNorm(["saveclient", "savebasic", "save", "submit"]);
        await waitAndCaptureClientCodeAfterSave();
        return;
      }
    }

    setStatus(`Filled ${filled}/3 New Client fields! Save it, then click 'Capture Group Code'.`);
    showToast(`Filled ${filled}/3 New Client fields!`);
  }

  function captureClientGroupCode({ quiet = false } = {}) {
    if (!activeCase) {
      if (!quiet) showToast("No active policy loaded.", true);
      return false;
    }
    const targetName = norm(activeCase.fields?.client_name);
    const tables = Array.from(document.querySelectorAll("table"));

    for (const tbl of tables) {
      const headers = Array.from(tbl.querySelectorAll("th")).map((th) => norm(th.textContent));
      const idxClient = headers.findIndex((h) => h.includes("clientname"));
      const idxGroup = headers.findIndex((h) => h.includes("groupcode"));
      if (idxClient === -1 || idxGroup === -1) continue;

      const rows = Array.from(tbl.querySelectorAll("tbody tr, tr")).slice(1);
      for (const tr of rows) {
        const tds = Array.from(tr.querySelectorAll("td"));
        if (tds.length <= Math.max(idxClient, idxGroup)) continue;
        const cName = norm(tds[idxClient].textContent);
        const gCode = (tds[idxGroup].textContent || "").trim();
        if (!gCode) continue;
        const matches =
          cName === targetName ||
          (targetName.length >= 6 && (cName.includes(targetName.slice(0, 10)) || targetName.includes(cName.slice(0, 10))));
        if (matches) {
          tr.style.outline = "2px solid #10b981";
          const capturedFileId = activeCase.file_id;
          safeSendMessage(
            { type: "SAVE_CLIENT_CODE", payload: { file_id: capturedFileId, group_code: gCode } },
            async (resp) => {
              if (resp?.ok) {
                activeCase.client_group_code = gCode;
                const localMatch = allCases.find((x) => x.file_id === capturedFileId);
                if (localMatch) localMatch.client_group_code = gCode;

                const bState = await getBatchClientState();
                if (bState && bState.active) {
                  bState.done = (bState.done || 0) + 1;
                  await setBatchClientState(bState);
                  showToast(`✅ #${activeCase.case_seq || 1} Group Code ${gCode} saved! Moving to next client...`);
                  setTimeout(() => advanceBatchClientLoop(bState), 450);
                  return;
                }

                selectedStepTab = "PAGE1";
                renderPanelBody();
                setStatus(`✅ Captured recent Group Code ${gCode}! Ready on Policy Purchase GI.`);
                showToast(`✅ Group Code: ${gCode}`);
              }
            }
          );
          return true;
        }
      }
    }

    if (!quiet) showToast("Matching client row not found in table yet. Save client first.", true);
    return false;
  }

  // ── STEP 2: POLICY PURCHASE GI (Page 1 & Page 2) ────────────────────────
  async function fillPolicyPage1() {
    if (!activeCase) return showToast("No active policy loaded.", true);
    const f = activeCase.fields || {};

    // If still on Policy Purchase GI List page, click "+ Add New GI Policy" & auto-fill once Page 1 loads!
    if (!findFieldByLabel(["Policy Number"], "input")) {
      const addPolBtn = findClickableByNorm(["addnewgipolicy", "addnewpolicy"]);
      if (addPolBtn) {
        setStatus("Opening '+ Add New GI Policy'...");
        await savePendingTask("FILL_PAGE1");
        await mainWorldClickByNorm(["addnewgipolicy", "addnewpolicy"]);
        return;
      }
    }

    let count = 0;
    setStatus("Filling Page 1 (picking Client, Agency, Company, BA Name, Product & Dates)...");

    // 1. Insured Name autocomplete (types digit-by-digit; waits 5s ONCE; continues filling rest if missed)
    const insuredInp = findFieldByLabel(["Insured Name"], "input");
    const clientPicked = await fillAndPickClientAutocomplete(insuredInp, activeCase.client_group_code, f.client_name);
    if (clientPicked) count++;
    else showToast("⚠️ Client Name dropdown did not appear in 5s — filling remaining fields. Please select Client Name!", true);

    // 2. Policy Type & Policy Number
    if (await selectDropdownSmart(findFieldByLabel(["Policy Type"], "select"), activeCase.policy_type || "Fresh")) count++;
    if (setInputVal(findFieldByLabel(["Policy Number"], "input"), f.policy_no)) count++;

    // 3. Agency Name, Company Name (dynamic progressive search: 1st brand word -> narrow -> final/exact match), BA Name (TPA)
    if (await selectDropdownSmart(findFieldByLabel(["Agency Name"], "select"), f.intermediary)) count++;
    const compCandidates = getCompanyCandidates(f.ins_com);
    const brandWord = (String(f.ins_com || "").split(/\s+/)[0] || "").trim();
    const compQueries = [];
    if (brandWord && brandWord.toLowerCase() !== "the") compQueries.push(brandWord);
    if (compCandidates[1] && !compQueries.includes(compCandidates[1])) compQueries.push(compCandidates[1]);
    if (compCandidates[2] && !compQueries.includes(compCandidates[2])) compQueries.push(compCandidates[2]);
    if (await selectDropdownSmart(findFieldByLabel(["Company Name"], "select"), compCandidates, compQueries)) count++;
    const baCtrl = findFieldByLabel(["BA Name"], "select,input");
    if (await selectDropdownSmart(baCtrl, activeCase.tpa_code, activeCase.tpa_code)) count++;

    // Helper: wait cleanly (without mutating .value prematurely) & select Health Insurance Sub Type
    const subTypeLabels = ["Insurance Sub Type", "Sub Type", "Policy Sub Type", "Plan Type", "Cover Type"];
    const getSubTypeSelectedText = (sel) => {
      if (!sel || sel.selectedIndex < 0) return "";
      return String(sel.options[sel.selectedIndex]?.textContent || "").trim();
    };
    const isUnselectedSubTypeText = (txt) => {
      const t = String(txt || "").trim().toLowerCase();
      return !t || t === "-select-" || t === "select" || t.startsWith("--select") || t.includes("select ");
    };
    const hasMatchingSubOption = (sel, candidates) => {
      if (!sel || !sel.options) return false;
      for (const opt of sel.options) {
        const txt = String(opt.textContent || "").trim();
        if (isUnselectedSubTypeText(txt)) continue;
        if (scoreOptionMatch(txt, opt.value || "", candidates) >= 35) return true;
      }
      return false;
    };
    const isSubTypeControlVisible = (sel) => {
      if (!sel) return false;
      if (isVisible(sel)) return true;
      const s2 = sel.nextElementSibling?.classList?.contains("select2")
        ? sel.nextElementSibling
        : sel.parentElement?.querySelector(".select2-container");
      return Boolean(s2 && isVisible(s2));
    };
    const pickHealthSubType = async (subTypeValue) => {
      const wantIndividual = /individual/i.test(String(subTypeValue || ""));
      const subCandidates = wantIndividual
        ? ["Individual", "Family Individual", "Single"]
        : ["Family Floater", "Floater", "Family"];
      const subSearchQueries = wantIndividual
        ? ["Individual", "Family Individual"]
        : ["Family Floater", "Floater"];
      const matchesIntent = (txt) => {
        if (isUnselectedSubTypeText(txt)) return false;
        return wantIndividual
          ? /individual|single/i.test(txt)
          : /floater|family/i.test(txt) && !/individual/i.test(txt);
      };

      let subSel = findFieldByLabel(subTypeLabels, "select");
      for (let i = 0; i < 24; i++) {
        subSel = findFieldByLabel(subTypeLabels, "select");
        if (subSel && isSubTypeControlVisible(subSel) && hasMatchingSubOption(subSel, subCandidates)) break;
        await wait(180);
      }
      if (!subSel || !hasMatchingSubOption(subSel, subCandidates)) return false;

      let ok = await selectDropdownSmart(subSel, subCandidates, subSearchQueries, 35);
      let curText = getSubTypeSelectedText(subSel);
      if (!matchesIntent(curText)) {
        await wait(300);
        subSel = findFieldByLabel(subTypeLabels, "select") || subSel;
        ok = await selectDropdownSmart(subSel, subCandidates, subSearchQueries, 35);
        curText = getSubTypeSelectedText(subSel);
      }
      return Boolean(ok && matchesIntent(curText));
    };

    // 4. Insurance Type & Product Name (2W/4W auto rules + learned map fallback)
    const insTypeSel = findFieldByLabel(["Insurance Type"], "select");
    const prodRule = resolvePortalProductRule(activeCase);
    if (prodRule.insuranceType && insTypeSel) {
      if (await selectDropdownSmart(insTypeSel, prodRule.insuranceType, prodRule.insuranceType)) count++;
      if (prodRule.insuranceSubType) {
        if (await pickHealthSubType(prodRule.insuranceSubType)) count++;
      }
      if (prodRule.productName) {
        // Wait dynamically for Product Name options to load after Insurance Type changes
        let prodSel = findFieldByLabel(["Product Name"], "select");
        for (let i = 0; i < 16; i++) {
          await wait(160);
          prodSel = findFieldByLabel(["Product Name"], "select");
          if (prodSel && selectOptionFuzzy(prodSel, [prodRule.productName])) break;
        }
        if (prodSel && (await selectDropdownSmart(prodSel, prodRule.productName, prodRule.productName))) count++;
      }
      // Health/Travel: allow portal tax/GST mode to settle BEFORE filling premiums (prevents false 18% GST)
      if (prodRule.isHealthOrTravel) {
        await wait(450);
        // Post-Product Name re-verification guard: MineInsu sometimes resets Insurance Sub Type back to -Select-
        if (prodRule.insuranceSubType) {
          const recheckSubSel = findFieldByLabel(subTypeLabels, "select");
          if (recheckSubSel && isUnselectedSubTypeText(getSubTypeSelectedText(recheckSubSel))) {
            await pickHealthSubType(prodRule.insuranceSubType);
            await wait(250);
          }
        }
      }
    }

    // Always bind Product learner for Commercial/Health/SME manual selections
    const prodSelBound = findFieldByLabel(["Product Name"], "select");
    const subSelBound = findFieldByLabel(subTypeLabels, "select");
    const savePortalMappingFromDom = () => {
      const itText = insTypeSel?.options?.[insTypeSel.selectedIndex]?.textContent?.trim() || "";
      const pnText = prodSelBound?.options?.[prodSelBound.selectedIndex]?.textContent?.trim() || "";
      const curSubSel = findFieldByLabel(subTypeLabels, "select") || subSelBound;
      const stText = getSubTypeSelectedText(curSubSel);
      if (itText && pnText && !pnText.toLowerCase().includes("select")) {
        const payload = {
          ins_com: f.ins_com,
          prod: f.prod,
          sub_product: f.sub_product,
          insurance_type: itText,
          product_name: pnText
        };
        if (stText && !isUnselectedSubTypeText(stText)) {
          payload.insurance_sub_type = stText;
        }
        safeSendMessage({
          type: "SAVE_PORTAL_MAPPING",
          payload
        });
      }
    };
    if (insTypeSel && prodSelBound && !prodSelBound.dataset.insBound) {
      prodSelBound.dataset.insBound = "1";
      prodSelBound.addEventListener("change", savePortalMappingFromDom);
    }
    if (insTypeSel && subSelBound && !subSelBound.dataset.insSubBound) {
      subSelBound.dataset.insSubBound = "1";
      subSelBound.addEventListener("change", savePortalMappingFromDom);
    }

    // 5. Indian DD-MMM-YYYY Dates (set Login Date, then Period From, wait, then Period To — and re-verify!)
    const loginDt = f.login_date || activeCase.mail_date || todayPortalDate();
    const loginEl = findFieldByLabel(["Login Date"], "input");
    const fromEl = findFieldByLabel(["Period From"], "input") || findFieldByLabel(["Start Date"], "input");
    const toEl = findFieldByLabel(["Period To"], "input") || findFieldByLabel(["End Date"], "input");

    if (await setPortalDateSmart(loginEl, loginDt)) count++;
    if (await setPortalDateSmart(fromEl, f.start_date)) {
      count++;
      await wait(280);
    }
    if (await setPortalDateSmart(toEl, f.expiry)) count++;

    // 6. Premiums, Add-On (for SA OD when Net > Basic OD), NCB, Discount
    const odNum = parseFloat(String(f.od || "0").replace(/,/g, "")) || 0;
    const netNum = parseFloat(String(f.net_amount || "0").replace(/,/g, "")) || 0;
    const subLow = String(f.sub_product || "").toLowerCase();
    const addOnVal = subLow.includes("sa od") && netNum > odNum + 1 ? String(Math.round(netNum - odNum)) : "";
    const basicPremVal = (f.prod === "Health" || f.prod === "SME") ? (f.od || f.net_amount || "0") : (f.od || "0");

    if (setInputVal(findFieldByLabel(["Basic/OD Premium", "Basic Premium"], "input"), basicPremVal)) count++;
    const tpInpEl = findFieldByLabel(["TP Premium"], "input");
    if (setInputVal(tpInpEl, f.tp || "0")) count++;
    if (prodRule.isGcvTp && tpInpEl) {
      const tpRow = tpInpEl.closest("tr, .row, .form-group, div") || tpInpEl.parentElement;
      const gcv5Cb = Array.from(document.querySelectorAll("input[type='checkbox']"))
        .filter((cb) => isVisible(cb) && !cb.closest("#ins-mineinsu-panel"))
        .find((cb) => {
          const lblTxt = ((cb.closest("label, div, td")?.textContent) || "").toLowerCase();
          return lblTxt.includes("5%") && (tpRow?.contains(cb) || lblTxt.includes("tp") || lblTxt.includes("5%"));
        });
      if (gcv5Cb && !gcv5Cb.checked) {
        gcv5Cb.click();
        await wait(180);
      }
    }
    if (addOnVal && setInputVal(findFieldByLabel(["Add On Cover", "Add-On Cover", "Addon Cover"], "input"), addOnVal)) count++;
    if (setInputVal(findFieldByLabel(["NCB"], "input"), f.ncb)) count++;
    const discEl = findFieldByLabel(["Discount"], "input");
    if (discEl) {
      const discVal = String(f.discount || "").trim();
      if (discVal && !/^(?:no\s*idea|pending|blank|na|n\/a|-)$/i.test(discVal)) {
        if (setInputVal(discEl, discVal)) count++;
      }
    }

    // 7. Payment Details
    const payMode = (f.payment_mode || "ONLINE").toUpperCase();
    if (await selectDropdownSmart(findFieldByLabel(["Payment Type"], "select"), payMode === "CHEQUE" ? "Cheque" : "Online")) count++;
    if (payMode === "CHEQUE") {
      await setPortalDateSmart(findFieldByLabel(["Payment Date"], "input"), f.chq_date);
      setInputVal(findFieldByLabel(["Payment. No", "Payment No"], "input"), f.chq_no);
      setInputVal(findFieldByLabel(["Bank & Branch Name"], "input"), f.bank_name);
    }

    await wait(300);
    // Final date safeguard: ensure Period From & Period To were never reset back to Today
    const expFrom = formatPortalDate(f.start_date);
    const expTo = formatPortalDate(f.expiry);
    if (fromEl && expFrom && fromEl.value !== expFrom) {
      await setPortalDateSmart(fromEl, f.start_date);
      await wait(200);
    }
    if (toEl && expTo && toEl.value !== expTo) {
      await setPortalDateSmart(toEl, f.expiry);
    }
    const fpEl = findFieldByLabel(["Final Premium"], "input");
    const portalFp = fpEl ? Math.round(parseFloat(fpEl.value || "0")) : 0;
    const pdfTot = Math.round(parseFloat(f.total_pre || "0"));
    const maxDiff = Math.max(0, Number(extSettings.amountGuardMaxDiff ?? 3) || 0);
    const diffAmt = Math.abs(portalFp - pdfTot);
    const fpMatches = !extSettings.amountGuardEnabled || !portalFp || !pdfTot || diffAmt <= maxDiff;
    if (portalFp > 0) {
      chrome.storage.local.set({
        lastPortalFinalPremium: { file_id: activeCase.file_id, portalFp, pdfTot, ts: Date.now() }
      }).catch(() => {});
    }

    if (!clientPicked) {
      setStatus(`⚠️ CLIENT NAME NEEDS TO BE SELECTED BY USER! (${count} other fields filled — pick Client Name in form.)`);
      showToast("⚠️ Client Name needs to be selected manually!", true);
      return;
    }

    const prodSelEnd = findFieldByLabel(["Product Name"], "select");
    const prodTxtEnd = prodSelEnd?.options[prodSelEnd.selectedIndex]?.textContent?.trim().toLowerCase() || "";
    const productMissing = prodSelEnd && (!prodSelEnd.value || prodTxtEnd.includes("select"));
    if (productMissing) {
      prodSelEnd.scrollIntoView({ behavior: "smooth", block: "center" });
      prodSelEnd.style.outline = "2px solid #f59e0b";
      prodSelEnd.style.boxShadow = "0 0 0 4px rgba(245, 158, 11, 0.45)";
      const s2 = prodSelEnd.nextElementSibling?.classList?.contains("select2")
        ? prodSelEnd.nextElementSibling.querySelector(".select2-selection")
        : null;
      if (s2) {
        s2.dispatchEvent(new MouseEvent("mousedown", { bubbles: true, cancelable: true }));
        s2.click();
      } else {
        prodSelEnd.focus();
        if (typeof prodSelEnd.showPicker === "function") {
          try { prodSelEnd.showPicker(); } catch { prodSelEnd.click(); }
        } else {
          prodSelEnd.click();
        }
      }
      setStatus(`⚠️ Product Name not auto-filled (${count} other fields filled) — pick Product Name highlighted in amber.`);
      showToast("⚠️ Select Product Name manually (highlighted in amber)!", true);
      return;
    }

    if (portalFp && pdfTot) {
      setStatus(
        fpMatches
          ? `Page 1 filled (${count} fields). Final Premium ₹${portalFp} == PDF ₹${pdfTot} ✅.`
          : `Page 1 filled (${count} fields). ⚠ Portal ₹${portalFp} != PDF ₹${pdfTot} — verify before Next!`
      );
    } else {
      setStatus(`Page 1 filled (${count} fields). Verify Client/Company/Product, then click Next.`);
    }

    showToast(`Filled ${count} fields on Page 1!`);

    if (extSettings.autoNextPage1) {
      if (!enforcePage1MandatoryGuard("Auto-Next")) return;
      if (!fpMatches) {
        showToast(`⚠ Held Auto-Next on Page 1: Portal ₹${portalFp} != PDF ₹${pdfTot}`, true);
        return;
      }
      setStatus("⚡ Auto-clicking Next (Page 1 -> Page 2)...");
      await wait(350);
      await savePendingTask("FILL_PAGE2");
      await mainWorldClickByNorm(["next"], { preferBottom: true });
      for (let i = 0; i < 20; i++) {
        await wait(180);
        if (isPage2Visible()) {
          await clearPendingTask();
          selectedStepTab = "PAGE2";
          renderPanelBody();
          await fillPolicyPage2();
          return;
        }
      }
    }
  }

  async function fillHealthMembersPage2(f) {
    const members = Array.isArray(f.health_members) ? f.health_members : [];
    if (members.length === 0) return 0;

    const findHealthEntryRow = () => {
      const addBtns = Array.from(document.querySelectorAll("button, input[type='button'], input[type='submit'], a"))
        .filter((el) => isVisible(el) && !el.closest("#ins-mineinsu-panel"))
        .filter((el) => {
          const t = (el.value || el.innerText || el.textContent || "").replace(/\s+/g, " ").trim().toLowerCase();
          return t === "add" || t === "+ add" || t === "add member" || t === "add row";
        });
      for (const btn of addBtns) {
        const row = btn.closest("tr");
        if (!row) continue;
        const inputs = Array.from(row.querySelectorAll("input[type='text'], input[type='number'], input:not([type])"));
        const selects = Array.from(row.querySelectorAll("select"));
        if (inputs.length >= 2 && (selects.length >= 1 || inputs.length >= 3)) {
          const tbl = row.closest("table");
          const ths = tbl ? Array.from(tbl.querySelectorAll("th")).map((t) => norm(t.textContent)) : [];
          let nameInp = inputs[0];
          let ageInp = inputs[3] || inputs[2] || inputs[1];
          if (ths.length >= 4) {
            const cells = Array.from(row.querySelectorAll("td"));
            const idxName = ths.findIndex((h) => h.includes("membername") || h === "name");
            const idxAge = ths.findIndex((h) => h === "age" || h.includes("age"));
            const idxRel = ths.findIndex((h) => h.includes("relation"));
            if (idxName >= 0 && cells[idxName]?.querySelector("input")) nameInp = cells[idxName].querySelector("input");
            if (idxAge >= 0 && cells[idxAge]?.querySelector("input")) ageInp = cells[idxAge].querySelector("input");
            const relSel = idxRel >= 0 && cells[idxRel]?.querySelector("select") ? cells[idxRel].querySelector("select") : selects[0];
            return { row, nameInp, ageInp, relSel, addBtn: btn };
          }
          return { row, nameInp, ageInp, relSel: selects[0], addBtn: btn };
        }
      }
      return null;
    };

    const getAddedMembersText = () => {
      const tbls = Array.from(document.querySelectorAll("table")).filter((t) => !t.closest("#ins-mineinsu-panel"));
      return tbls
        .filter((t) => (t.innerText || "").toLowerCase().includes("family member"))
        .map((t) => norm(t.innerText))
        .join(" ");
    };

    let added = 0;
    for (const m of members) {
      const mName = String(m.name || "").trim();
      if (!mName) continue;
      if (getAddedMembersText().includes(norm(mName))) {
        continue;
      }
      const entry = findHealthEntryRow();
      if (!entry) break;
      setInputVal(entry.nameInp, mName);
      if (m.age) setInputVal(entry.ageInp, String(m.age));
      const rel = String(m.relation || "Self").trim();
      await selectDropdownSmart(entry.relSel, [rel, rel === "Spouse" ? "Wife" : rel], rel);
      await wait(120);
      entry.addBtn.setAttribute("data-ins-main-click", "1");
      await new Promise((resolve) => {
        safeSendMessage({ type: "MAIN_WORLD_CLICK", needles: [] }, () => {
          entry.addBtn.removeAttribute("data-ins-main-click");
          resolve();
        });
      });
      for (let t = 0; t < 12; t++) {
        await wait(220);
        if (getAddedMembersText().includes(norm(mName))) break;
      }
      added++;
      await wait(150);
    }
    return added;
  }

  async function fillPolicyPage2() {
    if (!activeCase) return showToast("No active policy loaded.", true);
    const f = activeCase.fields || {};

    // If user is still on Page 1, automatically click Next (or Policy Related Information tab), wait for Page 2, then fill!
    if (!isPage2Visible()) {
      const hasNext = Boolean(findClickableByNorm(["next"], { preferBottom: true }) || findClickableByNorm(["policyrelatedinformation"]));
      if (hasNext) {
        setStatus("Clicking 'Next' to load Page 2...");
        await savePendingTask("FILL_PAGE2");
        const clickedNext = await mainWorldClickByNorm(["next"], { preferBottom: true });
        if (!clickedNext) {
          await mainWorldClickByNorm(["policyrelatedinformation"]);
        }
        for (let i = 0; i < 22; i++) {
          await wait(160);
          if (isPage2Visible()) {
            await clearPendingTask();
            break;
          }
        }
      }
      if (!isPage2Visible()) {
        showToast("Navigating to Page 2 — will auto-fill if page reloads.");
        return;
      }
      selectedStepTab = "PAGE2";
      renderPanelBody();
    }

    let count = 0;

    // User requirement: skip the first IDV DETAILS section (Vehicle Value) and fill ONLY TOTAL IDV / SA*
    const idvVal = (f.sub_product || "").toLowerCase().includes("tp") ? "0" : (f.sum_idv || "0");
    const rule = resolvePortalProductRule(activeCase);
    const isHealthCase = f.prod === "Health";

    if (isHealthCase) {
      const mAdded = await fillHealthMembersPage2(f);
      count += mAdded;
      if (mAdded > 0) {
        setStatus("⏳ Waiting 1s after final member added before filling TOTAL IDV / SA*...");
        await wait(1000);
      }
      if (setInputVal(findFieldByLabel(["TOTAL IDV / SA", "Total SA / IDV"], "input"), idvVal)) count++;
    } else {
      if (setInputVal(findFieldByLabel(["TOTAL IDV / SA", "Total SA / IDV"], "input"), idvVal)) count++;
    }

    if (f.prod === "Motor" || f.prod === "Commercial") {
      const makeSel = findFieldByLabel(["Make"], "select");
      const modelSel = findFieldByLabel(["Model"], "select");

      // User rules + portal_vehicle_map exact resolver:
      // Prefer server-resolved f.portal_make / f.portal_model (from 109 MineInsu Makes master JSON),
      // falling back to Honda/Hero Honda portal rules when portal_make is absent.
      const mkNorm = norm(f.make);
      const mdNorm = norm(f.model);
      const pMake = String(activeCase.portal_mapping?.portal_make || f.portal_make || "").trim();
      const pModel = String(activeCase.portal_mapping?.portal_model || f.portal_model || "").trim();
      const isHeroHondaTw = rule.is2W && mkNorm === "herohonda";
      const isHondaTw = rule.is2W && !isHeroHondaTw && mkNorm.includes("honda");
      let makeCandidates = pMake ? [pMake, f.make] : [f.make];
      let makePreferred = pMake || f.make;
      if (!pMake) {
        if (isHondaTw) {
          makeCandidates = ["HONDA SCOOTER", "HONDA SCOOTERS", f.make];
          makePreferred = "HONDA SCOOTER";
        } else if (isHeroHondaTw) {
          if (mdNorm === "passion") {
            makeCandidates = ["HERO HONDA", "HERO MOTO CORP"];
            makePreferred = "HERO HONDA";
          } else {
            makeCandidates = ["HERO MOTO CORP", "HERO HONDA"];
            makePreferred = "HERO MOTO CORP";
          }
        }
      }

      const rawModel = pModel || String(f.model || "").trim();
      const modWords = rawModel.split(/\s+/).filter(Boolean);
      const modelCandidates = pModel ? [pModel, String(f.model || "").trim()] : [rawModel];
      if (!pModel) {
        if (modWords.length >= 2) modelCandidates.push(modWords.slice(0, 2).join(" "));
        if (modWords.length >= 1 && modWords[0].length >= 3) modelCandidates.push(modWords[0]);
      }

      if (await selectDropdownSmart(makeSel, makeCandidates, makePreferred, 70)) {
        count++;
        for (let i = 0; i < 15; i++) {
          await wait(160);
          const mSelNow = findFieldByLabel(["Model"], "select");
          if (mSelNow && selectOptionFuzzy(mSelNow, modelCandidates, 70)) break;
        }
        if (await selectDropdownSmart(modelSel, modelCandidates, rawModel, 70)) count++;
      }

      if (await selectDropdownSmart(findFieldByLabel(["Fuel Type"], "select"), f.portal_fuel || f.fuel)) count++;
      if (setInputVal(findFieldByLabel(["Registration No"], "input"), f.reg_no)) count++;
      if (setInputVal(findFieldByLabel(["MFG Year"], "input"), f.mfg_year)) count++;
      if (setInputVal(findFieldByLabel(["Cubic Capacity"], "input"), f.cc)) count++;
      if (setInputVal(findFieldByLabel(["Engine Number"], "input"), f.engine_no)) count++;
      if (setInputVal(findFieldByLabel(["Chasis Number", "Chassis Number"], "input"), f.chassis_no)) count++;
    }

    setStatus(`Page 2 filled (${count} fields). On Page 3 upload from Downloads/insurance_cases_v4/${activeCase.attachment_folder || ""}/`);
    showToast(`Filled ${count} fields on Page 2!`);

    if (extSettings.autoNextPage2) {
      if (!enforcePage2MandatoryGuard("Auto-Next")) return;
      setStatus("⚡ Auto-clicking Next (Page 2 -> Page 3 Document Upload)...");
      await wait(350);
      if (extSettings.autoUploadPage3) {
        await savePendingTask("UPLOAD_PAGE3");
      }
      await mainWorldClickByNorm(["next"], { preferBottom: true });
      for (let i = 0; i < 20; i++) {
        await wait(200);
        if (isPage3Visible()) {
          await clearPendingTask();
          selectedStepTab = "PAGE3";
          renderPanelBody();
          if (extSettings.autoUploadPage3) {
            await uploadPage3Documents();
          }
          return;
        }
      }
    }
  }

  // ── STEP 3: TOP 50 RECORDS -> VERIFIED UNIQUE ID CAPTURE ────────────────
  function findVerifiedUniqueIdRow() {
    if (!activeCase) return null;
    const f = activeCase.fields || {};
    const targetPol = norm(f.policy_no);
    if (!targetPol) return null;

    const expPortal = norm(formatPortalDate(f.expiry));
    const nameTokens = String(f.client_name || "")
      .toLowerCase()
      .split(/\s+/)
      .filter((w) => w.length >= 3);
    const targetReg = norm(f.reg_no);
    const targetTot = Math.round(parseFloat(String(f.total_pre || "0").replace(/,/g, "")) || 0);
    const targetNet = Math.round(parseFloat(String(f.net_amount || "0").replace(/,/g, "")) || 0);

    const matches = [];
    const tables = Array.from(document.querySelectorAll("table"));
    for (const tbl of tables) {
      const headers = Array.from(tbl.querySelectorAll("th")).map((th) => norm(th.textContent));
      const idxPol = headers.findIndex((h) => h.includes("policyno"));
      const idxUid = headers.findIndex((h) => h.includes("uniqueid"));
      if (idxPol === -1 || idxUid === -1) continue;

      const idxExp = headers.findIndex((h) => h.includes("expirydate") || h === "expiry");
      const idxName = headers.findIndex((h) => h.includes("insuredname") || h.includes("clientname"));
      const idxReg = headers.findIndex((h) => h.includes("regno") || h.includes("registration"));
      const idxPrem = headers.findIndex((h) => h.includes("premium"));

      const rows = Array.from(tbl.querySelectorAll("tbody tr, tr")).slice(1);
      for (const tr of rows) {
        const tds = Array.from(tr.querySelectorAll("td"));
        if (tds.length <= Math.max(idxPol, idxUid)) continue;
        const rowPol = norm(tds[idxPol].textContent);
        const uid = (tds[idxUid].textContent || "").trim();
        if (rowPol !== targetPol || !uid) continue;

        const passed = ["Policy No"];
        const failed = [];

        if (idxExp >= 0 && expPortal && tds[idxExp]) {
          const rowExp = norm(formatPortalDate(tds[idxExp].textContent) || tds[idxExp].textContent);
          if (rowExp === expPortal) passed.push("Expiry");
          else if (rowExp) failed.push(`Expiry (${tds[idxExp].textContent.trim()} != ${formatPortalDate(f.expiry)})`);
        }

        if (idxName >= 0 && nameTokens.length > 0 && tds[idxName]) {
          const rowNameLow = (tds[idxName].textContent || "").toLowerCase();
          const hitWords = nameTokens.filter((w) => rowNameLow.includes(w));
          if (hitWords.length >= Math.min(2, nameTokens.length)) passed.push("Name");
          else failed.push(`Name (${tds[idxName].textContent.trim()})`);
        }

        if (idxReg >= 0 && targetReg && tds[idxReg]) {
          const rowReg = norm(tds[idxReg].textContent);
          if (rowReg === targetReg) passed.push("Reg No");
          else if (rowReg) failed.push(`Reg (${tds[idxReg].textContent.trim()})`);
        }

        if (idxPrem >= 0 && (targetTot > 0 || targetNet > 0) && tds[idxPrem]) {
          const rowPrem = Math.round(parseFloat(String(tds[idxPrem].textContent || "0").replace(/[^0-9.]/g, "")) || 0);
          if (rowPrem > 0) {
            const okTot = targetTot > 0 && Math.abs(rowPrem - targetTot) <= 5;
            const okNet = targetNet > 0 && Math.abs(rowPrem - targetNet) <= 5;
            if (okTot || okNet) passed.push(`₹${rowPrem}`);
            else failed.push(`Premium (₹${rowPrem} != ₹${targetTot || targetNet})`);
          }
        }

        matches.push({ tr, uid, passed, failed, score: passed.length * 10 - failed.length * 25 });
      }
    }

    if (matches.length === 0) return null;
    matches.sort((a, b) => b.score - a.score);
    return matches[0];
  }

  async function captureUniqueIdFromTable({ autoTriggerTop50 = true } = {}) {
    if (!activeCase) return showToast("No active policy loaded.", true);
    const f = activeCase.fields || {};
    const targetPol = norm(f.policy_no);
    if (!targetPol) return showToast("Active case has no Policy No to match.", true);

    let hit = findVerifiedUniqueIdRow();
    if (!hit && autoTriggerTop50) {
      const top50Btn = findClickableByNorm(["viewtop50records", "viewtop50", "top50records", "viewlast50records", "viewlast50"]);
      if (top50Btn) {
        setStatus("⏳ Clicking 'View Top 50 / Last 50 Records' & fetching Unique ID...");
        await savePendingTask("CAPTURE_UNIQUE_ID");
        top50Btn.setAttribute("data-ins-main-click", "1");
        await mainWorldClickByNorm(["viewtop50records", "viewtop50", "top50records", "viewlast50records", "viewlast50"]);

        for (let i = 0; i < 18; i++) {
          await wait(400);
          hit = findVerifiedUniqueIdRow();
          if (hit) {
            await clearPendingTask();
            break;
          }
        }
      }
    }

    if (!hit) {
      showToast(`Policy "${f.policy_no}" not found in Top 50 Records yet.`, true);
      setStatus(`Policy "${f.policy_no}" not in visible Top 50 table yet — ensure policy is saved, then click 'Capture Unique ID'.`);
      return false;
    }

    const { tr, uid, passed, failed } = hit;
    if (failed.length >= 2) {
      tr.style.outline = "2px solid #ef4444";
      const errMsg = `⚠ Row found for ${f.policy_no} (ID ${uid}), but cross-check failed: ${failed.join(", ")}!`;
      setStatus(errMsg);
      showToast(errMsg, true);
      return false;
    }

    tr.style.background = "rgba(16, 185, 129, 0.22)";
    tr.style.outline = "2px solid #10b981";
    safeSendMessage(
      {
        type: "SAVE_UNIQUE_ID",
        payload: {
          file_id: activeCase.file_id,
          policy_no: f.policy_no,
          unique_id: uid
        }
      },
      (resp) => {
        if (resp?.ok) {
          const d = resp.data || {};
          const verifiedStr = passed.join(" + ");
          const warnStr = failed.length ? ` (check: ${failed.join(", ")})` : "";
          const statusMsg =
            d.status_message ||
            `✅ #${d.completed_seq || activeCase.case_seq || 1} Verified (${verifiedStr}) → Unique ID ${uid}!${warnStr}`;
          if (d.next_active_file_id) {
            showToast(`✅ Verified (${verifiedStr}) → ID ${uid}! Switched to #${d.next_case_seq}`);
            loadAllAndActive().then(async (nextCase) => {
              const hasGroup = Boolean(String(nextCase?.client_group_code || "").trim());
              selectedStepTab = hasGroup ? "PAGE1" : "CLIENT";
              renderPanelBody();
              setStatus(statusMsg);
              if (hasGroup && extSettings.autoStartNextIfGroupCode) {
                const addPolicyBtn = findClickableByNorm([
                  "addnewgipolicy",
                  "addgipolicy",
                  "addnewpolicy",
                  "addpolicy"
                ]);
                if (addPolicyBtn) {
                  setStatus(`⚡ Group Code ${nextCase.client_group_code} found — opening + Add New GI Policy for #${d.next_case_seq}...`);
                  await savePendingTask("FILL_PAGE1");
                  addPolicyBtn.setAttribute("data-ins-main-click", "1");
                  await mainWorldClickByNorm(["addnewgipolicy", "addgipolicy", "addnewpolicy", "addpolicy"]);
                }
              }
            });
          } else {
            activeCase.unique_id = uid;
            activeCase.completed = true;
            loadAllAndActive().then(() => {
              setStatus(statusMsg);
            });
            showToast(`✅ Verified (${verifiedStr}) → ID ${uid}!`);
          }
        }
      }
    );
    return true;
  }

  function isSelectUnselected(el) {
    if (!el) return false;
    const v = String(el.value || "").trim().toLowerCase();
    const optTxt = (el.options?.[el.selectedIndex]?.textContent || "").trim().toLowerCase();
    const s2 = el.nextElementSibling?.classList?.contains("select2") ? el.nextElementSibling : null;
    const s2Txt = (s2?.querySelector(".select2-selection__rendered")?.textContent || "").trim().toLowerCase();
    const txt = optTxt || s2Txt;
    if (!v || v === "0" || v === "-1" || v === "select") return true;
    const cleanTxt = txt.replace(/[^a-z]/g, "");
    if (!cleanTxt || cleanTxt === "select" || cleanTxt === "pleaseselect" || /^select/.test(cleanTxt)) return true;
    return false;
  }

  function getPage1MissingFields() {
    const missing = [];
    const checkSel = (lbls, labelName) => {
      const el = findFieldByLabel(lbls, "select");
      if (!el) return;
      const s2 = el.nextElementSibling?.classList?.contains("select2") ? el.nextElementSibling : null;
      if (!isVisible(el) && !isVisible(s2)) return;
      if (isSelectUnselected(el)) missing.push({ el, s2, name: labelName, isSelect: true });
    };
    const checkInp = (lbls, labelName) => {
      const el = findFieldByLabel(lbls, "input");
      if (!el || !isVisible(el)) return;
      if (!String(el.value || "").trim()) missing.push({ el, s2: null, name: labelName, isSelect: false });
    };
    checkInp(["Policy Number"], "Policy No");
    checkSel(["Company Name"], "Company Name");
    if (activeCase?.tpa_code) checkSel(["BA Name"], "BA Name");
    checkSel(["Insurance Type"], "Insurance Type");
    checkSel(["Product Name"], "Product Name");
    checkInp(["Period From"], "Period From");
    checkInp(["Period To"], "Period To");
    return missing;
  }

  function enforcePage1MandatoryGuard(actionLabel = "Next") {
    const missing = getPage1MissingFields();
    if (missing.length === 0) return true;
    const first = missing[0];
    const target = first.s2 || first.el;
    target.scrollIntoView({ behavior: "smooth", block: "center" });
    target.style.outline = "2px solid #f59e0b";
    target.style.boxShadow = "0 0 0 4px rgba(245, 158, 11, 0.45)";
    if (first.isSelect && first.s2) {
      const btn = first.s2.querySelector(".select2-selection");
      if (btn) {
        btn.dispatchEvent(new MouseEvent("mousedown", { bubbles: true, cancelable: true }));
        btn.click();
      }
    } else {
      first.el.focus();
    }
    const names = missing.map((m) => m.name).join(", ");
    setStatus(`🛡️ Page 1 Lock Guard blocked ${actionLabel} — missing/Select: ${names}`);
    showToast(`🛡️ Page 1 Guard: ${names} missing!`, true);
    return false;
  }

  function getPage2MissingFields() {
    const missing = [];
    const checkSel = (lbls, labelName) => {
      const el = findFieldByLabel(lbls, "select");
      if (!el) return;
      const s2 = el.nextElementSibling?.classList?.contains("select2") ? el.nextElementSibling : null;
      if (!isVisible(el) && !isVisible(s2)) return;
      if (isSelectUnselected(el)) {
        missing.push({ el, s2, name: labelName, isSelect: true });
      }
    };
    const checkInp = (lbls, labelName) => {
      const el = findFieldByLabel(lbls, "input");
      if (!el || !isVisible(el)) return;
      if (!String(el.value || "").trim()) {
        missing.push({ el, s2: null, name: labelName, isSelect: false });
      }
    };
    checkInp(["TOTAL IDV / SA", "Total SA / IDV"], "TOTAL IDV / SA");
    checkSel(["Make"], "Make");
    checkSel(["Model"], "Model");
    checkSel(["Fuel Type"], "Fuel Type");
    checkInp(["Registration No"], "Registration No");
    checkInp(["MFG Year"], "MFG Year");
    checkInp(["Cubic Capacity"], "Cubic Capacity");
    checkInp(["Engine Number"], "Engine Number");
    checkInp(["Chasis Number", "Chassis Number"], "Chassis Number");
    return missing;
  }

  function enforcePage2MandatoryGuard(actionLabel = "Next") {
    const missing = getPage2MissingFields();
    if (missing.length === 0) return true;
    const first = missing[0];
    const target = first.s2 || first.el;
    target.scrollIntoView({ behavior: "smooth", block: "center" });
    target.style.outline = "2px solid #f59e0b";
    target.style.boxShadow = "0 0 0 4px rgba(245, 158, 11, 0.45)";
    if (first.isSelect && first.s2) {
      const btn = first.s2.querySelector(".select2-selection");
      if (btn) {
        btn.dispatchEvent(new MouseEvent("mousedown", { bubbles: true, cancelable: true }));
        btn.click();
      }
    } else {
      first.el.focus();
    }
    const names = missing.map((m) => m.name).join(", ");
    setStatus(`🛡️ Page 2 Lock Guard blocked ${actionLabel} — missing/Select: ${names}`);
    showToast(`🛡️ Page 2 Guard: ${names} missing!`, true);
    return false;
  }

  // Block manual Next click on Page 1 or Page 2 if any visible mandatory field is blank or "-Select-"
  document.addEventListener("click", (ev) => {
    if (!activeCase || benchmarkRunning || isPage3Visible()) return;
    const btn = ev.target?.closest?.("a, button, input[type='button'], input[type='submit']");
    if (!btn || btn.closest("#ins-mineinsu-panel")) return;
    const lbl = norm(btn.innerText || btn.textContent || btn.value || "");
    if (lbl === "next" || lbl === "saveandnext") {
      const ok = isPage2Visible() ? enforcePage2MandatoryGuard("Next") : enforcePage1MandatoryGuard("Next");
      if (!ok) {
        ev.preventDefault();
        ev.stopPropagation();
        ev.stopImmediatePropagation();
      }
    }
  }, true);

  async function nextPage2AndUpload() {
    if (!activeCase) return showToast("No active policy loaded.", true);
    if (isPage3Visible()) {
      await uploadPage3Documents({ respectAutoSave: true });
      return;
    }
    if (!enforcePage2MandatoryGuard("Next -> Page 3")) return;
    setStatus("➡️ Going Page 2 → Page 3 & running Auto-Upload...");
    await savePendingTask("UPLOAD_PAGE3");
    await mainWorldClickByNorm(["next"], { preferBottom: true });
    for (let i = 0; i < 25; i++) {
      await wait(200);
      if (isPage3Visible()) {
        await clearPendingTask();
        selectedStepTab = "PAGE3";
        renderPanelBody();
        await wait(250);
        await uploadPage3Documents({ respectAutoSave: true });
        return;
      }
    }
  }

  // ── PAGE 3: OPTION A DOCUMENT UPLOAD + OPTIONAL AUTO-SAVE ─────────────────
  function findPage3Radio(targetType) {
    const isPolicy = targetType === "policy";
    const radios = Array.from(document.querySelectorAll("input[type='radio']")).filter(
      (r) => !r.closest("#ins-mineinsu-panel")
    );
    for (const r of radios) {
      const lbls = r.labels ? Array.from(r.labels) : [];
      const vis = isVisible(r) || lbls.some((l) => isVisible(l));
      if (!vis) continue;
      let labelText = lbls.map((l) => l.innerText || l.textContent || "").join(" ");
      if (!labelText && r.nextSibling && r.nextSibling.nodeType === Node.TEXT_NODE) {
        labelText = r.nextSibling.textContent || "";
      }
      if (!labelText) {
        labelText = r.nextElementSibling?.innerText || r.value || "";
      }
      if (!labelText && r.parentElement && r.parentElement.querySelectorAll("input[type='radio']").length === 1) {
        labelText = r.parentElement.innerText || "";
      }
      const low = labelText.trim().toLowerCase();
      if (isPolicy && low.includes("policy") && !low.includes("other")) {
        return { radio: r, label: lbls[0] || null };
      }
      if (!isPolicy && (low.includes("other document") || low.includes("other"))) {
        return { radio: r, label: lbls[0] || null };
      }
    }
    return null;
  }

  function findPage3FileInput() {
    const allInputs = Array.from(document.querySelectorAll("input[type='file']")).filter(
      (el) => !el.closest("#ins-mineinsu-panel")
    );
    return allInputs.find((el) => isVisible(el)) || allInputs[0] || null;
  }

  function findPage3UploadButton() {
    // 1. Direct ASP.NET AjaxFileUpload button (visible in Page 3 screenshot!)
    const ajaxBtn = Array.from(
      document.querySelectorAll(".ajax__fileupload_uploadbutton, [id*='UploadOrCancelButton'], [id*='uploadButton' i]")
    ).find((el) => isVisible(el) && !el.closest("#ins-mineinsu-panel"));
    if (ajaxBtn) return ajaxBtn;

    // 2. Any visible button/input/a/div/span whose trimmed text or label says "upload"
    const btns = Array.from(
      document.querySelectorAll("button, input[type='button'], input[type='submit'], a, div, span")
    ).filter(
      (el) =>
        isVisible(el) &&
        !el.closest("#ins-mineinsu-panel") &&
        (el.tagName !== "INPUT" || el.type === "button" || el.type === "submit") &&
        el.children.length <= 2
    );
    return (
      btns.find((el) => {
        const txt = (el.value || el.innerText || el.textContent || el.title || el.getAttribute("aria-label") || "").trim().toLowerCase();
        if (!txt) return false;
        if (
          txt === "save" ||
          txt === "cancel" ||
          txt.includes("previous") ||
          txt.includes("delete") ||
          txt.includes("remove") ||
          txt.includes("view") ||
          txt.includes("select file")
        ) {
          return false;
        }
        return txt === "upload" || txt === "upload files" || txt === "upload all" || txt === "upload document" || txt === "attach";
      }) || null
    );
  }

  function _parseRgbColor(str) {
    const m = String(str || "").match(/rgba?\(\s*(\d+)\s*,\s*(\d+)\s*,\s*(\d+)/i);
    if (!m) return null;
    return [parseInt(m[1], 10), parseInt(m[2], 10), parseInt(m[3], 10)];
  }

  function _isGreenCss(cssColor) {
    const rgb = _parseRgbColor(cssColor);
    if (!rgb) return false;
    const [r, g, b] = rgb;
    return g >= 75 && g > r + 15 && g > b + 12;
  }

  function _isYellowCss(cssColor) {
    const rgb = _parseRgbColor(cssColor);
    if (!rgb) return false;
    const [r, g, b] = rgb;
    return r >= 150 && g >= 110 && b <= 95;
  }

  function getPage3UploadSnapshot() {
    const rows = Array.from(document.querySelectorAll("table tr")).filter(
      (tr) => isVisible(tr) && !tr.closest("#ins-mineinsu-panel")
    );
    let greenNodes = 0;
    let yellowNodes = 0;
    const greenTexts = [];
    const candidates = Array.from(
      document.querySelectorAll("span, td, a, div, label, li, strong, b, p, .bg-success, .text-success, .badge")
    );
    for (const el of candidates) {
      if (!isVisible(el) || el.closest("#ins-mineinsu-panel")) continue;
      const st = window.getComputedStyle(el);
      const cls = (el.className || "").toString().toLowerCase();
      const inGreen =
        _isGreenCss(st.color) ||
        _isGreenCss(st.backgroundColor) ||
        cls.includes("success") ||
        cls.includes("uploaded");
      const inYellow = _isYellowCss(st.color) || _isYellowCss(st.backgroundColor) || cls.includes("warning");
      if (inYellow && el.children.length <= 2) yellowNodes++;
      if (inGreen && el.children.length <= 2) {
        greenNodes++;
        const t = (el.innerText || el.textContent || "").trim().toLowerCase();
        if (t) greenTexts.push(t);
      }
    }
    const clone = document.body ? document.body.cloneNode(true) : null;
    if (clone) {
      const own = clone.querySelector("#ins-mineinsu-panel");
      if (own) own.remove();
    }
    const txt = ((clone || document.body)?.innerText || "").toLowerCase();
    const okWords = (txt.match(/\b(uploaded|success|completed|100%)\b/g) || []).length;
    const pendingCount = (txt.match(/\(\s*pending\s*\)/g) || []).length;
    return {
      rowsCount: rows.length,
      greenNodes,
      yellowNodes,
      greenTexts,
      okWords,
      pendingCount,
      text: txt
    };
  }

  async function waitForPage3UploadConfirm(beforeSnap, expectedFilenames, timeoutMs = 90000) {
    const startAt = Date.now();
    let deadline = startAt + timeoutMs;
    const hardMaxDeadline = startAt + Math.max(timeoutMs * 2, 180000);
    const nameTokens = (expectedFilenames || [])
      .map((fn) => String(fn || "").toLowerCase().trim())
      .filter(Boolean);
    const beforeGreenJoined = beforeSnap.greenTexts.join(" | ");
    let sawYellow = beforeSnap.yellowNodes > 0;

    while (Date.now() < deadline) {
      await wait(450);
      const cur = getPage3UploadSnapshot();
      if (cur.yellowNodes > beforeSnap.yellowNodes) sawYellow = true;

      const curGreenJoined = cur.greenTexts.join(" | ");
      const filenameIsGreenNow =
        nameTokens.length > 0 &&
        nameTokens.some((tok) => curGreenJoined.includes(tok) && !beforeGreenJoined.includes(tok));
      const newGreenNode = cur.greenNodes > beforeSnap.greenNodes;
      const newRowOrWord = cur.rowsCount > beforeSnap.rowsCount || cur.okWords > beforeSnap.okWords;
      const uploadingStillYellow = sawYellow && cur.yellowNodes > beforeSnap.yellowNodes;
      const pendingCleared = cur.pendingCount === 0;

      // Never abort while MineInsu is actively showing yellow/pending upload progress
      if ((uploadingStillYellow || !pendingCleared) && deadline < hardMaxDeadline) {
        deadline = Math.min(hardMaxDeadline, Math.max(deadline, Date.now() + 15000));
      }

      if (pendingCleared && !uploadingStillYellow && (filenameIsGreenNow || newGreenNode || newRowOrWord)) {
        await wait(450);
        return true;
      }
    }
    return false;
  }

  async function selectPage3Radio(role) {
    const hit = findPage3Radio(role);
    if (!hit) {
      throw new Error(`Could not find "${role === "policy" ? "Policy" : "Other Documents"}" radio option on Page 3`);
    }
    const targetEl = hit.label || hit.radio;
    hit.radio.checked = true;
    targetEl.setAttribute("data-ins-main-click", "1");
    await mainWorldClickByNorm([role === "policy" ? "policy" : "otherdocuments"]);
    hit.radio.checked = true;
    hit.radio.dispatchEvent(new Event("input", { bubbles: true }));
    hit.radio.dispatchEvent(new Event("change", { bubbles: true }));
    await wait(500);
  }

  async function clickUploadBtnSafely() {
    let uploadBtn = null;
    for (let i = 0; i < 8; i++) {
      uploadBtn = findPage3UploadButton();
      if (uploadBtn) break;
      await wait(250);
    }
    if (!uploadBtn) return false;
    uploadBtn.scrollIntoView({ block: "center" });
    uploadBtn.setAttribute("data-ins-main-click", "1");
    const res = await mainWorldClickByNorm(["uploaddocument", "uploadfiles", "upload", "adddocument", "attach"]);
    if (!res) {
      uploadBtn.click();
    }
    return true;
  }

  async function attachFilesAndClickUpload(role, fileMetas) {
    await selectPage3Radio(role);

    let fileInput = null;
    for (let i = 0; i < 15; i++) {
      fileInput = findPage3FileInput();
      if (fileInput) break;
      await wait(200);
    }
    if (!fileInput) {
      throw new Error("Could not find file upload input (<input type='file'>) on Page 3");
    }

    const batches = fileInput.multiple || fileMetas.length === 1 ? [fileMetas] : fileMetas.map((m) => [m]);
    for (const batch of batches) {
      const beforeSnap = getPage3UploadSnapshot();
      const dt = new DataTransfer();
      for (const meta of batch) {
        const fileObj = new File([new Uint8Array(meta.bytes)], meta.filename, {
          type: meta.mime || "application/pdf"
        });
        meta.bytes = null;
        dt.items.add(fileObj);
      }
      fileInput.files = dt.files;
      fileInput.dispatchEvent(new Event("input", { bubbles: true }));
      fileInput.dispatchEvent(new Event("change", { bubbles: true }));
      await wait(400);

      const clicked = await clickUploadBtnSafely();
      if (!clicked) {
        setStatus("⏳ File attached — waiting for auto-upload / user Upload click...");
      }

      const confirmed = await waitForPage3UploadConfirm(
        beforeSnap,
        batch.map((b) => b.filename),
        90000
      );
      if (!confirmed) {
        throw new Error(`Upload confirmation (green) not detected for: ${batch.map((b) => b.filename).join(", ")}`);
      }
      // Refresh element reference after upload finished before next radio/batch
      fileInput = findPage3FileInput() || fileInput;
    }
  }

  async function uploadPage3Documents({ respectAutoSave = true } = {}) {
    if (!activeCase) return showToast("No active policy loaded.", true);
    if (page3UploadRunning) return;
    if (!isPage3Visible()) {
      showToast("Open Page 3 (Document Upload) first.", true);
      return;
    }

    page3UploadRunning = true;
    try {
      setStatus("📦 Fetching Policy PDF & Other Docs from Workstation...");
      const resp = await new Promise((resolve) => {
        safeSendMessage(
          { type: "FETCH_CASE_ATTACHMENTS", session_id: activeSessionId, file_id: activeCase.file_id },
          (r) => resolve(r)
        );
      });
      if (!resp?.ok || !resp.data) {
        throw new Error(resp?.error || "Could not load case attachments from localhost:5052");
      }

      const { policy_pdf: polFile, other_documents: otherFiles = [] } = resp.data;
      if (!polFile) {
        throw new Error("Policy PDF file was not found in the case folder.");
      }

      lastAutoUploadedPage3Key = activeCase.file_id;
      setStatus(`📄 Uploading Policy PDF: ${polFile.filename}...`);
      await attachFilesAndClickUpload("policy", [polFile]);

      if (otherFiles.length > 0) {
        setStatus(`📎 Uploading ${otherFiles.length} Other Document(s)...`);
        await attachFilesAndClickUpload("other", otherFiles);
      } else {
        setStatus("⚠️ No Other Documents found — add Other Documents manually if needed, then click SAVE.");
        showToast("⚠️ Add Other Documents (paused before Save)", true);
        return;
      }

      if (respectAutoSave && extSettings.autoSavePolicy) {
        setStatus("✅ All docs uploaded green! Checking Amount Guard & clicking SAVE on Page 3...");
        showToast("✅ Docs uploaded! Checking Amount Guard...");
        await wait(350);
        page3UploadRunning = false;
        await savePolicyOnlyOnPage3({ isAuto: true });
        return;
      }

      setStatus("✅ Policy & Other Docs uploaded! Review green status, then click SAVE (Hold mode).");
      showToast("✅ Docs uploaded! Click SAVE when ready.");
    } catch (err) {
      setStatus(`⚠️ Page 3 Auto-Upload paused: ${err.message}`);
      showToast(`⚠️ Page 3 Upload stopped: ${err.message}`, true);
    } finally {
      page3UploadRunning = false;
    }
  }

  // ── ONE-CLICK SAVE -> VIEW TOP 50 -> AUTO-CAPTURE UNIQUE ID ─────────────
  function findPolicyFinalSaveButton() {
    const p3Raw =
      findPage3Radio("other") ||
      findPage3Radio("policy") ||
      document.querySelector(".ajax__fileupload_uploadbutton, input[type='file']");
    const p3Anchor = p3Raw?.radio || p3Raw?.label || p3Raw;
    const minTop = p3Anchor && typeof p3Anchor.getBoundingClientRect === "function"
      ? p3Anchor.getBoundingClientRect().top
      : -1;

    const btns = Array.from(
      document.querySelectorAll("button, input[type='submit'], input[type='button'], a, span[role='button'], div[role='button']")
    ).filter((el) => {
      if (!isVisible(el)) return false;
      if (el.closest("#ins-mineinsu-panel") || el.closest("nav, .navbar, .sidebar, header")) return false;
      if (minTop >= 0 && el.getBoundingClientRect().top < minTop) return false;
      return true;
    });

    const exact = btns.filter((el) => {
      const txt = (el.value || el.innerText || el.textContent || el.title || "").replace(/\s+/g, " ").trim().toLowerCase();
      return txt === "save" || txt === "save policy" || txt === "final save" || txt === "save & finish";
    });
    if (exact.length > 0) {
      // Pick the left-side SAVE button strictly inside Page 3 below Document Upload
      exact.sort((a, b) => a.getBoundingClientRect().left - b.getBoundingClientRect().left);
      return exact[0];
    }

    const fallback = btns.filter((el) => {
      const txt = (el.value || el.innerText || el.textContent || el.title || "").replace(/\s+/g, " ").trim().toLowerCase();
      if (
        !txt ||
        txt.includes("cancel") ||
        txt.includes("previous") ||
        txt.includes("back") ||
        txt.includes("show result") ||
        txt.includes("top 50") ||
        txt.includes("search") ||
        txt.includes("upload") ||
        txt.includes("remove") ||
        txt.includes("clear")
      ) {
        return false;
      }
      return txt === "submit" || txt.startsWith("save");
    });
    if (fallback.length > 0) {
      fallback.sort((a, b) => a.getBoundingClientRect().left - b.getBoundingClientRect().left);
      return fallback[0];
    }
    return null;
  }

  async function savePolicyOnlyOnPage3({ isAuto = false } = {}) {
    if (!activeCase) return showToast("No active policy loaded.", true);
    if (!isPage3Visible()) {
      showToast("Open Document Upload (Page 3) first before clicking Save Policy.", true);
      setStatus("⚠️ Open Page 3 (Document Upload) first — Save Policy runs on Page 3 only.");
      return;
    }

    if (extSettings.amountGuardEnabled) {
      const f = activeCase.fields || {};
      const pdfTot = Math.round(parseFloat(f.total_pre || "0"));
      const maxDiff = Math.max(0, Number(extSettings.amountGuardMaxDiff ?? 3) || 0);
      const fpInput = findFieldByLabel(["Final Premium"], "input");
      let portalFp = fpInput ? Math.round(parseFloat(fpInput.value || "0")) : 0;
      if (!portalFp) {
        try {
          const st = await chrome.storage.local.get(["lastPortalFinalPremium"]);
          const rec = st.lastPortalFinalPremium;
          if (rec && rec.file_id === activeCase.file_id && Date.now() - rec.ts < 1800000) {
            portalFp = Math.round(Number(rec.portalFp || 0));
          }
        } catch {}
      }
      if (portalFp > 0 && pdfTot > 0 && Math.abs(portalFp - pdfTot) > maxDiff) {
        const diff = Math.abs(portalFp - pdfTot);
        const msg = `🛡️ Amount Guard blocked ${isAuto ? "Auto-Save" : "Save"}: Portal ₹${portalFp} vs PDF ₹${pdfTot} (diff ₹${diff} > ₹${maxDiff})`;
        setStatus(msg);
        showToast(msg, true);
        if (isAuto) return;
      }
    }

    const saveBtn = findPolicyFinalSaveButton();
    if (!saveBtn) {
      showToast("⚠️ SAVE button not visible on Page 3 — scroll down or click SAVE manually.", true);
      setStatus("⚠️ Scroll down on Page 3 so SAVE button is visible, then click Save Policy.");
      return;
    }

    saveBtn.scrollIntoView({ block: "center" });
    await wait(120);
    const rect = saveBtn.getBoundingClientRect();
    const clickX = Math.round(rect.left + rect.width / 2);
    const clickY = Math.round(rect.top + rect.height / 2);
    const saveLabel = (saveBtn.value || saveBtn.innerText || saveBtn.textContent || "SAVE").trim();
    const willAutoCapture = Boolean(extSettings.autoCaptureUidAfterSave);
    setStatus(
      willAutoCapture
        ? `💾 Clicking '${saveLabel}' (${saveBtn.id || saveBtn.tagName} @ ${clickX},${clickY}) on Page 3 — will auto-capture Unique ID on Top 50...`
        : `💾 Clicking '${saveLabel}' (${saveBtn.id || saveBtn.tagName} @ ${clickX},${clickY}) on Page 3...`
    );
    await savePendingTask(willAutoCapture ? "WAIT_POST_SAVE_TOP50" : "WAIT_POST_SAVE_LIST_ONLY");
    const trustedRes = await new Promise((resolve) => {
      safeSendMessage({ type: "TRUSTED_CLICK", x: clickX, y: clickY }, resolve);
    });
    if (!trustedRes?.ok) {
      saveBtn.setAttribute("data-ins-main-click", "1");
      await new Promise((resolve) => {
        safeSendMessage({ type: "MAIN_WORLD_CLICK", needles: [] }, () => {
          saveBtn.removeAttribute("data-ins-main-click");
          resolve();
        });
      });
    }

    // Handle AJAX / UpdatePanel transition without full page reload
    for (let i = 0; i < 28; i++) {
      await wait(450);
      if (isTop50ListPage() && !isPage3Visible()) {
        await clearPendingTask();
        selectedStepTab = "TOP50";
        renderPanelBody();
        if (willAutoCapture) {
          setStatus("📋 List page opened! Settling 500ms, then capturing Unique ID...");
          await wait(500);
          await captureUniqueIdFromTable({ autoTriggerTop50: true });
        } else {
          setStatus("✅ Policy Saved! Click '🏆 Capture Unique ID' when ready.");
          showToast("✅ Policy Saved! Click Capture Unique ID on Top 50.");
        }
        return;
      }
    }
    setStatus("⏳ Waiting for mineinsu.com Policy List page... if form stays open, check required fields.");
  }

  // ── BETA v4 PRO: EXCEL BENCHMARK AUTO-DOWNLOADER (MINEINSU.COM LIST) ────
  function findBenchmarkUniqueIdInput() {
    const byLbl = findFieldByLabel(["Unique ID", "Unique Id", "UniqueID", "Unique No"], "input");
    if (byLbl && isVisible(byLbl)) return byLbl;
    const candidates = Array.from(document.querySelectorAll("input[type='text'], input[type='number'], input:not([type])"))
      .filter((el) => isVisible(el) && !el.closest("#ins-mineinsu-panel"));
    const byMeta = candidates.find((el) => {
      const meta = `${el.id || ""} ${el.name || ""} ${el.placeholder || ""} ${el.getAttribute("aria-label") || ""}`.toLowerCase();
      return meta.includes("unique") || meta === "uid" || meta.endsWith("_uid");
    });
    if (byMeta) return byMeta;
    return (
      candidates.find((el) => {
        const box = el.closest("div, td, .form-group");
        const txt = (box?.innerText || "").toLowerCase();
        return txt.includes("unique id") || txt.includes("unique no");
      }) || null
    );
  }

  function findListRowDownloadTarget(uid) {
    const targetUid = String(uid || "").trim();
    if (!targetUid) return null;
    const tables = Array.from(document.querySelectorAll("table")).filter((t) => isVisible(t) && !t.closest("#ins-mineinsu-panel"));
    for (const tbl of tables) {
      let headers = Array.from(tbl.querySelectorAll("thead th, thead td, th")).map((th) => norm(th.textContent));
      if (!headers.some((h) => h.includes("unique"))) {
        const firstRow = tbl.querySelector("tr");
        if (firstRow) {
          headers = Array.from(firstRow.querySelectorAll("th, td")).map((th) => norm(th.textContent));
        }
      }
      const idxUid = headers.findIndex((h) => h.includes("uniqueid") || h === "unique");
      if (idxUid === -1) continue;
      const idxDlCol = headers.findIndex((h) => h.includes("download"));
      const rows = Array.from(tbl.querySelectorAll("tbody tr, tr")).slice(1);
      for (const tr of rows) {
        const tds = Array.from(tr.querySelectorAll("td"));
        if (tds.length <= idxUid) continue;
        const cellUid = (tds[idxUid].textContent || "").trim();
        if (cellUid !== targetUid) continue;

        let dlBtn = null;
        if (idxDlCol >= 0 && tds[idxDlCol]) {
          dlBtn = tds[idxDlCol].querySelector("a, button, input[type='button'], input[type='submit'], span[onclick], i, svg, img");
        }
        if (!dlBtn) {
          const clickables = Array.from(tr.querySelectorAll("a, button, input[type='button'], input[type='submit'], span[onclick], i, img"));
          dlBtn =
            clickables.find((el) => {
              const meta = `${el.title || ""} ${el.alt || ""} ${el.className || ""} ${el.getAttribute("onclick") || ""} ${el.getAttribute("href") || ""} ${el.textContent || ""}`.toLowerCase();
              return meta.includes("download") || meta.includes("cloud") || meta.includes(".pdf");
            }) || null;
        }
        return { tr, dlBtn };
      }
    }
    return null;
  }

  function waitForBenchmarkFile(uid, timeoutMs = 25000, startedAt = Date.now() - 1000, storageKey = "lastBenchmarkIngest") {
    return new Promise((resolve) => {
      let settled = false;
      const finish = (res) => {
        if (settled) return;
        settled = true;
        clearTimeout(timer);
        clearInterval(poller);
        pendingBenchmarkWait = null;
        resolve(res);
      };
      const timer = setTimeout(() => finish({ ok: false, error: "Download timeout (25s)" }), timeoutMs);
      const poller = setInterval(async () => {
        try {
          const st = await chrome.storage.local.get([storageKey]);
          const rec = st[storageKey];
          if (rec && String(rec.unique_id) === String(uid) && rec.ts >= startedAt) {
            finish(rec.ok ? { ok: true, data: rec.data } : { ok: false, error: rec.error || "Ingest failed" });
          }
        } catch {}
      }, 650);
      pendingBenchmarkWait = {
        uid: String(uid),
        resolve: (res) => finish(res)
      };
    });
  }

  function updateBenchmarkProgressUi() {
    const p = benchmarkProgress;
    const benchProgEl = document.getElementById("ins-bench-progress");
    if (benchProgEl) {
      benchProgEl.innerHTML = `Done <b>${p.done}/${p.total}</b> (cached skipped: ${p.cached}) &bull; <span style="color:#34d399;">Pass ${p.passed}</span> &bull; <span style="color:#f87171;">Fail ${p.failed}</span>${p.currentUid ? ` &bull; Now: <code>${escHtml(p.currentUid)}</code>` : ""}<div style="color:#cbd5e1;margin-top:2px;">${escHtml(p.lastNote)}</div>`;
    }
    const auditProgEl = document.getElementById("ins-audit-progress");
    if (auditProgEl) {
      auditProgEl.innerHTML = `Done <b>${p.done}/${p.total}</b> (cached: ${p.cached}) &bull; <span style="color:#34d399;">Saved ${p.passed}</span> &bull; <span style="color:#f59e0b;">Skip ${p.skipped}</span>${p.currentUid ? ` &bull; Now: <code>${escHtml(p.currentUid)}</code>` : ""}<div style="color:#cbd5e1;margin-top:2px;">${escHtml(p.lastNote)}</div>`;
    }
    const startBtn = document.getElementById("ins-bench-start");
    const stopBtn = document.getElementById("ins-bench-stop");
    if (startBtn) startBtn.disabled = benchmarkRunning;
    if (stopBtn) stopBtn.disabled = !benchmarkRunning;
    const aStartBtn = document.getElementById("ins-audit-start");
    const aStopBtn = document.getElementById("ins-audit-stop");
    if (aStartBtn) aStartBtn.disabled = benchmarkRunning;
    if (aStopBtn) aStopBtn.disabled = !benchmarkRunning;
  }

  async function saveBenchmarkRunState(state) {
    try {
      await chrome.storage.local.set({ benchmarkRunState: state });
    } catch {}
  }

  async function clearBenchmarkRunState() {
    try {
      await chrome.storage.local.remove(["benchmarkRunState"]);
    } catch {}
  }

  function clearDateFilterInputsIfSet() {
    let cleared = 0;
    const labels = [
      ["From Date", "Start Date", "Date From", "Policy From"],
      ["To Date", "End Date", "Date To", "Policy To"]
    ];
    for (const lbls of labels) {
      const inp = findFieldByLabel(lbls, "input");
      if (inp && isVisible(inp) && String(inp.value || "").trim()) {
        setInputVal(inp, "");
        cleared++;
      }
    }
    return cleared;
  }

  async function driveBenchmarkStep(runState) {
    if (benchmarkRunning) return;
    benchmarkRunning = true;
    benchmarkStopRequested = false;
    const isAudit = runState?.targetType === "AUDIT";
    const storageKey = isAudit ? "lastAuditIngest" : "lastBenchmarkIngest";
    const targetRunId = isAudit ? String(runState.run_id || auditRunId || _defaultAuditRunId) : "";

    try {
      while (runState && runState.active && !benchmarkStopRequested) {
        const queue = runState.queue || [];
        let idx = runState.index || 0;
        if (idx >= queue.length) {
          benchmarkProgress.lastNote = isAudit
            ? `Audit vault complete! Saved ${benchmarkProgress.passed}/${benchmarkProgress.total}.`
            : `Batch complete! Processed ${benchmarkProgress.done}/${benchmarkProgress.total}.`;
          await clearBenchmarkRunState();
          if (isAudit) {
            showToast(`Audit PDFs done: Saved ${benchmarkProgress.passed}, Skipped ${benchmarkProgress.skipped}`);
          } else {
            await new Promise((r) => safeSendMessage({ type: "BENCHMARK_REPLAY" }, r));
            showToast(`Benchmark finished: Pass ${benchmarkProgress.passed}, Fail ${benchmarkProgress.failed}`);
          }
          break;
        }

        const item = queue[idx];
        const uid = String(item.unique_id);
        benchmarkProgress.currentUid = uid;
        updateBenchmarkProgressUi();

        let rowHit = null;
        if (runState.phase === "POST_SEARCH") {
          for (let t = 0; t < 16; t++) {
            rowHit = findListRowDownloadTarget(uid);
            if (rowHit) break;
            await wait(350);
          }
          // If ASP.NET reloaded with 0 rows because From/To Date filtered Nov rows, clear date inputs & re-search once
          if (!rowHit && !runState.dateClearedOnce) {
            const clearedCnt = clearDateFilterInputsIfSet();
            if (clearedCnt > 0) {
              runState.dateClearedOnce = true;
              runState.phase = "SEARCH";
              await saveBenchmarkRunState(runState);
              continue;
            }
          }
        } else {
          benchmarkProgress.lastNote = `Searching UID ${uid} (${item.ins_com || ""} | ${item.sub_product || ""})...`;
          updateBenchmarkProgressUi();

          const uidInput = findBenchmarkUniqueIdInput();
          if (!uidInput) {
            throw new Error("Could not find 'Unique ID' search input on Policy List page.");
          }
          setInputVal(uidInput, uid);
          await wait(120);

          const showBtn = findClickableByNorm(["showresult", "search"]);
          if (!showBtn) {
            throw new Error("Could not find 'Show Result' button on Policy List page.");
          }
          runState.phase = "POST_SEARCH";
          await saveBenchmarkRunState(runState);
          showBtn.setAttribute("data-ins-main-click", "1");
          await mainWorldClickByNorm(["showresult", "search"]);

          for (let t = 0; t < 18; t++) {
            await wait(350);
            rowHit = findListRowDownloadTarget(uid);
            if (rowHit) break;
          }
          if (!rowHit && !runState.dateClearedOnce) {
            const clearedCnt = clearDateFilterInputsIfSet();
            if (clearedCnt > 0) {
              runState.dateClearedOnce = true;
              benchmarkProgress.lastNote = `Cleared date filters for historical UID ${uid}, retrying search...`;
              updateBenchmarkProgressUi();
              const uidInputRetry = findBenchmarkUniqueIdInput();
              if (uidInputRetry) setInputVal(uidInputRetry, uid);
              showBtn.setAttribute("data-ins-main-click", "1");
              await mainWorldClickByNorm(["showresult", "search"]);
              for (let t = 0; t < 16; t++) {
                await wait(350);
                rowHit = findListRowDownloadTarget(uid);
                if (rowHit) break;
              }
            }
          }
        }

        if (!rowHit || !rowHit.dlBtn) {
          benchmarkProgress.skipped++;
          benchmarkProgress.done++;
          const skipReason = (rowHit && !rowHit.dlBtn)
            ? "NO_PDF_UPLOADED_PENDING_POLICY"
            : "UID_ROW_NOT_FOUND_ON_PORTAL";
          const skipMsg = (rowHit && !rowHit.dlBtn)
            ? `Skipped ${uid}: Pending policy (no PDF uploaded on portal).`
            : `Skipped ${uid}: UID row not found on MineInsu.`;
          benchmarkProgress.lastNote = skipMsg;
          if (isAudit) {
            safeSendMessage({
              type: "AI_AUDIT_LOG_SKIP",
              run_id: targetRunId,
              unique_id: uid,
              reason: skipReason,
              client_name: item.client_name || "",
              policy_no: item.policy_no || "",
              ins_com: item.ins_com || ""
            });
          }
          runState.index = idx + 1;
          runState.phase = "SEARCH";
          runState.dateClearedOnce = false;
          runState.progress = { ...benchmarkProgress };
          await saveBenchmarkRunState(runState);
          updateBenchmarkProgressUi();
          continue;
        }

        if (runState.phase === "WAIT_FILE") {
          const startedTs = runState.downloadStartedAt || Date.now() - 20000;
          benchmarkProgress.lastNote = isAudit
            ? `Waiting for UID ${uid} PDF download → audit_vault/${targetRunId}/${uid}/...`
            : `Waiting for UID ${uid} PDF download & Excel comparison...`;
          updateBenchmarkProgressUi();
          const ingestRes = await waitForBenchmarkFile(uid, 20000, startedTs, storageKey);
          benchmarkProgress.done++;
          if (isAudit) {
            if (ingestRes?.ok) {
              benchmarkProgress.passed++;
              benchmarkProgress.lastNote = `✅ Saved UID ${uid} to audit_vault/${targetRunId}/${uid}/`;
            } else {
              benchmarkProgress.skipped++;
              const skipReason = ingestRes?.error || "Download failed";
              benchmarkProgress.lastNote = `⚠️ ${uid}: ${skipReason}`;
              safeSendMessage({
                type: "AI_AUDIT_LOG_SKIP",
                run_id: targetRunId,
                unique_id: uid,
                reason: skipReason,
                client_name: item.client_name || "",
                policy_no: item.policy_no || "",
                ins_com: item.ins_com || ""
              });
            }
          } else if (ingestRes?.ok && ingestRes.data?.result) {
            const r = ingestRes.data.result;
            if (r.passed) {
              benchmarkProgress.passed++;
              benchmarkProgress.lastNote = `✅ ${uid} (${r.insurer_canon || item.ins_com}): 100% PASS (${r.matched_count}/${r.total_fields})`;
            } else {
              benchmarkProgress.failed++;
              const badKeys = (r.mismatches || []).map((m) => m.field).slice(0, 4).join(", ");
              benchmarkProgress.lastNote = `❌ ${uid} (${r.insurer_canon || item.ins_com}): ${r.accuracy_pct}% (diff: ${badKeys})`;
            }
          } else {
            benchmarkProgress.skipped++;
            benchmarkProgress.lastNote = `⚠️ ${uid}: ${ingestRes?.error || "Download failed"}`;
          }
          runState.index = idx + 1;
          runState.phase = "SEARCH";
          runState.dateClearedOnce = false;
          runState.progress = { ...benchmarkProgress };
          await saveBenchmarkRunState(runState);
          updateBenchmarkProgressUi();
          await wait(300);
          continue;
        }

        if (isAudit) {
          await new Promise((r) => safeSendMessage({ type: "AUDIT_SET_TARGET", run_id: targetRunId, unique_id: uid }, r));
        } else {
          await new Promise((r) => safeSendMessage({ type: "BENCHMARK_SET_TARGET", unique_id: uid }, r));
        }
        const dlStartTs = Date.now();
        runState.phase = "WAIT_FILE";
        runState.downloadStartedAt = dlStartTs;
        await saveBenchmarkRunState(runState);

        rowHit.tr.scrollIntoView({ block: "center" });
        const dlEl = rowHit.dlBtn.closest("a, button") || rowHit.dlBtn;
        dlEl.setAttribute("data-ins-main-click", "1");
        const clicked = await new Promise((resolve) => {
          safeSendMessage({ type: "MAIN_WORLD_CLICK", selector: '[data-ins-main-click="1"]' }, (r) => {
            dlEl.removeAttribute("data-ins-main-click");
            resolve(Boolean(r?.ok && (r?.result?.clicked || r?.clicked)));
          });
        });
        if (!clicked) {
          const hrefLow = (dlEl.getAttribute("href") || "").trim().toLowerCase();
          if (!hrefLow.startsWith("javascript:")) {
            dlEl.click();
          }
        }

        benchmarkProgress.lastNote = isAudit
          ? `Downloading UID ${uid} → Downloads/Entry/audit_vault/${targetRunId}/${uid}/...`
          : `Downloading, saving to Downloads/insurance_benchmark_v4/${uid}/ & comparing Excel row...`;
        updateBenchmarkProgressUi();

        const ingestRes = await waitForBenchmarkFile(uid, 25000, dlStartTs - 500, storageKey);
        benchmarkProgress.done++;
        if (isAudit) {
          if (ingestRes?.ok) {
            benchmarkProgress.passed++;
            benchmarkProgress.lastNote = `✅ Saved UID ${uid} to audit_vault/${targetRunId}/${uid}/`;
          } else {
            benchmarkProgress.skipped++;
            const skipReason = ingestRes?.error || "Download failed";
            benchmarkProgress.lastNote = `⚠️ ${uid}: ${skipReason}`;
            safeSendMessage({
              type: "AI_AUDIT_LOG_SKIP",
              run_id: targetRunId,
              unique_id: uid,
              reason: skipReason,
              client_name: item.client_name || "",
              policy_no: item.policy_no || "",
              ins_com: item.ins_com || ""
            });
          }
        } else if (ingestRes?.ok && ingestRes.data?.result) {
          const r = ingestRes.data.result;
          if (r.passed) {
            benchmarkProgress.passed++;
            benchmarkProgress.lastNote = `✅ ${uid} (${r.insurer_canon || item.ins_com}): 100% PASS (${r.matched_count}/${r.total_fields})`;
          } else {
            benchmarkProgress.failed++;
            const badKeys = (r.mismatches || []).map((m) => m.field).slice(0, 4).join(", ");
            benchmarkProgress.lastNote = `❌ ${uid} (${r.insurer_canon || item.ins_com}): ${r.accuracy_pct}% (diff: ${badKeys})`;
          }
        } else {
          benchmarkProgress.skipped++;
          benchmarkProgress.lastNote = `⚠️ ${uid}: ${ingestRes?.error || "Download failed"}`;
        }

        runState.index = idx + 1;
        runState.phase = "SEARCH";
        runState.dateClearedOnce = false;
        runState.progress = { ...benchmarkProgress };
        await saveBenchmarkRunState(runState);
        updateBenchmarkProgressUi();
        await wait(350);
      }

      if (benchmarkStopRequested) {
        benchmarkProgress.lastNote = "Stopped by user (progress saved — already cached PDFs will be skipped).";
        await clearBenchmarkRunState();
      }
    } catch (err) {
      benchmarkProgress.lastNote = `❌ Error: ${err.message || err}`;
      await clearBenchmarkRunState();
      showToast(`${isAudit ? "Audit downloader" : "Benchmark"} stopped: ${err.message || err}`, true);
    } finally {
      benchmarkRunning = false;
      benchmarkProgress.currentUid = "";
      safeSendMessage({ type: isAudit ? "AUDIT_CLEAR_TARGET" : "BENCHMARK_CLEAR_TARGET" });
      updateBenchmarkProgressUi();
    }
  }

  async function runExcelBenchmark() {
    if (benchmarkRunning) return;
    if (!isTop50ListPage()) {
      showToast("Open mineinsu.com Policy Purchase List (where Unique ID & Show Result exist) first!", true);
      setStatus("⚠️ Benchmark runs on Policy Purchase List page.");
      return;
    }

    benchmarkProgress.lastNote = "Loading batch queue from localhost:5052...";
    updateBenchmarkProgressUi();

    try {
      const qResp = await new Promise((resolve) => {
        safeSendMessage(
          {
            type: "BENCHMARK_GET_QUEUE",
            mode: benchmarkMode,
            company: benchmarkCompany,
            min_uid: benchmarkMinUid ? parseInt(benchmarkMinUid, 10) : undefined,
            max_uid: benchmarkMaxUid ? parseInt(benchmarkMaxUid, 10) : undefined,
            skip_cached: true
          },
          resolve
        );
      });

      if (!qResp?.ok || !qResp.data?.ok) {
        throw new Error(qResp?.error || qResp?.data?.error || "Could not fetch benchmark queue");
      }

      const d = qResp.data;
      const queue = d.queue || [];
      benchmarkProgress = {
        total: queue.length,
        cached: d.cached_count || 0,
        done: 0,
        passed: 0,
        failed: 0,
        skipped: 0,
        currentUid: "",
        lastNote: queue.length === 0 ? "All items in this batch already cached! Click Replay Cached in Extractor." : `Starting ${queue.length} PDF download(s)...`
      };
      updateBenchmarkProgressUi();

      if (queue.length === 0) {
        await clearBenchmarkRunState();
        showToast("All items in this batch are already cached! Click Replay Cached.");
        return;
      }

      const runState = {
        active: true,
        mode: benchmarkMode,
        queue,
        index: 0,
        phase: "SEARCH",
        dateClearedOnce: false,
        progress: { ...benchmarkProgress },
        expiresAt: Date.now() + 3_600_000
      };
      await saveBenchmarkRunState(runState);
      await driveBenchmarkStep(runState);
    } catch (err) {
      benchmarkProgress.lastNote = `❌ Error: ${err.message || err}`;
      updateBenchmarkProgressUi();
      showToast(`Benchmark error: ${err.message || err}`, true);
    }
  }

  async function runAuditDownload() {
    if (benchmarkRunning) return;
    if (!isTop50ListPage()) {
      showToast("Open mineinsu.com Policy Purchase List (where Unique ID & Show Result exist) first!", true);
      setStatus("⚠️ AI Audit downloader runs on Policy Purchase List page.");
      return;
    }

    const cleanRunId = (auditRunId || _defaultAuditRunId).trim();
    benchmarkProgress.lastNote = `Building AI Audit queue for run ${cleanRunId}...`;
    updateBenchmarkProgressUi();

    try {
      const uidTokens = (auditUidList || "").trim()
        ? auditUidList.split(/[\s,;]+/).map((s) => s.trim()).filter(Boolean)
        : undefined;
      const qResp = await new Promise((resolve) => {
        const useRange = auditRangeMode === "RANGE";
        safeSendMessage(
          {
            type: "AUDIT_GET_QUEUE",
            run_id: cleanRunId,
            min_uid: useRange && auditMinUid ? parseInt(auditMinUid, 10) : undefined,
            max_uid: useRange && auditMaxUid ? parseInt(auditMaxUid, 10) : undefined,
            uid_list: uidTokens,
            batch_size: auditBatchSize,
            skip_downloaded: true
          },
          resolve
        );
      });

      if (!qResp?.ok || !qResp.data?.ok) {
        throw new Error(qResp?.error || qResp?.data?.error || "Could not fetch AI Audit queue");
      }

      const d = qResp.data;
      const queue = d.remaining_queue || [];
      auditBatchSize = d.batch_size || 12;
      auditBatchCount = d.batch_count || 0;
      benchmarkProgress = {
        total: queue.length,
        cached: d.already_have_pdf || 0,
        done: 0,
        passed: 0,
        failed: 0,
        skipped: 0,
        currentUid: "",
        lastNote: queue.length === 0
          ? `All ${d.total_selected || 0} PDFs ready (${auditBatchCount} batches × ${auditBatchSize}). Open AI Audit!`
          : `Downloading ${queue.length}/${d.total_selected || queue.length} PDFs (${auditBatchCount} batches × ${auditBatchSize})...`
      };
      updateBenchmarkProgressUi();

      if (queue.length === 0) {
        await clearBenchmarkRunState();
        showToast(`All ${d.total_selected || 0} PDFs already in audit_vault!`);
        return;
      }

      const runState = {
        active: true,
        targetType: "AUDIT",
        run_id: d.run_id || cleanRunId,
        queue,
        index: 0,
        phase: "SEARCH",
        dateClearedOnce: false,
        progress: { ...benchmarkProgress },
        expiresAt: Date.now() + 3_600_000
      };
      await saveBenchmarkRunState(runState);
      await driveBenchmarkStep(runState);
    } catch (err) {
      benchmarkProgress.lastNote = `❌ Error: ${err.message || err}`;
      updateBenchmarkProgressUi();
      showToast(`Audit download error: ${err.message || err}`, true);
    }
  }

  async function resumeBenchmarkIfRunning() {
    try {
      const stored = await chrome.storage.local.get(["benchmarkRunState"]);
      const st = stored.benchmarkRunState;
      if (!st || !st.active || Date.now() > (st.expiresAt || 0) || !isTop50ListPage()) return;
      if (st.progress) benchmarkProgress = st.progress;
      if (st.targetType === "AUDIT") {
        labActiveTab = "AUDIT";
        if (st.run_id) auditRunId = st.run_id;
      } else {
        labActiveTab = "BENCHMARK";
        if (st.mode) benchmarkMode = st.mode;
      }
      selectedStepTab = "TOP50";
      renderPanelBody();
      await wait(350);
      await driveBenchmarkStep(st);
    } catch {}
  }

  function renderBenchmarkSectionHtml() {
    const p = benchmarkProgress;
    const isAuditTab = labActiveTab !== "BENCHMARK";
    const tabBtnStyle = (active) =>
      `flex:1; padding:4px 6px; font-size:10px; font-weight:700; border-radius:5px; cursor:pointer; border:1px solid ${active ? "#818cf8" : "#334155"}; background:${active ? "rgba(99,102,241,0.32)" : "rgba(15,23,42,0.7)"}; color:${active ? "#f8fafc" : "#94a3b8"};`;

    return `
      <div style="margin-top:6px; padding:7px; border-radius:7px; background:rgba(99,102,241,0.10); border:1px solid rgba(99,102,241,0.35); display:flex; flex-direction:column; gap:6px;">
        <div style="display:flex; gap:4px;">
          <button type="button" id="ins-lab-tab-audit" style="${tabBtnStyle(isAuditTab)}" ${benchmarkRunning ? "disabled" : ""}>🔍 AI Audit Suite</button>
          <button type="button" id="ins-lab-tab-bench" style="${tabBtnStyle(!isAuditTab)}" ${benchmarkRunning ? "disabled" : ""}>🧪 Regression Benchmark Lab</button>
        </div>
        ${
          isAuditTab
            ? `
              <div style="font-weight:700; color:#c7d2fe; font-size:11px;">🔍 AI Audit Suite (Live Verification)</div>
              <div style="display:flex; gap:4px; align-items:center;">
                <label style="font-size:10px; color:#cbd5e1; white-space:nowrap;">Run ID:</label>
                <input id="ins-audit-run-id" type="text" value="${escHtml(auditRunId)}" placeholder="2026-12" ${benchmarkRunning ? "disabled" : ""} style="flex:1; padding:3px 5px; font-size:11px; border-radius:4px; border:1px solid #475569; background:#0f172a; color:#f8fafc;" />
              </div>
              <select id="ins-audit-range-mode" class="ins-case-select" style="font-size:10.5px;" ${benchmarkRunning ? "disabled" : ""}>
                <option value="ALL" ${auditRangeMode !== "RANGE" ? "selected" : ""}>All UIDs in Audit Excel (A-to-Z)</option>
                <option value="RANGE" ${auditRangeMode === "RANGE" ? "selected" : ""}>Custom Min–Max UID Range</option>
              </select>
              ${
                auditRangeMode === "RANGE"
                  ? `<div style="display:flex; gap:4px;">
                       <input id="ins-audit-min" type="number" placeholder="Min UID" value="${escHtml(auditMinUid)}" ${benchmarkRunning ? "disabled" : ""} style="width:50%; padding:3px 5px; font-size:11px; border-radius:4px; border:1px solid #475569; background:#0f172a; color:#f8fafc;" />
                       <input id="ins-audit-max" type="number" placeholder="Max UID" value="${escHtml(auditMaxUid)}" ${benchmarkRunning ? "disabled" : ""} style="width:50%; padding:3px 5px; font-size:11px; border-radius:4px; border:1px solid #475569; background:#0f172a; color:#f8fafc;" />
                     </div>`
                  : ""
              }
              <input id="ins-audit-uids" type="text" placeholder="Optional UIDs (comma-separated)" value="${escHtml(auditUidList)}" ${benchmarkRunning ? "disabled" : ""} style="width:100%; box-sizing:border-box; padding:3px 5px; font-size:10px; border-radius:4px; border:1px solid #475569; background:#0f172a; color:#f8fafc;" />
              <div style="font-size:9.5px; color:#a5b4fc;">Auto-split: <b>${auditBatchSize} policies/batch</b> for Fix-As-You-Go AI review${auditBatchCount ? ` (${auditBatchCount} batches)` : ""}</div>
              <div style="display:flex; gap:5px; flex-wrap:wrap;">
                <button type="button" class="ins-ext-btn sm" id="ins-audit-start" ${benchmarkRunning ? "disabled" : ""}>▶ Download Audit PDFs</button>
                <button type="button" class="ins-ext-btn gray sm" id="ins-audit-stop" ${!benchmarkRunning ? "disabled" : ""}>⏹ Stop</button>
                <button type="button" class="ins-ext-btn amber sm" id="ins-audit-open">📊 Open AI Audit (:5052/audit)</button>
                <button type="button" class="ins-ext-btn gray sm" id="ins-audit-skip-report">⚠️ Skip Report</button>
              </div>
              <div id="ins-audit-progress" style="font-size:10px; color:#e2e8f0; line-height:1.35;">
                Done <b>${p.done}/${p.total}</b> (cached: ${p.cached}) &bull; <span style="color:#34d399;">Saved ${p.passed}</span> &bull; <span style="color:#f59e0b;">Skip ${p.skipped}</span>
                <div style="color:#cbd5e1;margin-top:2px;">${escHtml(p.lastNote)}</div>
              </div>
            `
            : `
              <div style="font-weight:700; color:#c7d2fe; font-size:11px;">🧪 Regression Benchmark Lab (Dev Gate)</div>
              <select id="ins-bench-mode" class="ins-case-select" style="font-size:11px;" ${benchmarkRunning ? "disabled" : ""}>
                <option value="dec15_plus" ${benchmarkMode === "dec15_plus" ? "selected" : ""}>Phase 4: Dec 15+ New IRDAI Format (140 Rows)</option>
                <option value="phase1_4w_pkg" ${benchmarkMode === "phase1_4w_pkg" ? "selected" : ""}>Phase 1A: Motor - 4w Package (3-5/Co.)</option>
                <option value="phase1_2w_pkg" ${benchmarkMode === "phase1_2w_pkg" ? "selected" : ""}>Phase 1B: Motor - 2w Package (3-5/Co.)</option>
                <option value="phase1_2w_tp" ${benchmarkMode === "phase1_2w_tp" ? "selected" : ""}>Phase 1C: Motor - SA TP - 2w (3-5/Co.)</option>
                <option value="phase1_2w_od" ${benchmarkMode === "phase1_2w_od" ? "selected" : ""}>Phase 1D: Motor - 2w SA OD (3-5/Co.)</option>
                <option value="phase1_4w_tp" ${benchmarkMode === "phase1_4w_tp" ? "selected" : ""}>Phase 1E: Motor - SA TP - 4w (3-5/Co.)</option>
                <option value="phase1_4w_od" ${benchmarkMode === "phase1_4w_od" ? "selected" : ""}>Phase 1F: Motor - 4w SA OD (3-5/Co.)</option>
                <option value="phase1_travel" ${benchmarkMode === "phase1_travel" ? "selected" : ""}>Phase 1G: Health - Travel (3-5/Co.)</option>
                <option value="phase2_health" ${benchmarkMode === "phase2_health" ? "selected" : ""}>Phase 2A: Health Other (PA/Family/Ind/HC)</option>
                <option value="phase2_sme" ${benchmarkMode === "phase2_sme" ? "selected" : ""}>Phase 2B: SME (Fire/WC/Marine/Burglary)</option>
                <option value="phase2_cv" ${benchmarkMode === "phase2_cv" ? "selected" : ""}>Phase 2C: Commercial Vehicles (CV)</option>
                <option value="range" ${benchmarkMode === "range" ? "selected" : ""}>Phase 3A: Custom UID Range (min–max)</option>
                <option value="all" ${benchmarkMode === "all" ? "selected" : ""}>Phase 3B: All 694 Rows (12388–13114)</option>
              </select>
              ${
                benchmarkMode === "range"
                  ? `<div style="display:flex; gap:4px;">
                       <input id="ins-bench-min" type="number" placeholder="Min UID" value="${escHtml(benchmarkMinUid)}" style="width:50%; padding:3px 5px; font-size:11px; border-radius:4px; border:1px solid #475569; background:#0f172a; color:#f8fafc;" />
                       <input id="ins-bench-max" type="number" placeholder="Max UID" value="${escHtml(benchmarkMaxUid)}" style="width:50%; padding:3px 5px; font-size:11px; border-radius:4px; border:1px solid #475569; background:#0f172a; color:#f8fafc;" />
                     </div>`
                  : ""
              }
              <div style="display:flex; gap:5px; flex-wrap:wrap;">
                <button type="button" class="ins-ext-btn sm" id="ins-bench-start" ${benchmarkRunning ? "disabled" : ""}>▶ Start Benchmark</button>
                <button type="button" class="ins-ext-btn gray sm" id="ins-bench-stop" ${!benchmarkRunning ? "disabled" : ""}>⏹ Stop</button>
                <button type="button" class="ins-ext-btn amber sm" id="ins-bench-replay">🔄 Replay Cached</button>
              </div>
              <div id="ins-bench-progress" style="font-size:10px; color:#e2e8f0; line-height:1.35;">
                Done <b>${p.done}/${p.total}</b> (cached skipped: ${p.cached}) &bull; <span style="color:#34d399;">Pass ${p.passed}</span> &bull; <span style="color:#f87171;">Fail ${p.failed}</span>
                <div style="color:#cbd5e1;margin-top:2px;">${escHtml(p.lastNote)}</div>
              </div>
            `
        }
      </div>
    `;
  }

  function wireBenchmarkEvents() {
    document.getElementById("ins-lab-tab-audit")?.addEventListener("click", () => {
      labActiveTab = "AUDIT";
      renderPanelBody();
    });
    document.getElementById("ins-lab-tab-bench")?.addEventListener("click", () => {
      labActiveTab = "BENCHMARK";
      renderPanelBody();
    });

    const aRunEl = document.getElementById("ins-audit-run-id");
    if (aRunEl) aRunEl.oninput = (e) => { auditRunId = e.target.value; };
    const aModeEl = document.getElementById("ins-audit-range-mode");
    if (aModeEl) {
      aModeEl.onchange = (e) => {
        auditRangeMode = e.target.value;
        renderPanelBody();
      };
    }
    const aMinEl = document.getElementById("ins-audit-min");
    if (aMinEl) aMinEl.oninput = (e) => { auditMinUid = e.target.value; };
    const aMaxEl = document.getElementById("ins-audit-max");
    if (aMaxEl) aMaxEl.oninput = (e) => { auditMaxUid = e.target.value; };
    const aUidsEl = document.getElementById("ins-audit-uids");
    if (aUidsEl) aUidsEl.oninput = (e) => { auditUidList = e.target.value; };
    document.getElementById("ins-audit-start")?.addEventListener("click", runAuditDownload);
    document.getElementById("ins-audit-stop")?.addEventListener("click", () => {
      benchmarkStopRequested = true;
      benchmarkProgress.lastNote = "Stopping after current download...";
      updateBenchmarkProgressUi();
    });
    document.getElementById("ins-audit-open")?.addEventListener("click", () => {
      safeSendMessage({ type: "OPEN_AI_AUDIT" });
    });
    document.getElementById("ins-audit-skip-report")?.addEventListener("click", () => {
      safeSendMessage({ type: "OPEN_AI_AUDIT", hash: "#skipped-panel" });
    });

    const modeSel = document.getElementById("ins-bench-mode");
    if (modeSel) {
      modeSel.onchange = (e) => {
        benchmarkMode = e.target.value;
        renderPanelBody();
      };
    }
    const minEl = document.getElementById("ins-bench-min");
    if (minEl) minEl.oninput = (e) => { benchmarkMinUid = e.target.value; };
    const maxEl = document.getElementById("ins-bench-max");
    if (maxEl) maxEl.oninput = (e) => { benchmarkMaxUid = e.target.value; };

    document.getElementById("ins-bench-start")?.addEventListener("click", runExcelBenchmark);
    document.getElementById("ins-bench-stop")?.addEventListener("click", () => {
      benchmarkStopRequested = true;
      benchmarkProgress.lastNote = "Stopping after current download...";
      updateBenchmarkProgressUi();
    });
    document.getElementById("ins-bench-replay")?.addEventListener("click", () => {
      safeSendMessage({ type: "BENCHMARK_REPLAY" }, (r) => {
        const s = r?.data?.summary;
        if (s) {
          benchmarkProgress.lastNote = `Replay: ${s.total_passed}/${s.total_tested} PASS (${s.overall_pass_pct}%). View details in :5052 Benchmark Report.`;
          updateBenchmarkProgressUi();
          showToast(`Replay complete: ${s.total_passed}/${s.total_tested} passed (${s.overall_pass_pct}%)`);
        } else {
          showToast(r?.error || "Replay failed — check localhost:5052", true);
        }
      });
    });
  }

  function renderPanelBody() {
    const body = document.getElementById("ins-portal-body");
    if (!body) return;

    if (!activeCase) {
      body.innerHTML = `
        <div class="ins-portal-meta">
          No active policy in Workstation yet.<br/>
          Send an email from Gmail with <b>⚡ Send + Download Folder</b> or drop a PDF on <code>localhost:5052</code>.
        </div>
        <div class="ins-portal-actions">
          <button class="ins-ext-btn" id="ins-btn-refresh">🔄 Refresh Cases</button>
          <button class="ins-ext-btn gray" id="ins-btn-open-ws">🛡️ Open Extractor (:5052)</button>
        </div>
        ${renderBenchmarkSectionHtml()}
      `;
      document.getElementById("ins-btn-refresh").onclick = loadAllAndActive;
      document.getElementById("ins-btn-open-ws").onclick = () => safeSendMessage({ type: "OPEN_WORKSTATION" });
      wireBenchmarkEvents();
      return;
    }

    const f = activeCase.fields || {};
    const ag = activeCase.agent_info || {};
    const detected = detectPortalContext();
    const tab = selectedStepTab || detected;
    const rule = resolvePortalProductRule(activeCase);

    const switcherHtml =
      allCases.length > 0
        ? `
        <select class="ins-case-select" id="ins-case-switcher" title="Switch active policy for mineinsu.com">
          ${allCases
            .map((rec, idx) => {
              const rf = rec.fields || {};
              const seq = rec.case_seq || idx + 1;
              const doneMark = (rec.completed || rec.unique_id) ? "✅ " : "";
              const lbl = `${doneMark}#${seq} | ${rf.client_name || rec.filename} | ${rf.policy_no || "Pending"}`;
              return `<option value="${escHtml(rec.file_id)}" ${rec.file_id === activeCase.file_id ? "selected" : ""}>${escHtml(lbl)}</option>`;
            })
            .join("")}
        </select>`
        : "";

    let tabActionsHtml = "";
    let tabToggleHtml = "";
    if (tab === "CLIENT") {
      const pendingClientsCount = getPendingClientCases(allCases).length;
      tabActionsHtml = `
        <button class="ins-ext-btn" id="ins-btn-client-fill">${
          extSettings.autoSaveClient ? "👤⚡ Add, Save &amp; Fetch Code" : "👤+ Add / Fill Client (3 Fields)"
        }</button>
        <button class="ins-ext-btn green" id="ins-btn-client-code">🆔 Capture Group Code</button>
        ${pendingClientsCount > 1 ? `<button class="ins-ext-btn amber" id="ins-btn-batch-clients" title="Auto-fill, Save & Capture Group Codes for all ${pendingClientsCount} pending clients automatically">👥⚡ Auto-Save All (${pendingClientsCount})</button>` : ""}
      `;
      tabToggleHtml = `
        <div style="display:flex; flex-direction:column; gap:3px;">
          <label class="ins-setting-toggle" title="ON: auto-click Save & Fetch Group Code | OFF: hold for manual Save">
            <input type="checkbox" class="ins-opt-toggle" data-key="autoSaveClient" ${extSettings.autoSaveClient ? "checked" : ""} />
            <span>⚡ Auto-Save Client &amp; Fetch Group Code</span>
          </label>
          <label class="ins-setting-toggle" title="ON: keep creating & saving ALL pending clients (1..N) automatically on Client Master">
            <input type="checkbox" class="ins-opt-toggle" data-key="autoBatchAllClients" ${extSettings.autoBatchAllClients ? "checked" : ""} />
            <span>👥 Batch Auto-Clients (All Pending 1..N)</span>
          </label>
        </div>
      `;
    } else if (tab === "PAGE2") {
      tabActionsHtml = `
        <button class="ins-ext-btn amber" id="ins-btn-p2">${f.prod === "Health" ? "👨‍👩‍👧‍👦 Fill Page 2 (Members + SA)" : "🚗 Fill Page 2 (IDV + Vehicle)"}</button>
        <button class="ins-ext-btn" id="ins-btn-p2-next-upload" title="Click Next to Page 3 Document Upload and run Option A Auto-Upload">📎 Next → Page 3 &amp; Upload</button>
      `;
      tabToggleHtml = `
        <label class="ins-setting-toggle" title="ON: auto-click Next after filling Page 2 | OFF: hold for user">
          <input type="checkbox" class="ins-opt-toggle" data-key="autoNextPage2" ${extSettings.autoNextPage2 ? "checked" : ""} />
          <span>⚡ Auto-Click Next after Page 2</span>
        </label>
      `;
    } else if (tab === "PAGE3") {
      tabActionsHtml = `
        <button class="ins-ext-btn" id="ins-btn-p3-upload" title="Option A: attach Policy PDF + Other Docs from localhost:5052 automatically">📎 Auto-Upload Docs</button>
        <button class="ins-ext-btn green" id="ins-btn-save-policy" title="Clicks left-side SAVE directly on Page 3 only">💾 Save Policy</button>
      `;
      tabToggleHtml = `
        <div style="display:flex; flex-direction:column; gap:3px;">
          <label class="ins-setting-toggle" title="ON: run Option A upload automatically when Page 3 opens">
            <input type="checkbox" class="ins-opt-toggle" data-key="autoUploadPage3" ${extSettings.autoUploadPage3 ? "checked" : ""} />
            <span>📎 Auto-Upload Docs when Page 3 opens</span>
          </label>
          <label class="ins-setting-toggle" title="ON: click SAVE automatically after green uploads | OFF: hold for review">
            <input type="checkbox" class="ins-opt-toggle" data-key="autoSavePolicy" ${extSettings.autoSavePolicy ? "checked" : ""} />
            <span>💾 Auto-Click Policy SAVE after Upload</span>
          </label>
          <label class="ins-setting-toggle" title="ON: auto-capture Unique ID from Top 50 Records once Policy SAVE opens List page">
            <input type="checkbox" class="ins-opt-toggle" data-key="autoCaptureUidAfterSave" ${extSettings.autoCaptureUidAfterSave ? "checked" : ""} />
            <span>🏆 Auto-Capture ID on Top 50 after Save</span>
          </label>
          <div style="display:flex; align-items:center; justify-content:space-between; gap:6px; padding-top:2px;">
            <label class="ins-setting-toggle" style="flex:1;" title="Block Auto-Save if Portal Final Premium differs from PDF Total by more than Max Diff">
              <input type="checkbox" class="ins-opt-toggle" data-key="amountGuardEnabled" ${extSettings.amountGuardEnabled ? "checked" : ""} />
              <span>🛡️ Pre-Save Amount Guard</span>
            </label>
            <span style="font-size:10px; color:#cbd5e1;">Max ₹</span>
            <input type="number" min="0" step="1" id="ins-amount-guard-diff" value="${Number(extSettings.amountGuardMaxDiff ?? 3)}" style="width:46px; padding:2px 4px; font-size:11px; border-radius:4px; border:1px solid #475569; background:#0f172a; color:#f8fafc;" />
          </div>
        </div>
      `;
    } else if (tab === "TOP50") {
      tabActionsHtml = `
        <button class="ins-ext-btn green" id="ins-btn-uid">🏆 Capture Unique ID</button>
      `;
      tabToggleHtml = `
        <div style="display:flex; flex-direction:column; gap:4px;">
          <label class="ins-setting-toggle" title="ON: auto-capture Unique ID from Top 50 Records once Policy SAVE opens List page">
            <input type="checkbox" class="ins-opt-toggle" data-key="autoCaptureUidAfterSave" ${extSettings.autoCaptureUidAfterSave ? "checked" : ""} />
            <span>🏆 Auto-Capture ID on Top 50 after Save</span>
          </label>
          ${renderBenchmarkSectionHtml()}
        </div>
      `;
    } else {
      tabActionsHtml = `
        <button class="ins-ext-btn" id="ins-btn-p1">📝 Fill Page 1 (Basic + Prem)</button>
        <button class="ins-ext-btn amber" id="ins-btn-p2">🚗 Fill Page 2</button>
      `;
      tabToggleHtml = `
        <div style="display:flex; flex-direction:column; gap:3px;">
          <label class="ins-setting-toggle" title="ON: auto-click Next after Page 1 if all mandatory fields & Final Premium pass | OFF: hold for user">
            <input type="checkbox" class="ins-opt-toggle" data-key="autoNextPage1" ${extSettings.autoNextPage1 ? "checked" : ""} />
            <span>⚡ Auto-Click Next after Page 1</span>
          </label>
          <label class="ins-setting-toggle" title="ON: after Unique ID capture, if next policy already has a Group Code, auto-open + Add New GI Policy & fill Page 1">
            <input type="checkbox" class="ins-opt-toggle" data-key="autoStartNextIfGroupCode" ${extSettings.autoStartNextIfGroupCode ? "checked" : ""} />
            <span>🚀 Auto-Start Next Policy if Group Code Exists</span>
          </label>
        </div>
      `;
    }

    const extraDocs = Array.isArray(activeCase.other_documents) ? activeCase.other_documents : [];
    const policyPdfHtml = activeCase.filename
      ? `<div style="margin-top:4px; padding:4px 6px; border-radius:6px; background:rgba(16,185,129,0.14); border:1px solid rgba(16,185,129,0.35); color:#6ee7b7;">
           📄 <b>Policy PDF:</b> <code>${escHtml(activeCase.filename)}</code>
           ${extraDocs.length > 0 ? `<div style="color:#cbd5e1; font-size:10px; margin-top:2px;">📎 <b>Other Docs (${extraDocs.length}):</b> ${escHtml(extraDocs.join(", "))}</div>` : ""}
         </div>`
      : "";

    body.innerHTML = `
      ${switcherHtml}

      <div class="ins-step-tabs">
        <button type="button" class="ins-step-tab ${tab === "CLIENT" ? "active" : ""}" data-tab="CLIENT">Client</button>
        <button type="button" class="ins-step-tab ${tab === "PAGE1" ? "active" : ""}" data-tab="PAGE1">Page 1</button>
        <button type="button" class="ins-step-tab ${tab === "PAGE2" ? "active" : ""}" data-tab="PAGE2">Page 2</button>
        <button type="button" class="ins-step-tab ${tab === "PAGE3" ? "active" : ""}" data-tab="PAGE3">Docs</button>
        <button type="button" class="ins-step-tab ${tab === "TOP50" ? "active" : ""}" data-tab="TOP50">Top 50</button>
      </div>

      <div class="ins-portal-meta">
        <div>
          <strong>#${activeCase.case_seq || 1} &bull; ${escHtml(f.client_name || "Unknown Client")}</strong>
          ${(activeCase.completed || activeCase.unique_id) ? ' <span style="color:#34d399;font-weight:700;">&bull; ✅ Completed</span>' : ""}
        </div>
        <div>Pol: <code>${escHtml(f.policy_no || "Pending")}</code> | TPA: <strong>${escHtml(activeCase.tpa_code || "-")}</strong></div>
        <div>Group: <strong>${escHtml(activeCase.client_group_code || "Pending")}</strong> | Unique ID: <strong>${escHtml(activeCase.unique_id || "-")}</strong></div>
        ${rule.insuranceType ? `<div style="color:#93c5fd;">Target: <b>${escHtml(rule.insuranceType)}</b> &rarr; <b>${escHtml(rule.productName)}</b></div>` : ""}
        ${policyPdfHtml}
      </div>

      <div class="ins-portal-actions">
        ${tabActionsHtml}
        <button class="ins-ext-btn gray sm" id="ins-btn-open-ws">🛡️ Extractor</button>
      </div>

      ${tabToggleHtml}

      <div class="ins-portal-status" id="ins-portal-status">
        ${
          tab === "CLIENT"
            ? "Client Master: click 'Add / Fill Client', save client, then 'Capture Group Code'."
            : tab === "PAGE2"
            ? "Policy Page 2: fill IDV & Motor details (Honda TW selects HONDA SCOOTER), then Next."
            : tab === "PAGE3"
            ? "Page 3 Upload (Option A): attaches Policy PDF + Other Docs from Downloads automatically."
            : tab === "TOP50"
            ? "Top 50 Records: click 'Capture Unique ID' to match Policy No & update Excel/Gmail."
            : "Policy Page 1: clicks & picks Client, Company, BA Name, 2W/4W Product & DD-MMM-YYYY Dates."
        }
      </div>
    `;

    const switcher = document.getElementById("ins-case-switcher");
    if (switcher) {
      switcher.onchange = (e) => {
        const fid = e.target.value;
        safeSendMessage(
          { type: "SWITCH_ACTIVE_FILE", session_id: activeSessionId, file_id: fid },
          (resp) => {
            if (resp?.ok && resp.data) {
              activeCase = resp.data;
              renderPanelBody();
              showToast(`Switched to #${activeCase.case_seq || 1}: ${activeCase.fields?.client_name || fid}`);
            }
          }
        );
      };
    }

    body.querySelectorAll(".ins-step-tab").forEach((btn) => {
      btn.onclick = () => {
        selectedStepTab = btn.dataset.tab;
        renderPanelBody();
      };
    });

    document.getElementById("ins-btn-open-ws").onclick = () => safeSendMessage({ type: "OPEN_WORKSTATION" });
    document.getElementById("ins-btn-client-fill")?.addEventListener("click", () => fillClientMaster());
    document.getElementById("ins-btn-client-code")?.addEventListener("click", () => captureClientGroupCode());
    document.getElementById("ins-btn-batch-clients")?.addEventListener("click", startBatchAllClients);
    body.querySelectorAll(".ins-opt-toggle").forEach((chk) => {
      chk.onchange = () => {
        const key = chk.dataset.key;
        const val = Boolean(chk.checked);
        if (key) {
          extSettings[key] = val;
          if (key === "autoSaveClient") autoSaveClient = val;
          chrome.storage.local.set({ [key]: val }).catch(() => {});
          renderPanelBody();
          showToast(`${val ? "⚡ Auto-Click" : "✋ Hold"} updated (${key})`);
        }
      };
    });
    document.getElementById("ins-amount-guard-diff")?.addEventListener("change", (e) => {
      const val = Math.max(0, Number(e.target.value || 0) || 0);
      extSettings.amountGuardMaxDiff = val;
      chrome.storage.local.set({ amountGuardMaxDiff: val }).catch(() => {});
      showToast(`🛡️ Amount Guard Max Diff set to ₹${val}`);
    });
    document.getElementById("ins-btn-p1")?.addEventListener("click", fillPolicyPage1);
    document.getElementById("ins-btn-p2")?.addEventListener("click", fillPolicyPage2);
    document.getElementById("ins-btn-p2-next-upload")?.addEventListener("click", nextPage2AndUpload);
    document.getElementById("ins-btn-p3-upload")?.addEventListener("click", () => uploadPage3Documents({ respectAutoSave: true }));
    document.getElementById("ins-btn-save-policy")?.addEventListener("click", savePolicyOnlyOnPage3);
    document.getElementById("ins-btn-uid")?.addEventListener("click", () => captureUniqueIdFromTable({ autoTriggerTop50: true }));
    wireBenchmarkEvents();
  }

  function makeDraggable(panel, handle) {
    let startX = 0, startY = 0, origRight = 16, origTop = 66, dragging = false;
    handle.addEventListener("mousedown", (e) => {
      if (e.target.tagName === "BUTTON") return;
      dragging = true;
      startX = e.clientX;
      startY = e.clientY;
      const rect = panel.getBoundingClientRect();
      origTop = rect.top;
      origRight = window.innerWidth - rect.right;
    });
    window.addEventListener("mousemove", (e) => {
      if (!dragging) return;
      const dx = e.clientX - startX;
      const dy = e.clientY - startY;
      panel.style.top = `${Math.max(8, origTop + dy)}px`;
      panel.style.right = `${Math.max(8, origRight - dx)}px`;
    });
    window.addEventListener("mouseup", () => {
      dragging = false;
    });
  }

  function mountPanel() {
    if (document.getElementById(PANEL_ID)) return;
    const panel = document.createElement("div");
    panel.id = PANEL_ID;
    panel.className = "ins-portal-panel";
    panel.innerHTML = `
      <div class="ins-portal-head" id="ins-portal-drag">
        <span>🛡️ Extractor Beta v4 (:5052)</span>
        <button type="button" id="ins-panel-toggle" style="background:none;border:none;color:#94a3b8;cursor:pointer;font-weight:700;font-size:14px;">—</button>
      </div>
      <div class="ins-portal-body" id="ins-portal-body">Loading active case...</div>
    `;
    document.body.appendChild(panel);
    makeDraggable(panel, document.getElementById("ins-portal-drag"));

    const toggle = document.getElementById("ins-panel-toggle");
    const body = document.getElementById("ins-portal-body");
    toggle.onclick = () => {
      const hidden = body.style.display === "none";
      body.style.display = hidden ? "flex" : "none";
      toggle.textContent = hidden ? "—" : "+";
    };

    try {
      chrome.storage.local.get(extSettings, (cfg) => {
        syncSettingsFromObj(cfg);
        renderPanelBody();
      });
      chrome.storage.onChanged.addListener((changes, area) => {
        if (area === "local") {
          let changed = false;
          Object.keys(extSettings).forEach((k) => {
            if (changes[k]) {
              if (typeof extSettings[k] === "number") {
                const n = Number(changes[k].newValue);
                if (!Number.isNaN(n)) {
                  extSettings[k] = Math.max(0, n);
                  changed = true;
                }
              } else {
                extSettings[k] = Boolean(changes[k].newValue);
                changed = true;
              }
            }
          });
          if (changed) {
            autoSaveClient = Boolean(extSettings.autoSaveClient);
            renderPanelBody();
          }
        }
      });
    } catch {}

    loadAllAndActive();
    resumeBenchmarkIfRunning();

    let lastCtx = detectPortalContext();
    setInterval(() => {
      if (document.hidden || selectedStepTab) return;
      const cur = detectPortalContext();
      if (cur !== lastCtx) {
        lastCtx = cur;
        renderPanelBody();
        if (
          cur === "PAGE3" &&
          extSettings.autoUploadPage3 &&
          activeCase &&
          !page3UploadRunning &&
          lastAutoUploadedPage3Key !== activeCase.file_id
        ) {
          setTimeout(() => {
            if (isPage3Visible() && !page3UploadRunning && activeCase && lastAutoUploadedPage3Key !== activeCase.file_id) {
              uploadPage3Documents({ respectAutoSave: true });
            }
          }, 400);
        }
      }
    }, 2500);
  }

  if (document.readyState === "loading") {
    document.addEventListener("DOMContentLoaded", mountPanel);
  } else {
    mountPanel();
  }
})();
