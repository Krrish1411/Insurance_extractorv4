// Persistent object URL map so browser can view original PDFs instantly
window.uploadedBlobUrls = {};

// ── DROPZONE & FILE INPUT EVENTS ───────────────────────
const dz = document.getElementById('dropzone');
dz.addEventListener('dragover', e => { e.preventDefault(); dz.classList.add('drag-over'); });
dz.addEventListener('dragleave', () => dz.classList.remove('drag-over'));
dz.addEventListener('drop', e => {
  e.preventDefault();
  dz.classList.remove('drag-over');
  const allFiles = Array.from(e.dataTransfer.files);
  const pdfFiles = allFiles.filter(f => f.name.toLowerCase().endsWith('.pdf'));
  const zipFiles = allFiles.filter(f => f.name.toLowerCase().endsWith('.zip'));

  // Dedicated session export archive dropped alone
  const sessionZip = zipFiles.find(f => f.name.toLowerCase().startsWith('insurance_session_'));
  if (sessionZip && pdfFiles.length === 0) {
    uploadSessionZip(sessionZip);
    return;
  }

  // Any PDFs or general ZIPs (containing PDFs)
  const extractableFiles = allFiles.filter(f => {
    const n = f.name.toLowerCase();
    return n.endsWith('.pdf') || n.endsWith('.zip');
  });

  if (extractableFiles.length > 0) {
    handleFiles(extractableFiles);
  } else {
    showStatus('Please drop valid PDF files or an exported session ZIP.', 'error');
  }
});

// Window-wide drag & drop support (drag file anywhere!)
window.addEventListener('dragover', e => { e.preventDefault(); });
window.addEventListener('drop', e => {
  if (e.target.closest('#dropzone')) return;
  e.preventDefault();
  const allFiles = Array.from(e.dataTransfer.files);
  const pdfFiles = allFiles.filter(f => f.name.toLowerCase().endsWith('.pdf'));
  const zipFiles = allFiles.filter(f => f.name.toLowerCase().endsWith('.zip'));

  const sessionZip = zipFiles.find(f => f.name.toLowerCase().startsWith('insurance_session_'));
  if (sessionZip && pdfFiles.length === 0) {
    uploadSessionZip(sessionZip);
    return;
  }

  const extractableFiles = allFiles.filter(f => {
    const n = f.name.toLowerCase();
    return n.endsWith('.pdf') || n.endsWith('.zip');
  });

  if (extractableFiles.length > 0) {
    handleFiles(extractableFiles);
  }
});

document.getElementById('file-input').addEventListener('change', e => {
  const allFiles = Array.from(e.target.files);
  const sessionZip = allFiles.find(f => f.name.toLowerCase().startsWith('insurance_session_') && f.name.toLowerCase().endsWith('.zip'));
  if (sessionZip && allFiles.length === 1) {
    uploadSessionZip(sessionZip);
    e.target.value = '';
    return;
  }
  const files = allFiles.filter(f => {
    const n = f.name.toLowerCase();
    return n.endsWith('.pdf') || n.endsWith('.zip');
  });
  if (files.length > 0) handleFiles(files);
  e.target.value = ''; // reset so same files can be re-selected if needed
});

// ── KEYBOARD SHORTCUTS ─────────────────────────────────
window.addEventListener('keydown', e => {
  // Alt+A or Ctrl+O: Add more PDFs
  if ((e.altKey && e.key.toLowerCase() === 'a') || (e.ctrlKey && e.key.toLowerCase() === 'o')) {
    e.preventDefault();
    document.getElementById('file-input').click();
  }
  // Alt+C: Copy all rows
  if (e.altKey && e.key.toLowerCase() === 'c') {
    e.preventDefault();
    copyAllRows();
  }
  // Alt+R: Reverse order
  if (e.altKey && e.key.toLowerCase() === 'r') {
    e.preventDefault();
    reversePolicyOrder();
  }
  // Escape: Close modal and open dropdown menus
  if (e.key === 'Escape') {
    closeConfirmModal();
    closeAllSearchableDropdowns();
  }
});

// Global click closes open searchable dropdowns
document.addEventListener('click', e => {
  if (!e.target.closest('.searchable-select')) {
    closeAllSearchableDropdowns();
  }
  const gMenu = document.getElementById('global-type-menu');
  if (gMenu && !e.target.closest('#global-policy-type-input')) {
    gMenu.style.display = 'none';
  }
});

// ── TOAST NOTIFICATION ─────────────────────────────────
function showToast(msg) {
  const toast = document.getElementById('toast');
  toast.innerHTML = msg;
  toast.classList.add('show');
  setTimeout(() => toast.classList.remove('show'), 2200);
}

function showStatus(msg, type = 'info') {
  const bar = document.getElementById('status-bar');
  bar.textContent = msg;
  bar.className = type;
  bar.style.display = 'block';
}

function hideStatus() {
  document.getElementById('status-bar').style.display = 'none';
}

// ── OPEN PDF IN NEW BROWSER TAB ────────────────────────
function openPdfInNewTab(fileId) {
  const blobUrl = window.uploadedBlobUrls[fileId];
  if (blobUrl) {
    window.open(blobUrl, '_blank');
    return;
  }
  window.open(`/pdf/${fileId}`, '_blank');
}

function updateBatchChrome() {
  const count = policies.length;
  document.getElementById('sticky-policy-count').textContent = `${count} ${count === 1 ? 'Policy' : 'Policies'} Loaded`;
  document.getElementById('batch-stats').textContent = `${count} Policies Loaded`;

  const syncBtn = document.getElementById('sticky-sync-excel');
  if (count === 0) {
    document.getElementById('batch-bar').style.display = 'none';
    document.getElementById('sticky-copy-all').style.display = 'none';
    if (syncBtn) syncBtn.style.display = 'none';
    document.getElementById('sticky-reverse-order').style.display = 'none';
    document.getElementById('sticky-export-zip').style.display = 'none';
    document.getElementById('sticky-clear-all').style.display = 'none';
    document.getElementById('btn-view-report').style.display = 'none';
    updateDashboardMetrics();
    return;
  }

  document.getElementById('batch-bar').style.display = 'flex';
  document.getElementById('sticky-copy-all').style.display = 'inline-flex';
  document.getElementById('sticky-copy-all').textContent = `📋 Copy All (${count})`;
  if (syncBtn) syncBtn.style.display = 'inline-flex';
  document.getElementById('sticky-reverse-order').style.display = 'inline-flex';
  document.getElementById('sticky-export-zip').style.display = 'inline-flex';
  document.getElementById('sticky-clear-all').style.display = 'inline-flex';

  const reportBtn = document.getElementById('btn-view-report');
  reportBtn.style.display = 'inline-flex';
  reportBtn.href = `/session/report/${sessionId}`;
  updateDashboardMetrics();
}

function updateDashboardMetrics() {
  const count = policies.length;
  const doneCount = policies.filter(p => Boolean(p.unique_id)).length;
  const pct = count ? Math.round((doneCount / count) * 100) : 0;
  const warnCount = policies.filter(p => p.validation && p.validation.status === 'WARN').length;
  const errCount = policies.filter(p => p.validation && p.validation.status === 'ERROR').length;

  const sidEl = document.getElementById('dash-session-id');
  if (sidEl) sidEl.textContent = sessionId ? `#${sessionId}` : '—';
  const totEl = document.getElementById('dash-total-cases');
  if (totEl) totEl.textContent = `${count} ${count === 1 ? 'Case' : 'Cases'}`;

  const subEl = document.getElementById('dash-filter-pills');
  if (subEl) {
    const syncedRows = policies.filter(p => Boolean(p.excel_row_num)).length;
    subEl.textContent = count
      ? `${syncedRows}/${count} synced to Excel • Click chips below to jump`
      : 'Ready to receive from Gmail or Dropzone';
  }

  const progCnt = document.getElementById('dash-progress-count');
  if (progCnt) progCnt.textContent = `${doneCount} / ${count} Done`;
  const progPct = document.getElementById('dash-progress-pct');
  if (progPct) progPct.textContent = `${pct}%`;
  const progBar = document.getElementById('dash-progress-bar');
  if (progBar) progBar.style.width = `${pct}%`;

  const actRec = policies.find(p => p.file_id === portalActiveFileId) || policies[0];
  const actLbl = document.getElementById('dash-active-label');
  if (actLbl) {
    actLbl.textContent = actRec
      ? `Portal Active: #${actRec.case_seq || 1} ${actRec.fields?.client_name || actRec.filename}`
      : 'Portal Active: —';
  }

  const modePill = document.getElementById('dash-excel-mode-pill');
  if (modePill) {
    modePill.textContent = workstationSettings.excel_mode === 'per_session' ? 'Per Session' : 'Single Master File';
  }
  const exName = document.getElementById('dash-excel-filename');
  if (exName) exName.textContent = workbookInfo.filename || workstationSettings.excel_filename || 'AUTO_INWARD_SHEET.xlsx';
  const exMeta = document.getElementById('dash-excel-meta');
  if (exMeta) {
    const rCnt = workbookInfo.row_count || 0;
    exMeta.textContent = `${rCnt} row${rCnt === 1 ? '' : 's'} saved${workbookInfo.updated_at ? ' • ' + workbookInfo.updated_at : ''}`;
  }
  const dlLink = document.getElementById('btn-download-excel');
  if (dlLink) dlLink.href = `/api/excel/download${sessionId ? '?session_id=' + encodeURIComponent(sessionId) : ''}`;

  const hVal = document.getElementById('dash-health-val');
  const hSub = document.getElementById('dash-health-sub');
  if (hVal && hSub) {
    if (errCount > 0) {
      hVal.innerHTML = `<span style="color:#f87171;">${errCount} Error${errCount > 1 ? 's' : ''}</span>`;
      hSub.textContent = `${warnCount} warning(s) • Click for full report`;
    } else if (warnCount > 0) {
      hVal.innerHTML = `<span style="color:#facc15;">${warnCount} Warning${warnCount > 1 ? 's' : ''}</span>`;
      hSub.textContent = 'Minor checks pending • Click for details';
    } else {
      hVal.innerHTML = `<span style="color:#34d399;">All Clear</span>`;
      hSub.textContent = count ? 'All CO amounts & mandatory fields look good ✅' : 'Checks CO == COMM PRE & missing fields';
    }
  }

  const jumpEl = document.getElementById('case-jump-strip');
  if (jumpEl) {
    if (count === 0) {
      jumpEl.style.display = 'none';
      jumpEl.innerHTML = '';
    } else {
      jumpEl.style.display = 'flex';
      jumpEl.innerHTML = '<span style="font-size:0.74rem; color:var(--text-muted); font-weight:700; margin-right:4px;">JUMP TO:</span>' +
        policies.map((p, i) => {
          const seq = p.case_seq || (i + 1);
          const isAct = p.file_id === portalActiveFileId;
          const isDone = Boolean(p.unique_id);
          const cls = isDone ? 'is-done' : (isAct ? 'is-active' : '');
          const icon = isDone ? '✅' : (isAct ? '🎯' : '📄');
          const hasNote = Boolean(p.auto_note || p.user_note);
          const name = (p.fields?.client_name || p.filename || 'Case').slice(0, 22);
          return `<button type="button" class="jump-chip ${cls}" ${hasNote ? 'style="border-color:#f59e0b;"' : ''} onclick="jumpToPolicy('${p.file_id}')">${icon}${hasNote ? ' 📝' : ''} #${seq} ${escHtml(name)}</button>`;
        }).join('');
    }
  }
}

let viewMode = localStorage.getItem('ins_view_mode') || 'focus';
let statusFilter = 'all';

function setViewMode(mode) {
  viewMode = mode === 'all' ? 'all' : 'focus';
  localStorage.setItem('ins_view_mode', viewMode);
  renderAllPolicies();
}

function setStatusFilter(sf) {
  statusFilter = sf || 'all';
  renderAllPolicies();
}

function stepActivePolicy(delta) {
  if (!policies.length) return;
  const curIdx = Math.max(0, policies.findIndex(p => p.file_id === portalActiveFileId));
  const nextIdx = (curIdx + delta + policies.length) % policies.length;
  jumpToPolicy(policies[nextIdx].file_id);
}

function jumpNextPending() {
  if (!policies.length) return;
  const curIdx = Math.max(0, policies.findIndex(p => p.file_id === portalActiveFileId));
  for (let offset = 1; offset <= policies.length; offset++) {
    const cand = policies[(curIdx + offset) % policies.length];
    if (!cand.unique_id) {
      jumpToPolicy(cand.file_id);
      return;
    }
  }
  showToast("✅ All loaded policies have Unique IDs!");
}

function updateViewModeButtons() {
  const bFocus = document.getElementById('btn-view-focus');
  const bAll = document.getElementById('btn-view-all');
  const sfBox = document.getElementById('scroll-status-filters');
  if (bFocus) bFocus.className = `btn btn-sm ${viewMode === 'focus' ? 'btn-primary' : 'btn-secondary'}`;
  if (bAll) bAll.className = `btn btn-sm ${viewMode === 'all' ? 'btn-primary' : 'btn-secondary'}`;
  if (sfBox) {
    sfBox.style.display = viewMode === 'all' ? 'inline-flex' : 'none';
    sfBox.querySelectorAll('button[data-sf]').forEach(btn => {
      btn.className = `btn btn-sm ${btn.dataset.sf === statusFilter ? 'btn-primary' : 'btn-secondary'}`;
    });
  }
  const pbFocus = document.getElementById('pro-btn-focus');
  const pbAll = document.getElementById('pro-btn-all');
  const psfBox = document.getElementById('pro-scroll-filters');
  if (pbFocus) pbFocus.className = `btn btn-sm ${viewMode === 'focus' ? 'btn-primary' : 'btn-secondary'}`;
  if (pbAll) pbAll.className = `btn btn-sm ${viewMode === 'all' ? 'btn-primary' : 'btn-secondary'}`;
  if (psfBox) {
    psfBox.style.display = viewMode === 'all' ? 'inline-flex' : 'none';
    psfBox.querySelectorAll('button[data-sf]').forEach(btn => {
      btn.className = `btn btn-sm ${btn.dataset.sf === statusFilter ? 'btn-primary' : 'btn-secondary'}`;
    });
  }
  const hdrStats = document.getElementById('pro-hdr-stats');
  if (hdrStats) hdrStats.textContent = `${policies.length} Loaded`;
}

function jumpToPolicy(fileId) {
  portalActiveFileId = fileId;
  fetch('/api/case/set-active', {
    method: 'POST',
    headers: { 'Content-Type': 'application/json' },
    body: JSON.stringify({ session_id: sessionId, file_id: fileId })
  }).catch(() => {});
  if (viewMode === 'focus') {
    renderAllPolicies();
    window.scrollTo({ top: 0, behavior: 'smooth' });
  } else {
    renderAllPolicies();
    const el = document.getElementById(`card-${fileId}`);
    if (el) el.scrollIntoView({ behavior: 'smooth', block: 'start' });
  }
}

let appLayout = localStorage.getItem('ins_app_layout') || 'classic';

function setAppLayout(mode) {
  appLayout = mode === 'pro' ? 'pro' : 'classic';
  localStorage.setItem('ins_app_layout', appLayout);
  document.body.classList.toggle('pro-layout', appLayout === 'pro');
  document.body.classList.toggle('has-policies', policies.length > 0);
  const bC = document.getElementById('btn-layout-classic');
  const bP = document.getElementById('btn-layout-pro');
  if (bC) bC.className = `btn ${appLayout === 'classic' ? 'btn-primary' : 'btn-secondary'}`;
  if (bP) bP.className = `btn ${appLayout === 'pro' ? 'btn-primary' : 'btn-secondary'}`;
  renderAllPolicies();
}

let proLeftCollapsed = localStorage.getItem('ins_pro_left_col') === '1';
let proRightCollapsed = localStorage.getItem('ins_pro_right_col') === '1';
let proLeftW = Number(localStorage.getItem('ins_pro_left_w') || 255);
let proRightW = Number(localStorage.getItem('ins_pro_right_w') || 460);

function applyProSidebarWidths() {
  const ws = document.getElementById('pro-workspace');
  if (ws) {
    ws.style.setProperty('--pro-left-w', proLeftCollapsed ? '58px' : `${proLeftW}px`);
    ws.style.setProperty('--pro-right-w', proRightCollapsed ? '42px' : `${proRightW}px`);
  }
  document.body.classList.toggle('pro-left-collapsed', proLeftCollapsed);
  document.body.classList.toggle('pro-right-collapsed', proRightCollapsed);
}

function toggleProLeft() {
  proLeftCollapsed = !proLeftCollapsed;
  localStorage.setItem('ins_pro_left_col', proLeftCollapsed ? '1' : '0');
  applyProSidebarWidths();
  renderProSidebars();
}

function toggleProRight() {
  proRightCollapsed = !proRightCollapsed;
  localStorage.setItem('ins_pro_right_col', proRightCollapsed ? '1' : '0');
  applyProSidebarWidths();
}

// Hand-Pan + Zoom PDF state for Pro Right Sidebar
let proPdfState = { fileId: '', page: 1, totalPages: 1, zoom: 1, panX: 0, panY: 0 };

function proPdfApplyTransform() {
  const img = document.getElementById('pro-pdf-img');
  if (img) img.style.transform = `translate(${proPdfState.panX}px, ${proPdfState.panY}px) scale(${proPdfState.zoom})`;
  const zl = document.getElementById('pro-pdf-zoom-lbl');
  if (zl) zl.textContent = `${Math.round(proPdfState.zoom * 100)}%`;
  const pl = document.getElementById('pro-pdf-pg-lbl');
  if (pl) pl.textContent = `${proPdfState.page}/${proPdfState.totalPages}`;
}

function proPdfZoom(delta) {
  proPdfState.zoom = Math.max(0.4, Math.min(4.0, +(proPdfState.zoom + delta).toFixed(2)));
  proPdfApplyTransform();
}

function proPdfReset() {
  proPdfState.zoom = 1;
  proPdfState.panX = 0;
  proPdfState.panY = 0;
  proPdfApplyTransform();
}

function proPdfLoadPage(pageNum) {
  const img = document.getElementById('pro-pdf-img');
  const emptyEl = document.getElementById('pro-pdf-empty');
  if (!img || !sessionId || !proPdfState.fileId) return;
  proPdfState.page = Math.max(1, Math.min(proPdfState.totalPages || 1, pageNum));
  if (emptyEl) { emptyEl.textContent = 'Loading PDF page...'; emptyEl.style.display = 'block'; }
  img.onload = () => {
    img.style.display = 'block';
    if (emptyEl) emptyEl.style.display = 'none';
    const vp = document.getElementById('pro-pdf-viewport');
    if (vp && img.naturalWidth > 0) {
      const fitScale = Math.min(1, (vp.clientWidth - 20) / img.naturalWidth);
      proPdfState.zoom = +Math.max(0.4, fitScale).toFixed(2);
      proPdfState.panX = 0;
      proPdfState.panY = 0;
    }
    proPdfApplyTransform();
  };
  img.onerror = () => {
    img.style.display = 'none';
    if (emptyEl) {
      emptyEl.textContent = 'PDF preview unavailable — click ↗ above to open PDF';
      emptyEl.style.display = 'block';
    }
  };
  img.src = `/api/pdf-page-img/${encodeURIComponent(sessionId)}/${encodeURIComponent(proPdfState.fileId)}/${proPdfState.page}?dpi=150`;
}

function proPdfStep(delta) {
  proPdfLoadPage(proPdfState.page + delta);
}

async function proPdfSelectFile(fileId) {
  if (!fileId || !sessionId) return;
  if (proPdfState.fileId === fileId) return;
  proPdfState.fileId = fileId;
  proPdfState.page = 1;
  proPdfState.totalPages = 1;
  try {
    const r = await fetch(`/api/pdf-pages/${encodeURIComponent(sessionId)}/${encodeURIComponent(fileId)}`);
    const d = await r.json();
    if (d && d.ok) proPdfState.totalPages = d.count || d.page_count || 1;
  } catch {}
  proPdfLoadPage(1);
}

// Init Hand-Pan & Drag-Resize listeners once
(function initProInteractiveUi() {
  const vp = document.getElementById('pro-pdf-viewport');
  if (vp) {
    let dragging = false, sx = 0, sy = 0, ox = 0, oy = 0;
    vp.addEventListener('mousedown', (e) => {
      if (e.button !== 0 || !proPdfState.fileId) return;
      dragging = true;
      sx = e.clientX; sy = e.clientY;
      ox = proPdfState.panX; oy = proPdfState.panY;
      vp.classList.add('panning');
    });
    window.addEventListener('mousemove', (e) => {
      if (!dragging) return;
      proPdfState.panX = ox + (e.clientX - sx);
      proPdfState.panY = oy + (e.clientY - sy);
      proPdfApplyTransform();
    });
    window.addEventListener('mouseup', () => {
      if (dragging) { dragging = false; vp.classList.remove('panning'); }
    });
    vp.addEventListener('wheel', (e) => {
      if (!proPdfState.fileId) return;
      e.preventDefault();
      proPdfZoom(e.deltaY < 0 ? 0.12 : -0.12);
    }, { passive: false });
  }

  let resSide = null, rx0 = 0, rw0 = 0;
  document.addEventListener('mousedown', (e) => {
    if (e.target.id === 'pro-resizer-left') {
      resSide = 'left'; rx0 = e.clientX; rw0 = proLeftW; e.target.classList.add('dragging'); e.preventDefault();
    } else if (e.target.id === 'pro-resizer-right') {
      resSide = 'right'; rx0 = e.clientX; rw0 = proRightW; e.target.classList.add('dragging'); e.preventDefault();
    }
  });
  window.addEventListener('mousemove', (e) => {
    if (!resSide) return;
    if (resSide === 'left') {
      proLeftW = Math.max(180, Math.min(420, rw0 + (e.clientX - rx0)));
    } else {
      proRightW = Math.max(320, Math.min(760, rw0 - (e.clientX - rx0)));
    }
    applyProSidebarWidths();
  });
  window.addEventListener('mouseup', () => {
    if (!resSide) return;
    document.querySelectorAll('.pro-resizer.dragging').forEach(el => el.classList.remove('dragging'));
    localStorage.setItem('ins_pro_left_w', String(proLeftW));
    localStorage.setItem('ins_pro_right_w', String(proRightW));
    resSide = null;
  });
})();

// ── 1-CLICK COPY ON BLOCK CLICK ────────────────────────
function handleCellBlockClick(evt, fileId, key, label) {
  if (evt.target.closest('.field-input-wrapper') || evt.target.closest('.btn-reset') || evt.target.closest('.ss-menu')) return;

  const p = policies.find(x => x.file_id === fileId);
  if (!p) return;

  const isTp = (p.fields.sub_product || '').toLowerCase().includes('tp');
  let val = p.fields[key] !== undefined && p.fields[key] !== null ? String(p.fields[key]) : "";
  if (key === 'sum_idv' && isTp && (!val || val === '')) val = '0';

  // Visual pulse animation on clicked cell
  const cell = document.getElementById(`cell-${fileId}-${key}`);
  if (cell) {
    cell.classList.remove('cell-copied-anim');
    void cell.offsetWidth; // trigger reflow
    cell.classList.add('cell-copied-anim');
  }

  navigator.clipboard.writeText(val).then(() => {
    showToast(`📋 Copied <b>${label}</b>: "${val || '(blank)'}"`);
  });
}

function copyBlockValue(val, label, evt) {
  if (evt && evt.target.closest('.field-input-wrapper')) return;
  navigator.clipboard.writeText(val).then(() => {
    showToast(`📋 Copied <b>${label}</b>: "${val || '(blank)'}"`);
  });
}

// ── DYNAMIC YELLOW HIGHLIGHT & LIVE RESET LOGIC ────────
function handleLiveInput(inputEl, fileId, key) {
  const p = policies.find(x => x.file_id === fileId);
  if (!p) return;

  const newVal = inputEl.value;
  const origVal = p.raw_data[key] !== undefined && p.raw_data[key] !== null ? String(p.raw_data[key]) : "";

  const cell = document.getElementById(`cell-${fileId}-${key}`);
  const resetBtn = document.getElementById(`reset-btn-${fileId}-${key}`);

  const isChanged = String(newVal).trim() !== String(origVal).trim();
  if (isChanged) {
    if (cell) cell.classList.add('is-modified-yellow');
    if (resetBtn) resetBtn.style.display = 'inline-flex';
  } else {
    if (cell) cell.classList.remove('is-modified-yellow');
    if (resetBtn) resetBtn.style.display = 'none';
  }

  p.fields[key] = newVal;
  if (key === 'make') {
    p.fields.portal_make = '';
    if (p.portal_mapping) p.portal_mapping.portal_make = '';
  } else if (key === 'model') {
    p.fields.portal_model = '';
    if (p.portal_mapping) p.portal_mapping.portal_model = '';
  }
  recomputeLocalMisRow(p);
  const prevEl = document.getElementById(`preview-${fileId}`);
  if (prevEl) prevEl.innerHTML = renderRowPreview(p);
  refreshPortalUiForCard(fileId);
  scheduleLiveFieldSync(fileId, key, newVal);
}

const liveFieldSyncTimers = new Map();
const pendingLivePayloads = new Map();

function scheduleLiveFieldSync(fileId, key, val) {
  const k = `${fileId}:${key}`;
  pendingLivePayloads.set(k, { fileId, key, val });
  if (liveFieldSyncTimers.has(k)) clearTimeout(liveFieldSyncTimers.get(k));
  liveFieldSyncTimers.set(k, setTimeout(() => {
    liveFieldSyncTimers.delete(k);
    pendingLivePayloads.delete(k);
    syncFieldBackend(fileId, key, val);
  }, 450));
}

window.addEventListener('pagehide', () => {
  if (!sessionId || pendingLivePayloads.size === 0) return;
  pendingLivePayloads.forEach(({ fileId, key, val }) => {
    try {
      const blob = new Blob([JSON.stringify({ session_id: sessionId, file_id: fileId, field: key, value: val })], { type: 'application/json' });
      navigator.sendBeacon('/api/field-update', blob);
    } catch {}
  });
  pendingLivePayloads.clear();
});

async function syncFieldBackend(fileId, key, val) {
  const k = `${fileId}:${key}`;
  if (liveFieldSyncTimers.has(k)) {
    clearTimeout(liveFieldSyncTimers.get(k));
    liveFieldSyncTimers.delete(k);
  }
  pendingLivePayloads.delete(k);
  try {
    const resp = await fetch('/api/field-update', {
      method: 'POST',
      headers: { 'Content-Type': 'application/json' },
      body: JSON.stringify({ session_id: sessionId, file_id: fileId, field: key, value: val })
    });
    if (!resp.ok) return;
    const updatedRec = await resp.json();
    const p = policies.find(x => x.file_id === fileId);
    if (p) {
      p.mis_row = updatedRec.mis_row;
      p.validation = updatedRec.validation;
      if (updatedRec.quote_blank_excel !== undefined) p.quote_blank_excel = Boolean(updatedRec.quote_blank_excel);
      if (updatedRec.fields) {
        p.fields = { ...p.fields, ...updatedRec.fields };
      }
      if (updatedRec.portal_mapping !== undefined) p.portal_mapping = updatedRec.portal_mapping || {};
      const commInp = document.getElementById(`input-${fileId}-comm_pre`);
      if (commInp && p.fields.comm_pre !== undefined) commInp.value = p.fields.comm_pre || '';

      if (key === 'prod' || key === 'sub_product' || key === 'payment_mode') {
        if (typeof refreshStructuralCardDom === 'function') refreshStructuralCardDom(p);
      } else {
        ['ncb', 'sum_idv'].forEach(sk => {
          const el = document.getElementById(`input-${fileId}-${sk}`);
          if (el && document.activeElement !== el && p.fields[sk] !== undefined) {
            el.value = p.fields[sk] || '';
          }
        });
        const prevEl = document.getElementById(`preview-${fileId}`);
        if (prevEl) prevEl.innerHTML = renderRowPreview(p);
        const valEl = document.getElementById(`val-banner-${fileId}`);
        if (valEl) valEl.innerHTML = renderValidationBanner(p);
        if (typeof refreshCoBadgeAndCell === 'function') refreshCoBadgeAndCell(p);
        refreshPortalUiForCard(fileId);
        if (typeof updateDashboardMetrics === 'function') updateDashboardMetrics();
        if (typeof renderProSidebars === 'function') renderProSidebars();
      }
    }
  } catch (e) {
    console.error("Field sync error:", e);
  }
}

function copyMissingQuery(text) {
  navigator.clipboard.writeText(text).then(() => {
    showToast(`❓ Copied reply query: ${escHtml(text)}`);
  });
}

// ── QUICK CARD SEARCH / FILTER ─────────────────────────
function filterCards(query) {
  const q = String(query || '').trim().toLowerCase();
  const clearBtn = document.getElementById('btn-clear-filter');
  if (clearBtn) clearBtn.style.display = q ? 'inline' : 'none';

  let matchCount = 0;
  policies.forEach(p => {
    const card = document.getElementById(`card-${p.file_id}`);
    if (!card) return;

    if (!q) {
      card.style.display = 'block';
      matchCount++;
      return;
    }

    const searchableText = [
      p.filename,
      p.fields.client_name,
      p.fields.reg_no,
      p.fields.policy_no,
      p.fields.ins_com,
      p.fields.prod,
      p.fields.sub_product,
      p.tpa_code
    ].join(' ').toLowerCase();

    if (searchableText.includes(q)) {
      card.style.display = 'block';
      matchCount++;
    } else {
      card.style.display = 'none';
    }
  });

  const countBadge = document.getElementById('sticky-policy-count');
  if (q) {
    countBadge.textContent = `${matchCount} of ${policies.length} Shown`;
  } else {
    countBadge.textContent = `${policies.length} ${policies.length === 1 ? 'Policy' : 'Policies'} Loaded`;
  }
}

function clearCardFilter() {
  const input = document.getElementById('card-filter-input');
  if (input) input.value = '';
  filterCards('');
}

// ── REVERSE ORDER ──────────────────────────────────────
async function reversePolicyOrder() {
  policies.reverse();
  renderAllPolicies();
  showToast("🔃 Policy order flipped!");

  try {
    await fetch('/api/reorder-session', {
      method: 'POST',
      headers: { 'Content-Type': 'application/json' },
      body: JSON.stringify({ session_id: sessionId, order: policies.map(p => p.file_id) })
    });
  } catch (e) {}
}

// ── EXCEL ROW COPY (COLUMNS B THROUGH AL, LEAVES VLOOKUP COL F BLANK) ──────
function parseInwardDateAndMonth(p) {
  const MONTHS = ['Jan', 'Feb', 'Mar', 'Apr', 'May', 'Jun', 'Jul', 'Aug', 'Sep', 'Oct', 'Nov', 'Dec'];
  const raw = String(p?.fields?.login_date || p?.mail_date || '').trim();
  let dt = null;
  const m = raw.match(/^(\d{1,2})[\/\-](\d{1,2})[\/\-](\d{2,4})$/);
  if (m) {
    let yy = parseInt(m[3], 10);
    if (yy < 100) yy += 2000;
    dt = new Date(yy, parseInt(m[2], 10) - 1, parseInt(m[1], 10));
  } else if (raw) {
    const parsed = new Date(raw);
    if (!isNaN(parsed.getTime())) dt = parsed;
  }
  if (!dt || isNaN(dt.getTime())) dt = new Date();
  const dd = String(dt.getDate()).padStart(2, '0');
  const mm = String(dt.getMonth() + 1).padStart(2, '0');
  const yyyy = dt.getFullYear();
  const monLabel = `${MONTHS[dt.getMonth()]}-${String(yyyy).slice(-2)}`;
  return { monthStr: monLabel, dateStr: `${dd}/${mm}/${yyyy}` };
}

function getRowSlice(pOrRow) {
  // Returns columns B through AL (Col Index 1 through 37 = 37 columns):
  // B: Unique ID | C: Month | D: Inward Date | E: Policy Type | F: '' (leave VLOOKUP formula untouched) | G..AL
  const p = Array.isArray(pOrRow) ? { mis_row: pOrRow } : (pOrRow || {});
  const row = p.mis_row || [];
  const { monthStr, dateStr } = parseInwardDateAndMonth(p);
  const uid = String(p.unique_id || '').trim();
  const colE = row[4] === null || row[4] === undefined ? '' : String(row[4]);
  const colF = ''; // Leave VLOOKUP column only
  const colsGtoAL = row.slice(6, 38).map(v => v === null || v === undefined ? '' : String(v));
  return [uid, monthStr, dateStr, colE, colF, ...colsGtoAL];
}

function copyRowSingle(fileId) {
  const p = policies.find(x => x.file_id === fileId);
  if (!p || !p.mis_row) return;

  const slice = getRowSlice(p);
  const tsv = slice.join('\t');
  navigator.clipboard.writeText(tsv).then(() => {
    showToast(`📋 Copied Row B → AL${p.unique_id ? ` (ID: ${p.unique_id})` : ''} for <b>${p.filename}</b>`);
  });
}

function copyAllRows() {
  if (policies.length === 0) {
    showToast("⚠️ No policies to copy");
    return;
  }

  const lines = policies.map(p => getRowSlice(p).join('\t'));
  const allTsv = lines.join('\n');

  navigator.clipboard.writeText(allTsv).then(() => {
    showToast(`📋 <b>Copied ${policies.length} rows (B → AL)!</b> Paste at Column B in Excel (leaves Col F VLOOKUP).`);
  });
}

// ── RECOMPUTE LOCAL MIS ROW ────────────────────────────
function recomputeLocalMisRow(p) {
  const f = p.fields;
  const isHealth = f.prod === 'Health';
  const isTp = (f.sub_product || '').toLowerCase().includes('tp');

  let idv = f.sum_idv || '';
  if (isTp) idv = '';

  const isPkg = (f.prod === 'Motor' || f.prod === 'Commercial') && (f.sub_product || '').toLowerCase().includes('package');
  let ncbVal = String(f.ncb || '').trim();
  if (isTp) ncbVal = '';
  else if (isPkg && (!ncbVal || /^(no\s*ncb|nil|na|n\/a|none|0%?)$/i.test(ncbVal))) ncbVal = '0';

  const payMode = String(f.payment_mode || 'ONLINE').trim().toUpperCase();
  let bankVal = '';
  let chqNo = '';
  let chqDate = '';
  let chqAmt = '';

  if (payMode === 'CHEQUE') {
    bankVal = f.bank_name || '';
    chqNo = f.chq_no || '';
    chqDate = f.chq_date || '';
    chqAmt = f.chq_amount || f.total_pre || '';
  } else if (payMode === 'CASH') {
    bankVal = 'CASH';
  }

  p.mis_row = [
    "",                         // A SR. NO
    "",                         // B UNIQUE ID
    "",                         // C MONTH
    "",                         // D INWARD DATE
    p.policy_type || "Fresh",   // E POLICY TYPE
    "",                         // F SM NAME (Blank for manual VLOOKUP drag)
    p.tpa_code || "",           // G Agent Code
    f.client_name || "",        // H CLIENT NAME
    f.ins_com || "",            // I INS COM
    "AHMEDABD",                 // J INSU BR
    f.prod || "",               // K PROD
    f.sub_product || "",        // L SUB-PRODUCT
    f.cc || "",                 // M Gvw / CC
    isHealth ? "" : (f.reg_no || ""), // N REG NO
    f.make || "",               // O MAKE
    f.model || "",              // P MODEL
    f.mfg_year || "",           // Q MFG YEAR
    f.tw_type || "",            // R TW Type
    ncbVal,                     // S NCB %
    f.fuel || "",               // T FUEL
    isHealth ? (f.age || "") : (f.discount || ""), // U DISCOUNT/AGE
    payMode,                    // V PAYMENT MODE
    bankVal,                    // W BANK NAME / CASH
    chqNo,                      // X CHQ NO
    chqDate,                    // Y CHQ DATE
    chqAmt,                     // Z CHQ AMOUNT
    "",                         // AA SHORT CASH
    f.total_pre || "",          // AB TOTAL PRE
    f.net_amount || "",         // AC NET AMOUNT
    f.tp || "",                 // AD Third Party
    f.od || "",                 // AE OD
    f.comm_pre || "",           // AF COMM PRE
    idv,                        // AG SUM INS// IDV
    "",                         // AH Agent Remark
    f.office_remark || "",      // AI Office Remark
    p.quote_blank_excel ? "" : (f.expiry || ""),      // AJ POL. EXP DATE
    p.quote_blank_excel ? "" : (f.policy_no || ""),   // AK POLICY NO
    f.intermediary || ""        // AL AGENCY NAME
  ];
}

function renderRowPreview(pOrRow) {
  if (!pOrRow) return '';
  const slice = getRowSlice(pOrRow);
  const labels = [
    "B:UniqueID","C:Month","D:InwardDate",
    "E:PolicyType","F:SM(VLOOKUP)","G:AgentCode","H:Client","I:InsCom","J:Branch",
    "K:Prod","L:SubProd","M:CC","N:RegNo","O:Make","P:Model","Q:MfgYear","R:TWType",
    "S:NCB","T:Fuel","U:Disc/Age","V:PayMode","W:Bank/Cash","X:ChqNo","Y:ChqDate","Z:ChqAmt",
    "AA:ShortCash","AB:TotalPre","AC:NetAmt","AD:TP","AE:OD","AF:CommPre","AG:IDV",
    "AH:AgRemark","AI:OffRemark","AJ:ExpDate","AK:PolicyNo","AL:Agency"
  ];
  return slice.map((val, i) => `<span>[${labels[i] || i}]</span> <b>${escHtml(val || '""')}</b>`).join(' | ');
}

// ── ESCAPE HELPERS ─────────────────────────────────────
function escHtml(str) {
  if (str === null || str === undefined) return '';
  return String(str)
    .replace(/&/g, '&amp;')
    .replace(/</g, '&lt;')
    .replace(/>/g, '&gt;')
    .replace(/"/g, '&quot;')
    .replace(/'/g, '&#039;');
}

function escAttr(str) {
  if (str === null || str === undefined) return '';
  return String(str)
    .replace(/'/g, "\\'")
    .replace(/"/g, '&quot;');
}

