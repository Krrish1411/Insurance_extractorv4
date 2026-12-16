function _normPortalStr(s) {
  return String(s || "").toLowerCase().replace(/[^a-z0-9]/g, "");
}

function _inferDefaultPortalType(p) {
  const pm = p.portal_mapping || {};
  if (pm.insurance_type) return pm.insurance_type;
  const f = p.fields || {};
  const prod = String(f.prod || "").trim();
  const sub = String(f.sub_product || "").toLowerCase();
  if (prod === "Motor") {
    if (sub.includes("2w") || sub.includes("tw") || ["SCOOTER", "BIKE", "ELECTRIC"].includes(String(f.tw_type || "").toUpperCase())) return "Motor - TW";
    return "Motor - pvt";
  }
  if (prod === "Commercial") {
    if (/\bmis[c\s\-]*d\b/i.test(sub)) return "Motor - Mis D";
    if (sub.includes("3w")) return "Motor 3 Whlr";
    return "Motor - GCV";
  }
  if (prod === "SME") {
    if (sub.includes("wc")) return "WC";
    if (sub.includes("marine")) return "Marine Cargo";
    if (sub.includes("burgl")) return "Burglary";
    if (sub.includes("fire") || sub.includes("dwell")) return "Fire";
  }
  if (prod === "Health") {
    if (sub.includes("travel")) return "Travel Insurance";
    if (/\bpa\b/.test(sub)) return "PA";
    return "Health Insurance";
  }
  return "";
}

function _inferDefaultPortalProduct(p, insType, insSubType = "") {
  const pm = p.portal_mapping || {};
  if (pm.product_name) return pm.product_name;
  const f = p.fields || {};
  const co = String(f.ins_com || "").toLowerCase();
  const sub = String(f.sub_product || "").toLowerCase();
  const tw = String(f.tw_type || "").toUpperCase();
  if (insType === "WC") return "Workmen Compensation Insurance";
  if (insType === "Health Insurance" && co.includes("tata") && sub.includes("medicare")) {
    return insSubType === "Family Floater" ? "Tata AIG Medicare Family Floater" : "Tata AIG MediCare";
  }
  if (insType === "Motor - pvt") {
    if (sub.includes("tp") || sub.includes("liability")) return "Pvt Car - Liability";
    if (sub.includes("sa od") || sub.includes("od only")) return "Pvt Car - OD Only";
    return "Private Car Package";
  }
  if (insType === "Motor - TW") {
    if (sub.includes("tp") || sub.includes("liability")) return "Two Wheeler Liability";
    if (sub.includes("sa od") || sub.includes("od only")) return "Two Wheeler - Only OD";
    return "Two Wheeler Package";
  }
  if (insType === "Motor - GCV") {
    return (sub.includes("tp") || sub.includes("liability")) ? "GCV - Public - Liability" : "GCV - Public - Package";
  }
  if (insType === "Motor - Mis D") {
    return (sub.includes("tp") || sub.includes("liability")) ? "Misc D - Liability" : "Misc D - Package";
  }
  return "";
}

function _stripCoSuffix(s) {
  return String(s || "").toLowerCase().replace(/\b(general|insurance|company|limited|ltd|co|india|allied)\b/g, "").replace(/[^a-z0-9]/g, "");
}

const _PORTAL_CO_ALIASES = {
  kotakmahindra: "Zurich Kotak General Insurance Company Limited",
  futuregenerali: "Generali Central Insurance Co. Ltd.",
  reliance: "IndusInd General Insurance Company Limited",
};

function _findPortalCompanyBuckets(p, insType) {
  const pbc = PORTAL_MASTERS.products_by_company || {};
  const coRaw = String((p.fields && p.fields.ins_com) || "").trim();
  const coNorm = _normPortalStr(coRaw);
  const coBrand = _stripCoSuffix(coRaw);
  let coKey = Object.keys(pbc).find((k) => _normPortalStr(k) === coNorm);
  if (!coKey && coBrand && _PORTAL_CO_ALIASES[coBrand] && pbc[_PORTAL_CO_ALIASES[coBrand]]) {
    coKey = _PORTAL_CO_ALIASES[coBrand];
  }
  if (!coKey && coBrand) {
    coKey = Object.keys(pbc).find((k) => {
      const kb = _stripCoSuffix(k);
      return kb && (kb === coBrand || (coBrand.length >= 4 && kb.includes(coBrand)) || (kb.length >= 4 && coBrand.includes(kb)));
    });
  }
  const buckets = coKey ? (pbc[coKey] || []) : [];
  const typeNorm = _normPortalStr(insType);
  return buckets.filter((b) => !typeNorm || _normPortalStr(b.insurance_type) === typeNorm);
}

function _getPortalSubTypesForCase(p, insType) {
  const out = [];
  const seen = new Set();
  for (const b of _findPortalCompanyBuckets(p, insType)) {
    const st = String(b.sub_type || "").trim();
    if (st && !seen.has(st)) { seen.add(st); out.push(st); }
  }
  return out;
}

function _inferDefaultPortalSubType(p, insType, subTypes) {
  const pm = p.portal_mapping || {};
  if (pm.insurance_sub_type && (!subTypes.length || subTypes.includes(pm.insurance_sub_type))) {
    return pm.insurance_sub_type;
  }
  if (!subTypes.length) return "";
  const f = p.fields || {};
  const sub = String(f.sub_product || "").toLowerCase();
  const hm = Array.isArray(f.health_members) ? f.health_members : [];
  if (insType === "Travel Insurance") {
    const prefTravel = hm.length > 1 ? "Floater" : "Individual";
    if (subTypes.includes(prefTravel)) return prefTravel;
  }
  if (insType === "Health Insurance") {
    const isFloater = hm.length === 1 ? false : (sub.includes("floater") || sub.includes("family") || hm.length > 1);
    const pref = isFloater ? "Family Floater" : "Family Individual";
    if (subTypes.includes(pref)) return pref;
  }
  if (insType === "Fire") {
    const prefFire = subTypes.find((s) => /^preff?ered$/i.test(s));
    if (prefFire) return prefFire;
  }
  return subTypes[0] || "";
}

function _getPortalProductsForCase(p, insType, insSubType = "") {
  const buckets = _findPortalCompanyBuckets(p, insType);
  const stNorm = _normPortalStr(insSubType);
  const isTravel = _normPortalStr(insType) === "travelinsurance";
  const isBadTravelProd = (name) => /^(commercial package policy|motor dealer package policy|package insurance|shopkeeper policy)$/i.test(String(name || "").trim());
  const out = [];
  const seen = new Set();
  for (const b of buckets) {
    if (stNorm && b.sub_type && _normPortalStr(b.sub_type) !== stNorm) continue;
    for (const pr of (b.products || [])) {
      if (isTravel && isBadTravelProd(pr)) continue;
      if (!seen.has(pr)) { seen.add(pr); out.push(pr); }
    }
  }
  // Fallback for mis-scraped Travel Floater buckets: collect all valid Travel products for this company
  if (isTravel && out.length === 0) {
    for (const b of buckets) {
      for (const pr of (b.products || [])) {
        if (isBadTravelProd(pr)) continue;
        if (!seen.has(pr)) { seen.add(pr); out.push(pr); }
      }
    }
  }
  return out;
}

function computePortalReadiness(p) {
  const f = p.fields || {};
  const insType = _inferDefaultPortalType(p);
  let subTypes = _getPortalSubTypesForCase(p, insType);
  if (insType === "Health Insurance" && subTypes.length === 0) {
    subTypes = ["Family Individual", "Family Floater"];
  }
  const insSubType = _inferDefaultPortalSubType(p, insType, subTypes);
  const prodName = _inferDefaultPortalProduct(p, insType, insSubType);
  const isVehicle = f.prod === "Motor" || f.prod === "Commercial";
  const pMake = (p.portal_mapping && p.portal_mapping.portal_make) || f.portal_make || f.make || "";
  const pModel = (p.portal_mapping && p.portal_mapping.portal_model) || f.portal_model || f.model || "";
  const checks = [
    ["Company", f.ins_com],
    ["TPA/BA", p.tpa_code],
    ["Portal Type", insType],
    ["Portal Product", prodName],
    ["Policy No", f.policy_no],
    ["Start Date", f.start_date],
    ["Expiry Date", f.expiry],
    ["Total Pre", f.total_pre],
  ];
  if (isVehicle) {
    checks.push(["Make", pMake], ["Model", pModel], ["Reg No", f.reg_no], ["Fuel", f.fuel], ["CC/GVW", f.cc], ["MFG Yr", f.mfg_year], ["Engine", f.engine_no], ["Chassis", f.chassis_no]);
  }
  const missing = checks.filter(([, v]) => !String(v || "").trim() || /^(pending|blank|na|n\/a)$/i.test(String(v).trim())).map(([k]) => k);
  const pct = Math.round(((checks.length - missing.length) / checks.length) * 100);
  return { pct, missing, insType, insSubType, subTypes, prodName, pMake, pModel, isVehicle };
}

let _expandedPortalCards = new Set();

function togglePortalSetupBar(fileId) {
  if (_expandedPortalCards.has(fileId)) _expandedPortalCards.delete(fileId);
  else _expandedPortalCards.add(fileId);
  refreshPortalUiForCard(fileId);
}

function renderPortalTopBadgeHtml(p) {
  const r = computePortalReadiness(p);
  if (r.missing.length === 0) {
    return `<span class="badge" style="background:rgba(16,185,129,0.16);color:#34d399;border:1px solid rgba(16,185,129,0.4);cursor:pointer;" title="100% Portal Ready (click to view/edit Portal Setup)" onclick="togglePortalSetupBar('${p.file_id}')">🟢 100% Portal Ready</span>`;
  }
  return `<span class="badge" style="background:rgba(245,158,11,0.16);color:#fbbf24;border:1px solid rgba(245,158,11,0.4);cursor:pointer;" title="Missing: ${escAttr(r.missing.join(', '))}" onclick="togglePortalSetupBar('${p.file_id}')">🟡 Portal ${r.pct}%</span>`;
}

const _portalComboCache = {};

function renderPortalSearchSelect(fileId, which, currVal, options, placeholder, minW = "150px") {
  const key = `pm_${which}`;
  const valStr = String(currVal || "");
  _portalComboCache[`${fileId}::${which}`] = options || [];
  const optsHtml = (options || []).map(opt => {
    const s = String(opt || "");
    const sel = s === valStr ? "is-selected" : "";
    return `<div class="ss-option ${sel}" onclick="selectPortalComboOption('${fileId}', '${which}', '${escAttr(s)}')">${escHtml(s)}</div>`;
  }).join("") || `<div class="ss-empty-msg">No options</div>`;

  return `
    <div class="searchable-select portal-ss-wrap" id="ss-${fileId}-${key}" style="min-width:${minW};">
      <input type="hidden" id="pm-${which}-${fileId}" value="${escAttr(valStr)}" />
      <div class="ss-trigger" id="trigger-${fileId}-${key}" tabindex="0"
           onclick="togglePortalCombo('${fileId}', '${which}', event)">
        <span class="ss-trigger-label ${!valStr ? 'is-placeholder' : ''}" id="label-${fileId}-${key}">${escHtml(valStr || placeholder)}</span>
        <span class="ss-arrow" id="ss-arrow-${fileId}-${key}">▾</span>
      </div>
      <div class="ss-menu" id="ss-menu-${fileId}-${key}" onclick="event.stopPropagation()">
        <div class="ss-search-wrap">
          <span class="ss-search-icon">🔍</span>
          <input type="text" class="ss-search-bar" id="search-${fileId}-${key}"
                 placeholder="Type to search..." autocomplete="off"
                 onclick="event.stopPropagation()"
                 oninput="filterPortalCombo('${fileId}', '${which}', this.value)" />
        </div>
        <div class="ss-options-list" id="ss-opts-${fileId}-${key}">${optsHtml}</div>
      </div>
    </div>`;
}

function filterPortalCombo(fileId, which, query) {
  const key = `pm_${which}`;
  const listEl = document.getElementById(`ss-opts-${fileId}-${key}`);
  if (!listEl) return;
  const all = _portalComboCache[`${fileId}::${which}`] || [];
  const q = String(query || "").trim().toLowerCase();
  const currVal = document.getElementById(`pm-${which}-${fileId}`)?.value || "";
  const matched = q ? all.filter(o => String(o).toLowerCase().includes(q)) : all;
  listEl.innerHTML = matched.map(opt => {
    const s = String(opt || "");
    const sel = s === currVal ? "is-selected" : "";
    return `<div class="ss-option ${sel}" onclick="selectPortalComboOption('${fileId}', '${which}', '${escAttr(s)}')">${escHtml(s)}</div>`;
  }).join("") || `<div class="ss-empty-msg">No matching options</div>`;
}

function togglePortalCombo(fileId, which, event) {
  if (event) event.stopPropagation();
  const key = `pm_${which}`;
  const menu = document.getElementById(`ss-menu-${fileId}-${key}`);
  const trigger = document.getElementById(`trigger-${fileId}-${key}`);
  if (!menu) return;
  const isOpen = menu.style.display === "block";
  if (typeof closeAllSearchableDropdowns === "function") closeAllSearchableDropdowns();
  if (!isOpen) {
    menu.style.display = "block";
    if (trigger) trigger.classList.add("is-open");
    const inp = document.getElementById(`search-${fileId}-${key}`);
    if (inp) { inp.value = ""; filterPortalCombo(fileId, which, ""); setTimeout(() => inp.focus(), 20); }
  }
}

function selectPortalComboOption(fileId, which, val) {
  const inp = document.getElementById(`pm-${which}-${fileId}`);
  if (inp) inp.value = val;
  const menu = document.getElementById(`ss-menu-${fileId}-pm_${which}`);
  if (menu) menu.style.display = "none";
  updateCasePortalMapping(fileId, which);
}

function renderPortalSetupBar(p) {
  const r = computePortalReadiness(p);
  const showBar = r.missing.length > 0 || _expandedPortalCards.has(p.file_id);
  if (!showBar) {
    return `<div id="portal-setup-wrap-${p.file_id}"></div>`;
  }
  const types = PORTAL_MASTERS.insurance_types && PORTAL_MASTERS.insurance_types.length
    ? PORTAL_MASTERS.insurance_types
    : ["Motor - pvt", "Motor - TW", "Motor - GCV", "Motor - Mis D", "Motor 3 Whlr", "Health Insurance", "Travel Insurance", "PA", "WC", "Fire", "Marine Cargo", "Burglary"];
  const prodOpts = _getPortalProductsForCase(p, r.insType, r.insSubType);
  if (r.prodName && !prodOpts.includes(r.prodName)) prodOpts.unshift(r.prodName);
  const makesList = Object.keys(PORTAL_MASTERS.makes || {});
  if (r.pMake && !makesList.includes(r.pMake)) makesList.unshift(r.pMake);
  const modelsList = (PORTAL_MASTERS.makes && PORTAL_MASTERS.makes[r.pMake]) ? [...PORTAL_MASTERS.makes[r.pMake]] : [];
  if (r.pModel && !modelsList.includes(r.pModel)) modelsList.unshift(r.pModel);

  return `
    <div id="portal-setup-wrap-${p.file_id}">
      <div class="mail-fuse-bar" style="margin:6px 0 8px;">
        <div class="mail-fuse-row" style="justify-content:space-between;">
          <span style="font-size:0.74rem; font-weight:700; color:#93c5fd;">🌐 PORTAL SETUP:</span>
          <span style="font-size:0.73rem; color:${r.missing.length === 0 ? '#34d399' : '#fbbf24'}; font-weight:600;">
            ${r.missing.length === 0 ? '100% Ready ✅' : `Missing: ${escHtml(r.missing.join(", "))}`}
          </span>
        </div>
        <div style="display:flex; flex-wrap:wrap; gap:10px; align-items:center; margin-top:4px;">
          <div class="control-group" style="gap:5px;">
            <label style="font-size:0.74rem; color:var(--text-muted); white-space:nowrap;">Type:</label>
            ${renderPortalSearchSelect(p.file_id, 'type', r.insType, types, '-- Select Type --', '155px')}
          </div>
          ${r.subTypes && r.subTypes.length ? `
            <div class="control-group" style="gap:5px;">
              <label style="font-size:0.74rem; color:var(--text-muted); white-space:nowrap;">Sub-Type:</label>
              ${renderPortalSearchSelect(p.file_id, 'subtype', r.insSubType, r.subTypes, '-- Sub-Type --', '145px')}
            </div>
          ` : ''}
          <div class="control-group" style="gap:5px;">
            <label style="font-size:0.74rem; color:var(--text-muted); white-space:nowrap;">Product:</label>
            ${renderPortalSearchSelect(p.file_id, 'prod', r.prodName, prodOpts, '-- Select Portal Product --', '230px')}
          </div>
          ${r.isVehicle ? `
            <div class="control-group" style="gap:5px;">
              <label style="font-size:0.74rem; color:var(--text-muted);">Make:</label>
              ${renderPortalSearchSelect(p.file_id, 'make', r.pMake, makesList, '-- Select Make --', '145px')}
            </div>
            <div class="control-group" style="gap:5px;">
              <label style="font-size:0.74rem; color:var(--text-muted);">Model:</label>
              ${renderPortalSearchSelect(p.file_id, 'model', r.pModel, modelsList, '-- Select Model --', '155px')}
            </div>
          ` : ''}
        </div>
      </div>
    </div>
  `;
}

function refreshPortalUiForCard(fileId) {
  const p = policies.find(x => x.file_id === fileId);
  if (!p) return;
  const badgeWrap = document.getElementById(`portal-badge-wrap-${fileId}`);
  if (badgeWrap) badgeWrap.innerHTML = renderPortalTopBadgeHtml(p);
  const setupWrap = document.getElementById(`portal-setup-wrap-${fileId}`);
  if (setupWrap) setupWrap.outerHTML = renderPortalSetupBar(p);
}

async function updateCasePortalMapping(fileId, changedWhich) {
  const p = policies.find(x => x.file_id === fileId);
  if (!p) return;
  const f = p.fields || {};
  const insurance_type = document.getElementById(`pm-type-${fileId}`)?.value || "";
  const insurance_sub_type = changedWhich === "type" ? "" : (document.getElementById(`pm-subtype-${fileId}`)?.value || "");
  let product_name = changedWhich === "type" ? "" : (document.getElementById(`pm-prod-${fileId}`)?.value || "");
  if (changedWhich === "subtype") {
    const newProdOpts = _getPortalProductsForCase(p, insurance_type, insurance_sub_type);
    if (!product_name || (newProdOpts.length > 0 && !newProdOpts.includes(product_name))) {
      product_name = _inferDefaultPortalProduct(
        { ...p, portal_mapping: { ...(p.portal_mapping || {}), insurance_type, insurance_sub_type, product_name: "" } },
        insurance_type,
        insurance_sub_type
      ) || "";
    }
  }
  const portal_make = document.getElementById(`pm-make-${fileId}`)?.value || "";
  const portal_model = changedWhich === "make" ? "" : (document.getElementById(`pm-model-${fileId}`)?.value || "");

  p.portal_mapping = {
    ...(p.portal_mapping || {}),
    insurance_type,
    insurance_sub_type,
    product_name,
    portal_make,
    portal_model
  };
  if (portal_make) f.portal_make = portal_make;
  if (changedWhich === "make") f.portal_model = "";
  else if (portal_model) f.portal_model = portal_model;

  try {
    await fetch("/api/portal-mapping", {
      method: "POST",
      headers: { "Content-Type": "application/json" },
      body: JSON.stringify({
        session_id: sessionId,
        file_id: fileId,
        ins_com: f.ins_com || "",
        prod: f.prod || "",
        sub_product: f.sub_product || "",
        insurance_type,
        insurance_sub_type,
        product_name,
        portal_make,
        portal_model
      })
    });
  } catch (e) {}
  refreshPortalUiForCard(fileId);
}

