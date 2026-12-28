function renderProSidebars() {
  document.body.classList.toggle('has-policies', policies.length > 0);
  if (appLayout !== 'pro') return;
  applyProSidebarWidths();
  const hdrStats = document.getElementById('pro-hdr-stats');
  if (hdrStats) hdrStats.textContent = `${policies.length} Loaded`;

  const qEl = document.getElementById('pro-left-queue');
  if (qEl) {
    if (proLeftCollapsed) {
      qEl.innerHTML = `<button type="button" class="btn btn-secondary btn-sm" style="padding:3px 8px; width:100%;" onclick="toggleProLeft()" title="Expand Queue">»</button>` +
        policies.map((p, idx) => {
          const isAct = p.file_id === portalActiveFileId;
          const r = computePortalReadiness(p);
          const v = p.validation || {};
          const hasWarnOrErr = (v.errors && v.errors.length > 0) || (v.warnings && v.warnings.length > 0);
          const cls = p.unique_id
            ? 'pro-mini-done'
            : (hasWarnOrErr ? 'pro-mini-err' : (r.missing.length === 0 ? 'pro-mini-ready' : 'pro-mini-pending'));
          return `<div class="pro-mini-pill ${cls} ${isAct ? 'is-active' : ''}" onclick="jumpToPolicy('${p.file_id}')" title="#${p.case_seq || idx + 1} ${escAttr((p.fields && p.fields.client_name) || p.filename || '')}">#${p.case_seq || idx + 1}</div>`;
        }).join('');
    } else if (policies.length === 0) {
      qEl.innerHTML = `<div class="pro-resizer pro-resizer-r" id="pro-resizer-left" title="Drag to resize Queue"></div>
        <div style="display:flex; justify-content:space-between; align-items:center; padding:2px 4px;">
          <span style="font-size:0.72rem; font-weight:700; color:#94a3b8;">QUEUE (0)</span>
          <button type="button" class="btn btn-secondary btn-sm" style="padding:1px 6px; font-size:0.7rem;" onclick="toggleProLeft()" title="Collapse Queue">«</button>
        </div>
        <div style="font-size:0.76rem; color:var(--text-muted); padding:10px; text-align:center;">No policies loaded yet.</div>`;
    } else {
      qEl.innerHTML = `<div class="pro-resizer pro-resizer-r" id="pro-resizer-left" title="Drag to resize Queue"></div>
        <div style="display:flex; justify-content:space-between; align-items:center; padding:2px 4px 4px;">
          <span style="font-size:0.72rem; font-weight:700; color:#94a3b8;">QUEUE (${policies.length})</span>
          <button type="button" class="btn btn-secondary btn-sm" style="padding:1px 6px; font-size:0.7rem;" onclick="toggleProLeft()" title="Collapse Queue">«</button>
        </div>` +
        policies.map((p, idx) => {
          const isAct = p.file_id === portalActiveFileId;
          const r = computePortalReadiness(p);
          const v = p.validation || {};
          const hasWarnOrErr = (v.errors && v.errors.length > 0) || (v.warnings && v.warnings.length > 0);
          const cname = (p.fields && p.fields.client_name) || p.filename || 'Policy';
          const regOrPol = (p.fields && (p.fields.reg_no || p.fields.policy_no)) || '';
          const statusChip = p.unique_id
            ? `<span style="color:#10b981; font-weight:700;">✅ #${p.case_seq || idx + 1}</span>`
            : (hasWarnOrErr
              ? `<span style="color:#f87171; font-weight:700;">🔴 Err/Warn</span>`
              : (r.missing.length === 0
                ? `<span style="color:#4ade80;">🟢 100%</span>`
                : `<span style="color:#fbbf24;">🟡 ${r.pct}%</span>`));
          return `
            <div class="pro-q-item ${isAct ? 'is-active' : ''}" onclick="jumpToPolicy('${p.file_id}')">
              <div style="display:flex; justify-content:space-between; align-items:center; font-size:0.74rem; gap:4px;">
                <b style="color:#e2e8f0;">#${p.case_seq || idx + 1}</b>
                ${statusChip}
              </div>
              <div style="font-size:0.76rem; font-weight:600; color:#f8fafc; overflow:hidden; text-overflow:ellipsis; white-space:nowrap; margin-top:2px;">${escHtml(cname)}</div>
              <div style="font-size:0.69rem; color:#94a3b8; overflow:hidden; text-overflow:ellipsis; white-space:nowrap;">${escHtml(regOrPol)}</div>
            </div>`;
        }).join('');
    }
  }
  const activeP = policies.find(p => p.file_id === portalActiveFileId) || policies[0];
  const titleEl = document.getElementById('pro-pdf-title');
  if (activeP && sessionId) {
    if (titleEl) titleEl.textContent = `📄 #${activeP.case_seq || 1} ${activeP.filename || 'Policy PDF'}`;
    proPdfSelectFile(activeP.file_id);
  } else {
    proPdfState.fileId = '';
    const img = document.getElementById('pro-pdf-img');
    const emptyEl = document.getElementById('pro-pdf-empty');
    if (img) img.style.display = 'none';
    if (emptyEl) emptyEl.style.display = 'block';
  }
}

setAppLayout(appLayout);

// ── RENDER POLICIES (FOCUS 1 OR SCROLL ALL) ──────────────
function renderAllPolicies() {
  const container = document.getElementById('policies-container');
  container.innerHTML = '';
  updateBatchChrome();
  updateViewModeButtons();

  if (policies.length === 0) {
    renderProSidebars();
    return;
  }

  if (!portalActiveFileId || !policies.some(p => p.file_id === portalActiveFileId)) {
    const firstInc = policies.find(p => !p.unique_id) || policies[0];
    portalActiveFileId = firstInc.file_id;
  }

  if (viewMode === 'focus') {
    const activeIdx = Math.max(0, policies.findIndex(p => p.file_id === portalActiveFileId));
    container.appendChild(createPolicyCard(policies[activeIdx], activeIdx));
  } else {
    policies.forEach((p, idx) => {
      if (statusFilter === 'pending' && p.unique_id) return;
      if (statusFilter === 'completed' && !p.unique_id) return;
      container.appendChild(createPolicyCard(p, idx));
    });
  }

  // Re-apply filter if user had typed in search box
  const searchVal = document.getElementById('card-filter-input').value;
  if (searchVal) filterCards(searchVal);
  renderProSidebars();
}

// ── CREATE POLICY CARD DOM ─────────────────────────────
function createPolicyCard(p, idx) {
  const card = document.createElement('div');

  const isPending = !!p.fields.pending_doc || String(p.fields.policy_no || '').toLowerCase().includes('pending');
  const isActPortal = portalActiveFileId === p.file_id;
  const isDoneCard = Boolean(p.unique_id);
  card.className = `policy-card ${isPending ? 'is-pending-card' : ''} ${isActPortal ? 'is-portal-active' : ''} ${isDoneCard ? 'is-completed-card' : ''}`;
  card.id = `card-${p.file_id}`;

  const ag = p.agent_info || {};
  const hasAgent = !!p.tpa_code && !!ag.name;
  const isNonDefaultType = (p.policy_type || "Fresh") !== defaultPolicyType;

  // Ensure default payment mode is ONLINE
  if (!p.fields.payment_mode) p.fields.payment_mode = "ONLINE";
  const isCheque = String(p.fields.payment_mode).toUpperCase() === 'CHEQUE';

  card.innerHTML = `
    <!-- VALIDATION BANNER (Red / Amber / Green) -->
    <div id="val-banner-${p.file_id}">
      ${renderValidationBanner(p)}
    </div>

    <!-- HIGH-VISIBILITY AUTO / PERSONAL NOTE BANNER -->
    <div id="note-banner-${p.file_id}" style="${(p.auto_note || p.user_note) ? 'display:flex;' : 'display:none;'} align-items:center; justify-content:space-between; gap:10px; padding:9px 14px; margin-bottom:10px; border-radius:9px; background:linear-gradient(90deg, rgba(245,158,11,0.22), rgba(234,179,8,0.12)); border:1px solid rgba(245,158,11,0.55); border-left:5px solid #f59e0b; color:#fef08a; font-size:0.83rem; font-weight:600; box-shadow:0 4px 14px rgba(245,158,11,0.15);">
      <div style="display:flex; flex-direction:column; gap:3px;">
        ${p.auto_note ? `<div>📬 ${escHtml(p.auto_note)}</div>` : ''}
        ${p.user_note ? `<div>📝 Note: <span style="color:#ffffff;">${escHtml(p.user_note)}</span></div>` : ''}
      </div>
    </div>

    <!-- PENDING BANNER -->
    ${isPending ? `
      <div class="pending-banner">
        <span>⚠️</span>
        <span>PENDING DOCUMENT: Policy Number or important details are pending. Please review the PDF!</span>
      </div>
    ` : ''}

    <!-- MAIL SUBJECT FUSION BAR -->
    <div class="mail-fuse-bar">
      <div class="mail-fuse-row">
        <span style="font-size:0.75rem; font-weight:700; color:var(--accent2); white-space:nowrap;">✉️ MAIL SUBJECT:</span>
        <input type="text" class="text-input" id="mail-subj-${p.file_id}"
               value="${escHtml(p.mail_subject || '')}"
               placeholder="Paste Gmail subject (e.g. GJ01DS0858=TPA0134=FRESH=CO=1,190=PETROL/SCOOTER=TW)" />
        <button class="btn btn-secondary btn-sm" onclick="applyMailSubject('${p.file_id}')" title="Re-parse edited Mail Subject into fields">⚡ Fuse Mail</button>
      </div>
      <div class="mail-fuse-row" style="margin-top:2px;">
        <span style="font-size:0.74rem; font-weight:700; color:#fbbf24; white-space:nowrap;">📝 PERSONAL NOTE:</span>
        <input type="text" class="text-input" id="user-note-${p.file_id}"
               value="${escHtml(p.user_note || '')}"
               oninput="scheduleAutoSaveNote('${p.file_id}')"
               placeholder="Add a highlighted personal note for this entry (auto-saves)..." />
        <span id="note-status-${p.file_id}" style="font-size:0.7rem; color:#34d399; white-space:nowrap;">${p.user_note ? '✓ Saved' : ''}</span>
      </div>
      <div class="mail-fuse-meta">
        ${p.attachment_folder ? `<span class="badge-folder" title="Downloads/insurance_cases/${escAttr(p.attachment_folder)}">📁 ${escHtml(p.attachment_folder)}</span>` : ''}
        ${p.client_group_code ? `<span class="badge badge-uid" title="Captured Client Group Code" onclick="copyBlockValue('${escAttr(p.client_group_code)}', 'Group Code', event)">👤 Group: ${escHtml(p.client_group_code)}</span>` : ''}
        ${p.unique_id ? `<span class="badge badge-uid" title="Click to copy Unique ID" onclick="copyBlockValue('${escAttr(p.unique_id)}', 'Unique ID', event)">🆔 ID: ${escHtml(p.unique_id)} 📋</span>` : ''}
        <div style="display:inline-flex; align-items:center; gap:4px;" onclick="event.stopPropagation()">
          <input type="text" class="text-input" id="manual-uid-input-${p.file_id}"
                 value="${escHtml(p.unique_id || '')}" placeholder="Manual UID..."
                 style="width:94px; padding:2px 6px; font-size:0.73rem;"
                 onclick="event.stopPropagation()"
                 onkeydown="if(event.key==='Enter'){ event.preventDefault(); saveManualUniqueId('${p.file_id}'); }" />
          <button type="button" class="btn btn-primary btn-sm" id="btn-save-uid-${p.file_id}"
                  style="padding:2px 8px; font-size:0.72rem;"
                  onclick="event.stopPropagation(); saveManualUniqueId('${p.file_id}')"
                  title="Manually save Unique ID (syncs Master Excel + Gmail Batch/Insert UID)">
            🆔 ${p.unique_id ? 'Update UID' : 'Save UID'}
          </button>
        </div>
        <button type="button" class="btn btn-secondary btn-sm" id="btn-quote-blank-${p.file_id}"
                onclick="event.stopPropagation(); toggleQuoteBlankExcel('${p.file_id}')"
                style="padding:2px 8px; font-size:0.72rem; ${p.quote_blank_excel ? 'border-color:#f59e0b; background:rgba(245,158,11,0.2); color:#fde68a;' : ''}"
                title="Renewal Quote Mode: keep Policy No & Expiry BLANK in Excel while using temp Policy No on Portal">
          ${p.quote_blank_excel ? '📝 Quote (Excel Blank) ✓' : '📝 Quote Mode'}
        </button>
        <button type="button" class="btn btn-secondary btn-sm" id="btn-uid-extra-${p.file_id}"
                onclick="openUidExtraMsgModal('${p.file_id}')"
                style="padding:2px 8px; font-size:0.72rem; ${p.uid_extra_msg ? 'border-color:#a855f7; background:rgba(168,85,247,0.2); color:#e9d5ff;' : ''}"
                title="Add any extra message to send along with Unique ID (auto-saves)">
          ${p.uid_extra_msg ? '💬 +Msg Added ✓' : '💬 +Msg with ID'}
        </button>
        <button type="button" class="btn btn-secondary btn-sm" id="btn-custom-ask-${p.file_id}"
                onclick="openCustomMissingModal('${p.file_id}')"
                style="padding:2px 8px; font-size:0.72rem; ${p.use_custom_missing && p.custom_missing_query ? 'border-color:#10b981; background:rgba(16,185,129,0.18); color:#a7f3d0;' : ''}"
                title="Customize & Accept personalized Ask Missing message (auto-saves)">
          ${p.use_custom_missing && p.custom_missing_query ? '❓ Custom Ask ✓' : '❓ Custom Ask'}
        </button>
        ${p.other_documents && p.other_documents.length > 0 ? `<span class="badge-folder" title="${escAttr(p.other_documents.join(', '))}">📎 Supporting (${p.other_documents.length})</span>` : ''}
        ${p.case_dir && p.candidate_pdfs && p.candidate_pdfs.length > 1 ? `
          <select class="text-input" style="font-size:0.72rem; padding:2px 6px; max-width:210px;" title="Auto-selected highest scoring Policy PDF; switch if wrong PDF" onclick="event.stopPropagation()" onchange="switchCandidatePdf('${p.file_id}', this.value)">
            ${p.candidate_pdfs.map(c => `<option value="${escAttr(c.filename)}" ${c.filename === p.filename ? 'selected' : ''}>${c.filename === p.filename ? '✓ ' : ''}${escHtml(c.filename)} (${c.score})</option>`).join('')}
          </select>
        ` : ''}
      </div>
    </div>

    <!-- Top Identity & Actions -->
    <div class="card-top">
      <div class="card-identity">
        <span class="card-num">#${p.case_seq || (idx + 1)}</span>
        
        <!-- File Name (1-Click Copyable) -->
        <span class="filename-block" title="Click to copy file name" onclick="copyBlockValue('${escAttr(p.filename)}', 'File Name', event)">
          <span class="filename">${escHtml(p.filename)}</span>
          <span style="font-size:0.7rem; color:var(--text-muted);">📋</span>
        </span>

        <!-- Company Badge (1-Click Copyable) -->
        <span class="badge badge-company" title="Click to copy company" onclick="copyBlockValue('${escAttr(p.fields.ins_com || '')}', 'Company', event)">
          ${escHtml(p.fields.ins_com || 'Unknown Co.')} 📋
        </span>

        <!-- Non-Default / Renewal Highlight Badge -->
        ${isNonDefaultType ? `
          <span class="badge badge-policy-type-alert" title="Non-default policy type: ${p.policy_type}">
            🔄 ${escHtml((p.policy_type || '').toUpperCase())}
          </span>
        ` : ''}

        ${p.unique_id ? `<span class="badge" style="background:rgba(16,185,129,0.18);color:#34d399;border:1px solid rgba(16,185,129,0.4);">✅ #${p.case_seq || (idx + 1)} Completed</span>` : ''}
        <span id="portal-badge-wrap-${p.file_id}">${renderPortalTopBadgeHtml(p)}</span>
        ${isPending ? '<span class="badge badge-pending">⚠ PENDING</span>' : ''}
      </div>

      <div class="card-actions">
        <button class="btn btn-secondary btn-sm" onclick="openPdfInNewTab('${p.file_id}')" title="Open PDF in a new tab">
          👁️ Open PDF
        </button>
        ${(p.mail_url || p.mail_thread_id) ? `
          <button class="btn btn-secondary btn-sm" onclick="openMailThread('${p.file_id}')" style="border-color:rgba(96,165,250,0.45); color:#93c5fd;" title="Open this email thread directly in Gmail">
            📧 Open Mail ↗
          </button>
        ` : ''}
        <button class="btn btn-primary btn-sm" id="btn-auto-excel-${p.file_id}" onclick="writeAutoExcel('${p.file_id}')" title="Write row to Automated comparison Excel (data/AUTO_INWARD_SHEET.xlsx)">
          ${p.excel_row_num ? `✅ Auto-Excel #${p.excel_row_num}` : '📊 Save Auto-Excel'}
        </button>
        <button class="btn btn-secondary btn-sm" onclick="resetAllFields('${p.file_id}')" title="Restore all original extracted fields">
          ↺ Reset All
        </button>
        <!-- REMOVE / DELETE BUTTON WITH CONFIRMATION -->
        <button class="btn btn-remove btn-sm" onclick="promptRemovePolicy('${p.file_id}')" title="Remove this policy from list">
          ✖ Remove
        </button>
      </div>
    </div>

    <!-- TPA & Agent Details Bar -->
    <div class="card-agent-bar">
      <div class="agent-inputs">
        <div class="control-group">
          <label>Policy Type:</label>
          <div style="width: 140px;">
            ${renderSearchableSelect(p.file_id, 'policy_type', p.policy_type || 'Fresh', EXCEL_CONSTANTS.policy_types, isNonDefaultType)}
          </div>
        </div>

        <!-- TPA Block: Click copies TPA code, click inside input to edit -->
        <div class="tpa-input-block" title="Click block to copy TPA code" onclick="copyBlockValue('${escAttr(p.tpa_code || '')}', 'TPA Code', event)">
          <label style="color:var(--text-muted); font-size:0.75rem; font-weight:600; cursor:pointer;">TPA CODE:</label>
          <input type="text" class="text-input" value="${escHtml(p.tpa_code || '')}" placeholder="Paste TPA..." 
                 style="width: 105px; text-transform:uppercase;" 
                 onclick="event.stopPropagation()"
                 oninput="handleLiveTpaInput('${p.file_id}', this.value)"
                 onchange="updateTpaCode('${p.file_id}', this.value)" />
          <span style="font-size:0.75rem; color:var(--accent2);">📋</span>
        </div>
      </div>

      <!-- Agent Info Blocks (1-Click Copyable) -->
      <div class="agent-info-display" id="agent-box-${p.file_id}">
        ${hasAgent ? `
          <div class="copyable-pill-block" title="Click to copy Agent Name" onclick="copyBlockValue('${escAttr(ag.name || '')}', 'Agent Name', event)">
            <span class="pill-label">Agent:</span>
            <span class="pill-val">${escHtml(ag.name || '')}</span>
            <span class="pill-copy-icon">📋</span>
          </div>

          <div class="copyable-pill-block" title="Click to copy SM Name" onclick="copyBlockValue('${escAttr(ag.sm || '')}', 'SM Name', event)">
            <span class="pill-label">SM:</span>
            <span class="pill-val">${escHtml(ag.sm || '')}</span>
            <span class="pill-copy-icon">📋</span>
          </div>

          <div class="copyable-pill-block" title="Click to copy Mobile Number" onclick="copyBlockValue('${escAttr(ag.phone || '')}', 'Mobile Number', event)">
            <span class="pill-label">Mobile:</span>
            <span class="pill-val" style="color:var(--green);">${escHtml(ag.phone || 'N/A')}</span>
            <span class="pill-copy-icon">📋</span>
          </div>

          <div class="copyable-pill-block" title="Click to copy Email ID" onclick="copyBlockValue('${escAttr(ag.email || '')}', 'Email ID', event)">
            <span class="pill-label">Email:</span>
            <span class="pill-val" style="color:var(--accent2);">${escHtml(ag.email || 'N/A')}</span>
            <span class="pill-copy-icon">📋</span>
          </div>
        ` : `
          <span style="color:var(--text-muted); font-size:0.8rem;">Paste TPA code above to auto-fetch Agent Contact Number & Email</span>
        `}
      </div>
    </div>

    ${renderPortalSetupBar(p)}

    <!-- Fields Grid: Every Block is Clickable to Copy (Except edit subbox) -->
    <div class="card-fields-grid" id="grid-${p.file_id}">
      ${renderFieldCells(p)}
    </div>

    <!-- DYNAMIC CHEQUE PAYMENT SECTION (Appears only when Payment Mode is CHEQUE) -->
    <div class="cheque-details-box" id="cheque-box-${p.file_id}" style="${isCheque ? 'display:block;' : 'display:none;'}">
      <div class="cheque-header">
        <div class="cheque-title">
          <span>🏦</span> Cheque Details (Columns W, X, Y, Z in Excel MIS)
        </div>
        <span style="font-size:0.72rem; color:var(--text-muted);">Auto-aligns into MIS row</span>
      </div>
      ${p.cheque_image_filename ? `
        <div style="margin:8px 0 10px; padding:8px; border-radius:8px; background:rgba(15,23,42,0.65); border:1px solid rgba(250,204,21,0.35);">
          <div style="font-size:0.74rem; color:#fde047; margin-bottom:6px; font-weight:600;">
            💳 Detected Cheque Photo: <code>${escHtml(p.cheque_image_filename)}</code> (click image to open full size)
          </div>
          <a href="/api/case/${encodeURIComponent(p.file_id)}/attachment-preview/${encodeURIComponent(p.cheque_image_filename)}" target="_blank">
            <img src="/api/case/${encodeURIComponent(p.file_id)}/attachment-preview/${encodeURIComponent(p.cheque_image_filename)}" style="max-height:170px; max-width:100%; border-radius:6px; border:1px solid rgba(148,163,184,0.25);" alt="Cheque Preview" />
          </a>
        </div>
      ` : ''}
      <div class="cheque-fields-row">
        <!-- Col W: Bank Name -->
        <div class="field-cell ${isCellModified(p, 'bank_name') ? 'is-modified-yellow' : ''}" 
             id="cell-${p.file_id}-bank_name" 
             onclick="handleCellBlockClick(event, '${p.file_id}', 'bank_name', 'Bank Name')">
          <div class="field-top-row">
            <span class="field-title">Bank Name <span class="cell-copy-hint">📋</span></span>
            <span class="field-col-tag">Col W</span>
          </div>
          <div class="field-input-wrapper" onclick="event.stopPropagation()">
            ${renderSearchableSelect(p.file_id, 'bank_name', p.fields.bank_name || '', EXCEL_CONSTANTS.banks)}
            <button class="btn-reset" id="reset-btn-${p.file_id}-bank_name" 
                    style="${isCellModified(p, 'bank_name') ? 'display:inline-flex;' : 'display:none;'}"
                    onclick="event.stopPropagation(); doResetField('${p.file_id}', 'bank_name')">↺</button>
          </div>
        </div>

        <!-- Col X: Cheque No -->
        <div class="field-cell ${isCellModified(p, 'chq_no') ? 'is-modified-yellow' : ''}" 
             id="cell-${p.file_id}-chq_no" 
             onclick="handleCellBlockClick(event, '${p.file_id}', 'chq_no', 'Cheque No')">
          <div class="field-top-row">
            <span class="field-title">Cheque No <span class="cell-copy-hint">📋</span></span>
            <span class="field-col-tag">Col X</span>
          </div>
          <div class="field-input-wrapper" onclick="event.stopPropagation()">
            <input type="text" class="field-input" id="input-${p.file_id}-chq_no" 
                   value="${escHtml(p.fields.chq_no || '')}" placeholder="e.g. 000123" 
                   oninput="handleLiveInput(this, '${p.file_id}', 'chq_no')"
                   onchange="syncFieldBackend('${p.file_id}', 'chq_no', this.value)" />
            <button class="btn-reset" id="reset-btn-${p.file_id}-chq_no" 
                    style="${isCellModified(p, 'chq_no') ? 'display:inline-flex;' : 'display:none;'}"
                    onclick="event.stopPropagation(); doResetField('${p.file_id}', 'chq_no')">↺</button>
          </div>
        </div>

        <!-- Col Y: Cheque Date -->
        <div class="field-cell ${isCellModified(p, 'chq_date') ? 'is-modified-yellow' : ''}" 
             id="cell-${p.file_id}-chq_date" 
             onclick="handleCellBlockClick(event, '${p.file_id}', 'chq_date', 'Cheque Date')">
          <div class="field-top-row">
            <span class="field-title">Cheque Date <span class="cell-copy-hint">📋</span></span>
            <span class="field-col-tag">Col Y</span>
          </div>
          <div class="field-input-wrapper" onclick="event.stopPropagation()">
            <input type="text" class="field-input" id="input-${p.file_id}-chq_date" 
                   value="${escHtml(p.fields.chq_date || '')}" placeholder="dd/mm/yyyy" 
                   oninput="handleLiveInput(this, '${p.file_id}', 'chq_date')"
                   onchange="syncFieldBackend('${p.file_id}', 'chq_date', this.value)" />
            <button class="btn-reset" id="reset-btn-${p.file_id}-chq_date" 
                    style="${isCellModified(p, 'chq_date') ? 'display:inline-flex;' : 'display:none;'}"
                    onclick="event.stopPropagation(); doResetField('${p.file_id}', 'chq_date')">↺</button>
          </div>
        </div>

        <!-- Col Z: Cheque Amount -->
        <div class="field-cell ${isCellModified(p, 'chq_amount') ? 'is-modified-yellow' : ''}" 
             id="cell-${p.file_id}-chq_amount" 
             onclick="handleCellBlockClick(event, '${p.file_id}', 'chq_amount', 'Cheque Amount')">
          <div class="field-top-row">
            <span class="field-title">Cheque Amount <span class="cell-copy-hint">📋</span></span>
            <span class="field-col-tag">Col Z</span>
          </div>
          <div class="field-input-wrapper" onclick="event.stopPropagation()">
            <input type="text" class="field-input" id="input-${p.file_id}-chq_amount" 
                   value="${escHtml(p.fields.chq_amount || p.fields.total_pre || '')}" placeholder="e.g. 8722" 
                   oninput="handleLiveInput(this, '${p.file_id}', 'chq_amount')"
                   onchange="syncFieldBackend('${p.file_id}', 'chq_amount', this.value)" />
            <button class="btn-reset" id="reset-btn-${p.file_id}-chq_amount" 
                    style="${isCellModified(p, 'chq_amount') ? 'display:inline-flex;' : 'display:none;'}"
                    onclick="event.stopPropagation(); doResetField('${p.file_id}', 'chq_amount')">↺</button>
          </div>
        </div>
      </div>
    </div>

    <!-- HEALTH FLOATER MEMBERS SECTION (HTML & Portal Page 2 Only - Never Excel) -->
    <div class="cheque-details-box" id="health-members-box-${p.file_id}"
         style="${p.fields.prod === 'Health' ? 'display:block; border-color:rgba(14,165,233,0.45); background:rgba(14,165,233,0.06);' : 'display:none;'}">
      <div class="cheque-header" style="margin-bottom:8px;">
        <div class="cheque-title" style="color:#7dd3fc;">
          <span>👨‍👩‍👧‍👦</span> Insured Health Members (Floater / Individual &mdash; Portal Page 2 Only, Not in Excel)
        </div>
        <button type="button" class="btn btn-secondary btn-sm" onclick="addHealthMemberRow('${p.file_id}')">➕ Add Member</button>
      </div>
      <div id="health-members-rows-${p.file_id}" style="display:flex; flex-direction:column; gap:6px;">
        ${renderHealthMembersRows(p)}
      </div>
    </div>
  `;

  return card;
}

function isCellModified(p, key) {
  const curr = String(p.fields[key] || '').trim();
  const orig = String(p.raw_data[key] || '').trim();
  return curr !== orig;
}

// ── RENDER FIELD CELLS ─────────────────────────────────
function renderFieldCells(p) {
  const isHealth = p.fields.prod === 'Health';
  const isTp = (p.fields.sub_product || '').toLowerCase().includes('tp');

  // Dynamically obtain sub-products for current product or show all
  const prodSubProducts = EXCEL_CONSTANTS.sub_products[p.fields.prod] || EXCEL_CONSTANTS.all_sub_products;

  const FIELDS = [
    { key: "client_name", label: "Client Name", col: "Col H" },
    { key: "policy_no", label: "Policy No", col: "Col AK" },
    { key: "intermediary", label: "Agency Name", col: "Col AL" },
    { key: "ins_com", label: "Insurance Company", col: "Col I" },
    { key: "insu_br", label: "Insurance Branch", col: "Col J" },

    // Product & Sub-Product: Searchable Dropdowns matching Excel MIS
    { 
      key: "prod", 
      label: "Product", 
      col: "Col K", 
      isSearchable: true, 
      options: EXCEL_CONSTANTS.products 
    },
    { 
      key: "sub_product", 
      label: "Sub-Product", 
      col: "Col L", 
      isSearchable: true, 
      options: prodSubProducts 
    },

    { key: "start_date", label: "Start Date", col: "Manual" },
    { key: "expiry", label: "Expiry Date", col: "Col AJ" },
    { key: "reg_no", label: "Reg No", col: "Col N" },
    { key: "make", label: "Make", col: "Col O" },
    { key: "model", label: "Model", col: "Col P" },
    { key: "mfg_year", label: "Mfg Year", col: "Col Q" },
    { key: "cc", label: "Gvw / CC", col: "Col M" },
    { key: "fuel", label: "Fuel", col: "Col T" },
    { key: "ncb", label: "NCB %", col: "Col S" },
    { 
      key: "sum_idv", 
      label: isTp ? "IDV (TP Policy = 0)" : "IDV / Sum Insured", 
      col: "Col AG" 
    },
    
    // TW Type (Searchable)
    { 
      key: "tw_type", 
      label: "TW Type", 
      col: "Col R", 
      isSearchable: true, 
      options: EXCEL_CONSTANTS.tw_types 
    },
    { 
      key: isHealth ? "age" : "discount", 
      label: isHealth ? "Age (Max Age)" : "Discount % (Manual)", 
      col: "Col U" 
    },
    { 
      key: "office_remark", 
      label: "Office Remark (Manual)", 
      col: "Col AI", 
      isSearchable: true, 
      options: EXCEL_CONSTANTS.office_remarks 
    },

    // Payment Mode: Searchable Dropdown
    { 
      key: "payment_mode", 
      label: "Payment Mode", 
      col: "Col V", 
      isSearchable: true, 
      options: EXCEL_CONSTANTS.payment_modes 
    },

    { key: "od", label: "OD Premium", col: "Col AE" },
    { key: "tp", label: "Third Party", col: "Col AD" },
    { key: "net_amount", label: "Net Amount", col: "Col AC" },
    { key: "total_pre", label: "Total / Gross Pre", col: "Col AB" },
    { key: "comm_pre", label: "Comm Pre", col: "Col AF" },

    // Database Server fields (Excluded from Excel row)
    { key: "engine_no", label: "Engine No", col: "Database Server Only", isDbField: true },
    { key: "chassis_no", label: "Chassis No", col: "Database Server Only", isDbField: true },
  ];

  const byKey = Object.fromEntries(FIELDS.map(f => [f.key, f]));
  const hasCoMismatch = Boolean(p.fields?.mail_co && p.validation?.co_match === false && !p.accept_co_diff);

  const renderCellHtml = (f, extraClass = '') => {
    if (!f) return '';
    const rawFieldVal = p.fields[f.key] !== undefined && p.fields[f.key] !== null ? String(p.fields[f.key]) : "";
    let currVal = rawFieldVal;
    const origVal = p.raw_data[f.key] !== undefined && p.raw_data[f.key] !== null ? String(p.raw_data[f.key]) : "";
    if (f.key === 'sum_idv' && isTp && (!currVal || currVal === '' || currVal === '0')) {
      currVal = '0';
    }
    const isTpIdvDefault = (f.key === 'sum_idv' && isTp && !rawFieldVal.trim() && !origVal.trim());
    const isEdited = !isTpIdvDefault && (String(currVal).trim() !== String(origVal).trim());
    const isPendingVal = String(currVal).toLowerCase().includes('pending');
    return `
      <div class="field-cell ${isEdited ? 'is-modified-yellow' : ''} ${isPendingVal ? 'is-pending-field' : ''} ${f.isDbField ? 'db-field' : ''} ${extraClass}"
           id="cell-${p.file_id}-${f.key}"
           title="Click box to copy ${f.label}"
           onclick="handleCellBlockClick(event, '${p.file_id}', '${f.key}', '${f.label}')">
        <div class="field-top-row">
          <span class="field-title">${f.label} <span class="cell-copy-hint">📋</span></span>
          <span class="field-col-tag">${f.col}</span>
        </div>
        <div class="field-input-wrapper" onclick="event.stopPropagation()">
          ${f.isSearchable ?
            renderSearchableSelect(p.file_id, f.key, currVal, f.options) :
            `<input type="text" class="field-input" id="input-${p.file_id}-${f.key}"
                    value="${escHtml(currVal)}"
                    onclick="event.stopPropagation()"
                    oninput="handleLiveInput(this, '${p.file_id}', '${f.key}')"
                    onchange="syncFieldBackend('${p.file_id}', '${f.key}', this.value)" />`
          }
          <button class="btn-reset" id="reset-btn-${p.file_id}-${f.key}"
                  style="${isEdited ? 'display:inline-flex;' : 'display:none;'}"
                  title="Reset to original (${escHtml(origVal || 'blank')})"
                  onclick="event.stopPropagation(); doResetField('${p.file_id}', '${f.key}')">
            ↺ Reset
          </button>
        </div>
      </div>
    `;
  };

  const isProMode = (typeof appLayout !== 'undefined' && appLayout === 'pro');
  if (!isProMode) {
    return FIELDS.map(f => renderCellHtml(f, f.key === 'comm_pre' && hasCoMismatch ? 'is-comm-mismatch' : '')).join('');
  }

  const coTag = renderCoTagHtml(p);

  return `
    <div class="ws-sections">
      <div class="ws-top-pair">
        <div class="ws-group">
          <div class="ws-group-head">
            <span class="ws-group-title">1. Identity &amp; Insurer</span>
            <span class="ws-group-cols">Cols H–L, AK, AL</span>
          </div>
          <div class="ws-group-grid cols-2">
            ${renderCellHtml(byKey.client_name)}
            ${renderCellHtml(byKey.policy_no)}
            ${renderCellHtml(byKey.ins_com)}
            ${renderCellHtml(byKey.insu_br)}
            ${renderCellHtml(byKey.prod)}
            ${renderCellHtml(byKey.sub_product)}
            ${renderCellHtml(byKey.intermediary)}
          </div>
        </div>

        <div class="ws-group">
          <div class="ws-group-head">
            <span class="ws-group-title">2. Dates &amp; Discounts</span>
            <span class="ws-group-cols">Cols S, U, V, AI, AJ</span>
          </div>
          <div class="ws-group-grid cols-2">
            ${renderCellHtml(byKey.start_date)}
            ${renderCellHtml(byKey.expiry)}
            ${renderCellHtml(byKey.ncb)}
            ${renderCellHtml(byKey[isHealth ? 'age' : 'discount'])}
            ${renderCellHtml(byKey.payment_mode)}
            ${renderCellHtml(byKey.office_remark)}
          </div>
        </div>
      </div>

      <div class="ws-group">
        <div class="ws-group-head">
          <span class="ws-group-title">3. Premium Math</span>
          ${coTag}
        </div>
        <div class="ws-group-grid cols-prem">
          ${renderCellHtml(byKey.od)}
          <div class="ws-prem-op">+</div>
          ${renderCellHtml(byKey.tp)}
          <div class="ws-prem-op">=</div>
          ${renderCellHtml(byKey.net_amount, 'is-net-cell')}
          ${renderCellHtml(byKey.total_pre)}
          ${renderCellHtml(byKey.comm_pre, hasCoMismatch ? 'is-comm-mismatch' : '')}
        </div>
      </div>

      <div class="ws-group">
        <div class="ws-group-head">
          <span class="ws-group-title">4. Vehicle Details (Motor / CV)</span>
          <span class="ws-group-cols">Cols M–R, T, AG</span>
        </div>
        <div class="ws-group-grid cols-veh">
          ${renderCellHtml(byKey.reg_no)}
          ${renderCellHtml(byKey.make)}
          ${renderCellHtml(byKey.model)}
          ${renderCellHtml(byKey.mfg_year)}
          ${renderCellHtml(byKey.cc)}
          ${renderCellHtml(byKey.fuel)}
          ${renderCellHtml(byKey.tw_type)}
          ${renderCellHtml(byKey.sum_idv)}
        </div>
        <div class="ws-group-grid cols-db">
          ${renderCellHtml(byKey.engine_no)}
          ${renderCellHtml(byKey.chassis_no)}
        </div>
      </div>
    </div>
  `;
}

function renderCoTagHtml(p) {
  const hasCoMismatch = Boolean(p.fields?.mail_co && p.validation?.co_match === false && !p.accept_co_diff);
  if (hasCoMismatch) {
    return `<span id="co-tag-${p.file_id}" style="font-size:0.71rem; color:#fcd34d; background:rgba(245,158,11,0.14); border:1px solid rgba(245,158,11,0.45); border-radius:6px; padding:1px 7px; font-weight:700;">⚠ Mail CO (${escHtml(p.fields.mail_co)}) ≠ COMM PRE (${escHtml(p.fields.comm_pre)})</span>`;
  }
  if (p.fields?.mail_co && (p.validation?.co_match === true || p.accept_co_diff)) {
    const lbl = p.accept_co_diff ? `✅ CO Accepted (${escHtml(p.fields.comm_pre)})` : `✅ Mail CO (${escHtml(p.fields.mail_co)}) == COMM PRE (${escHtml(p.fields.comm_pre)})`;
    return `<span id="co-tag-${p.file_id}" style="font-size:0.71rem; color:#86efac; background:rgba(16,185,129,0.14); border:1px solid rgba(16,185,129,0.4); border-radius:6px; padding:1px 7px; font-weight:700;">${lbl}</span>`;
  }
  return `<span id="co-tag-${p.file_id}" class="ws-group-cols">Cols AB–AF</span>`;
}

function refreshCoBadgeAndCell(p) {
  if (!p) return;
  const ct = document.getElementById(`co-tag-${p.file_id}`);
  if (ct) ct.outerHTML = renderCoTagHtml(p);
  const commCell = document.getElementById(`cell-${p.file_id}-comm_pre`);
  if (commCell) {
    const hasCoMismatch = Boolean(p.fields?.mail_co && p.validation?.co_match === false && !p.accept_co_diff);
    commCell.classList.toggle('is-comm-mismatch', hasCoMismatch);
  }
}

// ── SEARCHABLE SELECT COMBOBOX COMPONENT ───────────────
function renderSearchableSelect(fileId, fieldKey, val, options, isAlert = false) {
  const valStr = val !== undefined && val !== null ? String(val) : "";
  return `
    <div class="searchable-select" id="ss-${fileId}-${fieldKey}">
      <input type="hidden" id="input-${fileId}-${fieldKey}" value="${escHtml(valStr)}" />
      <div class="ss-trigger ${isAlert ? 'is-non-default' : ''}" 
           id="trigger-${fileId}-${fieldKey}"
           tabindex="0"
           title="Click to select or search ${fieldKey}"
           onclick="toggleSearchableDropdown('${fileId}', '${fieldKey}', event)"
           onkeydown="handleTriggerKeydown(event, '${fileId}', '${fieldKey}')">
        <span class="ss-trigger-label ${!valStr ? 'is-placeholder' : ''}" id="label-${fileId}-${fieldKey}">
          ${escHtml(valStr || '(Select)')}
        </span>
        <span class="ss-arrow" id="ss-arrow-${fileId}-${fieldKey}">▾</span>
      </div>
      <div class="ss-menu" id="ss-menu-${fileId}-${fieldKey}" onclick="event.stopPropagation()">
        <div class="ss-search-wrap">
          <span class="ss-search-icon">🔍</span>
          <input type="text" class="ss-search-bar" 
                 id="search-${fileId}-${fieldKey}" 
                 placeholder="Type to search..." 
                 autocomplete="off"
                 onclick="event.stopPropagation()"
                 oninput="filterSearchableDropdown('${fileId}', '${fieldKey}', this.value)"
                 onkeydown="handleSearchableKeydown(event, '${fileId}', '${fieldKey}')" />
        </div>
        <div class="ss-options-list" id="ss-opts-${fileId}-${fieldKey}">
          ${renderDropdownOptionsHtml(fileId, fieldKey, options, valStr, "")}
        </div>
      </div>
    </div>
  `;
}

function renderDropdownOptionsHtml(fileId, fieldKey, options, selectedVal, searchQuery = "") {
  const q = String(searchQuery || '').trim();
  if (!options || options.length === 0) {
    if (q) {
      return `
        <div class="ss-custom-hint is-focused" data-value="${escAttr(q)}"
             onclick="selectSearchableOption('${fileId}', '${fieldKey}', '${escAttr(q)}')">
          ✏️ Press Enter to use: "<b>${escHtml(q)}</b>"
        </div>
      `;
    }
    return `<div class="ss-empty-msg">No matching options</div>`;
  }

  let html = options.map((opt, idx) => {
    const optStr = String(opt || '');
    const isSel = optStr.trim().toLowerCase() === String(selectedVal || '').trim().toLowerCase();
    // Default focus to index 0 so pressing Enter picks up whatever is on top!
    const isTopItem = idx === 0;
    return `
      <div class="ss-option ${isTopItem ? 'is-focused' : ''} ${isSel ? 'is-selected' : ''}" 
           data-value="${escAttr(optStr)}"
           id="opt-${fileId}-${fieldKey}-${idx}"
           onclick="selectSearchableOption('${fileId}', '${fieldKey}', '${escAttr(optStr)}')">
        <span>${escHtml(optStr || '(blank)')}</span>
        ${isSel ? '<span style="font-size:0.75rem;">✓</span>' : ''}
      </div>
    `;
  }).join('');

  if (q) {
    const exactMatch = options.some(opt => String(opt).trim().toLowerCase() === q.toLowerCase());
    if (!exactMatch) {
      html += `
        <div class="ss-custom-hint" data-value="${escAttr(q)}"
             onclick="selectSearchableOption('${fileId}', '${fieldKey}', '${escAttr(q)}')">
          ✏️ Or use custom text: "<b>${escHtml(q)}</b>"
        </div>
      `;
    }
  }

  return html;
}

function toggleSearchableDropdown(fileId, fieldKey, event) {
  if (event) event.stopPropagation();
  const menu = document.getElementById(`ss-menu-${fileId}-${fieldKey}`);
  const trigger = document.getElementById(`trigger-${fileId}-${fieldKey}`);
  if (!menu) return;

  const isOpen = menu.style.display === 'block';
  closeAllSearchableDropdowns();

  if (!isOpen) {
    menu.style.display = 'block';
    if (trigger) trigger.classList.add('is-open');

    const p = policies.find(x => x.file_id === fileId);
    const currVal = p ? p.fields[fieldKey] : "";
    const options = getFieldOptions(fieldKey, fileId);

    const searchInput = document.getElementById(`search-${fileId}-${fieldKey}`);
    const optsContainer = document.getElementById(`ss-opts-${fileId}-${fieldKey}`);
    if (optsContainer) {
      optsContainer.innerHTML = renderDropdownOptionsHtml(fileId, fieldKey, options, currVal, "");
    }
    if (searchInput) {
      searchInput.value = '';
      setTimeout(() => searchInput.focus(), 25);
    }
  }
}

function openSearchableDropdown(fileId, fieldKey, initialChar = "") {
  const menu = document.getElementById(`ss-menu-${fileId}-${fieldKey}`);
  const trigger = document.getElementById(`trigger-${fileId}-${fieldKey}`);
  if (!menu) return;

  closeAllSearchableDropdowns();
  menu.style.display = 'block';
  if (trigger) trigger.classList.add('is-open');

  const p = policies.find(x => x.file_id === fileId);
  const currVal = p ? p.fields[fieldKey] : "";
  const options = getFieldOptions(fieldKey, fileId);

  const searchInput = document.getElementById(`search-${fileId}-${fieldKey}`);
  const optsContainer = document.getElementById(`ss-opts-${fileId}-${fieldKey}`);
  if (optsContainer) {
    optsContainer.innerHTML = renderDropdownOptionsHtml(fileId, fieldKey, options, currVal, initialChar);
  }
  if (searchInput) {
    searchInput.value = initialChar;
    setTimeout(() => {
      searchInput.focus();
      if (initialChar) filterSearchableDropdown(fileId, fieldKey, initialChar);
    }, 25);
  }
}

function closeAllSearchableDropdowns() {
  document.querySelectorAll('.ss-menu').forEach(m => m.style.display = 'none');
  document.querySelectorAll('.ss-trigger').forEach(t => t.classList.remove('is-open'));
}

function handleTriggerKeydown(event, fileId, fieldKey) {
  if (event.key === 'Enter' || event.key === ' ' || event.key === 'ArrowDown') {
    event.preventDefault();
    toggleSearchableDropdown(fileId, fieldKey, event);
    return;
  }
  if (event.key.length === 1 && !event.ctrlKey && !event.altKey && !event.metaKey) {
    event.preventDefault();
    openSearchableDropdown(fileId, fieldKey, event.key);
  }
}

function filterSearchableDropdown(fileId, fieldKey, searchVal) {
  const optsContainer = document.getElementById(`ss-opts-${fileId}-${fieldKey}`);
  if (!optsContainer) return;

  const q = String(searchVal || '').trim().toLowerCase();
  const options = getFieldOptions(fieldKey, fileId);

  const filtered = q ? options.filter(opt => String(opt).toLowerCase().includes(q)) : options;
  const p = policies.find(x => x.file_id === fileId);
  const currVal = p ? p.fields[fieldKey] : "";

  optsContainer.innerHTML = renderDropdownOptionsHtml(fileId, fieldKey, filtered, currVal, searchVal);
}

function handleSearchableKeydown(event, fileId, fieldKey) {
  const menu = document.getElementById(`ss-menu-${fileId}-${fieldKey}`);
  const searchInput = document.getElementById(`search-${fileId}-${fieldKey}`);
  if (!menu || menu.style.display !== 'block') return;

  const items = Array.from(menu.querySelectorAll('.ss-option, .ss-custom-hint'));
  let focusedIdx = items.findIndex(el => el.classList.contains('is-focused'));

  if (event.key === 'ArrowDown') {
    event.preventDefault();
    if (items.length === 0) return;
    if (focusedIdx >= 0) items[focusedIdx].classList.remove('is-focused');
    focusedIdx = (focusedIdx + 1) % items.length;
    items[focusedIdx].classList.add('is-focused');
    items[focusedIdx].scrollIntoView({ block: 'nearest' });
  } else if (event.key === 'ArrowUp') {
    event.preventDefault();
    if (items.length === 0) return;
    if (focusedIdx >= 0) items[focusedIdx].classList.remove('is-focused');
    focusedIdx = (focusedIdx - 1 + items.length) % items.length;
    items[focusedIdx].classList.add('is-focused');
    items[focusedIdx].scrollIntoView({ block: 'nearest' });
  } else if (event.key === 'Enter') {
    event.preventDefault();
    // User requirement: WHEN I PRESS ENTER WHATEVER IS ON TOP OR THE THING I HAVE SELECTED AFTER SEARCH SHOULD BE PICKED UP
    if (focusedIdx >= 0 && items[focusedIdx]) {
      const val = items[focusedIdx].getAttribute('data-value');
      commitSearchableValue(fileId, fieldKey, val);
    } else if (items.length > 0) {
      // Pick whatever is on top!
      const val = items[0].getAttribute('data-value');
      commitSearchableValue(fileId, fieldKey, val);
    } else {
      // If nothing matched, use user's typed search query!
      const val = searchInput ? searchInput.value.trim() : "";
      if (val) commitSearchableValue(fileId, fieldKey, val);
      else closeAllSearchableDropdowns();
    }
  } else if (event.key === 'Escape') {
    event.preventDefault();
    closeAllSearchableDropdowns();
  }
}

function getFieldOptions(fieldKey, fileId) {
  if (fieldKey === 'prod') return EXCEL_CONSTANTS.products;
  if (fieldKey === 'sub_product') {
    const p = policies.find(x => x.file_id === fileId);
    if (p && p.fields.prod && EXCEL_CONSTANTS.sub_products && EXCEL_CONSTANTS.sub_products[p.fields.prod]) {
      const currentList = EXCEL_CONSTANTS.sub_products[p.fields.prod];
      const others = (EXCEL_CONSTANTS.all_sub_products || []).filter(x => !currentList.includes(x));
      return [...currentList, ...others];
    }
    return EXCEL_CONSTANTS.all_sub_products || [];
  }
  if (fieldKey === 'payment_mode') return EXCEL_CONSTANTS.payment_modes;
  if (fieldKey === 'bank_name') return EXCEL_CONSTANTS.banks;
  if (fieldKey === 'policy_type') return EXCEL_CONSTANTS.policy_types;
  if (fieldKey === 'tw_type') return EXCEL_CONSTANTS.tw_types;
  if (fieldKey === 'office_remark') return EXCEL_CONSTANTS.office_remarks;
  return [];
}

function selectSearchableOption(fileId, fieldKey, val) {
  commitSearchableValue(fileId, fieldKey, val);
}

function refreshStructuralCardDom(p) {
  if (!p) return;
  const fid = p.file_id;
  const gridEl = document.getElementById(`grid-${fid}`);
  if (gridEl) gridEl.innerHTML = renderFieldCells(p);

  const healthBox = document.getElementById(`health-members-box-${fid}`);
  if (healthBox) {
    if (p.fields && p.fields.prod === 'Health') {
      healthBox.style.display = 'block';
      healthBox.style.borderColor = 'rgba(14,165,233,0.45)';
      healthBox.style.background = 'rgba(14,165,233,0.06)';
      const rowsEl = document.getElementById(`health-members-rows-${fid}`);
      if (rowsEl && typeof renderHealthMembersRows === 'function') {
        rowsEl.innerHTML = renderHealthMembersRows(p);
      }
    } else {
      healthBox.style.display = 'none';
    }
  }

  const chequeBox = document.getElementById(`cheque-box-${fid}`);
  if (chequeBox) {
    const isChq = String((p.fields && p.fields.payment_mode) || '').toUpperCase() === 'CHEQUE';
    chequeBox.style.display = isChq ? 'block' : 'none';
  }

  const valEl = document.getElementById(`val-banner-${fid}`);
  if (valEl) valEl.innerHTML = renderValidationBanner(p);
  if (typeof refreshCoBadgeAndCell === 'function') refreshCoBadgeAndCell(p);
  if (typeof refreshPortalUiForCard === 'function') refreshPortalUiForCard(fid);
  if (typeof updateDashboardMetrics === 'function') updateDashboardMetrics();
  if (typeof renderProSidebars === 'function') renderProSidebars();
}

function commitSearchableValue(fileId, fieldKey, val) {
  closeAllSearchableDropdowns();

  const label = document.getElementById(`label-${fileId}-${fieldKey}`);
  if (label) {
    label.textContent = val || '(Select)';
    if (!val) label.classList.add('is-placeholder');
    else label.classList.remove('is-placeholder');
  }

  const hiddenInput = document.getElementById(`input-${fileId}-${fieldKey}`);
  if (hiddenInput) hiddenInput.value = val;

  const p = policies.find(x => x.file_id === fileId);
  if (!p) return;

  p.fields[fieldKey] = val;

  // Handle special dynamic linkages:
  if (fieldKey === 'policy_type') {
    updatePolicyType(fileId, val);
    return;
  }

  if (fieldKey === 'sub_product') {
    // If sub-product belongs to a specific product category, auto-align product!
    if (val.startsWith('CV')) {
      p.fields.prod = 'Commercial';
    } else if (val.startsWith('Health')) {
      p.fields.prod = 'Health';
    } else if (val.startsWith('SME')) {
      p.fields.prod = 'SME';
    } else if (val.startsWith('Motor')) {
      p.fields.prod = 'Motor';
    }

    if (String(val).toLowerCase().includes('tp')) {
      p.fields.sum_idv = '0';
    }
    if (p.portal_mapping) {
      delete p.portal_mapping.insurance_type;
      delete p.portal_mapping.insurance_sub_type;
      delete p.portal_mapping.product_name;
    }
  }

  if (fieldKey === 'prod') {
    const curSub = String(p.fields.sub_product || '');
    const subOwner = curSub.startsWith('CV') ? 'Commercial'
      : (curSub.startsWith('Health') ? 'Health'
        : (curSub.startsWith('SME') ? 'SME'
          : (curSub.startsWith('Motor') ? 'Motor' : '')));
    if (subOwner && subOwner !== val) {
      p.fields.sub_product = '';
    }
    if (p.portal_mapping) {
      delete p.portal_mapping.insurance_type;
      delete p.portal_mapping.insurance_sub_type;
      delete p.portal_mapping.product_name;
    }
  }

  if (fieldKey === 'payment_mode') {
    p.fields.payment_mode = val;
    const chequeBox = document.getElementById(`cheque-box-${fileId}`);
    if (chequeBox) {
      if (String(val).toUpperCase() === 'CHEQUE') {
        chequeBox.style.display = 'block';
        if (!p.fields.chq_amount && p.fields.total_pre) {
          p.fields.chq_amount = p.fields.total_pre;
          const chqAmtInput = document.getElementById(`input-${fileId}-chq_amount`);
          if (chqAmtInput) chqAmtInput.value = p.fields.total_pre;
          syncFieldBackend(fileId, 'chq_amount', p.fields.chq_amount);
        }
      } else {
        chequeBox.style.display = 'none';
        p.fields.bank_name = "";
        p.fields.chq_no = "";
        p.fields.chq_date = "";
        p.fields.chq_amount = "";
      }
    }
  }

  updateCellModifiedStatus(fileId, fieldKey, val);
  recomputeLocalMisRow(p);
  if (fieldKey === 'prod' || fieldKey === 'sub_product') {
    refreshStructuralCardDom(p);
  }
  const prevEl = document.getElementById(`preview-${fileId}`);
  if (prevEl) prevEl.innerHTML = renderRowPreview(p);
  syncFieldBackend(fileId, fieldKey, val);
}

function updateCellModifiedStatus(fileId, key, newVal) {
  const p = policies.find(x => x.file_id === fileId);
  if (!p) return;
  const origVal = p.raw_data[key] !== undefined && p.raw_data[key] !== null ? String(p.raw_data[key]) : "";
  const isChanged = String(newVal).trim() !== String(origVal).trim();

  const cell = document.getElementById(`cell-${fileId}-${key}`);
  const resetBtn = document.getElementById(`reset-btn-${fileId}-${key}`);

  if (isChanged) {
    if (cell) cell.classList.add('is-modified-yellow');
    if (resetBtn) resetBtn.style.display = 'inline-flex';
  } else {
    if (cell) cell.classList.remove('is-modified-yellow');
    if (resetBtn) resetBtn.style.display = 'none';
  }
}


function renderValidationBanner(p) {
  const v = p.validation || {};
  const errs = v.errors || [];
  const warns = v.warnings || [];
  const mailCo = p.fields?.mail_co || "";
  const commPre = p.fields?.comm_pre || "";
  const commRule = p.fields?.comm_rule || "";
  const defaultMissing = v.missing_query || "";
  const usingCustomMissing = Boolean(p.use_custom_missing && String(p.custom_missing_query || "").trim());
  const missingQuery = usingCustomMissing ? String(p.custom_missing_query || "").trim() : defaultMissing;

  let coBadge = '';
  if (mailCo) {
    if (p.accept_co_diff) {
      coBadge = `<span class="co-pill match">✅ CO Accepted (will send CO = ${escHtml(commPre)})</span>`;
    } else if (v.co_match === true) {
      coBadge = `<span class="co-pill match">✅ Mail CO (${escHtml(mailCo)}) == COMM PRE (${escHtml(commPre)})</span>`;
    } else if (v.co_match === false) {
      coBadge = `<span class="co-pill mismatch">❌ Mail CO (${escHtml(mailCo)}) ≠ COMM PRE (${escHtml(commPre)})</span>`;
    }
  } else if (commRule) {
    coBadge = `<span class="co-pill neutral">📐 ${escHtml(commRule)}</span>`;
  }

  if (mailCo && (v.co_match === false || p.accept_co_diff)) {
    coBadge += `
      <label style="display:inline-flex; align-items:center; gap:5px; cursor:pointer; font-size:0.74rem; padding:3px 8px; border-radius:7px; background:rgba(16,185,129,0.14); border:1px solid rgba(16,185,129,0.4); color:#a7f3d0;">
        <input type="checkbox" ${p.accept_co_diff ? 'checked' : ''} onchange="toggleAcceptCoDiff('${p.file_id}', this.checked)" />
        <span>Accept CO Diff (send CO = ${escHtml(commPre)})</span>
      </label>`;
  }

  const queryPill = missingQuery
    ? `<div style="margin-top:6px; display:flex; align-items:center; justify-content:space-between; gap:8px; flex-wrap:wrap; background:rgba(245,158,11,0.12); border:1px solid rgba(245,158,11,0.35); border-radius:8px; padding:6px 10px;">
         <span style="font-size:0.78rem; color:#fde68a;"><b>${usingCustomMissing ? '✅ Custom Ask:' : '❓ Ask in 1 Mail:'}</b> ${escHtml(missingQuery)}</span>
         <div style="display:flex; gap:6px;">
           <button class="btn btn-secondary" style="padding:3px 9px; font-size:0.72rem;" onclick="openCustomMissingModal('${p.file_id}')">✏️ Customize</button>
           <button class="btn btn-secondary" style="padding:3px 9px; font-size:0.72rem;" onclick='copyMissingQuery(${JSON.stringify(missingQuery)})'>📋 Copy 1-Mail Query</button>
         </div>
       </div>`
    : '';

  if (errs.length > 0) {
    return `
      <div class="validation-banner is-error">
        <div style="display:flex; justify-content:space-between; align-items:center; flex-wrap:wrap; gap:6px;">
          <strong>🚨 ${errs.length} Accuracy Issue(s) — Fix Before Saving:</strong>
          ${coBadge}
        </div>
        <ul style="margin:2px 0 0 18px;">
          ${errs.map(e => `<li>${escHtml(e)}</li>`).join('')}
          ${warns.map(w => `<li style="color:#fde68a;">⚠ ${escHtml(w)}</li>`).join('')}
        </ul>
        ${queryPill}
      </div>
    `;
  }
  if (warns.length > 0) {
    return `
      <div class="validation-banner is-warn">
        <div style="display:flex; justify-content:space-between; align-items:center; flex-wrap:wrap; gap:6px;">
          <strong>⚠️ ${warns.length} Warning(s) to Verify:</strong>
          ${coBadge}
        </div>
        <ul style="margin:2px 0 0 18px;">
          ${warns.map(w => `<li>${escHtml(w)}</li>`).join('')}
        </ul>
        ${queryPill}
      </div>
    `;
  }
  return `
    <div class="validation-banner is-ok">
      <span>✅ <strong>All Cross-Checks Passed</strong> (Dates, Premium Math & Required Fields OK)</span>
      ${coBadge}
    </div>
  `;
}

