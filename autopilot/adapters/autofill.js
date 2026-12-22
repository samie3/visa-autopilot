// Global Visa Autopilot - assisted autofill panel.
// Injected only on the adapter's official portal domains. Fills fields it can match by label,
// highlights them yellow for review. NEVER clicks buttons, never submits, never touches payment fields.
(() => {
  const CFG = window.__VA_CFG; if (!CFG) return;
  if (!CFG.hosts.some(h => location.hostname === h || location.hostname.endsWith('.' + h))) return;
  if (window.__VA_LOADED) return; window.__VA_LOADED = true;
  const D = CFG.data;
  const RULES = [ // [regex on label text, value key]
    [/passport\s*(no|number|#)|document\s*(no|number)|travel\s*document\s*number/i, 'passport_number'],
    [/(sur|last|family)\s*name/i, 'surname'],
    [/(given|first)\s*name|forename/i, 'given_names'],
    [/middle\s*name/i, 'middle_name'],
    [/(date\s*of\s*birth|birth\s*date|\bdob\b)/i, 'birth_date'],
    [/(place|city)\s*of\s*birth|birth\s*place/i, 'birth_place'],
    [/country\s*of\s*birth|birth\s*country/i, 'birth_country_name'],
    [/nationality|citizenship/i, 'nationality_name'],
    [/(date\s*of\s*)?(issue|issuance)\s*date|date\s*of\s*issue|issued\s*on/i, 'issue_date'],
    [/(expiry|expiration)\s*date|date\s*of\s*expiry|valid\s*until|expires/i, 'expiry_date'],
    [/issuing\s*(country|state|authority)/i, 'issuing_country_name'],
    [/e-?mail/i, 'email'],
    [/phone|mobile|telephone/i, 'phone'],
    [/occupation|profession|job\s*title/i, 'occupation'],
    [/(home|residen\w*|current)\s*address|address/i, 'current_address'],
    [/country\s*of\s*residence|residence\s*country/i, 'residence_country_name'],
    [/(residence|resident)\s*permit\s*(no|number)|iqama|qid|emirates\s*id/i, 'permit_number'],
    [/arrival\s*date|date\s*of\s*arrival|entry\s*date/i, 'arrival_date'],
    [/gender|\bsex\b/i, 'sex_word'],
  ];
  const NEVER = /card|cvv|cvc|expiry\s*month|cardholder|iban|password|otp|captcha|verification\s*code/i;
  function labelOf(el) {
    let t = '';
    if (el.id) { const l = document.querySelector(`label[for="${CSS.escape(el.id)}"]`); if (l) t += ' ' + l.innerText; }
    const pl = el.closest('label'); if (pl) t += ' ' + pl.innerText;
    t += ' ' + (el.getAttribute('aria-label') || '') + ' ' + (el.placeholder || '') + ' ' + (el.name || '') + ' ' + (el.id || '');
    if (t.trim().length < 3) { const p = el.parentElement; if (p) t += ' ' + (p.innerText || '').slice(0, 80); }
    return t.replace(/[_\-\[\]]/g, ' ');
  }
  function fmtDate(iso, el) {
    if (!iso) return '';
    if (el.type === 'date') return iso;
    const [y, m, d] = iso.split('-'); const ph = (el.placeholder || '').toLowerCase();
    if (ph.startsWith('mm')) return `${m}/${d}/${y}`;
    if (ph.startsWith('yyyy')) return `${y}-${m}-${d}`;
    return `${d}/${m}/${y}`;
  }
  function setVal(el, v) {
    const proto = el.tagName === 'TEXTAREA' ? HTMLTextAreaElement.prototype : HTMLInputElement.prototype;
    Object.getOwnPropertyDescriptor(proto, 'value').set.call(el, v);
    el.dispatchEvent(new Event('input', { bubbles: true })); el.dispatchEvent(new Event('change', { bubbles: true }));
    el.dispatchEvent(new Event('blur', { bubbles: true }));
  }
  function pickOption(sel, v) {
    const want = String(v).toLowerCase();
    const o = [...sel.options].find(o => o.text.trim().toLowerCase() === want) ||
              [...sel.options].find(o => o.text.trim().toLowerCase().startsWith(want));
    if (!o) return false;
    sel.value = o.value; sel.dispatchEvent(new Event('change', { bubbles: true })); return true;
  }
  function autofill() {
    const filled = [], skipped = [];
    document.querySelectorAll('input, select, textarea').forEach(el => {
      if (el.offsetParent === null || el.disabled || el.readOnly) return;
      if (['hidden', 'submit', 'button', 'file', 'checkbox', 'radio', 'password'].includes(el.type)) return;
      const lab = labelOf(el);
      if (NEVER.test(lab)) return;
      if ((el.value || '').trim() && el.tagName !== 'SELECT') return; // do not overwrite
      const rule = RULES.find(([re]) => re.test(lab)); if (!rule) return;
      let v = D[rule[1]]; if (!v) { skipped.push(rule[1]); return; }
      let ok = true;
      if (el.tagName === 'SELECT') ok = pickOption(el, v);
      else { if (/date/.test(rule[1])) v = fmtDate(v, el); setVal(el, v); }
      if (ok) { el.style.outline = '3px solid #f5c400'; el.style.background = '#fff8d0'; filled.push(rule[1]); }
    });
    status.textContent = `Filled ${filled.length} field(s). Yellow = check against passport. Nothing was submitted.`;
    return filled;
  }
  window.__VA_autofill = autofill;
  // ---- panel
  const host = document.createElement('div'); host.style.cssText = 'position:fixed;z-index:2147483647;right:8px;bottom:8px;';
  const root = host.attachShadow({ mode: 'closed' });
  root.innerHTML = `<style>
    .p{font:13px system-ui,sans-serif;background:#102a43;color:#fff;border-radius:10px;padding:10px;width:290px;box-shadow:0 4px 18px #0006}
    button{background:#f5c400;border:0;border-radius:6px;padding:6px 10px;font-weight:600;cursor:pointer;margin:2px}
    .r{display:flex;justify-content:space-between;gap:6px;border-bottom:1px solid #ffffff22;padding:2px 0}
    .r span:last-child{font-family:monospace;cursor:copy} .l{max-height:260px;overflow:auto;margin-top:6px;display:none}
    small{color:#bcccdc}</style>
    <div class="p"><b>Visa Autopilot</b> - ${CFG.adapter}<br><small>Official portal only. You do captcha, OTP, login and payment.</small><br>
    <button id="af">Autofill this page</button><button id="tg">Client data</button>
    <div id="st"><small></small></div><div class="l" id="l"></div></div>`;
  const status = root.getElementById('st');
  root.getElementById('af').onclick = autofill;
  const list = root.getElementById('l');
  Object.entries(D).forEach(([k, v]) => { if (!v) return; const r = document.createElement('div'); r.className = 'r';
    r.innerHTML = `<span>${k}</span><span title="click to copy"></span>`; r.lastChild.textContent = v;
    r.lastChild.onclick = () => navigator.clipboard.writeText(String(v)); list.appendChild(r); });
  root.getElementById('tg').onclick = () => { list.style.display = list.style.display === 'block' ? 'none' : 'block'; };
  const add = () => document.body ? document.body.appendChild(host) : setTimeout(add, 200); add();
})();
