function _attachModalCloseHelpers(modal, onClose) {
  modal.addEventListener('click', (e) => {
    if (e.target === modal) { modal.remove(); if (onClose) onClose(); }
  });
  const onEsc = (e) => {
    if (e.key === 'Escape') {
      document.removeEventListener('keydown', onEsc);
      if (document.body.contains(modal)) { modal.remove(); if (onClose) onClose(); }
    }
  };
  document.addEventListener('keydown', onEsc);
}

function openHealthSummaryModal() {
  let modal = document.getElementById('health-summary-modal');
  if (modal) modal.remove();
  const issueRows = policies.map((p, idx) => {
    const v = p.validation || {};
    const errs = v.errors || [];
    const warns = v.warnings || [];
    if (!errs.length && !warns.length) return null;
    return { p, seq: p.case_seq || (idx + 1), errs, warns, v };
  }).filter(Boolean);

  modal = document.createElement('div');
  modal.id = 'health-summary-modal';
  modal.className = 'modal-overlay is-active';
  modal.innerHTML = `
    <div class="modal-card" style="max-width:780px; width:94vw; max-height:85vh; display:flex; flex-direction:column;">
      <div class="modal-title" style="display:flex; justify-content:space-between; align-items:center;">
        <span>🩺 Extraction Health Report (${issueRows.length} Policy${issueRows.length === 1 ? '' : 's'} with Issues)</span>
        <button type="button" class="btn btn-secondary btn-sm" onclick="document.getElementById('health-summary-modal').remove()" style="padding:3px 9px;">✕</button>
      </div>
      <div style="overflow-y:auto; flex:1; display:flex; flex-direction:column; gap:10px; margin-top:6px;">
        ${issueRows.length === 0
          ? `<div style="padding:24px; text-align:center; color:#34d399; font-weight:700;">✅ All ${policies.length} loaded policies passed every check!</div>`
          : issueRows.map(({ p, seq, errs, warns, v }) => {
              const f = p.fields || {};
              const hasErr = errs.length > 0;
              return `
                <div style="padding:10px 12px; border-radius:10px; background:rgba(15,23,42,0.75); border:1px solid ${hasErr ? 'rgba(239,68,68,0.5)' : 'rgba(245,158,11,0.45)'};">
                  <div style="display:flex; justify-content:space-between; align-items:center; gap:8px; flex-wrap:wrap;">
                    <div style="font-weight:700; font-size:0.86rem; color:#f8fafc;">
                      <span style="color:${hasErr ? '#f87171' : '#facc15'};">#${seq}</span>
                      ${escHtml(f.client_name || p.filename || 'Policy')}
                      <span style="color:#94a3b8; font-weight:500; font-size:0.78rem;">• ${escHtml(f.reg_no || f.policy_no || '')} • ${escHtml(f.ins_com || '')}</span>
                    </div>
                    <button type="button" class="btn btn-primary btn-sm" style="padding:3px 10px; font-size:0.74rem;" onclick="document.getElementById('health-summary-modal').remove(); jumpToPolicy('${p.file_id}');">Jump to #${seq} →</button>
                  </div>
                  <ul style="margin:6px 0 0 18px; font-size:0.79rem; display:flex; flex-direction:column; gap:3px;">
                    ${errs.map(e => `<li style="color:#fca5a5;">🚨 ${escHtml(e)}</li>`).join('')}
                    ${warns.map(w => `<li style="color:#fde68a;">⚠️ ${escHtml(w)}</li>`).join('')}
                  </ul>
                  ${v.missing_query ? `<div style="margin-top:5px; font-size:0.75rem; color:#93c5fd;">❓ Ask Missing: ${escHtml(p.use_custom_missing && p.custom_missing_query ? p.custom_missing_query : v.missing_query)}</div>` : ''}
                </div>`;
            }).join('')}
      </div>
      <div class="modal-actions" style="margin-top:12px;">
        <button type="button" class="btn btn-primary btn-sm" onclick="document.getElementById('health-summary-modal').remove()">Close</button>
      </div>
    </div>`;
  document.body.appendChild(modal);
  _attachModalCloseHelpers(modal);
}

function openMailThread(fileId) {
  const p = policies.find(x => x.file_id === fileId);
  if (!p) return;
  const prefIdx = String(workstationSettings.gmail_account_index ?? '').trim();
  let url = String(p.mail_url || '').trim();
  if (url && prefIdx !== '') {
    url = url.replace(/\/mail\/u\/\d+\//, `/mail/u/${encodeURIComponent(prefIdx)}/`);
  }
  if (!url && p.mail_thread_id) {
    const cleanTid = String(p.mail_thread_id).replace(/^#?thread-[fa]:/i, '');
    const acct = prefIdx !== '' ? encodeURIComponent(prefIdx) : '0';
    url = `https://mail.google.com/mail/u/${acct}/#all/${encodeURIComponent(cleanTid)}`;
  }
  if (!url) {
    showToast('⚠️ No Gmail thread URL saved for this policy');
    return;
  }
  window.open(url, '_blank', 'noopener');
}

async function saveCaseReplyOverrides(fileId, patch) {
  const p = policies.find(x => x.file_id === fileId);
  if (!p) return null;
  Object.assign(p, patch);
  try {
    const resp = await fetch(`/api/case/${encodeURIComponent(fileId)}/reply-overrides`, {
      method: 'POST',
      headers: { 'Content-Type': 'application/json' },
      body: JSON.stringify({ session_id: sessionId, ...patch })
    });
    const d = await resp.json();
    if (d && d.ok) {
      p.accept_co_diff = d.accept_co_diff;
      p.custom_missing_query = d.custom_missing_query;
      p.use_custom_missing = d.use_custom_missing;
      p.uid_extra_msg = d.uid_extra_msg;
      p.reply_text = d.reply_text;
      p.effective_missing_query = d.effective_missing_query;
      p.validation = d.validation || p.validation;
      const vb = document.getElementById(`val-banner-${fileId}`);
      if (vb) vb.innerHTML = renderValidationBanner(p);
      if (typeof refreshCoBadgeAndCell === 'function') refreshCoBadgeAndCell(p);
      if (typeof updateDashboardMetrics === 'function') updateDashboardMetrics();
      const bUid = document.getElementById(`btn-uid-extra-${fileId}`);
      if (bUid) {
        bUid.textContent = p.uid_extra_msg ? '💬 +Msg Added ✓' : '💬 +Msg with ID';
        bUid.style.borderColor = p.uid_extra_msg ? '#a855f7' : '';
        bUid.style.background = p.uid_extra_msg ? 'rgba(168,85,247,0.2)' : '';
        bUid.style.color = p.uid_extra_msg ? '#e9d5ff' : '';
      }
      const bAsk = document.getElementById(`btn-custom-ask-${fileId}`);
      if (bAsk) {
        const active = Boolean(p.use_custom_missing && p.custom_missing_query);
        bAsk.textContent = active ? '❓ Custom Ask ✓' : '❓ Custom Ask';
        bAsk.style.borderColor = active ? '#10b981' : '';
        bAsk.style.background = active ? 'rgba(16,185,129,0.18)' : '';
        bAsk.style.color = active ? '#a7f3d0' : '';
      }
      if (typeof renderProSidebars === 'function') renderProSidebars();
    }
    return d;
  } catch (e) {
    return null;
  }
}

async function toggleAcceptCoDiff(fileId, accepted) {
  await saveCaseReplyOverrides(fileId, { accept_co_diff: Boolean(accepted) });
  showToast(accepted ? '✅ CO Diff accepted — will send CO = Actual with Unique ID' : '↩️ CO Diff accept cleared');
}

function openUidExtraMsgModal(fileId) {
  const p = policies.find(x => x.file_id === fileId);
  if (!p) return;
  let modal = document.getElementById('uid-extra-msg-modal');
  if (modal) modal.remove();
  modal = document.createElement('div');
  modal.id = 'uid-extra-msg-modal';
  modal.className = 'modal-overlay is-active';
  modal.innerHTML = `
    <div class="modal-card" style="max-width:520px;">
      <div class="modal-title" style="display:flex; justify-content:space-between; align-items:center; gap:8px;">
        <span>💬 Extra Message with Unique ID (#${p.case_seq || 1})</span>
        <div style="display:flex; align-items:center; gap:8px;">
          <span id="uid-extra-save-lbl" style="font-size:0.75rem; color:#34d399; font-weight:600;">✓ Auto-saves</span>
          <button type="button" class="btn btn-secondary btn-sm" onclick="document.getElementById('uid-extra-msg-modal').remove()" style="padding:2px 8px;">✕</button>
        </div>
      </div>
      <div style="font-size:0.8rem; color:var(--text-muted); margin-bottom:8px;">
        Jo bhi aap yahan likhoge, wo Gmail me Unique ID${p.accept_co_diff ? ' + CO = Actual' : ''} ke sath automatically send hoga.
      </div>
      <textarea id="uid-extra-msg-input" class="text-input" rows="4" style="width:100%; resize:vertical;" placeholder="e.g. Please collect balance amount / NCB 20% updated...">${escHtml(p.uid_extra_msg || '')}</textarea>
      <div class="modal-actions" style="margin-top:12px;">
        <button type="button" class="btn btn-secondary btn-sm" onclick="document.getElementById('uid-extra-msg-input').value=''; saveCaseReplyOverrides('${fileId}', { uid_extra_msg: '' }); document.getElementById('uid-extra-save-lbl').textContent='✓ Cleared';">🗑 Clear</button>
        <button type="button" class="btn btn-primary btn-sm" onclick="document.getElementById('uid-extra-msg-modal').remove()">Done</button>
      </div>
    </div>`;
  document.body.appendChild(modal);
  const ta = document.getElementById('uid-extra-msg-input');
  const lbl = document.getElementById('uid-extra-save-lbl');
  let tmr = null;
  const doSave = async () => {
    lbl.textContent = '⏳ Saving...';
    await saveCaseReplyOverrides(fileId, { uid_extra_msg: ta.value });
    lbl.textContent = '✓ Auto-saved';
  };
  ta.addEventListener('input', () => {
    lbl.textContent = '⏳ Typing...';
    clearTimeout(tmr);
    tmr = setTimeout(doSave, 250);
  });
  ta.addEventListener('blur', () => { clearTimeout(tmr); doSave(); });
  _attachModalCloseHelpers(modal, () => { clearTimeout(tmr); doSave(); });
  ta.focus();
}

function openCustomMissingModal(fileId) {
  const p = policies.find(x => x.file_id === fileId);
  if (!p) return;
  const defMsg = (p.validation && p.validation.missing_query) ? p.validation.missing_query : '(No default missing query)';
  let modal = document.getElementById('custom-missing-modal');
  if (modal) modal.remove();
  modal = document.createElement('div');
  modal.id = 'custom-missing-modal';
  modal.className = 'modal-overlay is-active';
  modal.innerHTML = `
    <div class="modal-card" style="max-width:580px;">
      <div class="modal-title" style="display:flex; justify-content:space-between; align-items:center; gap:8px;">
        <span>❓ Customize Ask Missing (#${p.case_seq || 1})</span>
        <div style="display:flex; align-items:center; gap:8px;">
          <span id="custom-ask-save-lbl" style="font-size:0.75rem; color:#34d399; font-weight:600;">✓ Auto-saves</span>
          <button type="button" class="btn btn-secondary btn-sm" onclick="document.getElementById('custom-missing-modal').remove()" style="padding:2px 8px;">✕</button>
        </div>
      </div>
      <div style="font-size:0.78rem; color:var(--text-muted); margin-bottom:8px; padding:8px 10px; background:rgba(15,23,42,0.7); border:1px solid var(--border); border-radius:8px;">
        <div style="display:flex; justify-content:space-between; align-items:center; gap:8px; margin-bottom:4px;">
          <b style="color:#fde68a;">Normal Default Ask Missing:</b>
          ${(p.validation && p.validation.missing_query) ? `<button type="button" id="btn-copy-def-ask" class="btn btn-secondary btn-sm" style="padding:2px 8px; font-size:0.7rem;">📋 Use Default as Base</button>` : ''}
        </div>
        <div style="color:#e2e8f0;">${escHtml(defMsg)}</div>
      </div>
      <textarea id="custom-ask-input" class="text-input" rows="3" style="width:100%; resize:vertical;" placeholder="Type your personalized Ask Missing message for this mail...">${escHtml(p.custom_missing_query || '')}</textarea>
      <label style="display:flex; align-items:center; gap:8px; margin-top:10px; cursor:pointer; font-size:0.82rem; color:#a7f3d0;">
        <input type="checkbox" id="custom-ask-accept" ${p.use_custom_missing ? 'checked' : ''} />
        <span><b>Accept & Use Personalized Message</b> (unchecked = Normal Default jayega)</span>
      </label>
      <div class="modal-actions" style="margin-top:12px;">
        <button type="button" class="btn btn-primary btn-sm" onclick="document.getElementById('custom-missing-modal').remove()">Done</button>
      </div>
    </div>`;
  document.body.appendChild(modal);
  const ta = document.getElementById('custom-ask-input');
  const chk = document.getElementById('custom-ask-accept');
  const lbl = document.getElementById('custom-ask-save-lbl');
  const copyDefBtn = document.getElementById('btn-copy-def-ask');
  let tmr = null;
  const doSave = async () => {
    lbl.textContent = '⏳ Saving...';
    await saveCaseReplyOverrides(fileId, {
      custom_missing_query: ta.value,
      use_custom_missing: chk.checked
    });
    lbl.textContent = '✓ Auto-saved';
  };
  if (copyDefBtn) {
    copyDefBtn.onclick = () => {
      ta.value = p.validation.missing_query || '';
      doSave();
      ta.focus();
    };
  }
  ta.addEventListener('input', () => {
    lbl.textContent = '⏳ Typing...';
    clearTimeout(tmr);
    tmr = setTimeout(doSave, 250);
  });
  ta.addEventListener('blur', () => { clearTimeout(tmr); doSave(); });
  chk.addEventListener('change', () => { clearTimeout(tmr); doSave(); });
  _attachModalCloseHelpers(modal, () => { clearTimeout(tmr); doSave(); });
  ta.focus();
}


async function openSettingsModal() {
  try {
    const resp = await fetch(`/api/settings?session_id=${encodeURIComponent(sessionId)}`);
    if (resp.ok) {
      const data = await resp.json();
      if (data.settings) workstationSettings = data.settings;
      if (data.workbook) workbookInfo = data.workbook;
    }
  } catch {}

  document.querySelectorAll('input[name="cfg-excel-mode"]').forEach(r => {
    r.checked = r.value === (workstationSettings.excel_mode || 'single_master');
  });
  document.querySelectorAll('input[name="cfg-excel-trigger"]').forEach(r => {
    r.checked = r.value === (workstationSettings.excel_trigger || 'manual_and_close');
  });
  const fnInp = document.getElementById('cfg-excel-filename');
  if (fnInp) fnInp.value = workstationSettings.excel_filename || 'AUTO_INWARD_SHEET.xlsx';
  const bkChk = document.getElementById('cfg-keep-backups');
  if (bkChk) bkChk.checked = Boolean(workstationSettings.keep_backups);
  const ocrChk = document.getElementById('cfg-cheque-ocr');
  if (ocrChk) ocrChk.checked = Boolean(workstationSettings.auto_detect_cheque_ocr);
  const tolInp = document.getElementById('cfg-amount-tol');
  if (tolInp) tolInp.value = workstationSettings.amount_tolerance_rs ?? 2;
  const gmInp = document.getElementById('cfg-gmail-idx');
  if (gmInp) gmInp.value = workstationSettings.gmail_account_index ?? '';
  const ocrSt = document.getElementById('cfg-cheque-ocr-status');
  if (ocrSt) {
    try {
      const r2 = await fetch(`/api/settings?session_id=${encodeURIComponent(sessionId)}`);
      const d2 = await r2.json();
      if (d2.ocr_status) {
        ocrSt.textContent = d2.ocr_status.available ? '(OCR Ready)' : `(${d2.ocr_status.reason})`;
        ocrSt.style.color = d2.ocr_status.available ? '#34d399' : '#facc15';
      }
    } catch {}
  }

  document.getElementById('settings-modal').classList.add('is-active');
  loadLearnedRules();
}

async function loadLearnedRules() {
  const box = document.getElementById('learned-rules-list');
  if (!box) return;
  try {
    const resp = await fetch('/api/learning/rules');
    const data = await resp.json();
    const rules = data.rules || [];
    if (!rules.length) {
      box.innerHTML = '<span style="color:#94a3b8;">No learned rules yet — manual fixes to Make / Model / Sub-Product / Branch are auto-learned here.</span>';
      return;
    }
    box.innerHTML = rules.map(r => `
      <div style="display:flex; align-items:center; justify-content:space-between; gap:8px; padding:6px 8px; background:rgba(15,23,42,0.55); border:1px solid rgba(148,163,184,0.16); border-radius:8px;">
        <label style="display:flex; align-items:center; gap:7px; flex:1; cursor:pointer;">
          <input type="checkbox" ${r.enabled ? 'checked' : ''} onchange='toggleLearnedRule(${JSON.stringify(r.key)}, this.checked)' style="accent-color:#10b981;" />
          <span><b style="color:#e2e8f0;">${escHtml(r.field)}</b>: <code>${escHtml(r.original)}</code> → <code style="color:#86efac;">${escHtml(r.corrected_to)}</code> <small style="color:#94a3b8;">(${escHtml(r.ins_com || '*')}, hits:${r.hits || 1})</small></span>
        </label>
        <button class="btn btn-secondary" style="padding:2px 7px; font-size:0.7rem;" onclick='deleteLearnedRule(${JSON.stringify(r.key)})'>🗑️</button>
      </div>
    `).join('');
  } catch (e) {
    box.innerHTML = `<span style="color:#fca5a5;">Failed loading learned rules: ${escHtml(e.message)}</span>`;
  }
}

async function toggleLearnedRule(key, enabled) {
  await fetch('/api/learning/rules/toggle', {
    method: 'POST',
    headers: { 'Content-Type': 'application/json' },
    body: JSON.stringify({ key, enabled })
  });
}

async function deleteLearnedRule(key) {
  await fetch('/api/learning/rules/delete', {
    method: 'POST',
    headers: { 'Content-Type': 'application/json' },
    body: JSON.stringify({ key })
  });
  loadLearnedRules();
}

function switchSettingsTab(tabName) {
  document.querySelectorAll('.settings-tab-btn').forEach(b => b.classList.toggle('is-active', b.dataset.stab === tabName));
  document.querySelectorAll('.settings-tab-pane').forEach(p => p.classList.toggle('is-active', p.id === `stab-${tabName}`));
}

function closeSettingsModal() {
  document.getElementById('settings-modal').classList.remove('is-active');
}

async function saveSettingsModal() {
  const mode = document.querySelector('input[name="cfg-excel-mode"]:checked')?.value || 'single_master';
  const trigger = document.querySelector('input[name="cfg-excel-trigger"]:checked')?.value || 'manual_and_close';
  const fname = document.getElementById('cfg-excel-filename')?.value?.trim() || 'AUTO_INWARD_SHEET.xlsx';
  const keepBackups = Boolean(document.getElementById('cfg-keep-backups')?.checked);
  const autoDetectChequeOcr = Boolean(document.getElementById('cfg-cheque-ocr')?.checked);
  const amountToleranceRs = Math.max(0, Math.min(50, Number(document.getElementById('cfg-amount-tol')?.value ?? 2)));
  const gmailAccountIdx = String(document.getElementById('cfg-gmail-idx')?.value ?? '').trim();

  try {
    const resp = await fetch('/api/settings', {
      method: 'POST',
      headers: { 'Content-Type': 'application/json' },
      body: JSON.stringify({
        session_id: sessionId,
        excel_mode: mode,
        excel_trigger: trigger,
        excel_filename: fname,
        keep_backups: keepBackups,
        auto_detect_cheque_ocr: autoDetectChequeOcr,
        amount_tolerance_rs: amountToleranceRs,
        gmail_account_index: gmailAccountIdx
      })
    });
    const data = await resp.json();
    if (!resp.ok || !data.ok) throw new Error(data.error || 'Failed saving settings');
    workstationSettings = data.settings;
    workbookInfo = data.workbook || workbookInfo;
    closeSettingsModal();
    updateDashboardMetrics();
    showToast(`✅ Saved Settings (${workstationSettings.excel_mode === 'per_session' ? 'Per-Session Excel' : workstationSettings.excel_filename})`);
  } catch (e) {
    showToast(`❌ ${e.message}`);
  }
}


// ── BETA v4 PRO: 3-WAY DAY-END VERIFIER MODAL ──────────
function openDayEndModal() {
  const m = document.getElementById('day-end-modal');
  if (m) m.classList.add('is-active');
}

function closeDayEndModal() {
  const m = document.getElementById('day-end-modal');
  if (m) m.classList.remove('is-active');
}

function renderDayEndResultHtml(data) {
  const rep = data.report || {};
  const s = rep.summary || {};
  const pill = (label, val, color) =>
    `<div style="padding:8px 12px;border-radius:8px;background:#0f172a;border:1px solid ${color};text-align:center;min-width:110px;">
       <div style="font-size:1.15rem;font-weight:800;color:${color};">${escHtml(val ?? 0)}</div>
       <div style="font-size:0.7rem;color:#94a3b8;">${escHtml(label)}</div>
     </div>`;
  const listTable = (title, color, rows, cols) => {
    if (!rows || !rows.length) return '';
    return `<div style="margin-top:12px;">
      <div style="font-weight:700;color:${color};margin-bottom:4px;">${escHtml(title)} (${rows.length})</div>
      <table style="width:100%;border-collapse:collapse;font-size:0.76rem;background:#0f172a;border-radius:6px;overflow:hidden;">
        <thead><tr style="border-bottom:1px solid #334155;color:#94a3b8;text-align:left;">
          ${cols.map(c => `<th style="padding:5px 6px;">${escHtml(c.label)}</th>`).join('')}
        </tr></thead>
        <tbody>
          ${rows.map(r => `<tr style="border-bottom:1px solid #1e293b;">
            ${cols.map(c => `<td style="padding:5px 6px;">${escHtml(c.get(r))}</td>`).join('')}
          </tr>`).join('')}
        </tbody>
      </table>
    </div>`;
  };
  return `
    <div style="font-size:0.74rem;color:#94a3b8;margin-bottom:8px;">
      Excel: <strong>${escHtml(data.excel_file || '')}</strong> (${escHtml(data.excel_count || 0)} rows) ·
      MineInsu: <strong>${escHtml(data.portal_count || 0)} rows</strong> ·
      Tolerance: ±₹${escHtml(data.tolerance_rs ?? 2)}
      ${data.gmail_audit_updated_at ? ` · Gmail Audit: ${escHtml(data.gmail_audit_updated_at)}` : ''}
    </div>
    <div style="display:flex;flex-wrap:wrap;gap:8px;margin-bottom:10px;">
      ${pill('Matched', s.matched, '#10b981')}
      ${pill('Amount/Field Diff', s.amount_mismatch, '#f59e0b')}
      ${pill('Missing in MineInsu', s.missing_in_portal, '#ef4444')}
      ${pill('Missing in Excel', s.missing_in_excel, '#a855f7')}
      ${pill('Missing Gmail UID', s.missing_uid_in_mail, '#38bdf8')}
    </div>
    ${listTable('Amount / Field Mismatches', '#f59e0b', rep.amount_mismatch, [
      { label: 'UID', get: r => r.unique_id || '-' },
      { label: 'Policy No', get: r => r.policy_no || '-' },
      { label: 'Client', get: r => r.client_name || '-' },
      { label: 'Diffs', get: r => (r.field_diffs || []).join(' | ') },
    ])}
    ${listTable('Missing in MineInsu Portal', '#ef4444', rep.missing_in_portal, [
      { label: 'UID', get: r => r.unique_id || '-' },
      { label: 'Policy No', get: r => r.policy_no || '-' },
      { label: 'Client', get: r => r.client_name || '-' },
      { label: 'Excel Total', get: r => r.excel_total || '' },
    ])}
    ${listTable('Missing in Master Excel', '#a855f7', rep.missing_in_excel, [
      { label: 'UID', get: r => r.unique_id || '-' },
      { label: 'Policy No', get: r => r.policy_no || '-' },
      { label: 'Client', get: r => r.client_name || '-' },
      { label: 'Portal Total', get: r => r.portal_total || '' },
    ])}
    ${listTable('Missing Gmail Unique ID Replies', '#38bdf8', rep.missing_uid_in_mail, [
      { label: 'Date', get: r => r.dateStr || '-' },
      { label: 'Sender', get: r => r.sender || '-' },
      { label: 'Subject', get: r => r.subj || r.subject || '-' },
    ])}
  `;
}

async function runDayEndVerify() {
  const fileInp = document.getElementById('day-end-file-input');
  const dateInp = document.getElementById('day-end-date-filter');
  const body = document.getElementById('day-end-modal-body');
  const btn = document.getElementById('btn-run-day-end');
  const file = fileInp && fileInp.files && fileInp.files[0];
  if (!file) {
    showToast('Please select PutUpRegister.xls first.');
    return;
  }
  const fd = new FormData();
  fd.append('portal_file', file);
  fd.append('date_filter', (dateInp && dateInp.value || '').trim());
  if (btn) { btn.disabled = true; btn.textContent = 'Checking...'; }
  body.innerHTML = 'Running 3-way reconciliation...';
  try {
    const resp = await fetch('/api/day-end-verify', { method: 'POST', body: fd });
    const data = await resp.json();
    if (!resp.ok || !data.ok) throw new Error(data.error || 'Day-End verification failed');
    body.innerHTML = renderDayEndResultHtml(data);
  } catch (e) {
    body.innerHTML = `<div style="color:#f87171;">Error: ${escHtml(e.message)}</div>`;
  } finally {
    if (btn) { btn.disabled = false; btn.textContent = 'Run 3-Way Check'; }
  }
}

document.addEventListener('keydown', (ev) => {
  if (ev.key === 'Escape') {
    const dm = document.getElementById('day-end-modal');
    if (dm && dm.classList.contains('is-active')) closeDayEndModal();
  }
});


// ── BETA v4 PRO: BENCHMARK REPORT MODAL ────────────────
async function openBenchmarkModal() {
  document.getElementById('benchmark-modal').classList.add('is-active');
  await loadBenchmarkSummary();
}

function closeBenchmarkModal() {
  document.getElementById('benchmark-modal').classList.remove('is-active');
}

async function loadBenchmarkSummary() {
  const box = document.getElementById('benchmark-modal-body');
  box.innerHTML = 'Loading benchmark metrics...';
  try {
    const r = await fetch('/api/benchmark/summary');
    const data = await r.json();
    if (!data.ok) throw new Error(data.error || 'Failed loading summary');
    box.innerHTML = renderBenchmarkSummaryHtml(data.summary);
  } catch (e) {
    box.innerHTML = `<div style="color:#f87171;">Error: ${escHtml(e.message)}</div>`;
  }
}

async function replayBenchmarkPdfs() {
  const btn = document.getElementById('btn-bench-replay');
  const box = document.getElementById('benchmark-modal-body');
  btn.disabled = true;
  btn.textContent = '⏳ Replaying...';
  box.innerHTML = 'Running extractor against all cached PDFs in ~/Downloads/insurance_benchmark_v4/ ...';
  try {
    const r = await fetch('/api/benchmark/replay', { method: 'POST' });
    const data = await r.json();
    if (!data.ok) throw new Error(data.error || 'Replay failed');
    box.innerHTML = renderBenchmarkSummaryHtml(data.summary);
    showToast(`Replay finished: ${data.summary.total_passed}/${data.summary.total_tested} 100% PASS`);
  } catch (e) {
    box.innerHTML = `<div style="color:#f87171;">Error: ${escHtml(e.message)}</div>`;
  } finally {
    btn.disabled = false;
    btn.textContent = '🔄 Replay Cached PDFs';
  }
}

async function clearBenchmarkFailures() {
  await fetch('/api/benchmark/clear-failures', { method: 'POST' });
  await loadBenchmarkSummary();
  showToast('Benchmark failure log cleared (cached PDFs kept intact).');
}

function renderBenchmarkSummaryHtml(s) {
  if (!s || !s.total_tested) {
    return `<div style="padding:14px; background:var(--surface2); border-radius:8px; color:var(--text-muted);">
      No cached PDFs tested yet.<br/><br/>
      1. Open <b>mineinsu.com &rarr; Policy Purchase List</b>.<br/>
      2. Open tab <b>5. Top 50</b> in the right-side Extractor Beta v4 helper.<br/>
      3. Select <b>Batch 1: Smart Format Sampler</b> and click <b>▶ Start Benchmark</b>.<br/>
      Downloaded PDFs save safely in <code>~/Downloads/insurance_benchmark_v4/&lt;UniqueID&gt;/</code>.
    </div>`;
  }
  const byInsList = Array.isArray(s.by_insurer)
    ? s.by_insurer
    : Object.entries(s.by_insurer || {}).map(([ins, st]) => ({ insurer: ins, ...st }));
  const byIns = byInsList.map(st =>
    `<tr><td style="padding:4px 8px;">${escHtml(st.insurer)}</td><td style="padding:4px 8px;">${st.passed}/${st.tested}</td><td style="padding:4px 8px; font-weight:700; color:${st.pass_pct >= 99.9 ? '#34d399' : '#fbbf24'};">${st.pass_pct}%</td></tr>`
  ).join('');
  const topF = (s.top_failed_fields || []).map(x => {
    const fname = Array.isArray(x) ? x[0] : x.field;
    const fcnt = Array.isArray(x) ? x[1] : x.count;
    return `<span style="display:inline-block; margin:2px 4px; padding:2px 7px; border-radius:6px; background:rgba(239,68,68,0.16); border:1px solid rgba(239,68,68,0.35); color:#fca5a5; font-size:0.75rem;">${escHtml(fname)}: <b>${fcnt}</b></span>`;
  }).join('') || '<span style="color:#34d399;">Zero failed fields!</span>';
  const fails = (s.recent_failures || []).slice(0, 12).map(f => {
    const diffs = (f.mismatches || []).map(m => `<li><code>${escHtml(m.field)}</code>: Excel=<b>${escHtml(m.excel ?? m.expected ?? '')}</b> vs Extracted=<b>${escHtml(m.extracted ?? m.actual ?? '')}</b></li>`).join('');
    return `<div style="margin-top:6px; padding:7px; border-radius:6px; background:var(--surface2); border:1px solid rgba(239,68,68,0.3);">
      <div><b>UID ${escHtml(f.unique_id)}</b> &bull; ${escHtml(f.ins_com)} &bull; ${escHtml(f.sub_product)} &bull; <span style="color:#f87171;">${(f.mismatches || []).length} diff(s)</span></div>
      <ul style="margin:4px 0 0 18px; padding:0; font-size:0.76rem;">${diffs}</ul>
    </div>`;
  }).join('');

  return `
    <div style="display:flex; gap:12px; flex-wrap:wrap; margin-bottom:10px;">
      <div style="padding:8px 12px; border-radius:8px; background:var(--surface2);"><b>Total Tested:</b> ${s.total_tested}</div>
      <div style="padding:8px 12px; border-radius:8px; background:rgba(16,185,129,0.14); color:#6ee7b7;"><b>100% Pass:</b> ${s.total_passed}</div>
      <div style="padding:8px 12px; border-radius:8px; background:rgba(99,102,241,0.14); color:#c7d2fe;"><b>Overall Pass Rate:</b> ${s.overall_pass_pct}%</div>
    </div>
    <div style="margin-bottom:10px;"><b>Top Failed Fields:</b><div style="margin-top:4px;">${topF}</div></div>
    <div style="margin-bottom:10px;"><b>By Insurer:</b>
      <table style="width:100%; border-collapse:collapse; margin-top:4px; font-size:0.78rem;">
        <thead><tr style="text-align:left; border-bottom:1px solid var(--border);"><th style="padding:4px 8px;">Insurer</th><th style="padding:4px 8px;">Pass/Total</th><th style="padding:4px 8px;">Pass %</th></tr></thead>
        <tbody>${byIns}</tbody>
      </table>
    </div>
    ${fails ? `<div><b>Recent Failure Diffs:</b>${fails}</div>` : '<div style="color:#34d399; font-weight:700;">All tested PDFs matched Excel 100%!</div>'}
  `;
}
