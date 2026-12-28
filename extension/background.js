const WORKSTATION_BASE = "http://localhost:5052";

let downloadRouteState = {
  folder: "",
  subject: "",
  mail_body: "",
  mail_date: "",
  thread_id: "",
  tabId: null,
  expiresAt: 0
};

// Beta v4 Pro: isolated Excel benchmark download routing (mineinsu.com -> ~/Downloads/insurance_benchmark_v4/<uid>/)
let benchmarkRouteState = {
  active: false,
  unique_id: "",
  tabId: null,
  expiresAt: 0
};

// AI Audit Suite: isolated live audit vault routing (mineinsu.com -> ~/Downloads/Entry/audit_vault/<run_id>/<uid>/)
let auditRouteState = {
  active: false,
  run_id: "",
  unique_id: "",
  tabId: null,
  expiresAt: 0
};

// Track downloadId -> case metadata for post-download auto-unzip & policy extraction
const routedDownloadMeta = {};
const routedBenchmarkMeta = {};
const routedAuditMeta = {};
const processedDownloadIds = new Set();
const recentFolderIngests = new Map();

function markProcessedDownload(id) {
  processedDownloadIds.add(id);
  if (processedDownloadIds.size > 200) {
    const first = processedDownloadIds.values().next().value;
    processedDownloadIds.delete(first);
  }
}

function persistWorkerState() {
  try {
    chrome.storage?.session?.set({
      sw_downloadRouteState: downloadRouteState,
      sw_benchmarkRouteState: benchmarkRouteState,
      sw_auditRouteState: auditRouteState,
      sw_routedDownloadMeta: routedDownloadMeta,
      sw_routedBenchmarkMeta: routedBenchmarkMeta,
      sw_routedAuditMeta: routedAuditMeta
    }).catch(() => {});
  } catch {}
}

async function restoreWorkerState() {
  try {
    const st = await chrome.storage?.session?.get([
      "sw_downloadRouteState",
      "sw_benchmarkRouteState",
      "sw_auditRouteState",
      "sw_routedDownloadMeta",
      "sw_routedBenchmarkMeta",
      "sw_routedAuditMeta"
    ]);
    if (!st) return;
    if (st.sw_downloadRouteState && !downloadRouteState.folder) {
      downloadRouteState = st.sw_downloadRouteState;
    }
    if (st.sw_benchmarkRouteState && !benchmarkRouteState.active) {
      benchmarkRouteState = st.sw_benchmarkRouteState;
    }
    if (st.sw_auditRouteState && !auditRouteState.active) {
      auditRouteState = st.sw_auditRouteState;
    }
    if (st.sw_routedDownloadMeta) {
      Object.assign(routedDownloadMeta, st.sw_routedDownloadMeta);
    }
    if (st.sw_routedBenchmarkMeta) {
      Object.assign(routedBenchmarkMeta, st.sw_routedBenchmarkMeta);
    }
    if (st.sw_routedAuditMeta) {
      Object.assign(routedAuditMeta, st.sw_routedAuditMeta);
    }
  } catch {}
}
restoreWorkerState();

function sanitizeFolderName(name) {
  return String(name || "case")
    .replace(/[<>:"/\\|?*\x00-\x1F]/g, "_")
    .replace(/\s+/g, "_")
    .replace(/_+/g, "_")
    .slice(0, 80)
    .replace(/^_+|_+$/g, "") || "case";
}

// Route Gmail attachment downloads into Downloads/insurance_cases_v4/<CaseFolder>/
// and active mineinsu.com Benchmark downloads into Downloads/insurance_benchmark_v4/<UniqueID>/
chrome.downloads.onDeterminingFilename.addListener((item, suggest) => {
  const now = Date.now();
  const srcUrl = ((item.url || "") + " " + (item.referrer || "")).toLowerCase();
  const isGmailUrl = srcUrl.includes("mail.google.com") || srcUrl.includes("googleusercontent.com");
  if (
    auditRouteState.active &&
    auditRouteState.run_id &&
    auditRouteState.unique_id &&
    now < auditRouteState.expiresAt &&
    !isGmailUrl
  ) {
    const rawBase = (item.filename || "").split(/[\\/]/).pop() || `${auditRouteState.unique_id}.pdf`;
    const cleanBase = rawBase.toLowerCase().endsWith(".pdf") ? rawBase : `${rawBase}.pdf`;
    const runId = sanitizeFolderName(auditRouteState.run_id);
    const uid = sanitizeFolderName(auditRouteState.unique_id);
    const target = `Entry/audit_vault/${runId}/${uid}/${cleanBase}`;
    routedAuditMeta[item.id] = {
      run_id: runId,
      unique_id: uid,
      tabId: auditRouteState.tabId
    };
    auditRouteState.active = false;
    persistWorkerState();
    suggest({ filename: target, conflictAction: "overwrite" });
    return;
  }

  if (
    benchmarkRouteState.active &&
    benchmarkRouteState.unique_id &&
    now < benchmarkRouteState.expiresAt &&
    !isGmailUrl
  ) {
    const rawBase = (item.filename || "").split(/[\\/]/).pop() || `${benchmarkRouteState.unique_id}.pdf`;
    const cleanBase = rawBase.toLowerCase().endsWith(".pdf") ? rawBase : `${rawBase}.pdf`;
    const uid = sanitizeFolderName(benchmarkRouteState.unique_id);
    const target = `insurance_benchmark_v4/${uid}/${cleanBase}`;
    routedBenchmarkMeta[item.id] = {
      unique_id: uid,
      tabId: benchmarkRouteState.tabId
    };
    benchmarkRouteState.active = false;
    persistWorkerState();
    suggest({ filename: target, conflictAction: "overwrite" });
    return;
  }

  if (
    downloadRouteState.folder &&
    now < downloadRouteState.expiresAt &&
    (item.url.includes("mail.google.com") ||
      item.url.includes("googleusercontent.com") ||
      item.referrer?.includes("mail.google.com"))
  ) {
    const cleanBase = item.filename.split(/[\\/]/).pop() || "attachment";
    const target = `insurance_cases_v4/${downloadRouteState.folder}/${cleanBase}`;
    routedDownloadMeta[item.id] = {
      folder: downloadRouteState.folder,
      subject: downloadRouteState.subject,
      mail_body: downloadRouteState.mail_body,
      mail_date: downloadRouteState.mail_date,
      thread_id: downloadRouteState.thread_id,
      tabId: downloadRouteState.tabId
    };
    chrome.storage.local.set({ lastRoutedMeta: routedDownloadMeta[item.id] }).catch(() => {});
    persistWorkerState();
    suggest({ filename: target, conflictAction: "overwrite" });
    return;
  }
  suggest();
});

// Once a download completes, route either to Benchmark ingest or Gmail case unzip/extraction
chrome.downloads.onChanged.addListener(async (delta) => {
  if (!delta.state || delta.state.current !== "complete") return;
  if (processedDownloadIds.has(delta.id)) return;
  markProcessedDownload(delta.id);
  await restoreWorkerState();

  chrome.downloads.search({ id: delta.id }, async (items) => {
    const item = items && items[0];
    if (!item || !item.filename) return;

    const auditMeta = routedAuditMeta[delta.id];
    if (auditMeta || (item.filename && item.filename.includes("audit_vault"))) {
      let targetRunId = auditMeta?.run_id || "";
      let targetUid = auditMeta?.unique_id || "";
      if ((!targetRunId || !targetUid) && item.filename.includes("audit_vault")) {
        const parts = item.filename.replace(/\\/g, "/").split("/");
        const aIdx = parts.indexOf("audit_vault");
        if (aIdx >= 0) {
          if (!targetRunId && parts[aIdx + 1]) targetRunId = parts[aIdx + 1];
          if (!targetUid && parts[aIdx + 2]) targetUid = parts[aIdx + 2];
        }
      }
      const tabId = auditMeta?.tabId || auditRouteState.tabId || null;
      if (auditMeta) delete routedAuditMeta[delta.id];
      if (!targetRunId || !targetUid) return;
      try {
        const res = await apiRequest("/api/ai-audit/ingest", "POST", {
          run_id: targetRunId,
          unique_id: targetUid,
          file_path: item.filename
        });
        await chrome.storage.local
          .set({ lastAuditIngest: { run_id: targetRunId, unique_id: targetUid, ok: true, data: res, ts: Date.now() } })
          .catch(() => {});
        if (tabId) {
          chrome.tabs
            .sendMessage(tabId, {
              type: "AUDIT_FILE_INGESTED",
              run_id: targetRunId,
              unique_id: targetUid,
              data: res
            })
            .catch(() => {});
        }
      } catch (err) {
        await chrome.storage.local
          .set({ lastAuditIngest: { run_id: targetRunId, unique_id: targetUid, ok: false, error: String(err.message || err), ts: Date.now() } })
          .catch(() => {});
        if (tabId) {
          chrome.tabs
            .sendMessage(tabId, {
              type: "AUDIT_FILE_ERROR",
              run_id: targetRunId,
              unique_id: targetUid,
              error: String(err.message || err)
            })
            .catch(() => {});
        }
      }
      return;
    }

    const benchMeta = routedBenchmarkMeta[delta.id];
    if (benchMeta || (item.filename && item.filename.includes("insurance_benchmark_v4"))) {
      let targetUid = benchMeta?.unique_id || "";
      if (!targetUid && item.filename.includes("insurance_benchmark_v4")) {
        const parts = item.filename.replace(/\\/g, "/").split("/");
        const bIdx = parts.indexOf("insurance_benchmark_v4");
        if (bIdx >= 0 && parts[bIdx + 1]) targetUid = parts[bIdx + 1];
      }
      const tabId = benchMeta?.tabId || benchmarkRouteState.tabId || null;
      if (benchMeta) delete routedBenchmarkMeta[delta.id];
      if (!targetUid) return;
      try {
        const res = await apiRequest("/api/benchmark/ingest", "POST", {
          unique_id: targetUid,
          file_path: item.filename
        });
        await chrome.storage.local
          .set({ lastBenchmarkIngest: { unique_id: targetUid, ok: true, data: res, ts: Date.now() } })
          .catch(() => {});
        if (tabId) {
          chrome.tabs
            .sendMessage(tabId, {
              type: "BENCHMARK_FILE_INGESTED",
              unique_id: targetUid,
              data: res
            })
            .catch(() => {});
        }
      } catch (err) {
        await chrome.storage.local
          .set({ lastBenchmarkIngest: { unique_id: targetUid, ok: false, error: String(err.message || err), ts: Date.now() } })
          .catch(() => {});
        if (tabId) {
          chrome.tabs
            .sendMessage(tabId, {
              type: "BENCHMARK_FILE_ERROR",
              unique_id: targetUid,
              error: String(err.message || err)
            })
            .catch(() => {});
        }
      }
      return;
    }

    let meta = routedDownloadMeta[delta.id];
    if (!meta && (item.filename.includes("insurance_cases_v4") || item.filename.includes("insurance_cases"))) {
      const stored = await chrome.storage.local.get(["lastRoutedMeta"]);
      if (stored.lastRoutedMeta && item.filename.includes(stored.lastRoutedMeta.folder)) {
        meta = stored.lastRoutedMeta;
      }
    }
    if (!meta) return;

    delete routedDownloadMeta[delta.id];
    const lower = item.filename.toLowerCase();
    if (!lower.endsWith(".zip") && !lower.endsWith(".pdf")) return;

    const lockKey = `${meta.folder}::${item.filename.split(/[\\/]/).pop()}`;
    const lastTs = recentFolderIngests.get(lockKey) || 0;
    if (Date.now() - lastTs < 30_000) return;
    recentFolderIngests.set(lockKey, Date.now());

    try {
      const res = await apiRequest("/api/case/ingest-download", "POST", {
        file_path: item.filename,
        folder: meta.folder,
        subject: meta.subject,
        mail_body: meta.mail_body || "",
        mail_date: meta.mail_date,
        thread_id: meta.thread_id
      });
      const chosenActiveId = (res && (res.active_file_id || res.file_id)) || "";
      if (chosenActiveId) {
        await chrome.storage.local.set({
          activeFileId: chosenActiveId,
          activeSessionId: res.session_id || ""
        });
      }
      if (meta.tabId) {
        chrome.tabs.sendMessage(meta.tabId, { type: "INGEST_COMPLETE", data: res }).catch(() => {});
      }
    } catch (err) {
      if (meta.tabId) {
        chrome.tabs
          .sendMessage(meta.tabId, {
            type: "INGEST_ERROR",
            error: String(err.message || err)
          })
          .catch(() => {});
      }
    }
  });
});

async function apiRequest(path, method = "GET", body = null, timeoutMs = null) {
  const ms = timeoutMs || (method === "GET" ? 4500 : 25000);
  const ctrl = new AbortController();
  const timer = setTimeout(() => ctrl.abort(), ms);
  const opts = {
    method,
    headers: { "Content-Type": "application/json" },
    signal: ctrl.signal
  };
  if (body !== null) {
    opts.body = JSON.stringify(body);
  }
  try {
    const resp = await fetch(`${WORKSTATION_BASE}${path}`, opts);
    const text = await resp.text();
    let data = {};
    try {
      data = JSON.parse(text);
    } catch {
      data = { raw: text };
    }
    if (!resp.ok) {
      throw new Error(data.error || data.message || `HTTP ${resp.status}`);
    }
    return data;
  } finally {
    clearTimeout(timer);
  }
}

chrome.runtime.onMessage.addListener((msg, sender, sendResponse) => {
  (async () => {
    try {
      if (msg.type === "SET_DOWNLOAD_FOLDER") {
        downloadRouteState = {
          folder: sanitizeFolderName(msg.folder),
          expiresAt: Date.now() + 90_000 // active for 90s while downloading attachments
        };
        persistWorkerState();
        sendResponse({ ok: true, folder: downloadRouteState.folder });
        return;
      }

      if (msg.type === "SEND_MAIL_CASE") {
        const data = await apiRequest("/api/case/from-mail", "POST", msg.payload);
        if (data.attachment_folder) {
          downloadRouteState = {
            folder: sanitizeFolderName(data.attachment_folder),
            subject: msg.payload.subject || "",
            mail_body: msg.payload.mail_body || "",
            mail_date: msg.payload.mail_date || "",
            thread_id: msg.payload.thread_id || "",
            tabId: sender?.tab?.id || null,
            expiresAt: Date.now() + 90_000
          };
          await chrome.storage.local.set({ lastRoutedMeta: downloadRouteState });
          persistWorkerState();
        }
        await chrome.storage.local.set({
          activeCaseId: data.case_id || "",
          activeThreadId: msg.payload.thread_id || ""
        });
        sendResponse({ ok: true, data });
        return;
      }

      if (msg.type === "FETCH_ACTIVE_CASE") {
        // Server's /api/case/active is the single source of truth (keeps #1 default until completed,
        // respects Workstation Portal Active clicks, and auto-advances #1 -> #2).
        const data = await apiRequest("/api/case/active");
        if (data?.file_id) {
          await chrome.storage.local.set({
            activeFileId: data.file_id,
            activeSessionId: data.session_id || ""
          });
        }
        sendResponse({ ok: true, data });
        return;
      }

      if (msg.type === "CHECK_HEALTH") {
        const data = await apiRequest("/api/health");
        sendResponse({ ok: true, data });
        return;
      }

      if (msg.type === "SAVE_CLIENT_CODE") {
        const data = await apiRequest("/api/case/client-code", "POST", msg.payload);
        sendResponse({ ok: true, data });
        return;
      }

      if (msg.type === "SAVE_UNIQUE_ID") {
        const data = await apiRequest("/api/case/unique-id", "POST", msg.payload);
        if (data?.next_active_file_id) {
          await chrome.storage.local.set({
            activeFileId: data.next_active_file_id,
            activeSessionId: data.session_id || ""
          });
        }
        sendResponse({ ok: true, data });
        return;
      }

      if (msg.type === "SAVE_PORTAL_MAPPING") {
        const data = await apiRequest("/api/portal-mapping", "POST", msg.payload);
        sendResponse({ ok: true, data });
        return;
      }

      if (msg.type === "GET_THREAD_UNIQUE_ID") {
        const params = new URLSearchParams();
        if (msg.thread_id) params.set("thread_id", msg.thread_id);
        if (msg.subject) params.set("subject", msg.subject);
        const q = params.toString() ? `?${params.toString()}` : "";
        const data = await apiRequest(`/api/case/reply-info${q}`);
        sendResponse({ ok: true, data });
        return;
      }

      if (msg.type === "CLEAR_MISSING_QUERY") {
        const fid = encodeURIComponent(msg.file_id || "");
        const data = await apiRequest(`/api/case/${fid}/clear-missing`, "POST", {});
        sendResponse({ ok: true, data });
        return;
      }

      if (msg.type === "GET_SESSION_CASES") {
        const data = await apiRequest("/api/session/latest");
        sendResponse({ ok: true, data });
        return;
      }

      if (msg.type === "SYNC_EXCEL_SESSION") {
        const data = await apiRequest("/api/excel/sync-session", "POST", msg.payload || {});
        sendResponse({ ok: true, data });
        return;
      }

      if (msg.type === "GET_SETTINGS") {
        const data = await apiRequest("/api/settings");
        sendResponse({ ok: true, data });
        return;
      }

      if (msg.type === "SAVE_SETTINGS") {
        const data = await apiRequest("/api/settings", "POST", msg.payload || {});
        sendResponse({ ok: true, data });
        return;
      }

      if (msg.type === "SWITCH_ACTIVE_FILE") {
        const fid = msg.file_id || "";
        const sid = msg.session_id || "";
        await chrome.storage.local.set({ activeFileId: fid, activeSessionId: sid });
        await apiRequest("/api/case/set-active", "POST", { session_id: sid, file_id: fid });
        const caseData = fid
          ? await apiRequest(`/api/case/${encodeURIComponent(fid)}`)
          : await apiRequest("/api/case/active");
        sendResponse({ ok: true, data: caseData });
        return;
      }

      if (msg.type === "OPEN_WORKSTATION") {
        const existingTabs = await chrome.tabs.query({
          url: ["http://localhost:5052/*", "http://127.0.0.1:5052/*"]
        });
        if (existingTabs && existingTabs.length > 0) {
          // Focus the last open Extractor tab instead of creating duplicate tabs
          const target = existingTabs[existingTabs.length - 1];
          await chrome.windows.update(target.windowId, { focused: true }).catch(() => {});
          await chrome.tabs.update(target.id, { active: true });
        } else {
          await chrome.tabs.create({ url: WORKSTATION_BASE });
        }
        sendResponse({ ok: true });
        return;
      }

      if (msg.type === "BENCHMARK_SET_TARGET") {
        benchmarkRouteState = {
          active: true,
          unique_id: sanitizeFolderName(msg.unique_id || ""),
          tabId: sender?.tab?.id || null,
          expiresAt: Date.now() + 30_000
        };
        sendResponse({ ok: true, unique_id: benchmarkRouteState.unique_id });
        return;
      }

      if (msg.type === "BENCHMARK_CLEAR_TARGET") {
        benchmarkRouteState = { active: false, unique_id: "", tabId: null, expiresAt: 0 };
        sendResponse({ ok: true });
        return;
      }

      if (msg.type === "BENCHMARK_GET_QUEUE") {
        const params = new URLSearchParams();
        if (msg.mode) params.set("mode", msg.mode);
        if (msg.company) params.set("company", msg.company);
        if (msg.min_uid) params.set("min_uid", String(msg.min_uid));
        if (msg.max_uid) params.set("max_uid", String(msg.max_uid));
        if (msg.limit) params.set("limit", String(msg.limit));
        if (msg.skip_cached !== undefined) params.set("skip_cached", msg.skip_cached ? "1" : "0");
        const data = await apiRequest(`/api/benchmark/queue?${params.toString()}`);
        sendResponse({ ok: true, data });
        return;
      }

      if (msg.type === "BENCHMARK_REPLAY") {
        const data = await apiRequest("/api/benchmark/replay", "POST", {});
        sendResponse({ ok: true, data });
        return;
      }

      if (msg.type === "BENCHMARK_SUMMARY") {
        const data = await apiRequest("/api/benchmark/summary");
        sendResponse({ ok: true, data });
        return;
      }

      if (msg.type === "AUDIT_SET_TARGET") {
        auditRouteState = {
          active: true,
          run_id: sanitizeFolderName(msg.run_id || ""),
          unique_id: sanitizeFolderName(msg.unique_id || ""),
          tabId: sender?.tab?.id || null,
          expiresAt: Date.now() + 30_000
        };
        persistWorkerState();
        sendResponse({ ok: true, run_id: auditRouteState.run_id, unique_id: auditRouteState.unique_id });
        return;
      }

      if (msg.type === "AUDIT_CLEAR_TARGET") {
        auditRouteState = { active: false, run_id: "", unique_id: "", tabId: null, expiresAt: 0 };
        persistWorkerState();
        sendResponse({ ok: true });
        return;
      }

      if (msg.type === "AUDIT_GET_QUEUE") {
        const data = await apiRequest("/api/ai-audit/queue", "POST", {
          run_id: msg.run_id || "",
          min_uid: msg.min_uid,
          max_uid: msg.max_uid,
          uid_list: msg.uid_list,
          batch_size: msg.batch_size || 12,
          skip_downloaded: msg.skip_downloaded !== false
        });
        sendResponse({ ok: true, data });
        return;
      }

      if (msg.type === "OPEN_AI_AUDIT") {
        const hashPart = typeof msg.hash === "string" && msg.hash.startsWith("#") ? msg.hash : "";
        const auditUrl = `${WORKSTATION_BASE}/audit${hashPart}`;
        const existingTabs = await chrome.tabs.query({ url: [`${WORKSTATION_BASE}/audit*`] });
        if (existingTabs && existingTabs.length > 0) {
          const target = existingTabs[existingTabs.length - 1];
          await chrome.windows.update(target.windowId, { focused: true }).catch(() => {});
          await chrome.tabs.update(target.id, { active: true, url: auditUrl });
        } else {
          await chrome.tabs.create({ url: auditUrl });
        }
        sendResponse({ ok: true });
        return;
      }

      if (msg.type === "AI_AUDIT_GMAIL_SYNC") {
        const data = await apiRequest("/api/ai-audit/gmail-sync", "POST", msg.payload || {});
        sendResponse({ ok: true, data });
        return;
      }

      if (msg.type === "AI_AUDIT_LOG_SKIP") {
        const data = await apiRequest("/api/ai-audit/log-skip", "POST", {
          run_id: msg.run_id || "",
          unique_id: msg.unique_id || "",
          reason: msg.reason || "UNKNOWN",
          client_name: msg.client_name || "",
          policy_no: msg.policy_no || "",
          ins_com: msg.ins_com || ""
        });
        sendResponse({ ok: true, data });
        return;
      }

      if (msg.type === "FETCH_CASE_ATTACHMENTS") {
        const fid = encodeURIComponent(msg.file_id || "");
        const sid = encodeURIComponent(msg.session_id || "");
        const q = sid ? `?session_id=${sid}` : "";
        const manifest = await apiRequest(`/api/case/${fid}/attachments-manifest${q}`);
        if (!manifest?.ok) {
          sendResponse({ ok: false, error: manifest?.error || "Manifest error" });
          return;
        }
        const fetchBytes = async (role, meta) => {
          const url = `${WORKSTATION_BASE}/api/case/${encodeURIComponent(manifest.file_id)}/attachment-file?role=${encodeURIComponent(role)}&name=${encodeURIComponent(meta.filename)}${sid ? `&session_id=${sid}` : ""}`;
          const r = await fetch(url);
          if (!r.ok) throw new Error(`Failed reading ${meta.filename} (${r.status})`);
          const buf = await r.arrayBuffer();
          return {
            filename: meta.filename,
            mime: meta.mime || "application/octet-stream",
            bytes: Array.from(new Uint8Array(buf))
          };
        };
        const policyFile = manifest.policy_pdf ? await fetchBytes("policy", manifest.policy_pdf) : null;
        const otherFiles = [];
        for (const m of manifest.other_documents || []) {
          otherFiles.push(await fetchBytes("other", m));
        }
        sendResponse({
          ok: true,
          data: {
            file_id: manifest.file_id,
            attachment_folder: manifest.attachment_folder || "",
            policy_pdf: policyFile,
            other_documents: otherFiles
          }
        });
        return;
      }

      if (msg.type === "TRUSTED_CLICK") {
        const tabId = sender?.tab?.id;
        const x = Number(msg.x);
        const y = Number(msg.y);
        if (!tabId || !Number.isFinite(x) || !Number.isFinite(y)) {
          sendResponse({ ok: false, error: "Invalid tabId or coordinates" });
          return;
        }
        try {
          await chrome.debugger.attach({ tabId }, "1.3");
          await chrome.debugger.sendCommand({ tabId }, "Input.dispatchMouseEvent", {
            type: "mouseMoved",
            x,
            y,
            button: "none",
            clickCount: 0
          });
          await chrome.debugger.sendCommand({ tabId }, "Input.dispatchMouseEvent", {
            type: "mousePressed",
            x,
            y,
            button: "left",
            clickCount: 1
          });
          await chrome.debugger.sendCommand({ tabId }, "Input.dispatchMouseEvent", {
            type: "mouseReleased",
            x,
            y,
            button: "left",
            clickCount: 1
          });
          setTimeout(() => {
            chrome.debugger.detach({ tabId }).catch(() => {});
          }, 120);
          sendResponse({ ok: true, clicked: true, mode: "trustedDebugger" });
        } catch (err) {
          chrome.debugger.detach({ tabId }).catch(() => {});
          sendResponse({ ok: false, error: String(err?.message || err) });
        }
        return;
      }

      if (msg.type === "MAIN_WORLD_CLICK") {
        const tabId = sender?.tab?.id;
        if (!tabId) {
          sendResponse({ ok: false, error: "No sender tab" });
          return;
        }
        const results = await chrome.scripting.executeScript({
          target: { tabId },
          world: "MAIN",
          args: [msg.needles || [], Boolean(msg.preferBottom)],
          func: (needles, preferBottom) => {
            let target = document.querySelector('[data-ins-main-click="1"]');
            if (target) {
              target.removeAttribute("data-ins-main-click");
            } else {
              const norm = (s) => String(s || "").toLowerCase().replace(/[^a-z0-9]/g, "");
              const isVis = (el) => {
                if (el.closest("#ins-mineinsu-panel")) return false;
                const st = window.getComputedStyle(el);
                return st.display !== "none" && st.visibility !== "hidden" && el.getClientRects().length > 0;
              };
              const list = Array.from(
                document.querySelectorAll("button, a, input[type='button'], input[type='submit'], [role='button']")
              ).filter(isVis);
              const hits = [];
              for (const el of list) {
                const n = norm(el.value || el.innerText || el.textContent || el.title || "");
                if (n && needles.some((k) => n === k || n.includes(k))) hits.push(el);
              }
              target = hits.length ? (preferBottom ? hits[hits.length - 1] : hits[0]) : null;
            }
            if (!target) return { clicked: false };

            const href = (target.getAttribute("href") || "").trim();
            if (href.toLowerCase().startsWith("javascript:")) {
              const dp = href.match(/__doPostBack\(\s*['"]([^'"]+)['"]\s*,\s*['"]([^'"]*)['"]\s*\)/i);
              if (dp && typeof window.__doPostBack === "function") {
                window.__doPostBack(dp[1], dp[2]);
                return { clicked: true, mode: "doPostBack" };
              }
              const fn = href.match(/^javascript:\s*([A-Za-z_$][\w$]*)\(\s*\)\s*;?$/i);
              if (fn && typeof window[fn[1]] === "function") {
                window[fn[1]]();
                return { clicked: true, mode: "fnCall" };
              }
            }
            target.dispatchEvent(new MouseEvent("mousedown", { bubbles: true, cancelable: true }));
            target.dispatchEvent(new MouseEvent("mouseup", { bubbles: true, cancelable: true }));
            target.click();
            return { clicked: true, mode: "nativeClick" };
          }
        });
        sendResponse({ ok: true, result: results?.[0]?.result || { clicked: false } });
        return;
      }

      if (msg.type === "MAIN_WORLD_TYPE_KEY") {
        const tabId = sender?.tab?.id;
        if (!tabId) {
          sendResponse({ ok: false, error: "No sender tab" });
          return;
        }
        const results = await chrome.scripting.executeScript({
          target: { tabId },
          world: "MAIN",
          args: [String(msg.value || ""), String(msg.key || ""), Boolean(msg.triggerAutocomplete)],
          func: (val, lastKey, triggerAc) => {
            const el = document.querySelector('[data-ins-type-target="1"]');
            if (!el) return { ok: false };
            const setter = Object.getOwnPropertyDescriptor(window.HTMLInputElement.prototype, "value")?.set;
            el.focus();
            if (setter) setter.call(el, val);
            else el.value = val;

            const k = lastKey || val.slice(-1) || "Backspace";
            const code = k === "Backspace" ? 8 : (k.charCodeAt(0) || 32);
            el.dispatchEvent(new KeyboardEvent("keydown", { bubbles: true, cancelable: true, key: k, keyCode: code, which: code }));
            el.dispatchEvent(new KeyboardEvent("keypress", { bubbles: true, cancelable: true, key: k, keyCode: code, which: code }));
            try {
              el.dispatchEvent(new InputEvent("input", { bubbles: true, data: k === "Backspace" ? null : k, inputType: k === "Backspace" ? "deleteContentBackward" : "insertText" }));
            } catch {
              el.dispatchEvent(new Event("input", { bubbles: true }));
            }
            el.dispatchEvent(new KeyboardEvent("keyup", { bubbles: true, cancelable: true, key: k, keyCode: code, which: code }));

            if (window.jQuery) {
              try {
                const $el = window.jQuery(el);
                $el.trigger("input").trigger("keyup");
                if (triggerAc && typeof $el.autocomplete === "function") {
                  try { $el.autocomplete("search", val); } catch {}
                }
              } catch {}
            }
            return { ok: true, value: el.value };
          }
        });
        sendResponse({ ok: true, result: results?.[0]?.result || { ok: false } });
        return;
      }

      if (msg.type === "MAIN_WORLD_SET_DATE") {
        const tabId = sender?.tab?.id;
        if (!tabId) {
          sendResponse({ ok: false, error: "No sender tab" });
          return;
        }
        const results = await chrome.scripting.executeScript({
          target: { tabId },
          world: "MAIN",
          args: [msg.portalStr || "", Number(msg.day || 0), Number(msg.month || 0), Number(msg.year || 0)],
          func: (portalStr, day, month, year) => {
            const el = document.querySelector('[data-ins-date-target="1"]');
            if (!el) return { ok: false, reason: "no_target" };
            el.removeAttribute("data-ins-date-target");

            const fullMonths = [
              "January", "February", "March", "April", "May", "June",
              "July", "August", "September", "October", "November", "December"
            ];
            const targetMonthName = fullMonths[month - 1] || "";
            const nativeSetter = Object.getOwnPropertyDescriptor(window.HTMLInputElement.prototype, "value")?.set;
            const writeVal = (inp, val) => {
              if (!inp) return;
              if (nativeSetter) nativeSetter.call(inp, val);
              else inp.value = val;
            };

            // 1. Locate Flatpickr instance on input, sibling, or altInput registry
            let fp = el._flatpickr || el.previousElementSibling?._flatpickr || el.nextElementSibling?._flatpickr;
            if (!fp) {
              const fpEls = document.querySelectorAll(".flatpickr-input");
              for (const node of fpEls) {
                if (node._flatpickr && (node._flatpickr.input === el || node._flatpickr.altInput === el)) {
                  fp = node._flatpickr;
                  break;
                }
              }
            }

            if (fp && typeof fp.setDate === "function" && day && month && year) {
              const dtObj = new Date(year, month - 1, day);
              fp.setDate(dtObj, true);
              if (typeof fp.jumpToDate === "function") fp.jumpToDate(dtObj);
              if (fp.altInput && portalStr && fp.altInput.value !== portalStr) {
                fp.setDate(portalStr, true);
              }
              el.dispatchEvent(new KeyboardEvent("keydown", { bubbles: true, cancelable: true, key: "Enter", code: "Enter", keyCode: 13, which: 13 }));
              el.dispatchEvent(new KeyboardEvent("keyup", { bubbles: true, cancelable: true, key: "Enter", code: "Enter", keyCode: 13, which: 13 }));
              if (typeof fp.close === "function") fp.close();
              el.dispatchEvent(new Event("change", { bubbles: true }));
              el.dispatchEvent(new Event("blur", { bubbles: true }));
              return { ok: true, mode: "flatpickr", value: el.value };
            }

            // 2. jQuery / Bootstrap datepicker
            if (window.jQuery && day && month && year) {
              const $el = window.jQuery(el);
              if (typeof $el.datepicker === "function" && ($el.data("datepicker") || $el.hasClass("hasDatepicker"))) {
                $el.datepicker("setDate", new Date(year, month - 1, day));
                if (typeof $el.datepicker === "function") {
                  try { $el.datepicker("hide"); } catch {}
                }
                $el.trigger("change");
                return { ok: true, mode: "jquery_datepicker", value: el.value };
              }
            }

            // 3. Fallback matching user's exact calendar interaction: set DD-MMM-YYYY, select day in open popup if shown, press Enter!
            el.focus();
            el.click();
            writeVal(el, portalStr);
            el.dispatchEvent(new Event("input", { bubbles: true }));

            const openCal = document.querySelector(".flatpickr-calendar.open");
            if (openCal && day && month && year) {
              const yrInp = openCal.querySelector("input.numInput.cur-year");
              if (yrInp) {
                yrInp.value = String(year);
                yrInp.dispatchEvent(new Event("input", { bubbles: true }));
                yrInp.dispatchEvent(new Event("change", { bubbles: true }));
              }
              const monSel = openCal.querySelector("select.flatpickr-monthDropdown-months");
              if (monSel) {
                monSel.value = String(month - 1);
                monSel.dispatchEvent(new Event("change", { bubbles: true }));
              }
              const exactLabel = `${targetMonthName} ${day}, ${year}`;
              const dayCell =
                openCal.querySelector(`.flatpickr-day[aria-label="${exactLabel}"]`) ||
                Array.from(openCal.querySelectorAll(".flatpickr-day:not(.prevMonthDay):not(.nextMonthDay)")).find(
                  (d) => (d.textContent || "").trim() === String(day)
                );
              if (dayCell) {
                dayCell.dispatchEvent(new MouseEvent("mousedown", { bubbles: true, cancelable: true }));
                dayCell.click();
              }
            }

            el.dispatchEvent(new KeyboardEvent("keydown", { bubbles: true, cancelable: true, key: "Enter", code: "Enter", keyCode: 13, which: 13 }));
            el.dispatchEvent(new KeyboardEvent("keypress", { bubbles: true, cancelable: true, key: "Enter", code: "Enter", keyCode: 13, which: 13 }));
            el.dispatchEvent(new KeyboardEvent("keyup", { bubbles: true, cancelable: true, key: "Enter", code: "Enter", keyCode: 13, which: 13 }));
            el.dispatchEvent(new Event("change", { bubbles: true }));
            el.dispatchEvent(new Event("blur", { bubbles: true }));
            return { ok: true, mode: "dom_enter", value: el.value };
          }
        });
        sendResponse({ ok: true, result: results?.[0]?.result || { ok: false } });
        return;
      }

      if (msg.type === "SET_ACTIVE_FILE") {
        await chrome.storage.local.set({ activeFileId: msg.file_id || "" });
        sendResponse({ ok: true });
        return;
      }

      if (msg.type === "TRIGGER_GMAIL_BATCH_REPLY") {
        const gmailTabs = await chrome.tabs.query({ url: ["https://mail.google.com/*"] });
        if (!gmailTabs || gmailTabs.length === 0) {
          sendResponse({ ok: false, error: "No open Gmail tab found. Open mail.google.com first." });
          return;
        }
        const target = gmailTabs[gmailTabs.length - 1];
        await chrome.windows.update(target.windowId, { focused: true }).catch(() => {});
        await chrome.tabs.update(target.id, { active: true });
        await chrome.tabs.sendMessage(target.id, { type: "START_GMAIL_BATCH_REPLY" });
        sendResponse({ ok: true });
        return;
      }

      sendResponse({ ok: false, error: "Unknown message type" });
    } catch (err) {
      sendResponse({ ok: false, error: String(err.message || err) });
    }
  })();
  return true;
});
