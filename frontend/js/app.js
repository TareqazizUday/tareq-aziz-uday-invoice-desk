/** Intake queue dashboard. */

let allRecords = [];
let systemStatus = null;
let currentFilter = 'ALL';

function badgeForStatus(status) {
  const map = {
    AUTO_REGISTERED: ['green', 'Auto-Registered'],
    APPROVED_AND_REGISTERED: ['green', 'Approved & Registered'],
    NEEDS_REVIEW: ['amber', 'Needs Review'],
    DUPLICATE_BLOCKED: ['red', 'Duplicate Blocked'],
    REJECTED: ['slate', 'Rejected'],
    ERROR: ['red', 'Error']
  };
  const [cls, label] = map[status] || ['slate', status];
  return `<span class="badge ${cls}">${label}</span>`;
}

async function refresh() {
  const [stRes, invData] = await Promise.all([
    apiGetStatus(),
    apiListInvoices(),
  ]);
  systemStatus = stRes;
  allRecords = invData.records || [];

  const banner = document.getElementById('configBanner');
  if (!systemStatus.accounting_api_ok) {
    banner.className = 'banner err';
    banner.textContent = 'Accounting system is unreachable. Intake cannot register invoices until it is online.';
  } else if (!systemStatus.openai_configured) {
    banner.className = 'banner warn';
    banner.textContent = 'Invoice extraction is not configured yet. Ask an admin to finish setup before processing.';
  } else {
    banner.className = 'banner';
    banner.textContent = '';
  }

  document.getElementById('systemMeta').textContent = systemStatus.accounting_api_ok
    ? 'Accounting system online · ready to process invoices'
    : 'Accounting system offline';

  const autoCount =
    (systemStatus.counts.AUTO_REGISTERED || 0) + (systemStatus.counts.APPROVED_AND_REGISTERED || 0);
  const reviewCount = systemStatus.counts.NEEDS_REVIEW || 0;
  const dupCount = systemStatus.counts.DUPLICATE_BLOCKED || 0;
  const rejectedCount = systemStatus.counts.REJECTED || 0;
  const errorCount = systemStatus.counts.ERROR || 0;
  const processed = Number(systemStatus.total_processed || 0);

  document.getElementById('kpiTotal').textContent = processed;
  document.getElementById('kpiRegistered').textContent =
    `${systemStatus.registered_in_accounting} registered in accounting`;
  document.getElementById('kpiAuto').textContent = autoCount;
  document.getElementById('kpiReview').textContent = reviewCount;
  document.getElementById('kpiDup').textContent = dupCount;
  const rejectedEl = document.getElementById('kpiRejected');
  if (rejectedEl) rejectedEl.textContent = rejectedCount;

  const totalCost = Number(systemStatus.total_estimated_cost_usd || 0);
  const avgMs = Number(systemStatus.avg_latency_ms || 0);
  const costEl = document.getElementById('kpiCost');
  const latencyEl = document.getElementById('kpiLatency');
  const eachEl = document.getElementById('kpiCostEach');
  if (costEl) {
    costEl.textContent = `$${totalCost.toFixed(totalCost >= 1 ? 2 : 4)}`;
  }
  if (latencyEl) {
    latencyEl.textContent = avgMs > 0
      ? (avgMs >= 1000 ? `${(avgMs / 1000).toFixed(1)}s` : `${avgMs} ms`)
      : '—';
  }
  if (eachEl) {
    eachEl.textContent = processed > 0
      ? `$${(totalCost / processed).toFixed(4)}`
      : '—';
  }

  const autoRate = processed > 0 ? Math.round((autoCount / processed) * 100) : 0;
  const rateEl = document.getElementById('kpiAutoRate');
  const rateFill = document.getElementById('kpiAutoRateFill');
  if (rateEl) rateEl.textContent = `${autoRate}%`;
  if (rateFill) {
    requestAnimationFrame(() => {
      rateFill.style.width = `${autoRate}%`;
    });
  }

  renderAnalytics({
    auto: autoCount,
    review: reviewCount,
    dup: dupCount,
    rejected: rejectedCount,
    error: errorCount,
    total: processed,
  });
  renderTable();
}

const STATUS_SERIES = [
  { key: 'auto', label: 'Auto-Registered', color: '#0b6e71' },
  { key: 'review', label: 'Needs Review', color: '#8a7355' },
  { key: 'dup', label: 'Duplicates', color: '#6b4f4f' },
  { key: 'rejected', label: 'Rejected', color: '#5c6670' },
];

function renderAnalytics(counts) {
  const series = STATUS_SERIES.map(s => ({ ...s, value: counts[s.key] || 0 }));
  const active = series.filter(s => s.value > 0);

  const mixMeta = document.getElementById('statusMixMeta');
  const volMeta = document.getElementById('statusVolMeta');
  if (mixMeta) mixMeta.textContent = counts.total ? `${counts.total} total` : 'Awaiting data';
  if (volMeta) volMeta.textContent = counts.total ? `${active.length} statuses` : 'Awaiting data';

  renderStatusDonut(series, counts.total);
  renderStatusBars(series, counts.total);
}

function renderStatusDonut(series, total) {
  const mount = document.getElementById('statusDonut');
  const legend = document.getElementById('statusLegend');
  if (!mount || !legend) return;

  mount.hidden = false;
  legend.hidden = false;
  mount.classList.toggle('is-empty', !total);

  const size = 132;
  const cx = 66;
  const cy = 66;
  const r = 46;
  const stroke = 12;
  const c = 2 * Math.PI * r;
  let offset = 0;

  const arcs = total
    ? series.filter(s => s.value > 0).map(s => {
        const frac = s.value / total;
        const len = frac * c;
        const arc = {
          ...s,
          dash: `${len} ${c - len}`,
          offset: -offset,
          pct: Math.round(frac * 100),
        };
        offset += len;
        return arc;
      })
    : [];

  const centerValue = total || '0';
  const centerLabel = total ? 'invoices' : 'ready';

  mount.innerHTML = `
    <svg viewBox="0 0 ${size} ${size}" role="img" aria-label="Status distribution">
      <circle cx="${cx}" cy="${cy}" r="${r}" fill="none" stroke="#e8ecef" stroke-width="${stroke}" />
      ${arcs.map(a => `
        <circle
          cx="${cx}" cy="${cy}" r="${r}"
          fill="none"
          stroke="${a.color}"
          stroke-width="${stroke}"
          stroke-dasharray="${a.dash}"
          stroke-dashoffset="${a.offset}"
          stroke-linecap="butt"
          transform="rotate(-90 ${cx} ${cy})"
        />
      `).join('')}
      <text x="${cx}" y="${cy - 4}" text-anchor="middle"
        font-family="Outfit, sans-serif" font-size="22" font-weight="600" fill="#0e1116">${centerValue}</text>
      <text x="${cx}" y="${cy + 14}" text-anchor="middle"
        font-family="Outfit, sans-serif" font-size="10" font-weight="500" fill="#8b949e">${centerLabel}</text>
    </svg>
  `;

  const legendRows = total ? arcs : series;
  legend.innerHTML = legendRows.map(a => {
    const zero = !total || !a.value;
    const value = total
      ? `${a.value} · ${a.pct}%`
      : '0 · —';
    const color = total ? a.color : '#c5ccd4';
    return `
      <li class="${zero ? 'is-zero' : ''}">
        <span class="legend-swatch" style="background:${color}"></span>
        <span class="legend-label">${a.label}</span>
        <span class="legend-value">${value}</span>
      </li>
    `;
  }).join('');
}

function renderStatusBars(series, total) {
  const mount = document.getElementById('statusBars');
  if (!mount) return;

  const rows = total ? series.filter(s => s.value > 0) : series;
  const max = Math.max(...rows.map(s => s.value), 1);

  mount.innerHTML = rows.map(s => {
    const pct = total ? Math.round((s.value / max) * 100) : 0;
    return `
      <div class="bar-row ${total ? '' : 'is-zero'}">
        <span class="bar-label">${s.label}</span>
        <div class="bar-track">
          <div class="bar-fill" data-w="${pct}" style="background:${total ? s.color : '#c5ccd4'};width:0%"></div>
        </div>
        <span class="bar-count">${s.value}</span>
      </div>
    `;
  }).join('');

  requestAnimationFrame(() => {
    mount.querySelectorAll('.bar-fill').forEach(el => {
      el.style.width = `${el.dataset.w}%`;
    });
  });
}

function setFilter(filter, btn) {
  currentFilter = filter;
  document.querySelectorAll('.filter-btn').forEach(b => b.classList.remove('active'));
  btn.classList.add('active');
  renderTable();
}

function renderTable() {
  const wrap = document.getElementById('tableWrap');
  const countEl = document.getElementById('queueCount');
  const filtered = allRecords.filter(r => {
    if (currentFilter === 'ALL') return true;
    if (currentFilter === 'AUTO_REGISTERED') {
      return r.status === 'AUTO_REGISTERED' || r.status === 'APPROVED_AND_REGISTERED';
    }
    return r.status === currentFilter;
  });

  if (countEl) {
    const n = filtered.length;
    countEl.textContent = currentFilter === 'ALL'
      ? `${n} invoice${n === 1 ? '' : 's'}`
      : `${n} shown`;
  }

  if (!filtered.length) {
    wrap.innerHTML = `<div class="empty-state">No invoices processed yet. Click <strong>Process 12 Sample Invoices</strong> above to run the pipeline.</div>`;
    return;
  }

  const rows = filtered.map(r => {
    const ext = r.extracted || {};
    const ver = r.verification || {};
    const pm = ver.partner_match || {};
    const partnerLabel = pm.matched
      ? `${pm.partner_code} (${pm.partner_name})`
      : `<span style="color:var(--red-fg)">${ext.supplier_name || 'Unknown'} (Unmatched)</span>`;
    const total = ext.total_amount != null ? `¥${Number(ext.total_amount).toLocaleString()}` : '-';
    const reason = r.accounting_id
      ? `Registered: ${r.accounting_id}`
      : (ver.routing_reasons && ver.routing_reasons.length
          ? ver.routing_reasons.join(' · ')
          : (r.api_error ? r.api_error.message : ''));
    return `
      <tr onclick="openReview('${r.id}')">
        <td class="file-cell"><strong>${r.filename}</strong><br><span class="file-meta">${r.file_type} · ${r.page_count}p</span></td>
        <td>${badgeForStatus(r.status)}</td>
        <td>${partnerLabel}</td>
        <td>${ext.invoice_number || '-'}</td>
        <td class="num"><strong>${total}</strong></td>
        <td style="max-width:340px;font-size:0.8rem;color:var(--muted)">${reason}</td>
      </tr>
    `;
  }).join('');

  wrap.innerHTML = `
    <table>
      <thead>
        <tr>
          <th>File</th>
          <th>Status</th>
          <th>Supplier</th>
          <th>Invoice #</th>
          <th class="num">Total</th>
          <th>Outcome / Flags</th>
        </tr>
      </thead>
      <tbody>${rows}</tbody>
    </table>
  `;
}

function openReview(id) {
  window.location.href = `/app/review?id=${encodeURIComponent(id)}`;
}

function formatApiDetail(detail, fallback) {
  if (typeof detail === 'string' && detail.trim()) return detail;
  if (Array.isArray(detail)) {
    return detail.map((item) => {
      if (typeof item === 'string') return item;
      if (item && typeof item.msg === 'string') return item.msg;
      return JSON.stringify(item);
    }).filter(Boolean).join(' · ') || fallback;
  }
  if (detail && typeof detail === 'object') {
    if (typeof detail.message === 'string') return detail.message;
    try { return JSON.stringify(detail); } catch (_) { /* ignore */ }
  }
  return fallback;
}

async function processSamples() {
  setUploadBusy(true);
  openAnalysisOverlay('12 sample invoices', {
    kicker: 'Batch processing',
    stages: BATCH_STAGES,
  });
  startAnalysisTicker({ mode: 'batch' });

  try {
    const res = await apiProcessSamples();
    const data = await res.json().catch(() => ({}));
    if (!res.ok) {
      showAnalysisError(formatApiDetail(data.detail, 'Batch processing failed'));
      return;
    }
    await showBatchResult(data);
  } catch (err) {
    showAnalysisError('Network error while processing samples. Check that the server is running.');
  } finally {
    setUploadBusy(false);
  }
}

const UPLOAD_STAGES = [
  { at: 0, label: 'Uploading document', title: 'Uploading invoice' },
  { at: 12, label: 'Reading pages', title: 'Reading document' },
  { at: 28, label: 'Extracting fields', title: 'AI field extraction' },
  { at: 58, label: 'Verifying amounts & partner', title: 'Running verification' },
  { at: 78, label: 'Routing / registering', title: 'Accounting registration' },
  { at: 92, label: 'Finalizing result', title: 'Almost done' },
];

const BATCH_STAGES = [
  { at: 0, label: 'Loading sample set', title: 'Starting batch' },
  { at: 10, label: 'Extracting invoice fields', title: 'Processing samples' },
  { at: 35, label: 'Verifying partners & totals', title: 'Running checks' },
  { at: 58, label: 'Routing & registering', title: 'Accounting updates' },
  { at: 78, label: 'Handling exceptions', title: 'Almost there' },
  { at: 92, label: 'Building queue summary', title: 'Finalizing batch' },
];

const ANALYSIS_RING_CIRCUMFERENCE = 2 * Math.PI * 52; // r=52 in SVG

let analysisTimer = null;
let analysisPct = 0;
let analysisStages = UPLOAD_STAGES;

function setUploadBusy(busy) {
  const btn = document.getElementById('btnProcess');
  const label = document.querySelector('.file-label');
  const resetBtn = document.querySelector('.toolbar-actions .danger');
  if (btn) btn.disabled = busy;
  if (label) label.classList.toggle('is-busy', busy);
  if (resetBtn) resetBtn.disabled = busy;
}

function setAnalysisProgress(pct) {
  analysisPct = Math.max(0, Math.min(100, Math.round(pct)));
  const stage = [...analysisStages].reverse().find((s) => analysisPct >= s.at) || analysisStages[0];
  const offset = ANALYSIS_RING_CIRCUMFERENCE * (1 - analysisPct / 100);
  document.getElementById('analysisPct').textContent = `${analysisPct}%`;
  document.getElementById('analysisRingFill').style.strokeDashoffset = String(offset);
  document.getElementById('analysisStage').textContent = stage.label;
  document.getElementById('analysisTitle').textContent = stage.title;
}

function openAnalysisOverlay(filename, opts = {}) {
  analysisStages = opts.stages || UPLOAD_STAGES;
  const overlay = document.getElementById('analysisOverlay');
  document.getElementById('analysisKicker').textContent = opts.kicker || 'Invoice analysis';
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

function startAnalysisTicker({ mode = 'upload' } = {}) {
  stopAnalysisTicker();
  const slow = mode === 'batch';
  analysisTimer = setInterval(() => {
    if (analysisPct >= 92) return;
    let step = 1;
    if (!slow) {
      step = analysisPct < 28 ? 3 : analysisPct < 58 ? 2 : 1;
    } else if (analysisPct < 25) {
      step = 2;
    } else if (analysisPct < 70) {
      step = 1;
    } else {
      step = 1;
    }
    setAnalysisProgress(analysisPct + step);
  }, slow ? 1100 : 450);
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
  // Brief beat at 100%, then open the full review page with the result.
  setTimeout(() => openReview(rec.id), 650);
}

async function showBatchResult(data) {
  stopAnalysisTicker();
  setAnalysisProgress(100);
  document.getElementById('analysisTitle').textContent = 'Batch complete';
  document.getElementById('analysisStage').textContent = 'Queue updated';

  const records = data.records || [];
  const counts = {
    AUTO_REGISTERED: 0,
    APPROVED_AND_REGISTERED: 0,
    NEEDS_REVIEW: 0,
    DUPLICATE_BLOCKED: 0,
    REJECTED: 0,
    ERROR: 0,
  };
  records.forEach((r) => {
    if (counts[r.status] != null) counts[r.status] += 1;
  });
  const auto = counts.AUTO_REGISTERED + counts.APPROVED_AND_REGISTERED;
  const processed = data.processed != null ? data.processed : records.length;

  const result = document.getElementById('analysisResult');
  result.hidden = false;
  result.innerHTML = `
    <p class="analysis-result-msg">
      Processed <strong>${processed}</strong> sample invoices.
    </p>
    <ul class="analysis-batch-stats">
      <li><span>Auto-Registered</span><strong>${auto}</strong></li>
      <li><span>Needs Review</span><strong>${counts.NEEDS_REVIEW}</strong></li>
      <li><span>Duplicates</span><strong>${counts.DUPLICATE_BLOCKED}</strong></li>
      <li><span>Rejected</span><strong>${counts.REJECTED}</strong></li>
    </ul>
  `;

  await refresh();

  const actions = document.getElementById('analysisActions');
  actions.hidden = false;
  const closeBtn = document.getElementById('analysisCloseBtn');
  closeBtn.textContent = 'View queue';
  closeBtn.onclick = () => closeAnalysisOverlay();
}

function showAnalysisError(message) {
  stopAnalysisTicker();
  setAnalysisProgress(analysisPct);
  document.getElementById('analysisTitle').textContent = 'Analysis failed';
  document.getElementById('analysisStage').textContent = 'Stopped';
  const result = document.getElementById('analysisResult');
  result.hidden = false;
  result.innerHTML = `<p class="analysis-result-msg" style="color:var(--red-fg)">${message}</p>`;
  const actions = document.getElementById('analysisActions');
  actions.hidden = false;
  const closeBtn = document.getElementById('analysisCloseBtn');
  closeBtn.textContent = 'Back to queue';
  closeBtn.onclick = () => closeAnalysisOverlay();
}

async function uploadSingle(event) {
  const file = event.target.files[0];
  if (!file) return;

  setUploadBusy(true);
  openAnalysisOverlay(file.name);
  startAnalysisTicker({ mode: 'upload' });

  try {
    const res = await apiUploadInvoice(file);
    const data = await res.json().catch(() => ({}));
    if (!res.ok) {
      showAnalysisError(
        typeof data.detail === 'string' ? data.detail : 'Upload failed'
      );
      return;
    }
    const rec = data.record;
    if (!rec) {
      showAnalysisError('Upload succeeded but no analysis result was returned.');
      return;
    }
    showAnalysisResult(rec);
  } catch (err) {
    showAnalysisError('Network error while analyzing this invoice. Check that the server is running.');
  } finally {
    setUploadBusy(false);
    event.target.value = '';
  }
}

async function resetAll() {
  if (!confirm('Clear all processed invoices and reset registered accounting data?')) return;
  await apiResetAll();
  await refresh();
}

refresh();
