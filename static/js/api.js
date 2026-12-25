// ── MULTI-FILE UPLOAD HANDLER ──────────────────────────
async function handleFiles(files) {
  // Automatically reverse the files so the first PDF selected appears #1 at the top,
  // compensating for OS/browser file pickers feeding selection in inverted order.
  files = Array.from(files).reverse();

  showStatus(`⏳ Uploading and extracting ${files.length} file(s)…`, 'info');
  const formData = new FormData();
  if (sessionId) formData.append('session_id', sessionId);

  const fileBlobMap = {};
  files.forEach(f => {
    formData.append('pdfs', f);
    fileBlobMap[f.name] = URL.createObjectURL(f);
  });

  try {
    const resp = await fetch('/extract-batch', { method: 'POST', body: formData });
    if (!resp.ok) throw new Error(await resp.text());
    const data = await resp.json();

    sessionId = data.session_id;

    data.files.forEach(rec => {
      // Ensure payment mode is always ONLINE by default
      if (!rec.fields.payment_mode) rec.fields.payment_mode = 'ONLINE';
      if (fileBlobMap[rec.filename]) {
        window.uploadedBlobUrls[rec.file_id] = fileBlobMap[rec.filename];
      }
    });

    policies = policies.concat(data.files);
    renderAllPolicies();

    showStatus(`✅ Successfully extracted ${data.files.length} policy PDF(s).`, 'success');
    setTimeout(hideStatus, 4000);
  } catch (err) {
    showStatus('❌ Error: ' + err.message, 'error');
  }
}


async function applyMailSubject(fileId) {
  const inp = document.getElementById(`mail-subj-${fileId}`);
  const subject = inp ? inp.value.trim() : '';
  if (!subject) {
    showToast('⚠️ Paste a Gmail subject first');
    return;
  }
  try {
    const resp = await fetch(`/api/case/${fileId}/apply-mail`, {
      method: 'POST',
      headers: { 'Content-Type': 'application/json' },
      body: JSON.stringify({ session_id: sessionId, subject })
    });
    if (!resp.ok) throw new Error('Failed to fuse mail subject');
    const updatedRec = await resp.json();
    const idx = policies.findIndex(x => x.file_id === fileId);
    if (idx >= 0) {
      policies[idx] = updatedRec;
      renderAllPolicies();
      showToast('✉️ Mail subject fused & cross-checked!');
    }
  } catch (e) {
    console.error(e);
    showToast('❌ Error applying mail subject');
  }
}

async function setActiveForPortal(fileId) {
  try {
    await fetch('/api/case/set-active', {
      method: 'POST',
      headers: { 'Content-Type': 'application/json' },
      body: JSON.stringify({ session_id: sessionId, file_id: fileId })
    });
    portalActiveFileId = fileId;
    const p = policies.find(x => x.file_id === fileId);
    renderAllPolicies();
    showToast(`🎯 Portal Active set to: <b>#${p?.case_seq || '?'} ${escHtml(p?.fields?.client_name || fileId)}</b>`);
  } catch (e) {
    console.error(e);
  }
}

async function writeAutoExcel(fileId) {
  const p = policies.find(x => x.file_id === fileId);
  if (p?.validation?.errors?.length > 0) {
    const ok = confirm(`There are ${p.validation.errors.length} accuracy issue(s) on this card:\n\n- ${p.validation.errors.join('\n- ')}\n\nSave to Automated Excel anyway?`);
    if (!ok) return;
  }
  try {
    const resp = await fetch('/api/excel/write-row', {
      method: 'POST',
      headers: { 'Content-Type': 'application/json' },
      body: JSON.stringify({ session_id: sessionId, file_id: fileId })
    });
    const res = await resp.json();
    if (!resp.ok || !res.success) throw new Error(res.error || 'Excel write failed');
    if (p) p.excel_row_num = res.row_num;
    const btn = document.getElementById(`btn-auto-excel-${fileId}`);
    if (btn) btn.textContent = `✅ Auto-Excel #${res.row_num}`;
    try {
      const sResp = await fetch(`/api/settings?session_id=${encodeURIComponent(sessionId)}`);
      if (sResp.ok) {
        const sData = await sResp.json();
        if (sData.workbook) workbookInfo = sData.workbook;
      }
    } catch {}
    updateDashboardMetrics();
    showToast(`📊 Saved to ${res.filename || 'Master Excel'} (Row #${res.row_num})`);
  } catch (e) {
    console.error(e);
    showToast(`❌ Excel Error: ${e.message}`);
  }
}

async function syncSessionExcel(closeSession = false) {
  if (policies.length === 0 && !closeSession) {
    showToast("⚠️ No policies loaded to sync.");
    return;
  }
  try {
    showStatus(`📊 Syncing ${policies.length} policy(s) to Master Excel...`, 'info');
    const resp = await fetch('/api/excel/sync-session', {
      method: 'POST',
      headers: { 'Content-Type': 'application/json' },
      body: JSON.stringify({ session_id: sessionId, close_session: closeSession })
    });
    const res = await resp.json();
    if (!resp.ok || !res.success) throw new Error(res.error || 'Batch Excel sync failed');
    if (res.workbook) workbookInfo = res.workbook;

    if (closeSession) {
      Object.values(window.uploadedBlobUrls || {}).forEach(u => {
        try { URL.revokeObjectURL(u); } catch {}
      });
      policies = [];
      sessionId = "";
      portalActiveFileId = "";
      window.uploadedBlobUrls = {};
      renderAllPolicies();
      showToast(`✅ Saved ${res.total_synced} row(s) to ${res.filename} & closed session!`);
    } else {
      const rows = res.rows || {};
      policies.forEach(p => {
        if (rows[p.file_id]) p.excel_row_num = rows[p.file_id];
      });
      renderAllPolicies();
      showToast(`📊 Synced ${res.total_synced} row(s) (${res.inserted_count} new, ${res.updated_count} updated) in ${res.filename}!`);
    }
    setTimeout(hideStatus, 2500);
  } catch (e) {
    console.error(e);
    showStatus(`❌ Excel Sync Failed: ${e.message}`, 'error');
  }
}

let _noteSaveTimers = {};
function scheduleAutoSaveNote(fileId) {
  const st = document.getElementById(`note-status-${fileId}`);
  if (st) { st.textContent = "Saving..."; st.style.color = "#fbbf24"; }
  clearTimeout(_noteSaveTimers[fileId]);
  _noteSaveTimers[fileId] = setTimeout(() => saveCaseNote(fileId, true), 550);
}

async function saveCaseNote(fileId, isAuto = false) {
  const inp = document.getElementById(`user-note-${fileId}`);
  const note = inp ? inp.value.trim() : '';
  try {
    const resp = await fetch(`/api/case/${encodeURIComponent(fileId)}/note`, {
      method: 'POST',
      headers: { 'Content-Type': 'application/json' },
      body: JSON.stringify({ session_id: sessionId, note })
    });
    const data = await resp.json();
    if (!resp.ok || !data.ok) throw new Error(data.error || 'Failed to save note');
    const p = policies.find(x => x.file_id === fileId);
    if (p) {
      p.user_note = data.user_note || '';
      p.auto_note = data.auto_note || p.auto_note || '';
    }
    const st = document.getElementById(`note-status-${fileId}`);
    if (st) {
      st.textContent = note ? '✓ Saved' : '';
      st.style.color = '#34d399';
    }
    if (!isAuto) {
      renderAllPolicies();
      showToast(note ? '📝 Personal note saved & highlighted!' : '📝 Note cleared.');
    }
  } catch (e) {
    if (!isAuto) showToast(`❌ ${e.message}`);
  }
}

function copyMailReply(fileId) {
  const p = policies.find(x => x.file_id === fileId);
  if (!p || !p.unique_id) return;
  const txt = String(p.unique_id).trim();
  navigator.clipboard.writeText(txt).then(() => {
    showToast(`↩️ Copied Unique ID: <b>${txt}</b>`);
  });
}

async function switchCandidatePdf(fileId, filename) {
  if (!filename) return;
  try {
    showStatus(`🔄 Switching to PDF ${filename}...`, 'info');
    const resp = await fetch(`/api/case/${fileId}/switch-pdf`, {
      method: 'POST',
      headers: { 'Content-Type': 'application/json' },
      body: JSON.stringify({ session_id: sessionId, filename })
    });
    const data = await resp.json();
    if (!resp.ok || !data.ok) throw new Error(data.error || 'Switch failed');
    const idx = policies.findIndex(x => x.file_id === fileId);
    if (idx >= 0) {
      policies[idx] = data.record;
      renderAllPolicies();
      if (typeof updateDashboardMetrics === 'function') updateDashboardMetrics();
      if (typeof appLayout !== 'undefined' && appLayout === 'pro' && typeof proPdfInitForFile === 'function') {
        proPdfInitForFile(fileId);
      }
    }
    showStatus(`✅ Extracted ${filename}`, 'success');
    setTimeout(hideStatus, 3000);
  } catch (e) {
    showStatus(`❌ Switch failed: ${e.message}`, 'error');
  }
}

async function syncLatestSession() {
  if (document.hidden) return;
  try {
    const q = sessionId ? `?session_id=${encodeURIComponent(sessionId)}` : '';
    const resp = await fetch(`/api/session/latest${q}`);
    if (!resp.ok) return;
    const data = await resp.json();
    if (data.settings) workstationSettings = data.settings;
    if (data.workbook) workbookInfo = data.workbook;
    if (!data.ok || !data.files || data.files.length === 0) {
      updateDashboardMetrics();
      return;
    }

    if (data.session_id && (!sessionId || (data.session_id !== sessionId && policies.length === 0))) {
      sessionId = data.session_id;
    }

    const prevActiveId = portalActiveFileId;
    if (data.active_file_id) {
      portalActiveFileId = data.active_file_id;
    }

    const container = document.getElementById('policies-container');
    const existingIds = new Set(policies.map(p => p.file_id));
    let addedAny = false;
    let anyMetaChanged = false;

    data.files.forEach(srvRec => {
      if (!existingIds.has(srvRec.file_id)) {
        if (!srvRec.fields.payment_mode) srvRec.fields.payment_mode = 'ONLINE';
        policies.push(srvRec);
        const cardEl = createPolicyCard(srvRec, policies.length - 1);
        container.appendChild(cardEl);
        addedAny = true;
      } else {
        const idx = policies.findIndex(p => p.file_id === srvRec.file_id);
        const local = policies[idx];
        if (!local) return;

        // Sync portal metadata AND background cheque OCR detection without overwriting manual field edits
        const localF = local.fields || {};
        const srvF = srvRec.fields || {};
        const chequeChanged =
          local.cheque_detected_source !== srvRec.cheque_detected_source ||
          local.cheque_image_filename !== srvRec.cheque_image_filename ||
          (!(local.edits && local.edits.payment_mode) && srvF.payment_mode === 'CHEQUE' && localF.payment_mode !== 'CHEQUE');
        const metaChanged =
          local.unique_id !== srvRec.unique_id ||
          local.completed !== srvRec.completed ||
          local.client_group_code !== srvRec.client_group_code ||
          local.excel_row_num !== srvRec.excel_row_num ||
          Boolean(local.quote_blank_excel) !== Boolean(srvRec.quote_blank_excel) ||
          chequeChanged ||
          prevActiveId !== portalActiveFileId;

        if (metaChanged) {
          anyMetaChanged = true;
          local.unique_id = srvRec.unique_id;
          local.completed = srvRec.completed;
          local.client_group_code = srvRec.client_group_code;
          local.excel_row_num = srvRec.excel_row_num;
          local.quote_blank_excel = Boolean(srvRec.quote_blank_excel);
          if (chequeChanged) {
            local.cheque_detected_source = srvRec.cheque_detected_source;
            local.cheque_image_filename = srvRec.cheque_image_filename;
            local.validation = srvRec.validation || local.validation;
            local.mis_row = srvRec.mis_row || local.mis_row;
            const ed = local.edits || {};
            if (!ed.payment_mode && srvF.payment_mode) localF.payment_mode = srvF.payment_mode;
            ['bank_name', 'chq_no', 'chq_date', 'chq_amount'].forEach(k => {
              if (!ed[k] && !localF[k] && srvF[k]) localF[k] = srvF[k];
            });
            local.fields = localF;
            showToast(`💳 Cheque detected on #${local.case_seq || idx + 1} — switched to CHEQUE (verify Bank / No / Date)!`);
          }
          const cardEl = document.getElementById(`card-${local.file_id}`);
          const activeEl = document.activeElement;
          const cardBeingEdited = cardEl && activeEl && cardEl.contains(activeEl);
          if (cardEl && !cardBeingEdited) {
            container.replaceChild(createPolicyCard(local, idx), cardEl);
          } else if (cardEl && chequeChanged) {
            const pmInp = document.getElementById(`input-${local.file_id}-payment_mode`);
            if (pmInp) pmInp.value = localF.payment_mode || 'CHEQUE';
            const pmLbl = document.getElementById(`label-${local.file_id}-payment_mode`);
            if (pmLbl) { pmLbl.textContent = localF.payment_mode || 'CHEQUE'; pmLbl.classList.remove('is-placeholder'); }
            const vb = document.getElementById(`val-banner-${local.file_id}`);
            if (vb) vb.innerHTML = renderValidationBanner(local);
          }
        }
      }
    });

    if (addedAny || anyMetaChanged) {
      updateBatchChrome();
      const searchVal = document.getElementById('card-filter-input').value;
      if (searchVal) filterCards(searchVal);
    } else {
      updateDashboardMetrics();
    }
  } catch (e) {}
}
setInterval(syncLatestSession, 2500);
syncLatestSession();

async function doResetField(fileId, key) {
  try {
    const resp = await fetch('/api/reset-field', {
      method: 'POST',
      headers: { 'Content-Type': 'application/json' },
      body: JSON.stringify({ session_id: sessionId, file_id: fileId, field: key })
    });
    if (!resp.ok) return;
    const updatedRec = await resp.json();
    const p = policies.find(x => x.file_id === fileId);
    if (!p) return;

    p.fields = { ...p.fields, ...(updatedRec.fields || {}) };
    p.mis_row = updatedRec.mis_row;
    if (updatedRec.validation) p.validation = updatedRec.validation;
    if (updatedRec.portal_mapping !== undefined) p.portal_mapping = updatedRec.portal_mapping || {};

    if (key === 'prod' || key === 'sub_product' || key === 'payment_mode') {
      if (typeof refreshStructuralCardDom === 'function') refreshStructuralCardDom(p);
      showToast(`↺ Reset ${key} to original value`);
      return;
    }

    if (updatedRec.fields && updatedRec.fields.comm_pre !== undefined) {
      const commInp = document.getElementById(`input-${fileId}-comm_pre`);
      if (commInp) commInp.value = p.fields.comm_pre || '';
    }
    refreshPortalUiForCard(fileId);

    const input = document.getElementById(`input-${fileId}-${key}`);
    if (input) input.value = updatedRec.fields[key] || '';

    const label = document.getElementById(`label-${fileId}-${key}`);
    if (label) {
      const v = updatedRec.fields[key] || '';
      label.textContent = v || '(Select)';
      if (!v) label.classList.add('is-placeholder');
      else label.classList.remove('is-placeholder');
    }

    const cell = document.getElementById(`cell-${fileId}-${key}`);
    if (cell) cell.classList.remove('is-modified-yellow');

    const resetBtn = document.getElementById(`reset-btn-${fileId}-${key}`);
    if (resetBtn) resetBtn.style.display = 'none';

    const prevEl = document.getElementById(`preview-${fileId}`);
    if (prevEl) prevEl.innerHTML = renderRowPreview(p);
    const valEl = document.getElementById(`val-banner-${fileId}`);
    if (valEl) valEl.innerHTML = renderValidationBanner(p);
    if (typeof refreshCoBadgeAndCell === 'function') refreshCoBadgeAndCell(p);
    if (typeof updateDashboardMetrics === 'function') updateDashboardMetrics();
    if (typeof renderProSidebars === 'function') renderProSidebars();

    showToast(`↺ Reset ${key} to original value`);
  } catch (e) {
    console.error("Reset error:", e);
  }
}

async function resetAllFields(fileId) {
  try {
    const resp = await fetch('/api/reset-all', {
      method: 'POST',
      headers: { 'Content-Type': 'application/json' },
      body: JSON.stringify({ session_id: sessionId, file_id: fileId })
    });
    if (!resp.ok) return;
    const updatedRec = await resp.json();
    const idx = policies.findIndex(x => x.file_id === fileId);
    if (idx >= 0) {
      policies[idx] = updatedRec;
      renderAllPolicies();
      showToast(`↺ Reset all fields for #${idx + 1}`);
    }
  } catch (e) {
    console.error("Reset all error:", e);
  }
}

// ── REMOVE / DELETE POLICY CARD (With Confirmation) ───
function promptRemovePolicy(fileId) {
  const p = policies.find(x => x.file_id === fileId);
  if (!p) return;

  pendingRemoveFileId = fileId;
  const modal = document.getElementById('confirm-modal');
  document.getElementById('modal-icon').textContent = '🗑️';
  document.getElementById('modal-title-text').textContent = 'Remove Policy?';
  document.getElementById('modal-desc-text').innerHTML = `Are you sure you want to remove <strong>${escHtml(p.filename)}</strong> from this session?`;
  
  const confirmBtn = document.getElementById('modal-confirm-btn');
  confirmBtn.textContent = 'Yes, Remove';
  confirmBtn.onclick = executeRemovePolicy;

  modal.classList.add('is-active');
}

function closeConfirmModal() {
  document.getElementById('confirm-modal').classList.remove('is-active');
  const saveCloseBtn = document.getElementById('modal-save-close-btn');
  if (saveCloseBtn) saveCloseBtn.style.display = 'none';
  pendingRemoveFileId = null;
}

async function executeRemovePolicy() {
  if (!pendingRemoveFileId) return;
  const fileId = pendingRemoveFileId;
  closeConfirmModal();

  const card = document.getElementById(`card-${fileId}`);
  if (card) {
    card.style.opacity = '0';
    card.style.transform = 'scale(0.95)';
  }

  try {
    const resp = await fetch('/api/remove-file', {
      method: 'POST',
      headers: { 'Content-Type': 'application/json' },
      body: JSON.stringify({ session_id: sessionId, file_id: fileId })
    });

    const removedItem = policies.find(x => x.file_id === fileId);
    policies = policies.filter(x => x.file_id !== fileId);
    renderAllPolicies();

    showToast(`🗑️ Removed ${removedItem ? removedItem.filename : 'policy'}`);
  } catch (e) {
    console.error("Remove error:", e);
    renderAllPolicies();
  }
}

// ── CONFIRM END / CLOSE SESSION ────────────────────────
function confirmClearAll() {
  if (policies.length === 0) return;
  const modal = document.getElementById('confirm-modal');
  const doneCount = policies.filter(p => Boolean(p.unique_id)).length;
  const excelName = workbookInfo.filename || workstationSettings.excel_filename || 'AUTO_INWARD_SHEET.xlsx';

  document.getElementById('modal-icon').textContent = '🔚';
  document.getElementById('modal-title-text').textContent = 'End & Close Session?';
  document.getElementById('modal-desc-text').innerHTML =
    `Session has <strong>${policies.length}</strong> polic${policies.length === 1 ? 'y' : 'ies'} (${doneCount} completed).<br/>` +
    `Target Excel: <code>${escHtml(excelName)}</code> (${workstationSettings.excel_mode === 'per_session' ? 'Per-Session' : 'Single Master File'}).`;

  const saveCloseBtn = document.getElementById('modal-save-close-btn');
  if (saveCloseBtn) {
    saveCloseBtn.style.display = 'inline-flex';
    saveCloseBtn.textContent = `📊 Save Excel & Close`;
    saveCloseBtn.onclick = async () => {
      closeConfirmModal();
      await syncSessionExcel(true);
    };
  }

  const confirmBtn = document.getElementById('modal-confirm-btn');
  confirmBtn.textContent = 'Close Without Saving';
  confirmBtn.onclick = executeClearAll;

  modal.classList.add('is-active');
}

async function executeClearAll() {
  closeConfirmModal();
  try {
    await fetch('/api/purge-temp', {
      method: 'POST',
      headers: { 'Content-Type': 'application/json' },
      body: JSON.stringify({ session_id: sessionId })
    });
  } catch (e) {}
  policies = [];
  sessionId = "";
  portalActiveFileId = "";
  window.uploadedBlobUrls = {};
  renderAllPolicies();
  showToast('🧹 Closed session and purged temporary files.');
}


// ── TPA AUTO-LOOKUP ────────────────────────────────────
let tpaTimers = {};
function handleLiveTpaInput(fileId, val) {
  const code = (val || "").trim().toUpperCase();
  const p = policies.find(x => x.file_id === fileId);
  if (p) {
    p.tpa_code = code;
    p.fields.agent_code = code;
    recomputeLocalMisRow(p);
    const prevEl = document.getElementById(`preview-${fileId}`);
    if (prevEl) prevEl.innerHTML = renderRowPreview(p);
  }

  clearTimeout(tpaTimers[fileId]);
  tpaTimers[fileId] = setTimeout(() => {
    updateTpaCode(fileId, code);
  }, 300);
}

async function updateTpaCode(fileId, code) {
  code = (code || "").trim().toUpperCase();
  const p = policies.find(x => x.file_id === fileId);
  if (!p) return;
  p.tpa_code = code;
  p.fields.agent_code = code;
  recomputeLocalMisRow(p);

  try {
    const resp = await fetch('/api/set-tpa', {
      method: 'POST',
      headers: { 'Content-Type': 'application/json' },
      body: JSON.stringify({ session_id: sessionId, file_id: fileId, tpa_code: code })
    });
    if (resp.ok) {
      const data = await resp.json();
      const agent = data.agent || (data.record ? data.record.agent_info : data.agent_info);
      const row = (data.record && data.record.mis_row) ? data.record.mis_row : (data.mis_row || p.mis_row);
      p.agent_info = agent;
      p.mis_row = row;
      updateAgentBarDOM(fileId, agent);
      const prevEl = document.getElementById(`preview-${fileId}`);
      if (prevEl) prevEl.innerHTML = renderRowPreview(p);
      if (agent && agent.name) {
        showToast(`⚡ Loaded Agent: <b>${agent.name}</b> (SM: ${agent.sm || 'N/A'})`);
      }
    }
  } catch (e) {
    console.error("TPA lookup error:", e);
  }
}

function updateAgentBarDOM(fileId, ag) {
  const box = document.getElementById(`agent-box-${fileId}`);
  if (!box) return;
  if (ag && ag.name) {
    box.innerHTML = `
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
    `;
  } else {
    box.innerHTML = `<span style="color:var(--text-muted); font-size:0.8rem;">Agent details not found in inward sheet for code</span>`;
  }
}

// ── POLICY TYPE TOGGLE ─────────────────────────────────
async function updatePolicyType(fileId, type) {
  const p = policies.find(x => x.file_id === fileId);
  if (!p) return;
  p.policy_type = type;

  try {
    const resp = await fetch('/api/set-policy-type', {
      method: 'POST',
      headers: { 'Content-Type': 'application/json' },
      body: JSON.stringify({ session_id: sessionId, file_id: fileId, policy_type: type })
    });
    if (resp.ok) {
      const data = await resp.json();
      p.mis_row = data.mis_row;
      renderAllPolicies();
      showToast(`🔄 Policy #${policies.findIndex(x => x.file_id === fileId) + 1} type set to <b>${type}</b>`);
    }
  } catch (e) {
    console.error("Policy type error:", e);
  }
}


// ── ON-DEMAND SESSION ARCHIVE EXPORT ───────────────────
function downloadSessionZip() {
  if (!sessionId) {
    showToast("⚠️ No active session to export");
    return;
  }
  showToast("📦 Generating Session ZIP archive with audit log & PDFs…");
  window.location.href = `/session/export-zip/${sessionId}`;
}


// ── HEALTH FLOATER MEMBERS EDITOR (PORTAL PAGE 2 ONLY) ──
const HEALTH_RELATIONS = ['Self', 'Spouse', 'Husband', 'Son', 'Daughter', 'Mother', 'Father'];

function renderHealthMembersRows(p) {
  const members = Array.isArray(p.fields?.health_members) ? p.fields.health_members : [];
  if (members.length === 0) {
    return `<div style="font-size:0.78rem; color:var(--text-muted); padding:4px 2px;">No members extracted yet &mdash; click <b>➕ Add Member</b> if this is a floater/health policy.</div>`;
  }
  return members.map((m, idx) => {
    const opts = HEALTH_RELATIONS.map(r => `<option value="${r}" ${(m.relation || 'Self') === r ? 'selected' : ''}>${r}</option>`).join('');
    return `
      <div style="display:grid; grid-template-columns:30px 1fr 85px 140px auto; gap:8px; align-items:center; background:var(--surface2); padding:6px 8px; border-radius:7px; border:1px solid var(--border);">
        <span style="font-size:0.76rem; color:var(--text-muted); text-align:center;">#${idx + 1}</span>
        <input type="text" class="field-input" value="${escHtml(m.name || '')}" placeholder="Member Full Name"
               onchange="updateHealthMemberField('${p.file_id}', ${idx}, 'name', this.value)" />
        <input type="text" class="field-input" value="${escHtml(m.age || '')}" placeholder="Age"
               onchange="updateHealthMemberField('${p.file_id}', ${idx}, 'age', this.value)" />
        <select class="field-input" onchange="updateHealthMemberField('${p.file_id}', ${idx}, 'relation', this.value)">
          ${opts}
        </select>
        <button type="button" class="btn btn-secondary btn-sm" style="color:#f87171;" onclick="removeHealthMemberRow('${p.file_id}', ${idx})" title="Remove Member">✕</button>
      </div>
    `;
  }).join('');
}

async function saveHealthMembersBackend(fileId) {
  const p = policies.find(x => x.file_id === fileId);
  if (!p) return;
  const members = Array.isArray(p.fields.health_members) ? p.fields.health_members : [];
  const container = document.getElementById(`health-members-rows-${fileId}`);
  if (container) container.innerHTML = renderHealthMembersRows(p);
  try {
    await fetch('/api/case/update-health-members', {
      method: 'POST',
      headers: { 'Content-Type': 'application/json' },
      body: JSON.stringify({ session_id: sessionId, file_id: fileId, health_members: members })
    });
    // Auto-switch Portal Sub-Type between Individual (1 member) and Floater (>1 members)
    if (p.fields.prod === 'Health' || members.length > 0) {
      const insType = typeof _inferDefaultPortalType === 'function' ? _inferDefaultPortalType(p) : '';
      let subTypes = typeof _getPortalSubTypesForCase === 'function' ? _getPortalSubTypesForCase(p, insType) : [];
      if (insType === 'Health Insurance' && subTypes.length === 0) subTypes = ['Family Individual', 'Family Floater'];
      const wantSingle = members.length === 1;
      const targetSub = wantSingle
        ? (subTypes.find(s => /^(family\s*)?individual$/i.test(s)) || (insType === 'Travel Insurance' ? 'Individual' : 'Family Individual'))
        : (members.length > 1 ? (subTypes.find(s => /^(family\s*)?floater$/i.test(s)) || (insType === 'Travel Insurance' ? 'Floater' : 'Family Floater')) : '');
      const subInp = document.getElementById(`pm-subtype-${fileId}`);
      if (targetSub && (!p.portal_mapping || p.portal_mapping.insurance_sub_type !== targetSub || (subInp && subInp.value !== targetSub))) {
        if (subInp) {
          subInp.value = targetSub;
          await updateCasePortalMapping(fileId, 'subtype');
        } else {
          p.portal_mapping = { ...(p.portal_mapping || {}), insurance_type: insType, insurance_sub_type: targetSub };
          refreshPortalUiForCard(fileId);
        }
      }
    }
    showToast('👨‍👩‍👧‍👦 Health members synced for Portal Page 2');
  } catch (e) {
    showToast('⚠️ Failed saving health members: ' + e.message);
  }
}

function addHealthMemberRow(fileId) {
  const p = policies.find(x => x.file_id === fileId);
  if (!p) return;
  if (!Array.isArray(p.fields.health_members)) p.fields.health_members = [];
  p.fields.health_members.push({ name: '', age: '', relation: p.fields.health_members.length === 0 ? 'Self' : 'Spouse' });
  saveHealthMembersBackend(fileId);
}

function removeHealthMemberRow(fileId, idx) {
  const p = policies.find(x => x.file_id === fileId);
  if (!p || !Array.isArray(p.fields.health_members)) return;
  p.fields.health_members.splice(idx, 1);
  saveHealthMembersBackend(fileId);
}

function updateHealthMemberField(fileId, idx, key, val) {
  const p = policies.find(x => x.file_id === fileId);
  if (!p || !Array.isArray(p.fields.health_members) || !p.fields.health_members[idx]) return;
  p.fields.health_members[idx][key] = key === 'name' ? String(val || '').toUpperCase() : String(val || '').trim();
  saveHealthMembersBackend(fileId);
}

// ── MANUAL UNIQUE ID & RENEWAL QUOTE BLANK-EXCEL MODE ───
async function saveManualUniqueId(fileId) {
  const p = policies.find(x => x.file_id === fileId);
  if (!p) return;
  const inp = document.getElementById(`manual-uid-input-${fileId}`);
  const uid = String(inp ? inp.value : '').trim();
  if (!uid) {
    showToast('⚠️ Enter a Unique ID first');
    if (inp) inp.focus();
    return;
  }
  try {
    const resp = await fetch('/api/case/unique-id', {
      method: 'POST',
      headers: { 'Content-Type': 'application/json' },
      body: JSON.stringify({
        session_id: sessionId,
        file_id: fileId,
        policy_no: p.fields?.policy_no || '',
        unique_id: uid,
        manual_entry: true,
      })
    });
    const data = await resp.json();
    if (!resp.ok || !data.ok) throw new Error(data.error || 'Failed saving Unique ID');
    p.unique_id = data.unique_id || uid;
    p.completed = true;
    p.reply_text = data.reply_text || uid;
    if (data.excel_row_num) p.excel_row_num = data.excel_row_num;
    renderAllPolicies();
    const rowMsg = data.excel_row_num ? ` + Excel Row #${data.excel_row_num}` : '';
    showToast(`🆔 Saved Unique ID ${p.unique_id}${rowMsg}! Ready for Gmail Batch/Insert UID.`);
  } catch (e) {
    showToast(`❌ ${e.message}`);
  }
}

async function toggleQuoteBlankExcel(fileId) {
  const p = policies.find(x => x.file_id === fileId);
  if (!p) return;
  const nextVal = !Boolean(p.quote_blank_excel);
  try {
    const resp = await fetch(`/api/case/${encodeURIComponent(fileId)}/quote-mode`, {
      method: 'POST',
      headers: { 'Content-Type': 'application/json' },
      body: JSON.stringify({ session_id: sessionId, quote_blank_excel: nextVal })
    });
    const data = await resp.json();
    if (!resp.ok || !data.ok) throw new Error(data.error || 'Failed toggling Quote mode');
    p.quote_blank_excel = Boolean(data.quote_blank_excel);
    if (data.mis_row) p.mis_row = data.mis_row;
    if (data.validation) p.validation = data.validation;
    renderAllPolicies();
    showToast(
      p.quote_blank_excel
        ? '📝 Quote Mode ON: Policy No & Expiry will stay BLANK in Excel'
        : '📝 Quote Mode OFF: Normal Policy No & Expiry in Excel'
    );
  } catch (e) {
    showToast(`❌ ${e.message}`);
  }
}

