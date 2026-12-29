(() => {
  "use strict";

  const THEME_KEY = "insAuditTheme";
  const LIVE_SYNC_KEY = "insAuditLiveSync";
  let currentRunId = "";
  let currentStatus = null;
  let activeFilter = "ACTION_NEEDED";
  let searchQuery = "";
  let skippedExpanded = false;
  let insurersExpanded = false;
  let commanderPreviewOpen = false;
  let liveSyncEnabled = true;
  let liveSyncTimer = null;
  let buildPollTimer = null;
  let buildPollTicks = 0;
  let preflightData = null;
  let preflightFilter = "ALL";
  let preflightSearch = "";
  let cloudPreviewOpen = false;

  const PREFLIGHT_BUCKET_META = {
    READY_4_OF_4: { label: "4/4 Ready", cls: "b-ok" },
    MISSING_GMAIL: { label: "Missing Gmail", cls: "b-blue" },
    MISSING_PORTAL: { label: "Missing Portal", cls: "b-purple" },
    PORTAL_ONLY: { label: "Portal-Only (Nov)", cls: "b-warn" },
    MISSING_PDF: { label: "Missing PDF", cls: "b-err" },
    SPECIAL_CANCELLED: { label: "Cancelled", cls: "b-muted" },
    SPECIAL_ENDORSEMENT: { label: "Endorsement", cls: "b-muted" },
  };

  const BUCKET_META = {
    ALL_CLEAN: { label: "🟢 All Clean", cls: "b-ok" },
    EXTRACTOR_FIXED: { label: "✅ Extractor Auto-Fixed", cls: "b-ok" },
    EXTRACTOR_BUG_DEFERRED: { label: "🔴 Extractor Deferred", cls: "b-err" },
    EXCEL_ERROR: { label: "🟠 Excel Error", cls: "b-warn" },
    PORTAL_MISMATCH: { label: "🟣 Portal Mismatch", cls: "b-purple" },
    GMAIL_CONFLICT: { label: "🔵 Gmail Conflict", cls: "b-blue" },
    NO_MAIL_UID: { label: "⚫ No Mail UID", cls: "b-muted" },
  };

  function escHtml(val) {
    return String(val ?? "")
      .replace(/&/g, "&amp;")
      .replace(/</g, "&lt;")
      .replace(/>/g, "&gt;")
      .replace(/"/g, "&quot;")
      .replace(/'/g, "&#39;");
  }

  function safeHttpUrl(url) {
    const s = String(url || "").trim();
    return /^https?:\/\//i.test(s) ? s : "";
  }

  function showBanner(msg, isErr = false) {
    const el = document.getElementById("audit-toast");
    if (!el) return;
    el.textContent = msg;
    el.className = "status-banner show";
    el.style.background = isErr ? "var(--err-bg)" : "var(--accent-soft)";
    el.style.color = isErr ? "var(--err-text)" : "var(--accent-text)";
    clearTimeout(el._t);
    el._t = setTimeout(() => { el.className = "status-banner"; }, 5500);
  }

  function applyTheme(mode) {
    const isDark = mode === "dark";
    document.body.classList.toggle("dark", isDark);
    const btn = document.getElementById("btn-theme-toggle");
    if (btn) btn.textContent = isDark ? "☀️ Light" : "🌙 Dark";
    try { localStorage.setItem(THEME_KEY, isDark ? "dark" : "light"); } catch {}
  }

  async function apiJson(url, opts = {}) {
    const resp = await fetch(url, opts);
    const data = await resp.json().catch(() => ({}));
    if (!resp.ok || data.ok === false) {
      throw new Error(data.error || `HTTP ${resp.status}`);
    }
    return data;
  }

  async function copyText(text) {
    if (navigator.clipboard && navigator.clipboard.writeText) {
      await navigator.clipboard.writeText(text);
      return;
    }
    const ta = document.createElement("textarea");
    ta.value = text;
    ta.style.position = "fixed";
    ta.style.opacity = "0";
    document.body.appendChild(ta);
    ta.select();
    document.execCommand("copy");
    document.body.removeChild(ta);
  }

  function getFilteredRows() {
    const rows = currentStatus?.merged_rows || [];
    const q = searchQuery.trim().toLowerCase();
    return rows.filter((r) => {
      if (activeFilter === "ACTION_NEEDED") {
        if (r.fault_bucket === "ALL_CLEAN" || r.fault_bucket === "EXTRACTOR_FIXED") return false;
      } else if (activeFilter !== "ALL" && r.fault_bucket !== activeFilter) {
        return false;
      }
      if (!q) return true;
      const hay = `${r.uid} ${r.insurer} ${r.client_name} ${r.policy_no} ${r.fault_bucket} ${r.fix_summary} ${r.ai_verdict} ${r.gmail_subject}`.toLowerCase();
      return hay.includes(q);
    });
  }

  function renderFilterChips() {
    const box = document.getElementById("filter-chips");
    if (!box) return;
    const fs = currentStatus?.fault_summary || {};
    const rows = currentStatus?.merged_rows || [];
    const actionCount = rows.filter((r) => r.fault_bucket !== "ALL_CLEAN" && r.fault_bucket !== "EXTRACTOR_FIXED").length;

    const defs = [
      ["ACTION_NEEDED", `All Action Needed (${actionCount})`],
      ["EXTRACTOR_FIXED", `✅ Extractor Auto-Fixed (${fs.EXTRACTOR_FIXED || 0})`],
      ["EXTRACTOR_BUG_DEFERRED", `🔴 Extractor Deferred (${fs.EXTRACTOR_BUG_DEFERRED || 0})`],
      ["EXCEL_ERROR", `🟠 Excel Error (${fs.EXCEL_ERROR || 0})`],
      ["PORTAL_MISMATCH", `🟣 Portal Mismatch (${fs.PORTAL_MISMATCH || 0})`],
      ["GMAIL_CONFLICT", `🔵 Gmail Conflict (${fs.GMAIL_CONFLICT || 0})`],
      ["NO_MAIL_UID", `⚫ No Mail UID (${fs.NO_MAIL_UID || 0})`],
      ["ALL_CLEAN", `🟢 All Clean (${fs.ALL_CLEAN || 0})`],
    ];

    box.innerHTML = defs.map(([key, label]) =>
      `<button type="button" class="chip ${activeFilter === key ? "active" : ""}" data-filter="${escHtml(key)}">${escHtml(label)}</button>`
    ).join("");
    box.querySelectorAll(".chip").forEach((btn) => {
      btn.onclick = () => {
        activeFilter = btn.dataset.filter;
        renderFilterChips();
        renderRowsTable();
      };
    });
  }

  function renderDiffsHtml(diffs) {
    if (!Array.isArray(diffs) || diffs.length === 0) {
      return `<span style="color:var(--muted);">No mismatches</span>`;
    }
    return `<div class="diff-list">${diffs.map((d) => {
      const parts = [];
      if (d.pdf_val) parts.push(`PDF: <b>${escHtml(d.pdf_val)}</b>`);
      if (d.extractor_val) parts.push(`Ext: ${escHtml(d.extractor_val)}`);
      if (d.excel_val) parts.push(`XL: ${escHtml(d.excel_val)}`);
      if (d.portal_val) parts.push(`Portal: ${escHtml(d.portal_val)}`);
      if (d.gmail_val) parts.push(`Mail: ${escHtml(d.gmail_val)}`);
      const note = d.note ? ` <span style="color:var(--muted);">(${escHtml(d.note)})</span>` : "";
      return `<div class="diff-item"><code>${escHtml(d.field || "field")}</code>: ${parts.join(" | ") || escHtml(d.note || "-")}${parts.length ? note : ""}</div>`;
    }).join("")}</div>`;
  }

  function renderRowsTable() {
    const tbody = document.getElementById("audit-tbody");
    if (!tbody) return;
    const allRows = currentStatus?.merged_rows || [];
    if (allRows.length === 0) {
      tbody.innerHTML = `<tr><td colspan="7" class="empty">No reviewed batch results yet. Copy a batch prompt above, run it in Antigravity, then click <b>Refresh Results</b>.</td></tr>`;
      return;
    }
    const rows = getFilteredRows();
    if (rows.length === 0) {
      tbody.innerHTML = `<tr><td colspan="7" class="empty">No policies match this filter. Try another chip above!</td></tr>`;
      return;
    }
    tbody.innerHTML = rows.map((r) => {
      const meta = BUCKET_META[r.fault_bucket] || { label: r.fault_bucket, cls: "b-muted" };
      const gmailHref = safeHttpUrl(r.gmail_link);
      const pdfHref = r.pdf_url ? escHtml(r.pdf_url) : "";
      const noteBits = [];
      if (r.fix_summary) noteBits.push(`<div><b>Fix:</b> ${escHtml(r.fix_summary)}</div>`);
      if (r.ai_verdict) noteBits.push(`<div>${escHtml(r.ai_verdict)}</div>`);
      if (r.needs_pdf_vision) noteBits.push(`<span class="badge b-warn">Scanned PDF</span>`);
      const gmailBtn = r.gmail_status === "NO_MAIL_UID" || !gmailHref
        ? `<button type="button" class="btn btn-sm" disabled title="No exact Unique ID matched in Gmail">📧 Open Gmail</button>`
        : `<a class="btn btn-sm" href="${escHtml(gmailHref)}" target="_blank" rel="noopener noreferrer" title="${escHtml(r.gmail_subject || "Open Gmail thread")}">📧 Open Gmail</a>`;

      return `
        <tr>
          <td><code>${escHtml(r.uid)}</code><div style="font-size:0.7rem;color:var(--muted);">${escHtml(r.batch_id || "")}</div></td>
          <td>${escHtml(r.insurer || "-")}</td>
          <td>
            <div style="font-weight:700;">${escHtml(r.client_name || "-")}</div>
            <div style="font-size:0.74rem;color:var(--muted);"><code>${escHtml(r.policy_no || "-")}</code></div>
          </td>
          <td><span class="badge ${meta.cls}">${escHtml(meta.label)}</span></td>
          <td>${renderDiffsHtml(r.diffs)}</td>
          <td>${noteBits.join("") || `<span style="color:var(--muted);">-</span>`}</td>
          <td>
            <div class="row" style="gap:5px;">
              ${pdfHref ? `<a class="btn btn-sm" href="${pdfHref}" target="_blank" rel="noopener">📄 Open PDF</a>` : `<button type="button" class="btn btn-sm" disabled>📄 Open PDF</button>`}
              ${gmailBtn}
            </div>
          </td>
        </tr>`;
    }).join("");
  }

  function renderBatchStrip() {
    const strip = document.getElementById("batch-strip");
    const summaryEl = document.getElementById("batches-summary-text");
    if (!strip) return;
    const batches = currentStatus?.batches || [];
    if (batches.length === 0) {
      strip.innerHTML = `<div class="empty" style="padding:10px; width:100%;">Click <b>Build AI Batches</b> to generate <code>batch_XX.json</code> &amp; ready-to-paste Antigravity prompts.</div>`;
      if (summaryEl) summaryEl.textContent = "No batches built yet for this run.";
      return;
    }
    const reviewed = batches.filter((b) => b.result_ready).length;
    if (summaryEl) summaryEl.textContent = `${batches.length} batch(es) built • ${reviewed}/${batches.length} reviewed`;
    strip.innerHTML = batches.map((b) => {
      const fixedCnt = b.fault_counts?.EXTRACTOR_FIXED || 0;
      const statusBadge = b.result_ready
        ? `<span class="badge b-ok">✅ Reviewed</span>`
        : `<span class="badge b-warn">⏳ Pending</span>`;
      const fixBadge = fixedCnt > 0 ? `<span class="badge b-ok">${fixedCnt} auto-fixed</span>` : "";
      return `
        <div class="batch-pill ${b.result_ready ? "reviewed" : ""}">
          <div class="b-top"><span>${escHtml(b.batch_id.replace("_", " ").toUpperCase())}</span>${statusBadge}</div>
          <div class="b-meta">${b.count} policies ${fixBadge}</div>
          <div class="row">
            <button type="button" class="btn btn-sm" data-copy-batch="${escHtml(b.batch_id)}" ${b.prompt_ready ? "" : "disabled"}>📋 Copy Prompt</button>
          </div>
        </div>`;
    }).join("");

    strip.querySelectorAll("[data-copy-batch]").forEach((btn) => {
      btn.onclick = async () => {
        const bid = btn.dataset.copyBatch;
        try {
          const data = await apiJson(`/api/ai-audit/run/${encodeURIComponent(currentRunId)}/batch-prompt/${encodeURIComponent(bid)}`);
          await copyText(data.prompt_text || "");
          showBanner(`Copied ${bid} Fix-As-You-Go prompt! Paste it into a fresh Antigravity chat (Helium High).`);
        } catch (err) {
          showBanner(`Could not copy prompt: ${err.message}`, true);
        }
      };
    });
  }

  function _reasonBadgeHtml(reason) {
    const r = String(reason || "UNKNOWN");
    if (r === "NO_PDF_UPLOADED_PENDING_POLICY") {
      return `<span class="badge b-warn" title="Policy row exists on MineInsu with no PDF uploaded yet">Pending Policy — No PDF</span>`;
    }
    if (r === "UID_ROW_NOT_FOUND_ON_PORTAL") {
      return `<span class="badge b-err">${escHtml(r)}</span>`;
    }
    return `<code>${escHtml(r)}</code>`;
  }

  function renderSkippedPanel() {
    const rep = currentStatus?.skipped_report || { excel_skipped: [], download_skipped: [], total_skipped: 0 };
    const exList = Array.isArray(rep.excel_skipped) ? rep.excel_skipped : [];
    const dlList = Array.isArray(rep.download_skipped) ? rep.download_skipped : [];
    const pendingList = dlList.filter((r) => String(r.reason || "") === "NO_PDF_UPLOADED_PENDING_POLICY");
    const retryList = dlList.filter((r) => String(r.reason || "") !== "NO_PDF_UPLOADED_PENDING_POLICY");
    const total = exList.length + dlList.length;

    const lbl = document.getElementById("skipped-summary-label");
    if (lbl) {
      const pendNote = pendingList.length > 0 ? ` · Pending No-PDF: ${pendingList.length}` : "";
      lbl.textContent = `⚠️ Skipped / Missing Rows: ${total} (Excel: ${exList.length} · MineInsu Download: ${dlList.length}${pendNote})`;
    }
    const chev = document.getElementById("skipped-chevron");
    if (chev) chev.textContent = skippedExpanded ? "▾" : "▸";
    const body = document.getElementById("skipped-panel-body");
    if (body) body.style.display = skippedExpanded ? "block" : "none";
    const copyBtn = document.getElementById("btn-copy-skipped-uids");
    if (copyBtn) {
      copyBtn.disabled = retryList.length === 0;
      copyBtn.textContent = retryList.length > 0
        ? `📋 Copy Skipped Download UIDs (${retryList.length})`
        : (pendingList.length > 0
          ? `📋 Retry UIDs: 0 (${pendingList.length} Pending No-PDF)`
          : "📋 Copy Skipped Download UIDs (for Retry)");
    }

    const tbody = document.getElementById("skipped-tbody");
    if (!tbody) return;
    if (total === 0) {
      tbody.innerHTML = `<tr><td colspan="6" class="empty" style="padding:14px;">No skipped or missing rows recorded for this run.</td></tr>`;
      return;
    }
    const exRows = exList.map((r) => `
      <tr>
        <td><span class="badge b-warn">Excel</span></td>
        <td>Row ${escHtml(r.row_num ?? "-")}${r.raw_uid ? ` · <code>${escHtml(r.raw_uid)}</code>` : ""}</td>
        <td>${escHtml(r.client_name || "-")}</td>
        <td><code>${escHtml(r.policy_no || "-")}</code></td>
        <td>${escHtml(r.ins_com || "-")}</td>
        <td>${_reasonBadgeHtml(r.reason)}</td>
      </tr>`);
    const dlRows = dlList.map((r) => `
      <tr>
        <td><span class="badge b-purple">MineInsu</span></td>
        <td><code>${escHtml(r.uid || "-")}</code></td>
        <td>${escHtml(r.client_name || "-")}</td>
        <td><code>${escHtml(r.policy_no || "-")}</code></td>
        <td>${escHtml(r.ins_com || "-")}</td>
        <td>${_reasonBadgeHtml(r.reason)}</td>
      </tr>`);
    tbody.innerHTML = exRows.concat(dlRows).join("");
  }

  function applyLiveSyncUi() {
    const btn = document.getElementById("btn-live-sync");
    if (!btn) return;
    btn.classList.toggle("btn-live-on", liveSyncEnabled);
    btn.textContent = liveSyncEnabled ? "🟢 Live Sync: ON (5s)" : "⏸️ Live Sync: OFF";
    try { localStorage.setItem(LIVE_SYNC_KEY, liveSyncEnabled ? "1" : "0"); } catch {}
  }

  function startLiveSyncLoop() {
    if (liveSyncTimer) clearInterval(liveSyncTimer);
    liveSyncTimer = setInterval(() => {
      if (!liveSyncEnabled || document.hidden || !currentRunId) return;
      loadRunStatus(currentRunId, { silent: true });
    }, 5000);
  }

  function formatEta(sec) {
    if (sec === null || sec === undefined || Number.isNaN(Number(sec))) return "--";
    const s = Math.max(0, Math.round(Number(sec)));
    if (s < 60) return `${s}s`;
    const m = Math.floor(s / 60);
    return `${m}m ${s % 60}s`;
  }

  function setBuildControlsDisabled(disabled) {
    ["btn-build-batches", "btn-refresh-pending", "batch-size-select"].forEach((id) => {
      const el = document.getElementById(id);
      if (el) el.disabled = Boolean(disabled);
    });
  }

  function renderBuildProgress(job) {
    const box = document.getElementById("build-progress-box");
    const titleEl = document.getElementById("build-progress-title");
    const pctEl = document.getElementById("build-progress-pct");
    const fillEl = document.getElementById("build-progress-fill");
    const detailEl = document.getElementById("build-progress-detail");
    const etaEl = document.getElementById("build-progress-eta");
    const errEl = document.getElementById("build-progress-err");
    if (!box) return;

    const state = job?.state || "idle";
    if (state === "idle") {
      box.classList.remove("show");
      setBuildControlsDisabled(false);
      return;
    }

    box.classList.add("show");
    const pct = Math.max(0, Math.min(100, Number(job.percent || 0)));
    const done = Number(job.processed_pdfs || 0);
    const total = Number(job.total_policies || 0);
    const bDone = Number(job.batches_written || 0);
    const bTot = Number(job.total_batches || 0);
    const errs = Number(job.error_count || 0);
    const uidTxt = job.current_uid ? ` • UID ${job.current_uid}` : "";

    if (titleEl) {
      titleEl.textContent = state === "running"
        ? (job.only_pending ? "⚡ Re-extracting pending batches..." : "📦 Building AI audit batches...")
        : state === "done"
          ? `✅ Build finished (${bDone} batch(es) written)`
          : "❌ Build failed";
    }
    if (pctEl) pctEl.textContent = `${pct}%`;
    if (fillEl) {
      fillEl.style.width = `${pct}%`;
      fillEl.classList.toggle("ok", state === "done");
    }
    if (detailEl) detailEl.textContent = `${done}/${total} PDFs • ${bDone}/${bTot} batches${uidTxt}`;
    if (etaEl) etaEl.textContent = state === "running" ? `ETA: ${formatEta(job.eta_sec)}` : `${job.elapsed_sec || 0}s`;
    if (errEl) {
      if (errs > 0 || (state === "error" && job.last_error)) {
        errEl.style.display = "block";
        errEl.textContent = state === "error"
          ? `Error: ${job.last_error || "Unknown error"}`
          : `⚠️ ${errs} PDF(s) fell back to vision (${job.last_error || "check pdf_path"})`;
      } else {
        errEl.style.display = "none";
      }
    }
    setBuildControlsDisabled(state === "running");
  }

  function stopBuildPoll() {
    if (buildPollTimer) {
      clearInterval(buildPollTimer);
      buildPollTimer = null;
    }
    buildPollTicks = 0;
  }

  function ensureBuildPoll(runId) {
    if (buildPollTimer) return;
    buildPollTicks = 0;
    buildPollTimer = setInterval(async () => {
      if (!runId || runId !== currentRunId) {
        stopBuildPoll();
        return;
      }
      try {
        const res = await apiJson(`/api/ai-audit/run/${encodeURIComponent(runId)}/build-progress`);
        const job = res.job || {};
        renderBuildProgress(job);
        buildPollTicks++;
        if (buildPollTicks % 3 === 0 || job.state !== "running") {
          await loadRunStatus(runId, { silent: true });
        }
        if (job.state !== "running") {
          stopBuildPoll();
          if (job.state === "done") {
            showBanner(`Batch build done: ${job.batches_written} batch(es) written${job.error_count ? ` (${job.error_count} PDF fallback)` : ""}.`);
          } else if (job.state === "error") {
            showBanner(`Batch build failed: ${job.last_error || "Unknown error"}`, true);
          }
        }
      } catch {}
    }, 1200);
  }

  function renderCommanderAndExports() {
    const st = currentStatus || {};
    const rid = currentRunId || "";
    const batches = st.batches || [];
    const totalB = batches.length;
    const reviewedB = batches.filter((b) => b.result_ready).length;
    const pendingB = Math.max(0, totalB - reviewedB);
    const waveSel = document.getElementById("commander-wave-select");
    const ws = Number(waveSel?.value || 3);

    const sub = document.getElementById("commander-subtitle");
    if (sub) {
      sub.textContent = `Ready for Run ${rid || "-"}: ${totalB} batches (${pendingB} pending) • Paste into Antigravity (Helium High).`;
    }
    const dlCmd = document.getElementById("btn-download-commander");
    if (dlCmd && rid) {
      dlCmd.href = `/api/ai-audit/run/${encodeURIComponent(rid)}/commander-prompt?wave_size=${encodeURIComponent(ws)}&download=1`;
    }
    const dlXlsx = document.getElementById("btn-export-xlsx");
    if (dlXlsx && rid) dlXlsx.href = `/api/ai-audit/run/${encodeURIComponent(rid)}/export-report?format=xlsx`;
    const dlHtml = document.getElementById("btn-export-html");
    if (dlHtml && rid) dlHtml.href = `/api/ai-audit/run/${encodeURIComponent(rid)}/export-report?format=html`;

    const fs = st.fault_summary || {};
    const rows = st.merged_rows || [];
    const totalAud = rows.length;
    const cleanOk = (fs.ALL_CLEAN || 0) + (fs.EXTRACTOR_FIXED || 0);
    const cleanPct = totalAud ? ((cleanOk / totalAud) * 100).toFixed(1) : "0";
    const actionCnt = rows.filter((r) => r.fault_bucket !== "ALL_CLEAN" && r.fault_bucket !== "EXTRACTOR_FIXED").length;
    document.getElementById("kpi-audited").textContent = String(totalAud);
    document.getElementById("kpi-clean-pct").textContent = `${cleanPct}%`;
    document.getElementById("kpi-fixed").textContent = String(fs.EXTRACTOR_FIXED || 0);
    document.getElementById("kpi-action").textContent = String(actionCnt);
    document.getElementById("kpi-nomail").textContent = String(fs.NO_MAIL_UID || 0);
    document.getElementById("kpi-deferred").textContent = String(fs.EXTRACTOR_BUG_DEFERRED || 0);

    const insRows = Array.isArray(st.insurer_summary) ? st.insurer_summary : [];
    const insBtn = document.getElementById("btn-toggle-insurers");
    if (insBtn) insBtn.textContent = `📊 Insurer Breakdown (${insRows.length}) ${insurersExpanded ? "▾" : "▸"}`;
    const insBody = document.getElementById("insurer-panel-body");
    if (insBody) insBody.style.display = insurersExpanded ? "block" : "none";
    const insTbody = document.getElementById("insurer-tbody");
    if (insTbody) {
      insTbody.innerHTML = insRows.length === 0
        ? `<tr><td colspan="11" class="empty" style="padding:14px;">No audited policies yet.</td></tr>`
        : insRows.map((ir) => `
          <tr>
            <td><b>${escHtml(ir.insurer)}</b></td>
            <td>${ir.total}</td>
            <td>${ir.all_clean}</td>
            <td>${ir.extractor_fixed}</td>
            <td>${ir.extractor_deferred}</td>
            <td>${ir.excel_error}</td>
            <td>${ir.portal_mismatch}</td>
            <td>${ir.gmail_conflict}</td>
            <td>${ir.no_mail_uid}</td>
            <td><b>${ir.action_needed}</b></td>
            <td>${ir.clean_pct}%</td>
          </tr>`).join("");
    }

    const totalPolicies = batches.reduce((acc, b) => acc + Number(b.count || 0), 0) || Number(st.total_selected || 0);
    const revPct = totalB ? Math.round((reviewedB / totalB) * 100) : 0;
    const revTxt = document.getElementById("review-progress-text");
    if (revTxt) revTxt.textContent = `Reviewed ${reviewedB} / ${totalB} batches • ${totalAud} / ${totalPolicies} policies • ${revPct}%`;
    const revFill = document.getElementById("review-progress-fill");
    if (revFill) revFill.style.width = `${revPct}%`;
  }

  function renderStatus() {
    const st = currentStatus || {};
    document.getElementById("metric-pdfs").textContent = `${st.pdfs_ready || 0} / ${st.total_selected || 0} PDFs Ready`;
    const exEl = document.getElementById("audit-excel-status");
    if (exEl) {
      exEl.textContent = st.excel_filename
        ? `Active Excel: ${st.excel_filename} (${st.total_selected || 0} A-to-Z UIDs)`
        : "Active Excel: default workbook.";
    }
    document.getElementById("metric-gmail").textContent = `Gmail Index: ${st.gmail_synced_count || 0} UIDs Synced`;
    const pEl = document.getElementById("portal-status");
    if (pEl) {
      pEl.textContent = st.portal_uploaded
        ? `Portal Register: ${st.portal_indexed_count || 0} rows indexed.`
        : "Portal Register: not uploaded yet (optional).";
    }
    const defCnt = st.fault_summary?.EXTRACTOR_BUG_DEFERRED || 0;
    const defBar = document.getElementById("deferred-bar");
    const defBtn = document.getElementById("btn-export-fix-pack");
    const defTxt = document.getElementById("deferred-text");
    if (defBar && defBtn && defTxt) {
      defBar.classList.toggle("show", defCnt > 0);
      defTxt.textContent = `${defCnt} tricky extractor bug(s) were deferred during inline batch reviews.`;
      defBtn.textContent = `🔧 Export Deferred Extractor Bugs (${defCnt})`;
    }
    renderCommanderAndExports();
    renderBuildProgress(st.build_job);
    if (st.build_job?.state === "running") ensureBuildPoll(currentRunId);
    renderSkippedPanel();
    renderBatchStrip();
    renderFilterChips();
    renderRowsTable();
  }

  function populateWaveIndexOptions(totalWaves, preserveVal) {
    const sel = document.getElementById("select-wave-index");
    if (!sel) return;
    const tw = Math.max(1, Number(totalWaves || 4));
    const cur = Number(preserveVal || sel.value || 1);
    sel.innerHTML = Array.from({ length: tw }, (_, i) => {
      const idx = i + 1;
      return `<option value="${idx}">Wave ${idx} of ${tw}</option>`;
    }).join("");
    sel.value = String(cur >= 1 && cur <= tw ? cur : 1);
  }

  function getFilteredPreflightRows() {
    const rows = preflightData?.rows || [];
    const q = preflightSearch.trim().toLowerCase();
    return rows.filter((r) => {
      if (preflightFilter === "SPECIAL") {
        if (r.bucket !== "SPECIAL_CANCELLED" && r.bucket !== "SPECIAL_ENDORSEMENT") return false;
      } else if (preflightFilter !== "ALL" && r.bucket !== preflightFilter) {
        return false;
      }
      if (!q) return true;
      const hay = `${r.uid} ${r.inward_date} ${r.client_name} ${r.policy_no} ${r.ins_com} ${r.sub_product} ${r.bucket}`.toLowerCase();
      return hay.includes(q);
    });
  }

  function renderPreflightDateChips() {
    const box = document.getElementById("preflight-date-chips");
    if (!box) return;
    const avail = preflightData?.available_dates || [];
    const excluded = new Set(preflightData?.excluded_dates || []);
    if (avail.length === 0) {
      box.innerHTML = `<span style="font-size:0.75rem; color:var(--muted);">No Excel dates loaded yet.</span>`;
      return;
    }
    box.innerHTML = avail.map((d) => {
      const isEx = excluded.has(d);
      return `<button type="button" class="chip ${isEx ? "active" : ""}" data-pf-date="${escHtml(d)}" title="${isEx ? "Excluded — click to re-include" : "Click to exclude this date"}">${isEx ? "✕ " : ""}${escHtml(d)}</button>`;
    }).join("");
    box.querySelectorAll("[data-pf-date]").forEach((btn) => {
      btn.onclick = async () => {
        const dt = btn.dataset.pfDate;
        const nextSet = new Set(preflightData?.excluded_dates || []);
        if (nextSet.has(dt)) nextSet.delete(dt);
        else nextSet.add(dt);
        await savePreflightOverrides({ excluded_dates: Array.from(nextSet) }, `Updated excluded dates (${nextSet.size} excluded).`);
      };
    });
  }

  function renderPreflightChips() {
    const box = document.getElementById("preflight-chips");
    if (!box) return;
    const bc = preflightData?.bucket_counts || {};
    const total = preflightData?.total_union || 0;
    const specialCnt = (bc.SPECIAL_CANCELLED || 0) + (bc.SPECIAL_ENDORSEMENT || 0);
    const defs = [
      ["ALL", `All (${total})`],
      ["READY_4_OF_4", `4/4 Ready (${bc.READY_4_OF_4 || 0})`],
      ["MISSING_GMAIL", `Missing Gmail (${bc.MISSING_GMAIL || 0})`],
      ["MISSING_PORTAL", `Missing Portal (${bc.MISSING_PORTAL || 0})`],
      ["PORTAL_ONLY", `Portal-Only (Nov Spillover) (${bc.PORTAL_ONLY || 0})`],
      ["MISSING_PDF", `Missing PDF (${bc.MISSING_PDF || 0})`],
      ["SPECIAL", `Cancelled / Endorsement (${specialCnt})`],
    ];
    box.innerHTML = defs.map(([key, label]) =>
      `<button type="button" class="chip ${preflightFilter === key ? "active" : ""}" data-pf-filter="${escHtml(key)}">${escHtml(label)}</button>`
    ).join("");
    box.querySelectorAll("[data-pf-filter]").forEach((btn) => {
      btn.onclick = () => {
        preflightFilter = btn.dataset.pfFilter;
        renderPreflightChips();
        renderPreflightTable();
      };
    });
  }

  function _srcPill(label, ok) {
    return `<span class="badge ${ok ? "b-ok" : "b-muted"}" style="font-size:0.68rem; padding:1px 6px;">${ok ? "✓" : "✕"} ${escHtml(label)}</span>`;
  }

  function renderPreflightTable() {
    const tbody = document.getElementById("preflight-tbody");
    if (!tbody) return;
    if (!preflightData) {
      tbody.innerHTML = `<tr><td colspan="6" class="empty" style="padding:14px;">Loading pre-flight alignment...</td></tr>`;
      return;
    }
    const rows = getFilteredPreflightRows();
    if (rows.length === 0) {
      tbody.innerHTML = `<tr><td colspan="6" class="empty" style="padding:14px;">No rows match this pre-flight filter.</td></tr>`;
      return;
    }
    tbody.innerHTML = rows.map((r) => {
      const bm = PREFLIGHT_BUCKET_META[r.bucket] || { label: r.bucket, cls: "b-muted" };
      const tags = [];
      if (r.is_cancelled) tags.push(`<span class="badge b-muted" style="font-size:0.68rem;">₹0</span>`);
      if (r.is_endorsement) tags.push(`<span class="badge b-muted" style="font-size:0.68rem;">Endt</span>`);
      if (r.is_date_excluded) tags.push(`<span class="badge b-warn" style="font-size:0.68rem;">Date Excl</span>`);
      const showMailEditor = !r.has_gmail || Boolean(r.manual_gmail_subject) || Boolean(r.skip_mail_check);
      const mailCell = showMailEditor
        ? `<div class="row" style="gap:4px; flex-wrap:nowrap;">
             <input type="text" data-pf-subj="${escHtml(r.uid)}" value="${escHtml(r.manual_gmail_subject || "")}" placeholder="Manual Gmail subject..." style="min-width:150px; flex:1; font-size:0.74rem; padding:3px 6px;" />
             <label style="font-size:0.72rem; color:var(--muted); white-space:nowrap; display:flex; align-items:center; gap:3px;">
               <input type="checkbox" data-pf-skipmail="${escHtml(r.uid)}" ${r.skip_mail_check ? "checked" : ""} /> Skip Mail
             </label>
             <button type="button" class="btn btn-sm" data-pf-savemail="${escHtml(r.uid)}" style="padding:3px 8px; font-size:0.72rem;">Save</button>
           </div>`
        : `<span style="font-size:0.74rem; color:var(--muted);" title="${escHtml(r.gmail_subject || "")}">✓ Synced</span>`;
      return `
        <tr>
          <td><input type="checkbox" data-pf-incl="${escHtml(r.uid)}" ${r.included ? "checked" : ""} aria-label="Include UID ${escHtml(r.uid)}" /></td>
          <td><code>${escHtml(r.uid)}</code><div style="font-size:0.7rem;color:var(--muted);">${escHtml(r.inward_date || "-")}</div></td>
          <td>
            <div style="font-weight:700; font-size:0.8rem;">${escHtml(r.client_name || "-")}</div>
            <div style="font-size:0.72rem; color:var(--muted);">${escHtml(r.ins_com || "-")}</div>
          </td>
          <td><div class="row" style="gap:3px; flex-wrap:wrap;">${_srcPill("PDF", r.has_pdf)}${_srcPill("XL", r.has_excel)}${_srcPill("Portal", r.has_portal)}${_srcPill("Mail", r.has_gmail)}</div></td>
          <td><span class="badge ${bm.cls}">${escHtml(bm.label)}</span> ${tags.join(" ")}</td>
          <td>${mailCell}</td>
        </tr>`;
    }).join("");

    tbody.querySelectorAll("[data-pf-incl]").forEach((cb) => {
      cb.onchange = async () => {
        const uid = cb.dataset.pfIncl;
        const patch = {};
        patch[uid] = { included: cb.checked };
        await savePreflightOverrides({ uid_overrides: patch }, `UID ${uid} ${cb.checked ? "included" : "excluded"}.`);
      };
    });
    tbody.querySelectorAll("[data-pf-savemail]").forEach((btn) => {
      btn.onclick = async () => {
        const uid = btn.dataset.pfSavemail;
        const inp = tbody.querySelector(`[data-pf-subj="${CSS.escape(uid)}"]`);
        const skp = tbody.querySelector(`[data-pf-skipmail="${CSS.escape(uid)}"]`);
        const patch = {};
        patch[uid] = {
          manual_gmail_subject: inp ? inp.value.trim() : "",
          skip_mail_check: skp ? skp.checked : false,
        };
        await savePreflightOverrides({ uid_overrides: patch }, `Saved Gmail override for UID ${uid}.`);
      };
    });
  }

  function renderPreflight() {
    const badge = document.getElementById("preflight-included-badge");
    if (badge) {
      badge.textContent = `Included: ${preflightData?.included_count || 0} / ${preflightData?.total_union || 0}`;
    }
    const dirInp = document.getElementById("input-local-pdf-dir");
    const dirSt = document.getElementById("local-pdf-dir-status");
    if (dirInp && preflightData && document.activeElement !== dirInp) {
      dirInp.value = preflightData.local_pdf_dir || "";
    }
    if (dirSt && preflightData) {
      dirSt.textContent = preflightData.local_pdf_dir
        ? `Local PDF folder: ${preflightData.local_pdf_dir}`
        : "Local PDF folder: not configured (using vault/benchmark cache).";
    }
    const packEl = document.getElementById("cloud-pack-path");
    if (packEl && preflightData) packEl.textContent = preflightData.cloud_pack_dir || "-";
    const driveInp = document.getElementById("input-drive-url");
    if (driveInp && preflightData && !driveInp.value && preflightData.drive_url) {
      driveInp.value = preflightData.drive_url;
    }
    const twSel = document.getElementById("select-total-waves");
    if (twSel && preflightData?.total_waves) {
      const sv = String(preflightData.total_waves);
      if (Array.from(twSel.options).some((o) => o.value === sv)) twSel.value = sv;
      populateWaveIndexOptions(preflightData.total_waves);
    }
    renderPreflightDateChips();
    renderPreflightChips();
    renderPreflightTable();
  }

  async function loadPreflight(runId, opts = {}) {
    if (!runId) return;
    try {
      preflightData = await apiJson(`/api/ai-audit/run/${encodeURIComponent(runId)}/preflight`);
      renderPreflight();
    } catch (err) {
      if (!opts.silent) showBanner(`Pre-flight scan failed: ${err.message}`, true);
    }
  }

  async function savePreflightOverrides(payload, okMsg) {
    if (!currentRunId) return;
    try {
      preflightData = await apiJson(`/api/ai-audit/run/${encodeURIComponent(currentRunId)}/preflight/overrides`, {
        method: "POST",
        headers: { "Content-Type": "application/json" },
        body: JSON.stringify(payload),
      });
      renderPreflight();
      if (okMsg) showBanner(okMsg);
    } catch (err) {
      showBanner(`Could not save override: ${err.message}`, true);
    }
  }

  async function requestCloudWavePrompt(download = false) {
    const driveUrl = (document.getElementById("input-drive-url")?.value || "").trim();
    const totalWaves = Number(document.getElementById("select-total-waves")?.value || 4);
    const waveIndex = Number(document.getElementById("select-wave-index")?.value || 1);
    const url = `/api/ai-audit/run/${encodeURIComponent(currentRunId)}/cloud-wave-prompt`;
    const body = JSON.stringify({ drive_url: driveUrl, total_waves: totalWaves, wave_index: waveIndex, download });
    if (download) {
      const resp = await fetch(url, { method: "POST", headers: { "Content-Type": "application/json" }, body });
      if (!resp.ok) throw new Error(`HTTP ${resp.status}`);
      const blob = await resp.blob();
      const dlUrl = URL.createObjectURL(blob);
      const a = document.createElement("a");
      a.href = dlUrl;
      a.download = `CLOUD_WAVE_${waveIndex}_OF_${totalWaves}_${currentRunId}.md`;
      document.body.appendChild(a);
      a.click();
      a.remove();
      setTimeout(() => URL.revokeObjectURL(dlUrl), 1000);
      return null;
    }
    return apiJson(url, { method: "POST", headers: { "Content-Type": "application/json" }, body });
  }

  async function loadRunStatus(runId, opts = {}) {
    if (!runId) return;
    currentRunId = runId;
    try {
      currentStatus = await apiJson(`/api/ai-audit/run/${encodeURIComponent(runId)}/status`);
      const sel = document.getElementById("batch-size-select");
      if (!opts.silent && sel && currentStatus.batch_size) {
        const strVal = String(currentStatus.batch_size);
        if (Array.from(sel.options).some((o) => o.value === strVal)) sel.value = strVal;
      }
      renderStatus();
      if (!opts.silent) {
        await loadPreflight(runId, { silent: true });
      }
    } catch (err) {
      if (!opts.silent) showBanner(`Failed to load run status: ${err.message}`, true);
    }
  }

  async function loadRuns(preferredRunId = "") {
    const sel = document.getElementById("run-select");
    try {
      const data = await apiJson("/api/ai-audit/runs");
      const runs = data.runs || [];
      if (runs.length === 0) {
        const d = new Date();
        const fallback = `${d.getFullYear()}-${String(d.getMonth() + 1).padStart(2, "0")}`;
        sel.innerHTML = `<option value="${escHtml(fallback)}">${escHtml(fallback)} (new)</option>`;
        await loadRunStatus(fallback);
        return;
      }
      sel.innerHTML = runs.map((r) =>
        `<option value="${escHtml(r.run_id)}">${escHtml(r.run_id)} (${r.pdfs_ready}/${r.total_selected || 0} PDFs)</option>`
      ).join("");
      const chosen = preferredRunId && runs.some((r) => r.run_id === preferredRunId) ? preferredRunId : runs[0].run_id;
      sel.value = chosen;
      await loadRunStatus(chosen);
    } catch (err) {
      showBanner(`Failed to load audit runs: ${err.message}`, true);
    }
  }

  function init() {
    let savedTheme = "light";
    try { savedTheme = localStorage.getItem(THEME_KEY) || "light"; } catch {}
    applyTheme(savedTheme);
    try {
      const ls = localStorage.getItem(LIVE_SYNC_KEY);
      liveSyncEnabled = ls !== "0";
    } catch {}
    applyLiveSyncUi();
    startLiveSyncLoop();

    document.getElementById("btn-save-pdf-dir")?.addEventListener("click", async () => {
      const folder = (document.getElementById("input-local-pdf-dir")?.value || "").trim();
      try {
        const res = await apiJson(`/api/ai-audit/run/${encodeURIComponent(currentRunId)}/pdf-folder`, {
          method: "POST",
          headers: { "Content-Type": "application/json" },
          body: JSON.stringify({ local_pdf_dir: folder }),
        });
        showBanner(folder
          ? `Scanned folder: ${res.pdfs_indexed} PDF(s) indexed, ${res.matched_excel_uids}/${res.total_excel_uids} Excel UIDs matched.`
          : "Cleared local PDF folder — reverted to vault/benchmark cache.");
        await loadRunStatus(currentRunId);
      } catch (err) {
        showBanner(`Could not save folder: ${err.message}`, true);
      }
    });
    document.getElementById("btn-refresh-preflight")?.addEventListener("click", async () => {
      await loadPreflight(currentRunId);
      showBanner("Pre-flight 4-source alignment refreshed.");
    });
    document.getElementById("preflight-search")?.addEventListener("input", (e) => {
      preflightSearch = e.target.value || "";
      renderPreflightTable();
    });
    document.getElementById("btn-preflight-include-bucket")?.addEventListener("click", async () => {
      const vis = getFilteredPreflightRows();
      if (!vis.length) return;
      const patch = {};
      vis.forEach((r) => { patch[r.uid] = { included: true }; });
      await savePreflightOverrides({ uid_overrides: patch }, `Included ${vis.length} visible row(s).`);
    });
    document.getElementById("btn-preflight-exclude-bucket")?.addEventListener("click", async () => {
      const vis = getFilteredPreflightRows();
      if (!vis.length) return;
      const patch = {};
      vis.forEach((r) => { patch[r.uid] = { included: false }; });
      await savePreflightOverrides({ uid_overrides: patch }, `Excluded ${vis.length} visible row(s).`);
    });
    document.getElementById("btn-copy-pack-path")?.addEventListener("click", async () => {
      const p = (document.getElementById("cloud-pack-path")?.textContent || "").trim();
      if (!p || p === "-") return;
      try {
        await copyText(p);
        showBanner("Copied cloud_audit_pack/ folder path! Upload this folder to Google Drive.");
      } catch (err) {
        showBanner(`Could not copy path: ${err.message}`, true);
      }
    });
    document.getElementById("select-total-waves")?.addEventListener("change", (e) => {
      populateWaveIndexOptions(Number(e.target.value || 4));
    });
    document.getElementById("btn-copy-cloud-prompt")?.addEventListener("click", async () => {
      try {
        const res = await requestCloudWavePrompt(false);
        await copyText(res.prompt_text || "");
        showBanner(`Copied Wave ${res.wave_index}/${res.total_waves} (${res.batch_range}, ${res.policy_count} policies)!`);
      } catch (err) {
        showBanner(`Could not copy Wave prompt: ${err.message}`, true);
      }
    });
    document.getElementById("btn-preview-cloud-prompt")?.addEventListener("click", async () => {
      const pre = document.getElementById("cloud-prompt-pre");
      if (!pre) return;
      cloudPreviewOpen = !cloudPreviewOpen;
      if (!cloudPreviewOpen) {
        pre.classList.remove("show");
        return;
      }
      try {
        const res = await requestCloudWavePrompt(false);
        pre.textContent = res.prompt_text || "";
        pre.classList.add("show");
      } catch (err) {
        cloudPreviewOpen = false;
        showBanner(`Could not preview Wave prompt: ${err.message}`, true);
      }
    });
    document.getElementById("btn-download-cloud-prompt")?.addEventListener("click", async () => {
      try {
        await requestCloudWavePrompt(true);
        showBanner("Downloaded Cloud Wave Prompt (.md).");
      } catch (err) {
        showBanner(`Download failed: ${err.message}`, true);
      }
    });
    populateWaveIndexOptions(4, 1);

    document.getElementById("btn-live-sync")?.addEventListener("click", () => {
      liveSyncEnabled = !liveSyncEnabled;
      applyLiveSyncUi();
    });
    document.getElementById("btn-theme-toggle")?.addEventListener("click", () => {
      applyTheme(document.body.classList.contains("dark") ? "light" : "dark");
    });
    document.getElementById("commander-wave-select")?.addEventListener("change", () => renderCommanderAndExports());
    document.getElementById("btn-copy-commander")?.addEventListener("click", async () => {
      const ws = Number(document.getElementById("commander-wave-select")?.value || 3);
      try {
        const data = await apiJson(`/api/ai-audit/run/${encodeURIComponent(currentRunId)}/commander-prompt?wave_size=${encodeURIComponent(ws)}`);
        await copyText(data.prompt_text || "");
        showBanner(`Copied Master Commander Prompt (${ws} subagents/wave) — paste into Antigravity (Helium High)!`);
      } catch (err) {
        showBanner(`Could not copy Commander prompt: ${err.message}`, true);
      }
    });
    document.getElementById("btn-preview-commander")?.addEventListener("click", async () => {
      const pre = document.getElementById("commander-preview-pre");
      if (!pre) return;
      commanderPreviewOpen = !commanderPreviewOpen;
      if (!commanderPreviewOpen) {
        pre.classList.remove("show");
        return;
      }
      const ws = Number(document.getElementById("commander-wave-select")?.value || 3);
      try {
        const data = await apiJson(`/api/ai-audit/run/${encodeURIComponent(currentRunId)}/commander-prompt?wave_size=${encodeURIComponent(ws)}`);
        pre.textContent = data.prompt_text || "";
        pre.classList.add("show");
      } catch (err) {
        commanderPreviewOpen = false;
        showBanner(`Could not load preview: ${err.message}`, true);
      }
    });
    document.getElementById("btn-toggle-insurers")?.addEventListener("click", () => {
      insurersExpanded = !insurersExpanded;
      renderCommanderAndExports();
    });
    document.getElementById("btn-reload-runs")?.addEventListener("click", () => loadRuns(currentRunId));
    document.getElementById("run-select")?.addEventListener("change", (e) => loadRunStatus(e.target.value));
    document.getElementById("btn-toggle-skipped")?.addEventListener("click", () => {
      skippedExpanded = !skippedExpanded;
      renderSkippedPanel();
    });
    document.getElementById("btn-copy-skipped-uids")?.addEventListener("click", async () => {
      const dlList = currentStatus?.skipped_report?.download_skipped || [];
      const retryList = dlList.filter((r) => String(r.reason || "") !== "NO_PDF_UPLOADED_PENDING_POLICY");
      const csv = retryList.map((r) => String(r.uid || "").trim()).filter(Boolean).join(",");
      if (!csv) return;
      try {
        await copyText(csv);
        showBanner(`Copied ${retryList.length} retryable download UID(s) (Pending No-PDF excluded) — paste into MineInsu 'Optional UIDs'!`);
      } catch (err) {
        showBanner(`Could not copy UIDs: ${err.message}`, true);
      }
    });
    document.getElementById("audit-excel-input")?.addEventListener("change", async (e) => {
      const file = e.target.files?.[0];
      if (!file) return;
      const fd = new FormData();
      fd.append("run_id", currentRunId);
      fd.append("file", file);
      try {
        const res = await apiJson("/api/ai-audit/upload-excel", { method: "POST", body: fd });
        showBanner(`Uploaded ${res.excel_filename}: ${res.valid_uids} valid A-to-Z UID(s) (${res.excel_skipped_count} Excel skips).`);
        await loadRuns(currentRunId);
      } catch (err) {
        showBanner(`Excel upload failed: ${err.message}`, true);
      } finally {
        e.target.value = "";
      }
    });
    document.getElementById("btn-refresh-results")?.addEventListener("click", async () => {
      await loadRunStatus(currentRunId);
      showBanner("Results refreshed.");
    });
    document.getElementById("row-search")?.addEventListener("input", (e) => {
      searchQuery = e.target.value || "";
      renderRowsTable();
    });

    document.getElementById("portal-xls-input")?.addEventListener("change", async (e) => {
      const file = e.target.files?.[0];
      if (!file) return;
      const fd = new FormData();
      fd.append("run_id", currentRunId);
      fd.append("file", file);
      try {
        const res = await apiJson("/api/ai-audit/upload-portal-xls", { method: "POST", body: fd });
        showBanner(`Uploaded MineInsu register: ${res.indexed_count} UID rows indexed.`);
        await loadRunStatus(currentRunId);
      } catch (err) {
        showBanner(`Portal upload failed: ${err.message}`, true);
      } finally {
        e.target.value = "";
      }
    });

    document.getElementById("btn-build-batches")?.addEventListener("click", async () => {
      const bsize = Number(document.getElementById("batch-size-select")?.value || 12);
      setBuildControlsDisabled(true);
      try {
        const res = await apiJson("/api/ai-audit/build-batches", {
          method: "POST",
          headers: { "Content-Type": "application/json" },
          body: JSON.stringify({ run_id: currentRunId, batch_size: bsize, only_pending: false }),
        });
        renderBuildProgress(res.job);
        ensureBuildPoll(currentRunId);
        showBanner(res.already_running ? "Batch build already running — attached live progress bar." : "Started async batch build — live progress below.");
      } catch (err) {
        setBuildControlsDisabled(false);
        showBanner(`Build batches failed: ${err.message}`, true);
      }
    });

    document.getElementById("btn-refresh-pending")?.addEventListener("click", async () => {
      const bsize = Number(document.getElementById("batch-size-select")?.value || 12);
      setBuildControlsDisabled(true);
      try {
        const res = await apiJson(`/api/ai-audit/run/${encodeURIComponent(currentRunId)}/refresh-pending`, {
          method: "POST",
          headers: { "Content-Type": "application/json" },
          body: JSON.stringify({ batch_size: bsize }),
        });
        renderBuildProgress(res.job);
        ensureBuildPoll(currentRunId);
        showBanner(res.already_running ? "Build already running — attached live progress bar." : "Started re-extract of pending batches — live progress below.");
      } catch (err) {
        setBuildControlsDisabled(false);
        showBanner(`Refresh pending failed: ${err.message}`, true);
      }
    });

    document.getElementById("btn-export-fix-pack")?.addEventListener("click", async () => {
      try {
        const res = await apiJson(`/api/ai-audit/run/${encodeURIComponent(currentRunId)}/export-fix-pack`, { method: "POST" });
        showBanner(`Exported ${res.count} deferred bug(s) to ${res.fix_pack_path}`);
      } catch (err) {
        showBanner(`Export failed: ${err.message}`, true);
      }
    });

    if (window.location.hash === "#skipped-panel") {
      skippedExpanded = true;
      setTimeout(() => document.getElementById("skipped-panel")?.scrollIntoView({ behavior: "smooth", block: "start" }), 250);
    }
    window.addEventListener("hashchange", () => {
      if (window.location.hash === "#skipped-panel") {
        skippedExpanded = true;
        renderSkippedPanel();
        document.getElementById("skipped-panel")?.scrollIntoView({ behavior: "smooth", block: "start" });
      }
    });
    loadRuns();
  }

  document.addEventListener("DOMContentLoaded", init);
})();
