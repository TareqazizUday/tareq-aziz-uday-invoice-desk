/** Thin fetch wrappers for the Invoice Intake FastAPI backend. */

async function apiGetStatus() {
  const res = await fetch('/api/status');
  return res.json();
}

async function apiListInvoices() {
  const res = await fetch('/api/invoices');
  return res.json();
}

async function apiGetInvoice(recordId) {
  const res = await fetch(`/api/invoices/${recordId}`);
  return res;
}

async function apiProcessSamples() {
  return fetch('/api/process-samples', { method: 'POST' });
}

async function apiUploadInvoice(file) {
  const form = new FormData();
  form.append('file', file);
  return fetch('/api/upload', { method: 'POST', body: form });
}

async function apiApproveInvoice(recordId, payload, reviewNote) {
  return fetch(`/api/invoices/${recordId}/approve`, {
    method: 'POST',
    headers: { 'Content-Type': 'application/json' },
    body: JSON.stringify({ payload, review_note: reviewNote }),
  });
}

async function apiRejectInvoice(recordId, reviewNote) {
  return fetch(`/api/invoices/${recordId}/reject`, {
    method: 'POST',
    headers: { 'Content-Type': 'application/json' },
    body: JSON.stringify({ review_note: reviewNote }),
  });
}

async function apiResetAll() {
  return fetch('/api/reset', { method: 'POST' });
}
