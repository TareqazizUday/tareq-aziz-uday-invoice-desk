/** Full-page invoice review workspace. */

let activeRecord = null;
let systemStatus = null;

function badgeForStatus(status) {
  const map = {
    AUTO_REGISTERED: ['green', 'Auto-Registered'],
    APPROVED_AND_REGISTERED: ['green', 'Approved & Registered'],
    NEEDS_REVIEW: ['amber', 'Needs Review'],
    DUPLICATE_BLOCKED: ['red', 'Duplicate Blocked'],
    REJECTED: ['slate', 'Rejected'],
    ERROR: ['red', 'Error'],
  };
  const [cls, label] = map[status] || ['slate', status];
  return `<span class="badge ${cls}">${label}</span>`;
}

function checkBadge(status) {
  const cls = status === 'pass' ? 'green' : status === 'warn' ? 'amber' : 'red';
  return `<span class="badge ${cls}">${status.toUpperCase()}</span>`;
}

function escapeAttr(val) {
  return String(val ?? '').replace(/&/g, '&amp;').replace(/"/g, '&quot;').replace(/</g, '&lt;');
}

function getRecordIdFromUrl() {
  return new URLSearchParams(window.location.search).get('id') || '';
}

function setBanner(type, text) {
  const banner = document.getElementById('reviewBanner');
  if (!text) {
    banner.className = 'banner review-banner';
    banner.textContent = '';
    return;
  }
  banner.className = `banner review-banner ${type}`;
  banner.textContent = text;
}

function parseOptionalInt(raw) {
  const text = String(raw ?? '').trim();
  if (text === '') return null;
  const n = Number.parseInt(text, 10);
  return Number.isFinite(n) ? n : NaN;
}

function parseRequiredInt(raw) {
  const n = Number.parseInt(String(raw ?? '').trim(), 10);
  return Number.isFinite(n) ? n : NaN;
}

function collectEditedPayload() {
  const lines = [];
  document.querySelectorAll('#linesBody tr').forEach((tr) => {
    const getVal = (f) => {
      const el = tr.querySelector(`[data-field="${f}"]`);
      if (!el) throw new Error(`Missing line field: ${f}`);
      return el.value;
    };
    lines.push({
      description: getVal('description').trim(),
      quantity: parseOptionalInt(getVal('quantity')),
      unit: getVal('unit').trim() || '式',
      unit_price: parseOptionalInt(getVal('unit_price')),
      amount: parseRequiredInt(getVal('amount')),
      tax_code: getVal('tax_code'),
    });
  });
  return {
    partner_code: document.getElementById('fPartner').value,
    invoice_number: document.getElementById('fInvNo').value.trim(),
    issue_date: document.getElementById('fIssue').value.trim(),
    due_date: document.getElementById('fDue').value.trim(),
    currency: 'JPY',
    lines,
    subtotal: parseRequiredInt(document.getElementById('fSub').value),
    tax_amount: parseRequiredInt(document.getElementById('fTax').value),
    total_amount: parseRequiredInt(document.getElementById('fTotal').value),
  };
}

/** Validate against accounting API rules in TAKE_HOME.md §4. */
function validatePayload(payload) {
  const dateRe = /^\d{4}-\d{2}-\d{2}$/;
  if (!payload.partner_code) {
    return 'Select a partner from the master. Only listed partners can be registered.';
  }
  if (!payload.invoice_number) return 'Invoice number is required.';
  if (!dateRe.test(payload.issue_date)) return 'Issue date must be YYYY-MM-DD.';
  if (!dateRe.test(payload.due_date)) return 'Due date must be YYYY-MM-DD.';
  if (payload.due_date < payload.issue_date) {
    return 'Due date cannot be before issue date.';
  }
  if (!payload.lines.length) return 'At least one line item is required.';
  for (let i = 0; i < payload.lines.length; i += 1) {
    const line = payload.lines[i];
    if (!line.description) return `Line ${i + 1}: description is required.`;
    if (!line.unit) return `Line ${i + 1}: unit is required.`;
    if (!Number.isFinite(line.amount)) return `Line ${i + 1}: amount must be an integer.`;
    if (line.quantity !== null && !Number.isFinite(line.quantity)) {
      return `Line ${i + 1}: quantity must be an integer or blank.`;
    }
    if (line.unit_price !== null && !Number.isFinite(line.unit_price)) {
      return `Line ${i + 1}: unit price must be an integer or blank.`;
    }
    if (line.tax_code !== 'T10' && line.tax_code !== 'T08') {
      return `Line ${i + 1}: tax code must be T10 or T08.`;
    }
  }
  if (![payload.subtotal, payload.tax_amount, payload.total_amount].every(Number.isFinite)) {
    return 'Subtotal, tax, and total must be integers (JPY, no decimals).';
  }
  return '';
}

function isTerminalRegistered(status) {
  return status === 'AUTO_REGISTERED' || status === 'APPROVED_AND_REGISTERED';
}

function canReviewAct(status) {
  return (
    status === 'NEEDS_REVIEW' ||
    status === 'ERROR' ||
    status === 'DUPLICATE_BLOCKED' ||
    status === 'REJECTED'
  );
}

function updateActionBar(rec) {
  const actions = document.getElementById('reviewActions');
  if (isTerminalRegistered(rec.status)) {
    actions.innerHTML = `
      <div class="review-action-note">
        Already registered in accounting${rec.accounting_id ? ` · ${escapeAttr(rec.accounting_id)}` : ''}.
        No further approve/reject action.
      </div>`;
    return;
  }
  if (rec.status === 'REJECTED') {
    actions.innerHTML = `
      <button id="btnReject" class="danger" type="button" disabled>Rejected</button>
      <button id="btnApprove" class="primary" type="button">Approve &amp; Register</button>`;
  } else {
    actions.innerHTML = `
      <button id="btnReject" class="danger" type="button">Reject / Hold</button>
      <button id="btnApprove" class="primary" type="button">Approve &amp; Register</button>`;
  }
  document.getElementById('btnApprove').addEventListener('click', submitApprove);
  const rejectBtn = document.getElementById('btnReject');
  if (!rejectBtn.disabled) {
    rejectBtn.addEventListener('click', submitReject);
  }
  if (!canReviewAct(rec.status) && rec.status !== 'REJECTED') {
    document.getElementById('btnApprove').disabled = true;
    rejectBtn.disabled = true;
  }
}

function renderReview(rec) {
  activeRecord = rec;
  document.getElementById('reviewTitle').textContent = rec.filename || 'Invoice';
  document.getElementById('reviewBadge').innerHTML = badgeForStatus(rec.status);
  document.getElementById('reviewSub').textContent =
    `${rec.file_type || 'file'} · ${rec.page_count || 1} page(s) · scan left, details right, checks below`;

  const preview = document.getElementById('previewPane');
  const imgs = (rec.preview_urls || [])
    .map((url, i) => `<img src="${url}" alt="Invoice page ${i + 1}" loading="lazy" />`)
    .join('');
  preview.innerHTML = imgs
    ? `<p class="preview-label">Original document</p>${imgs}`
    : '<p class="preview-empty">No preview available</p>';

  const ext = rec.extracted || {};
  const ver = rec.verification || {};
  const payload = ver.normalized_payload || {
    partner_code: (ver.partner_match && ver.partner_match.partner_code) || '',
    invoice_number: ext.invoice_number || '',
    issue_date: ext.issue_date_iso || '',
    due_date: ext.due_date_iso || '',
    currency: 'JPY',
    lines: (ext.lines || []).map((l) => ({
      description: l.description,
      quantity: l.quantity,
      unit: l.unit || '式',
      unit_price: l.unit_price,
      amount: l.amount,
      tax_code: l.tax_rate_percent === 8 ? 'T08' : 'T10',
    })),
    subtotal: ext.subtotal || 0,
    tax_amount: ext.tax_amount || 0,
    total_amount: ext.total_amount || 0,
  };

  const partners = (systemStatus && systemStatus.partners) || [];
  const partnerOptions = [
    `<option value="">-- Unregistered / Select Partner --</option>`,
    ...partners.map(
      (p) =>
        `<option value="${p.partner_code}" ${payload.partner_code === p.partner_code ? 'selected' : ''}>${p.partner_code} — ${p.name}</option>`
    ),
  ].join('');

  // Only show attention when human action is still required (TAKE_HOME human-review path).
  // Already registered / rejected invoices keep checks below; do not re-alarm the reviewer.
  const attentionReasons = (ver.routing_reasons || []).filter(Boolean);
  const needsAttention =
    attentionReasons.length > 0 &&
    (rec.status === 'NEEDS_REVIEW' ||
      rec.status === 'ERROR' ||
      rec.status === 'DUPLICATE_BLOCKED');
  const riskBanner = needsAttention
    ? `<div class="risk-box">
         <strong>Attention required</strong>
         <ul>${attentionReasons.map((x) => `<li>${escapeAttr(x)}</li>`).join('')}</ul>
         ${
           ext.handwritten_notes && ext.handwritten_notes.length
             ? `<div style="margin-top:6px;"><strong>Handwritten notes:</strong> ${escapeAttr(ext.handwritten_notes.join(' | '))}</div>`
             : ''
         }
       </div>`
    : '';

  const apiErrBox = rec.api_error
    ? `<div class="risk-box err">
         <strong>Accounting error (${rec.api_error.code || 'ERROR'}):</strong> ${rec.api_error.message || ''}
       </div>`
    : '';

  const checksHtml = (ver.checks || [])
    .map(
      (c) => `
    <div class="check-row">
      ${checkBadge(c.status)}
      <div class="check-copy">
        <strong>${escapeAttr(String(c.name || '').replaceAll('_', ' '))}</strong>
        <span>${escapeAttr(c.message || '')}</span>
      </div>
    </div>`
    )
    .join('');

  const linesHtml = (payload.lines || [])
    .map(
      (l, idx) => `
    <tr>
      <td><input data-line="${idx}" data-field="description" value="${escapeAttr(l.description)}" /></td>
      <td style="width:64px"><input data-line="${idx}" data-field="quantity" type="number" value="${l.quantity ?? ''}" /></td>
      <td style="width:56px"><input data-line="${idx}" data-field="unit" value="${escapeAttr(l.unit)}" /></td>
      <td style="width:88px"><input data-line="${idx}" data-field="unit_price" type="number" value="${l.unit_price ?? ''}" /></td>
      <td style="width:96px"><input data-line="${idx}" data-field="amount" type="number" value="${l.amount}" /></td>
      <td style="width:72px">
        <select data-line="${idx}" data-field="tax_code">
          <option value="T10" ${l.tax_code === 'T10' ? 'selected' : ''}>T10</option>
          <option value="T08" ${l.tax_code === 'T08' ? 'selected' : ''}>T08</option>
        </select>
      </td>
    </tr>`
    )
    .join('');

  document.getElementById('editPane').innerHTML = `
    ${riskBanner}
    ${apiErrBox}
    <div class="detail-block">
      <div class="section-title">Editable posting details</div>
      <div class="form-grid">
        <div class="field">
          <label>Partner <span class="hint">· ${escapeAttr(ext.supplier_name || 'unknown supplier')}</span></label>
          <select id="fPartner">${partnerOptions}</select>
        </div>
        <div class="field">
          <label>Invoice number</label>
          <input id="fInvNo" value="${escapeAttr(payload.invoice_number)}" />
        </div>
        <div class="field">
          <label>Issue date <span class="hint">· ${escapeAttr(ext.raw_issue_date || '—')}</span></label>
          <input id="fIssue" value="${escapeAttr(payload.issue_date)}" />
        </div>
        <div class="field">
          <label>Due date <span class="hint">· ${escapeAttr(ext.raw_due_date || '—')}</span></label>
          <input id="fDue" value="${escapeAttr(payload.due_date)}" />
        </div>
        <div class="field">
          <label>Subtotal (JPY)</label>
          <input id="fSub" type="number" value="${payload.subtotal}" />
        </div>
        <div class="field">
          <label>Tax amount (JPY)</label>
          <input id="fTax" type="number" value="${payload.tax_amount}" />
        </div>
        <div class="field">
          <label>Total amount (JPY)</label>
          <input id="fTotal" type="number" value="${payload.total_amount}" />
        </div>
        <div class="field">
          <label>Reviewer note</label>
          <input id="fNote" value="${escapeAttr(rec.review_note || '')}" placeholder="e.g. Verified bank account via phone" />
        </div>
      </div>
    </div>
    <div class="detail-block">
      <div class="section-title">Line items (${(payload.lines || []).length})</div>
      <div class="lines-wrap">
        <table class="lines-table">
          <thead>
            <tr><th>Description</th><th>Qty</th><th>Unit</th><th>Unit price</th><th>Amount</th><th>Tax</th></tr>
          </thead>
          <tbody id="linesBody">${linesHtml}</tbody>
        </table>
      </div>
    </div>
  `;

  document.getElementById('checksPane').innerHTML = `
    <div class="detail-block">
      <div class="section-title">Verification checks</div>
      <div class="checks-list">${checksHtml || '<div style="font-size:0.85rem;color:var(--muted)">No checks recorded</div>'}</div>
    </div>
  `;

  document.getElementById('footerInfo').textContent = rec.status
    ? `Status: ${String(rec.status).replaceAll('_', ' ')}`
    : '';

  updateActionBar(rec);

  if (isTerminalRegistered(rec.status)) {
    setBanner(
      'ok',
      'This invoice is already posted to the accounting API. Open a Needs Review item to approve or reject.'
    );
  } else if (rec.status === 'DUPLICATE_BLOCKED') {
    setBanner(
      'err',
      'Duplicate blocked — change the invoice number or partner, then Approve & Register, or Reject / Hold.'
    );
  } else if (rec.status === 'NEEDS_REVIEW' || rec.status === 'ERROR') {
    setBanner(
      'warn',
      'Correct the posting details if needed, then Approve & Register to POST /invoices, or Reject / Hold.'
    );
  } else if (rec.status === 'REJECTED') {
    setBanner('warn', 'Previously rejected. You can correct details and Approve & Register.');
  } else {
    setBanner('', '');
  }
}

async function submitApprove() {
  if (!activeRecord) return;
  if (isTerminalRegistered(activeRecord.status)) {
    setBanner('ok', 'Already registered — no action needed.');
    return;
  }

  let payload;
  try {
    payload = collectEditedPayload();
  } catch (err) {
    setBanner('err', err.message || 'Could not read the review form.');
    return;
  }

  const validationError = validatePayload(payload);
  if (validationError) {
    setBanner('err', validationError);
    return;
  }

  const btn = document.getElementById('btnApprove');
  const rejectBtn = document.getElementById('btnReject');
  if (btn) btn.disabled = true;
  if (rejectBtn) rejectBtn.disabled = true;

  try {
    const res = await apiApproveInvoice(
      activeRecord.id,
      payload,
      document.getElementById('fNote')?.value.trim() || ''
    );
    const data = await res.json().catch(() => ({}));

    if (!res.ok) {
      const detail =
        (typeof data.detail === 'string' && data.detail) ||
        (Array.isArray(data.detail) && data.detail[0]?.msg) ||
        data.error?.message ||
        `Approve failed (${res.status}).`;
      setBanner('err', detail);
      updateActionBar(activeRecord);
      return;
    }

    if (data.record?.api_error) {
      renderReview(data.record);
      setBanner(
        'err',
        `${data.record.api_error.code || 'ERROR'}: ${data.record.api_error.message || 'Accounting registration failed.'}`
      );
      return;
    }

    window.location.href = '/app';
  } catch (err) {
    setBanner('err', 'Network error while registering. Is the accounting API running on :8080?');
    updateActionBar(activeRecord);
  }
}

async function submitReject() {
  if (!activeRecord) return;
  if (isTerminalRegistered(activeRecord.status)) {
    setBanner('ok', 'Already registered — reject is not available.');
    return;
  }

  const btn = document.getElementById('btnReject');
  const approveBtn = document.getElementById('btnApprove');
  if (btn) btn.disabled = true;
  if (approveBtn) approveBtn.disabled = true;

  try {
    const res = await apiRejectInvoice(
      activeRecord.id,
      document.getElementById('fNote')?.value.trim() || ''
    );
    const data = await res.json().catch(() => ({}));
    if (!res.ok) {
      const detail =
        (typeof data.detail === 'string' && data.detail) ||
        `Reject failed (${res.status}).`;
      setBanner('err', detail);
      updateActionBar(activeRecord);
      return;
    }
    window.location.href = '/app';
  } catch (err) {
    setBanner('err', 'Network error while rejecting this invoice.');
    updateActionBar(activeRecord);
  }
}

const ANALYSIS_STAGES = [
  { at: 0, label: 'Uploading document', title: 'Uploading invoice' },
  { at: 12, label: 'Reading pages', title: 'Reading document' },
  { at: 28, label: 'Extracting fields', title: 'AI field extraction' },
  { at: 58, label: 'Verifying amounts & partner', title: 'Running verification' },
  { at: 78, label: 'Routing / registering', title: 'Accounting registration' },
  { at: 92, label: 'Finalizing result', title: 'Almost done' },
];

const ANALYSIS_RING_CIRCUMFERENCE = 2 * Math.PI * 52;
let analysisTimer = null;
let analysisPct = 0;

function setReviewUploadBusy(busy) {
  const label = document.getElementById('reviewUploadLabel');
  if (label) label.classList.toggle('is-busy', busy);
  const approve = document.getElementById('btnApprove');
  const reject = document.getElementById('btnReject');
  if (busy) {
    if (approve) approve.disabled = true;
    if (reject) reject.disabled = true;
  } else if (activeRecord) {
    updateActionBar(activeRecord);
  }
}

function setAnalysisProgress(pct) {
  analysisPct = Math.max(0, Math.min(100, Math.round(pct)));
  const stage = [...ANALYSIS_STAGES].reverse().find((s) => analysisPct >= s.at) || ANALYSIS_STAGES[0];
  const offset = ANALYSIS_RING_CIRCUMFERENCE * (1 - analysisPct / 100);
  document.getElementById('analysisPct').textContent = `${analysisPct}%`;
  document.getElementById('analysisRingFill').style.strokeDashoffset = String(offset);
  document.getElementById('analysisStage').textContent = stage.label;
  document.getElementById('analysisTitle').textContent = stage.title;
}

function openAnalysisOverlay(filename) {
  const overlay = document.getElementById('analysisOverlay');
  document.getElementById('analysisKicker').textContent = 'Invoice analysis';
  document.getElementById('analysisFile').textContent = filename;
  document.getElementById('analysisMeter').hidden = false;
  document.getElementById('analysisResult').hidden = true;
  document.getElementById('analysisResult').innerHTML = '';
  document.getElementById('analysisActions').hidden = true;
  const ring = document.getElementById('analysisRingFill');
  ring.style.strokeDasharray = String(ANALYSIS_RING_CIRCUMFERENCE);
  ring.style.strokeDashoffset = String(ANALYSIS_RING_CIRCUMFERENCE);
  setAnalysisProgress(0);
  overlay.hidden = false;
}

function startAnalysisTicker() {
  if (analysisTimer) clearInterval(analysisTimer);
  analysisTimer = setInterval(() => {
    if (analysisPct >= 92) return;
    const step = analysisPct < 28 ? 3 : analysisPct < 58 ? 2 : 1;
    setAnalysisProgress(analysisPct + step);
  }, 450);
}

function stopAnalysisTicker() {
  if (analysisTimer) {
    clearInterval(analysisTimer);
    analysisTimer = null;
  }
}

function closeAnalysisOverlay() {
  stopAnalysisTicker();
  document.getElementById('analysisOverlay').hidden = true;
}

function showAnalysisResult(rec) {
  stopAnalysisTicker();
  setAnalysisProgress(100);
  document.getElementById('analysisTitle').textContent = 'Analysis complete';
  document.getElementById('analysisStage').textContent = 'Opening review…';
  setTimeout(() => {
    window.location.href = `/app/review?id=${encodeURIComponent(rec.id)}`;
  }, 650);
}

function showAnalysisError(message) {
  stopAnalysisTicker();
  setAnalysisProgress(analysisPct);
  document.getElementById('analysisTitle').textContent = 'Analysis failed';
  document.getElementById('analysisStage').textContent = 'Stopped';
  const result = document.getElementById('analysisResult');
  result.hidden = false;
  result.innerHTML = `<p class="analysis-result-msg" style="color:var(--red-fg)">${message}</p>`;
  document.getElementById('analysisActions').hidden = false;
  document.getElementById('analysisCloseBtn').onclick = () => closeAnalysisOverlay();
}

async function uploadFromReview(event) {
  const file = event.target.files[0];
  if (!file) return;

  setReviewUploadBusy(true);
  openAnalysisOverlay(file.name);
  startAnalysisTicker();

  try {
    const res = await apiUploadInvoice(file);
    const data = await res.json().catch(() => ({}));
    if (!res.ok) {
      showAnalysisError(typeof data.detail === 'string' ? data.detail : 'Upload failed');
      return;
    }
    if (!data.record) {
      showAnalysisError('Upload succeeded but no analysis result was returned.');
      return;
    }
    showAnalysisResult(data.record);
  } catch (err) {
    showAnalysisError('Network error while analyzing this invoice. Check that the server is running.');
  } finally {
    setReviewUploadBusy(false);
    event.target.value = '';
  }
}

async function boot() {
  const id = getRecordIdFromUrl();
  if (!id) {
    setBanner('err', 'Missing invoice id. Return to the intake queue and open a row again.');
    document.getElementById('reviewSub').textContent = 'No invoice selected';
    return;
  }

  try {
    systemStatus = await apiGetStatus();
    const res = await apiGetInvoice(id);
    if (!res.ok) {
      const err = await res.json().catch(() => ({}));
      setBanner('err', err.detail || 'Invoice not found.');
      document.getElementById('reviewSub').textContent = 'Invoice unavailable';
      return;
    }
    const data = await res.json();
    renderReview(data.record);
  } catch (err) {
    setBanner('err', 'Could not load this invoice. Check that the server is running.');
  }
}

document.getElementById('reviewUploadInput').addEventListener('change', uploadFromReview);

boot();
