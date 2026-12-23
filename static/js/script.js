/* ============================================================================
   TalentRank AI - Frontend API Client & Interactive Page Controllers
   ============================================================================ */

const VALID_STATUSES = ['New', 'Shortlisted', 'Interview', 'Hired', 'Rejected'];

function esc(value) {
  return String(value ?? '')
    .replaceAll('&', '&amp;')
    .replaceAll('<', '&lt;')
    .replaceAll('>', '&gt;')
    .replaceAll('"', '&quot;')
    .replaceAll("'", '&#39;');
}

function showToast(message, type = 'success') {
  let container = document.getElementById('toast-container');
  if (!container) {
    container = document.createElement('div');
    container.id = 'toast-container';
    container.className = 'toast-container';
    document.body.appendChild(container);
  }
  const el = document.createElement('div');
  el.className = `toast ${type}`;
  el.textContent = message;
  container.appendChild(el);
  setTimeout(() => {
    el.style.opacity = '0';
    el.style.transition = 'opacity 0.25s ease';
    setTimeout(() => el.remove(), 260);
  }, 3600);
}

async function apiFetch(url, options = {}) {
  const opts = { ...options };
  if (opts.body && !(opts.body instanceof FormData) && typeof opts.body === 'object') {
    opts.headers = { 'Content-Type': 'application/json', ...(opts.headers || {}) };
    opts.body = JSON.stringify(opts.body);
  }
  const res = await fetch(url, opts);
  const isJson = (res.headers.get('content-type') || '').includes('application/json');
  const data = isJson ? await res.json() : await res.text();
  if (!res.ok) {
    const msg = (data && data.error) ? data.error : `Request failed (${res.status})`;
    throw new Error(msg);
  }
  return data;
}

function statusBadge(status) {
  const key = String(status || 'New').toLowerCase();
  return `<span class="badge badge-${esc(key)}">${esc(status || 'New')}</span>`;
}

function scoreClass(score) {
  const s = Number(score || 0);
  if (s >= 82) return 'score-high';
  if (s >= 68) return 'score-mid';
  if (s >= 50) return 'score-warn';
  return 'score-low';
}

function scoreMeterHtml(score) {
  const s = Math.max(0, Math.min(100, Number(score || 0)));
  return `
    <span class="score-pill ${scoreClass(s)}">
      <span class="score-num">${s.toFixed(1)}%</span>
      <span class="score-mini-track"><span class="score-mini-fill" style="width:${s}%"></span></span>
    </span>
  `;
}

function formatDate(iso) {
  if (!iso) return '—';
  const clean = String(iso).split('-').slice(0, 3).join('-').replace(/-[a-f0-9]{4}$/i, '');
  const d = new Date(clean.length > 20 ? iso.slice(0, 20) : iso);
  if (Number.isNaN(d.getTime())) return String(iso).slice(0, 16).replace('T', ' ');
  return d.toLocaleString('en-IN', {
    day: '2-digit',
    month: 'short',
    year: 'numeric',
    hour: '2-digit',
    minute: '2-digit',
  });
}

function openModal(id) {
  document.getElementById(id)?.classList.add('open');
}
function closeModal(id) {
  document.getElementById(id)?.classList.remove('open');
}

/* --------------------------------------------------------------------------
   Global Shell & System Mode Hydrator
   -------------------------------------------------------------------------- */

function initShell() {
  const menuBtn = document.getElementById('menu-toggle');
  const sidebar = document.getElementById('sidebar');
  const overlay = document.getElementById('sidebar-overlay');
  if (menuBtn && sidebar && overlay) {
    menuBtn.addEventListener('click', () => {
      sidebar.classList.toggle('open');
      overlay.classList.toggle('open');
    });
    overlay.addEventListener('click', () => {
      sidebar.classList.remove('open');
      overlay.classList.remove('open');
    });
  }

  // Close modals on backdrop click
  document.querySelectorAll('.modal-backdrop').forEach((bd) => {
    bd.addEventListener('click', (e) => {
      if (e.target === bd) bd.classList.remove('open');
    });
  });

  // Load live mode badge
  apiFetch('/api/system/status')
    .then((st) => {
      const dot = document.getElementById('sidebar-mode-dot');
      const label = document.getElementById('sidebar-mode-label');
      const caption = document.getElementById('sidebar-mode-caption');
      const topBadge = document.getElementById('topbar-mode-badge');
      const isAws = st.mode === 'aws';
      if (dot) dot.classList.toggle('aws', isAws);
      if (label) label.textContent = st.mode_label;
      if (caption) caption.textContent = isAws ? `DynamoDB + SNS (${st.aws_region})` : 'JSON storage + simulated SNS';
      if (topBadge) {
        topBadge.textContent = isAws ? 'AWS Mode' : 'Local Demo Mode';
        topBadge.className = `badge ${isAws ? 'badge-aws' : 'badge-local'}`;
      }
    })
    .catch(() => {});
}

/* --------------------------------------------------------------------------
   Dashboard Page Controller
   -------------------------------------------------------------------------- */

async function initDashboardPage() {
  try {
    const data = await apiFetch('/api/dashboard');
    document.getElementById('kpi-total').textContent = data.kpis.total_candidates;
    document.getElementById('kpi-jobs').textContent = data.kpis.active_jobs;
    document.getElementById('kpi-shortlisted').textContent = data.kpis.shortlisted_pipeline;
    document.getElementById('kpi-avg').textContent = `${data.kpis.avg_match_score}%`;

    // Score distribution chart
    const maxBucket = Math.max(1, ...data.score_distribution.map((b) => b.count));
    const bucketColors = ['rose', 'amber', 'sky', 'emerald'];
    document.getElementById('score-chart').innerHTML = data.score_distribution
      .map((b, i) => `
        <div class="bar-row">
          <span class="bar-label">${esc(b.label)}</span>
          <span class="bar-track"><span class="bar-fill ${bucketColors[i]}" style="width:${(b.count / maxBucket) * 100}%"></span></span>
          <span class="bar-value">${b.count}</span>
        </div>
      `).join('');

    // Pipeline chart
    const maxPipe = Math.max(1, ...data.pipeline.map((p) => p.count));
    const pipeColors = { New: 'sky', Shortlisted: '', Interview: 'amber', Hired: 'emerald', Rejected: 'rose' };
    document.getElementById('pipeline-chart').innerHTML = data.pipeline
      .map((p) => `
        <div class="bar-row">
          <span class="bar-label">${esc(p.status)}</span>
          <span class="bar-track"><span class="bar-fill ${pipeColors[p.status] || ''}" style="width:${(p.count / maxPipe) * 100}%"></span></span>
          <span class="bar-value">${p.count}</span>
        </div>
      `).join('');

    // Top candidates table
    const tbody = document.getElementById('top-candidates-body');
    if (!data.top_candidates.length) {
      tbody.innerHTML = `<tr><td colspan="5" class="empty-state">No candidates uploaded yet. Upload your first resume to start ranking.</td></tr>`;
    } else {
      tbody.innerHTML = data.top_candidates
        .map((c) => `
          <tr>
            <td>
              <a class="candidate-cell-name" href="/candidates/${encodeURIComponent(c.candidate_id)}">${esc(c.full_name)}</a>
              <span class="candidate-cell-sub">${esc(c.location || 'Not Specified')} · ${Number(c.experience_years || 0)} yrs</span>
            </td>
            <td class="hide-mobile">${esc(c.job_title)}</td>
            <td>${scoreMeterHtml(c.match_score)}</td>
            <td>${statusBadge(c.status)}</td>
            <td><a class="btn btn-secondary btn-sm" href="/candidates/${encodeURIComponent(c.candidate_id)}">Inspect</a></td>
          </tr>
        `).join('');
    }

    // Recent SNS activity
    const feed = document.getElementById('dashboard-sns-feed');
    if (!data.recent_notifications.length) {
      feed.innerHTML = `<div class="empty-state">No notification events yet.</div>`;
    } else {
      feed.innerHTML = data.recent_notifications
        .map((lg) => `
          <div class="timeline-item">
            <span class="timeline-dot ${lg.entity_type === 'sns' ? 'sns' : ''}"></span>
            <div class="timeline-body">
              <div class="timeline-msg">${esc(lg.message)}</div>
              <div class="timeline-meta">
                <span class="mono-badge">${esc(lg.event_type)}</span>
                <span>${esc(lg.delivery_mode)}</span>
                <span>${esc(formatDate(lg.event_timestamp))}</span>
              </div>
            </div>
          </div>
        `).join('');
    }
  } catch (err) {
    showToast(`Failed to load dashboard: ${err.message}`, 'error');
  }
}

/* --------------------------------------------------------------------------
   Upload & Parse Resume Page Controller
   -------------------------------------------------------------------------- */

let selectedResumeFile = null;
let activeUploadMode = 'file';

async function initUploadPage() {
  try {
    const { jobs } = await apiFetch('/api/jobs');
    const sel = document.getElementById('upload-job-select');
    if (!jobs.length) {
      sel.innerHTML = `<option value="">No job roles found — create one in Jobs first</option>`;
    } else {
      sel.innerHTML = jobs
        .map((j) => `<option value="${esc(j.job_id)}">${esc(j.title)} (${j.required_skills.length} req skills · ${j.min_experience}+ yrs)</option>`)
        .join('');
    }
  } catch (err) {
    showToast(err.message, 'error');
  }

  // Tabs
  document.querySelectorAll('[data-upload-tab]').forEach((btn) => {
    btn.addEventListener('click', () => {
      activeUploadMode = btn.dataset.uploadTab;
      document.querySelectorAll('[data-upload-tab]').forEach((b) => b.classList.toggle('active', b === btn));
      document.getElementById('upload-panel-file').style.display = activeUploadMode === 'file' ? 'block' : 'none';
      document.getElementById('upload-panel-text').style.display = activeUploadMode === 'text' ? 'block' : 'none';
    });
  });

  // Dropzone
  const dz = document.getElementById('resume-dropzone');
  const fileInput = document.getElementById('resume-file-input');
  const banner = document.getElementById('selected-file-banner');

  function setFile(file) {
    selectedResumeFile = file;
    if (file) {
      banner.style.display = 'inline-flex';
      banner.textContent = `Selected: ${file.name} (${(file.size / 1024).toFixed(1)} KB)`;
    } else {
      banner.style.display = 'none';
    }
  }

  dz.addEventListener('click', () => fileInput.click());
  fileInput.addEventListener('change', () => setFile(fileInput.files[0] || null));
  ['dragenter', 'dragover'].forEach((evt) => {
    dz.addEventListener(evt, (e) => {
      e.preventDefault();
      dz.classList.add('dragover');
    });
  });
  ['dragleave', 'drop'].forEach((evt) => {
    dz.addEventListener(evt, (e) => {
      e.preventDefault();
      dz.classList.remove('dragover');
    });
  });
  dz.addEventListener('drop', (e) => {
    const file = e.dataTransfer?.files?.[0];
    if (file) setFile(file);
  });

  // Load sample resume button
  document.getElementById('load-sample-btn')?.addEventListener('click', () => {
    document.querySelector('[data-upload-tab="text"]').click();
    document.getElementById('upload-name').value = 'Ananya Reddy';
    document.getElementById('upload-email').value = 'ananya.reddy@example.com';
    document.getElementById('upload-resume-text').value =
`Ananya Reddy
Bengaluru, India | ananya.reddy@example.com | +91 98455 31029

Cloud-Native Python Engineer with 5.5 years of experience architecting serverless and EC2-hosted platforms on AWS.

Education: M.Tech in Computer Science, IISc Bengaluru (2020)
Certifications: AWS Certified Solutions Architect, HashiCorp Terraform Associate

Technical Skills: Python, Flask, FastAPI, Boto3, AWS, Amazon EC2, Amazon DynamoDB, Amazon SNS, Amazon S3, AWS IAM, Docker, Terraform, CI/CD, Linux, PostgreSQL, REST APIs, Git, Microservices

Experience:
- Senior Software Engineer, FinScale Cloud (2022 - Present): Built Flask + DynamoDB intake APIs and event-driven SNS notifications using IAM instance profiles. Reduced manual ops review time by 70%.
- Backend Developer, Nimbus Data (2020 - 2022): Containerized Python microservices with Docker and automated deployments via GitHub Actions.`;
    showToast('Sample resume loaded — click Analyze & Rank Resume.', 'info');
  });

  // Form submit
  document.getElementById('upload-form').addEventListener('submit', async (e) => {
    e.preventDefault();
    const jobId = document.getElementById('upload-job-select').value;
    if (!jobId) {
      showToast('Select a target job requisition first.', 'error');
      return;
    }

    const fd = new FormData();
    fd.append('job_id', jobId);
    fd.append('candidate_name', document.getElementById('upload-name').value.trim());
    fd.append('email', document.getElementById('upload-email').value.trim());
    fd.append('source', document.getElementById('upload-source').value);

    if (activeUploadMode === 'file') {
      if (!selectedResumeFile) {
        showToast('Choose a resume file (PDF, DOCX, TXT, MD) or switch to Paste Text.', 'error');
        return;
      }
      fd.append('resume', selectedResumeFile);
    } else {
      const text = document.getElementById('upload-resume-text').value.trim();
      if (text.length < 25) {
        showToast('Paste at least 25 characters of resume text.', 'error');
        return;
      }
      fd.append('resume_text', text);
    }

    const submitBtn = document.getElementById('upload-submit-btn');
    submitBtn.disabled = true;
    submitBtn.textContent = 'Parsing & Ranking...';

    try {
      const res = await apiFetch('/api/resumes/upload', { method: 'POST', body: fd });
      const c = res.candidate;
      renderUploadResult(c, res.notification);
      showToast(`Ranked ${c.full_name} — ${c.match_score}% match! SNS notification dispatched.`);
      selectedResumeFile = null;
      document.getElementById('selected-file-banner').style.display = 'none';
      document.getElementById('resume-file-input').value = '';
    } catch (err) {
      showToast(err.message, 'error');
    } finally {
      submitBtn.disabled = false;
      submitBtn.textContent = 'Analyze & Rank Resume';
    }
  });
}

function renderUploadResult(c, notif) {
  const panel = document.getElementById('upload-result-panel');
  const matchedChips = (c.matched_skills || []).map((s) => `<span class="chip matched">${esc(s)}</span>`).join('') || '<span class="form-hint">None</span>';
  const missingChips = (c.missing_skills || []).map((s) => `<span class="chip missing">${esc(s)}</span>`).join('') || '<span class="chip matched">All required matched</span>';
  const bd = c.score_breakdown || {};

  panel.innerHTML = `
    <div style="display:flex; justify-content:space-between; align-items:flex-start; gap:14px; flex-wrap:wrap; margin-bottom:16px;">
      <div>
        <span class="badge badge-shortlisted" style="margin-bottom:6px;">Ranked & Stored</span>
        <h3 style="font-size:20px;">${esc(c.full_name)}</h3>
        <div class="card-subtitle">${esc(c.email || 'No email')} · ${esc(c.location)} · ${Number(c.experience_years || 0)} yrs · ${esc(c.education)}</div>
      </div>
      <div class="score-circle" style="--pct:${c.match_score};">
        <div class="score-circle-inner">${Number(c.match_score).toFixed(0)}%</div>
      </div>
    </div>

    <p style="font-size:13.5px; color:var(--text-secondary); margin-bottom:16px;">${esc(c.summary)}</p>

    <div class="bar-chart" style="margin-bottom:18px;">
      <div class="bar-row"><span class="bar-label">Skills (50%)</span><span class="bar-track"><span class="bar-fill" style="width:${bd.skills || 0}%"></span></span><span class="bar-value">${bd.skills || 0}%</span></div>
      <div class="bar-row"><span class="bar-label">Experience (25%)</span><span class="bar-track"><span class="bar-fill emerald" style="width:${bd.experience || 0}%"></span></span><span class="bar-value">${bd.experience || 0}%</span></div>
      <div class="bar-row"><span class="bar-label">Education (15%)</span><span class="bar-track"><span class="bar-fill sky" style="width:${bd.education || 0}%"></span></span><span class="bar-value">${bd.education || 0}%</span></div>
      <div class="bar-row"><span class="bar-label">Keywords (10%)</span><span class="bar-track"><span class="bar-fill amber" style="width:${bd.keywords || 0}%"></span></span><span class="bar-value">${bd.keywords || 0}%</span></div>
    </div>

    <div style="margin-bottom:12px;">
      <div class="form-label" style="margin-bottom:6px;">Matched Required Skills</div>
      <div class="chip-group">${matchedChips}</div>
    </div>
    <div style="margin-bottom:16px;">
      <div class="form-label" style="margin-bottom:6px;">Missing Required Skills</div>
      <div class="chip-group">${missingChips}</div>
    </div>

    ${notif ? `<div class="job-stats-row" style="margin-bottom:14px;"><span><strong>SNS Event:</strong> ${esc(notif.event_type)} (${esc(notif.delivery_mode)})</span></div>` : ''}

    <div style="display:flex; gap:10px; flex-wrap:wrap;">
      <a class="btn btn-primary btn-sm" href="/candidates/${encodeURIComponent(c.candidate_id)}">Open Full Profile</a>
      <a class="btn btn-secondary btn-sm" href="/candidates">View Ranked Pool</a>
    </div>
  `;
}

/* --------------------------------------------------------------------------
   Candidates List, Filtering & Comparison Controller
   -------------------------------------------------------------------------- */

let compareSet = new Set();

async function initCandidatesPage() {
  try {
    const { jobs } = await apiFetch('/api/jobs');
    const jobSel = document.getElementById('filter-job');
    jobSel.innerHTML = `<option value="">All Job Roles</option>` +
      jobs.map((j) => `<option value="${esc(j.job_id)}">${esc(j.title)}</option>`).join('');
    const urlParams = new URLSearchParams(window.location.search);
    const presetJob = urlParams.get('job_id');
    if (presetJob) jobSel.value = presetJob;
    const presetStatus = urlParams.get('status');
    if (presetStatus) document.getElementById('filter-status').value = presetStatus;
  } catch (err) {
    showToast(err.message, 'error');
  }

  const controls = ['filter-q', 'filter-job', 'filter-status', 'filter-min-score', 'filter-sort'];
  let timer;
  controls.forEach((id) => {
    const el = document.getElementById(id);
    if (!el) return;
    el.addEventListener(id === 'filter-q' ? 'input' : 'change', () => {
      clearTimeout(timer);
      timer = setTimeout(loadCandidatesTable, 160);
    });
  });

  document.getElementById('filter-reset-btn').addEventListener('click', () => {
    document.getElementById('filter-q').value = '';
    document.getElementById('filter-job').value = '';
    document.getElementById('filter-status').value = 'All';
    document.getElementById('filter-min-score').value = '0';
    document.getElementById('filter-sort').value = 'score_desc';
    loadCandidatesTable();
  });

  document.getElementById('compare-open-btn').addEventListener('click', runCompareModal);

  await loadCandidatesTable();
}

function updateCompareBtn() {
  const btn = document.getElementById('compare-open-btn');
  if (!btn) return;
  btn.disabled = compareSet.size < 2;
  btn.textContent = `Compare (${compareSet.size})`;
}

async function loadCandidatesTable() {
  const params = new URLSearchParams({
    q: document.getElementById('filter-q').value.trim(),
    job_id: document.getElementById('filter-job').value,
    status: document.getElementById('filter-status').value,
    min_score: document.getElementById('filter-min-score').value,
    sort: document.getElementById('filter-sort').value,
  });

  try {
    const data = await apiFetch(`/api/candidates?${params.toString()}`);
    document.getElementById('candidates-count-label').textContent = `${data.count} candidate${data.count === 1 ? '' : 's'} shown`;
    const tbody = document.getElementById('candidates-table-body');
    if (!data.candidates.length) {
      tbody.innerHTML = `<tr><td colspan="7" class="empty-state">No candidates match these filters. Try lowering the minimum match score.</td></tr>`;
      return;
    }

    tbody.innerHTML = data.candidates.map((c) => {
      const checked = compareSet.has(c.candidate_id) ? 'checked' : '';
      const statusOpts = VALID_STATUSES.map(
        (st) => `<option value="${esc(st)}" ${c.status === st ? 'selected' : ''}>${esc(st)}</option>`
      ).join('');
      const topSkills = (c.matched_skills || []).slice(0, 3).map((s) => `<span class="chip matched">${esc(s)}</span>`).join('');
      return `
        <tr>
          <td><input type="checkbox" class="compare-check" data-cid="${esc(c.candidate_id)}" ${checked} aria-label="Select ${esc(c.full_name)} to compare"></td>
          <td>
            <a class="candidate-cell-name" href="/candidates/${encodeURIComponent(c.candidate_id)}">${esc(c.full_name)}</a>
            <span class="candidate-cell-sub">${esc(c.email || '—')} · ${esc(c.location || '')}</span>
          </td>
          <td class="hide-mobile">
            <div style="font-weight:500;">${esc(c.job_title)}</div>
            <div class="candidate-cell-sub">${Number(c.experience_years || 0)} yrs · ${esc(c.education || '')}</div>
          </td>
          <td>${scoreMeterHtml(c.match_score)}</td>
          <td class="hide-mobile"><div class="chip-group">${topSkills || '<span class="form-hint">—</span>'}</div></td>
          <td>
            <select class="form-select status-quick-select" style="padding:5px 8px; font-size:12.5px; min-width:118px;" data-cid="${esc(c.candidate_id)}">
              ${statusOpts}
            </select>
          </td>
          <td>
            <div style="display:flex; gap:6px;">
              <a class="btn btn-secondary btn-sm" href="/candidates/${encodeURIComponent(c.candidate_id)}">View</a>
              <button class="btn btn-danger btn-sm btn-del-cand" data-cid="${esc(c.candidate_id)}" data-name="${esc(c.full_name)}">Delete</button>
            </div>
          </td>
        </tr>
      `;
    }).join('');

    tbody.querySelectorAll('.compare-check').forEach((chk) => {
      chk.addEventListener('change', () => {
        if (chk.checked) {
          if (compareSet.size >= 4) {
            chk.checked = false;
            showToast('Compare up to 4 candidates at a time.', 'info');
            return;
          }
          compareSet.add(chk.dataset.cid);
        } else {
          compareSet.delete(chk.dataset.cid);
        }
        updateCompareBtn();
      });
    });

    tbody.querySelectorAll('.status-quick-select').forEach((sel) => {
      sel.addEventListener('change', async () => {
        try {
          await apiFetch(`/api/candidates/${encodeURIComponent(sel.dataset.cid)}/status`, {
            method: 'PATCH',
            body: { status: sel.value },
          });
          showToast(`Status updated to ${sel.value} — SNS alert logged.`);
        } catch (err) {
          showToast(err.message, 'error');
          loadCandidatesTable();
        }
      });
    });

    tbody.querySelectorAll('.btn-del-cand').forEach((btn) => {
      btn.addEventListener('click', async () => {
        if (!confirm(`Delete candidate profile for ${btn.dataset.name}?`)) return;
        try {
          await apiFetch(`/api/candidates/${encodeURIComponent(btn.dataset.cid)}`, { method: 'DELETE' });
          compareSet.delete(btn.dataset.cid);
          updateCompareBtn();
          showToast(`Removed ${btn.dataset.name}.`);
          loadCandidatesTable();
        } catch (err) {
          showToast(err.message, 'error');
        }
      });
    });
  } catch (err) {
    showToast(err.message, 'error');
  }
}

async function runCompareModal() {
  try {
    const { candidates } = await apiFetch('/api/candidates/compare', {
      method: 'POST',
      body: { candidate_ids: Array.from(compareSet) },
    });
    const cols = candidates.map((c) => `
      <div class="card" style="padding:16px;">
        <div style="display:flex; justify-content:space-between; align-items:flex-start; gap:8px; margin-bottom:10px;">
          <div>
            <a href="/candidates/${encodeURIComponent(c.candidate_id)}" style="font-weight:700; font-size:15px;">${esc(c.full_name)}</a>
            <div class="card-subtitle">${esc(c.job_title)}</div>
          </div>
          ${statusBadge(c.status)}
        </div>
        <div style="margin-bottom:12px;">${scoreMeterHtml(c.match_score)}</div>
        <div style="font-size:12.5px; color:var(--text-secondary); display:flex; flex-direction:column; gap:5px; margin-bottom:12px;">
          <span><strong>Experience:</strong> ${Number(c.experience_years || 0)} yrs</span>
          <span><strong>Education:</strong> ${esc(c.education || '—')}</span>
          <span><strong>Location:</strong> ${esc(c.location || '—')}</span>
          <span><strong>Skills Score:</strong> ${c.score_breakdown?.skills ?? 0}%</span>
        </div>
        <div class="form-label" style="margin-bottom:4px;">Matched Skills</div>
        <div class="chip-group" style="margin-bottom:10px;">
          ${(c.matched_skills || []).map((s) => `<span class="chip matched">${esc(s)}</span>`).join('') || '<span class="form-hint">None</span>'}
        </div>
        <div class="form-label" style="margin-bottom:4px;">Missing Skills</div>
        <div class="chip-group">
          ${(c.missing_skills || []).map((s) => `<span class="chip missing">${esc(s)}</span>`).join('') || '<span class="chip matched">None</span>'}
        </div>
      </div>
    `).join('');
    document.getElementById('compare-grid').innerHTML = cols;
    openModal('compare-modal');
  } catch (err) {
    showToast(err.message, 'error');
  }
}

/* --------------------------------------------------------------------------
   Candidate Detail Page Controller
   -------------------------------------------------------------------------- */

async function initCandidateDetailPage() {
  const cid = document.getElementById('detail-root').dataset.candidateId;
  try {
    const { candidate: c, history } = await apiFetch(`/api/candidates/${encodeURIComponent(cid)}`);
    document.getElementById('detail-name').textContent = c.full_name;
    document.getElementById('detail-meta').textContent =
      `${c.job_title} · ${c.email || 'No email'} · ${c.phone || 'No phone'} · ${c.location || 'Location unspecified'}`;
    document.getElementById('detail-status-badge').innerHTML = statusBadge(c.status);
    document.getElementById('detail-status-select').value = c.status;
    document.getElementById('detail-score-circle').style.setProperty('--pct', c.match_score);
    document.getElementById('detail-score-num').textContent = `${Number(c.match_score).toFixed(0)}%`;
    document.getElementById('detail-summary').textContent = c.summary;
    document.getElementById('detail-exp').textContent = `${Number(c.experience_years || 0)} yrs`;
    document.getElementById('detail-edu').textContent = c.education || 'Not Specified';
    document.getElementById('detail-source').textContent = c.source || 'Upload';
    document.getElementById('detail-hash').textContent = c.resume_hash || '—';
    document.getElementById('detail-notes').value = c.notes || '';
    document.getElementById('detail-resume-text').textContent = c.resume_text || 'No raw resume text available.';
    document.getElementById('detail-download-btn').href = `/api/candidates/${encodeURIComponent(cid)}/resume`;

    const bd = c.score_breakdown || {};
    document.getElementById('detail-breakdown').innerHTML = `
      <div class="bar-row"><span class="bar-label">Skills (50%)</span><span class="bar-track"><span class="bar-fill" style="width:${bd.skills || 0}%"></span></span><span class="bar-value">${bd.skills || 0}%</span></div>
      <div class="bar-row"><span class="bar-label">Experience (25%)</span><span class="bar-track"><span class="bar-fill emerald" style="width:${bd.experience || 0}%"></span></span><span class="bar-value">${bd.experience || 0}%</span></div>
      <div class="bar-row"><span class="bar-label">Education (15%)</span><span class="bar-track"><span class="bar-fill sky" style="width:${bd.education || 0}%"></span></span><span class="bar-value">${bd.education || 0}%</span></div>
      <div class="bar-row"><span class="bar-label">Keywords (10%)</span><span class="bar-track"><span class="bar-fill amber" style="width:${bd.keywords || 0}%"></span></span><span class="bar-value">${bd.keywords || 0}%</span></div>
    `;

    document.getElementById('detail-matched-skills').innerHTML =
      (c.matched_skills || []).map((s) => `<span class="chip matched">${esc(s)}</span>`).join('') || '<span class="form-hint">None matched</span>';
    document.getElementById('detail-missing-skills').innerHTML =
      (c.missing_skills || []).map((s) => `<span class="chip missing">${esc(s)}</span>`).join('') || '<span class="chip matched">No missing required skills</span>';
    document.getElementById('detail-all-skills').innerHTML =
      (c.extracted_skills || []).map((s) => `<span class="chip">${esc(s)}</span>`).join('') || '<span class="form-hint">None detected</span>';
    document.getElementById('detail-certs').innerHTML =
      (c.certifications || []).map((s) => `<span class="chip preferred">${esc(s)}</span>`).join('') || '<span class="form-hint">None detected</span>';

    document.getElementById('detail-strengths').innerHTML = (c.strengths || []).map((s) => `<li>${esc(s)}</li>`).join('');
    document.getElementById('detail-gaps').innerHTML = (c.gaps || []).map((s) => `<li>${esc(s)}</li>`).join('');

    renderHistoryTimeline(history);

    // Status update button
    document.getElementById('detail-save-status').addEventListener('click', async () => {
      const status = document.getElementById('detail-status-select').value;
      try {
        const res = await apiFetch(`/api/candidates/${encodeURIComponent(cid)}/status`, {
          method: 'PATCH',
          body: { status },
        });
        document.getElementById('detail-status-badge').innerHTML = statusBadge(res.candidate.status);
        showToast(`Status changed to ${status} — SNS alert sent.`);
        const refreshed = await apiFetch(`/api/candidates/${encodeURIComponent(cid)}`);
        renderHistoryTimeline(refreshed.history);
      } catch (err) {
        showToast(err.message, 'error');
      }
    });

    // Notes save button
    document.getElementById('detail-save-notes').addEventListener('click', async () => {
      const notes = document.getElementById('detail-notes').value;
      try {
        await apiFetch(`/api/candidates/${encodeURIComponent(cid)}`, {
          method: 'PUT',
          body: { notes },
        });
        showToast('Recruiter notes saved.');
      } catch (err) {
        showToast(err.message, 'error');
      }
    });

    // Delete candidate
    document.getElementById('detail-delete-btn').addEventListener('click', async () => {
      if (!confirm(`Permanently delete ${c.full_name} from the talent pool?`)) return;
      try {
        await apiFetch(`/api/candidates/${encodeURIComponent(cid)}`, { method: 'DELETE' });
        showToast('Candidate deleted.');
        setTimeout(() => { window.location.href = '/candidates'; }, 400);
      } catch (err) {
        showToast(err.message, 'error');
      }
    });
  } catch (err) {
    showToast(`Failed to load candidate: ${err.message}`, 'error');
  }
}

function renderHistoryTimeline(history) {
  const el = document.getElementById('detail-history');
  if (!history || !history.length) {
    el.innerHTML = `<div class="empty-state">No timeline events recorded yet.</div>`;
    return;
  }
  el.innerHTML = history.map((lg) => `
    <div class="timeline-item">
      <span class="timeline-dot ${lg.entity_type === 'sns' ? 'sns' : ''}"></span>
      <div class="timeline-body">
        <div class="timeline-msg">${esc(lg.message)}</div>
        <div class="timeline-meta">
          <span class="mono-badge">${esc(lg.event_type)}</span>
          <span>${esc(lg.delivery_mode)}</span>
          <span>${esc(formatDate(lg.event_timestamp))}</span>
        </div>
      </div>
    </div>
  `).join('');
}

/* --------------------------------------------------------------------------
   Jobs Requisition Management Page Controller
   -------------------------------------------------------------------------- */

let jobsCache = [];

async function initJobsPage() {
  document.getElementById('open-create-job-btn').addEventListener('click', () => {
    document.getElementById('job-modal-title').textContent = 'Create Job Requisition';
    document.getElementById('job-form-id').value = '';
    document.getElementById('job-form').reset();
    document.getElementById('job-status').value = 'Open';
    openModal('job-modal');
  });

  document.getElementById('job-form').addEventListener('submit', async (e) => {
    e.preventDefault();
    const jobId = document.getElementById('job-form-id').value;
    const payload = {
      title: document.getElementById('job-title').value.trim(),
      department: document.getElementById('job-dept').value.trim(),
      location: document.getElementById('job-location').value.trim(),
      employment_type: document.getElementById('job-type').value,
      min_experience: Number(document.getElementById('job-min-exp').value || 0),
      education_level: document.getElementById('job-edu').value,
      status: document.getElementById('job-status').value,
      required_skills: document.getElementById('job-req-skills').value,
      preferred_skills: document.getElementById('job-pref-skills').value,
      description: document.getElementById('job-desc').value.trim(),
    };
    try {
      if (jobId) {
        await apiFetch(`/api/jobs/${encodeURIComponent(jobId)}`, { method: 'PUT', body: payload });
        showToast('Job requisition updated. Click Re-Rank to refresh candidate scores.');
      } else {
        await apiFetch('/api/jobs', { method: 'POST', body: payload });
        showToast('New job requisition published — SNS alert logged.');
      }
      closeModal('job-modal');
      await loadJobsGrid();
    } catch (err) {
      showToast(err.message, 'error');
    }
  });

  await loadJobsGrid();
}

async function loadJobsGrid() {
  try {
    const { jobs } = await apiFetch('/api/jobs');
    jobsCache = jobs;
    const grid = document.getElementById('jobs-grid');
    if (!jobs.length) {
      grid.innerHTML = `<div class="card empty-state">No job requisitions created yet.</div>`;
      return;
    }

    grid.innerHTML = jobs.map((j) => `
      <div class="card job-card">
        <div style="display:flex; justify-content:space-between; align-items:flex-start; gap:10px;">
          <div>
            <div style="display:flex; align-items:center; gap:8px; margin-bottom:4px;">
              <span class="mono-badge">${esc(j.job_id)}</span>
              <span class="badge ${j.status === 'Open' ? 'badge-hired' : 'badge-neutral'}">${esc(j.status)}</span>
            </div>
            <h3 style="font-size:17px;">${esc(j.title)}</h3>
            <div class="card-subtitle">${esc(j.department)} · ${esc(j.location)} · ${esc(j.employment_type)}</div>
          </div>
        </div>

        <p style="font-size:13.5px; color:var(--text-secondary);">${esc(j.description || 'No description provided.')}</p>

        <div class="job-stats-row">
          <span><strong>${j.applicant_count || 0}</strong> Applicants</span>
          <span><strong>${j.shortlisted_count || 0}</strong> In Pipeline</span>
          <span><strong>${j.avg_score || 0}%</strong> Avg Match</span>
          <span><strong>${j.min_experience}+ yrs</strong> · ${esc(j.education_level)}</span>
        </div>

        <div>
          <div class="form-label" style="margin-bottom:5px;">Required Skills</div>
          <div class="chip-group">
            ${(j.required_skills || []).map((s) => `<span class="chip matched">${esc(s)}</span>`).join('')}
          </div>
        </div>
        ${(j.preferred_skills || []).length ? `
          <div>
            <div class="form-label" style="margin-bottom:5px;">Preferred Skills</div>
            <div class="chip-group">
              ${j.preferred_skills.map((s) => `<span class="chip preferred">${esc(s)}</span>`).join('')}
            </div>
          </div>
        ` : ''}

        <div class="job-card-actions">
          <button class="btn btn-primary btn-sm btn-rerank" data-jid="${esc(j.job_id)}">Re-Rank</button>
          <button class="btn btn-secondary btn-sm btn-edit-job" data-jid="${esc(j.job_id)}">Edit Role</button>
          <a class="btn btn-secondary btn-sm" href="/candidates?job_id=${encodeURIComponent(j.job_id)}">Applicants</a>
          <button class="btn btn-danger btn-sm btn-del-job" data-jid="${esc(j.job_id)}" data-title="${esc(j.title)}" style="margin-left:auto;">Delete</button>
        </div>
      </div>
    `).join('');

    grid.querySelectorAll('.btn-rerank').forEach((btn) => {
      btn.addEventListener('click', async () => {
        btn.disabled = true;
        btn.textContent = 'Re-Ranking...';
        try {
          const res = await apiFetch(`/api/jobs/${encodeURIComponent(btn.dataset.jid)}/rerank`, { method: 'POST' });
          showToast(`Re-ranked ${res.reranked_count} candidate(s) and updated match scores.`);
          loadJobsGrid();
        } catch (err) {
          showToast(err.message, 'error');
        } finally {
          btn.disabled = false;
          btn.textContent = 'Re-Rank';
        }
      });
    });

    grid.querySelectorAll('.btn-edit-job').forEach((btn) => {
      btn.addEventListener('click', () => {
        const j = jobsCache.find((x) => x.job_id === btn.dataset.jid);
        if (!j) return;
        document.getElementById('job-modal-title').textContent = `Edit ${j.job_id}`;
        document.getElementById('job-form-id').value = j.job_id;
        document.getElementById('job-title').value = j.title;
        document.getElementById('job-dept').value = j.department;
        document.getElementById('job-location').value = j.location;
        document.getElementById('job-type').value = j.employment_type;
        document.getElementById('job-min-exp').value = j.min_experience;
        document.getElementById('job-edu').value = j.education_level;
        document.getElementById('job-status').value = j.status;
        document.getElementById('job-req-skills').value = (j.required_skills || []).join(', ');
        document.getElementById('job-pref-skills').value = (j.preferred_skills || []).join(', ');
        document.getElementById('job-desc').value = j.description || '';
        openModal('job-modal');
      });
    });

    grid.querySelectorAll('.btn-del-job').forEach((btn) => {
      btn.addEventListener('click', async () => {
        if (!confirm(`Delete job requisition "${btn.dataset.title}"?`)) return;
        try {
          await apiFetch(`/api/jobs/${encodeURIComponent(btn.dataset.jid)}`, { method: 'DELETE' });
          showToast('Job requisition deleted.');
          loadJobsGrid();
        } catch (err) {
          showToast(err.message, 'error');
        }
      });
    });
  } catch (err) {
    showToast(err.message, 'error');
  }
}

/* --------------------------------------------------------------------------
   AI Recruiter Assistant Chatbot Page Controller
   -------------------------------------------------------------------------- */

function initAssistantPage() {
  const messagesEl = document.getElementById('chat-messages');
  const inputEl = document.getElementById('chat-input');
  const formEl = document.getElementById('chat-form');

  function appendBubble(role, text, candidates = []) {
    const bubble = document.createElement('div');
    bubble.className = `chat-bubble ${role}`;
    bubble.textContent = text;

    if (candidates && candidates.length) {
      const wrap = document.createElement('div');
      wrap.className = 'chat-mini-cards';
      wrap.innerHTML = candidates.map((c) => `
        <a class="chat-cand-card" href="/candidates/${encodeURIComponent(c.candidate_id)}">
          <div style="display:flex; justify-content:space-between; gap:8px;">
            <strong style="font-size:13.5px; color:var(--text-primary);">${esc(c.full_name)}</strong>
            <span class="mono" style="font-size:12.5px; font-weight:700; color:var(--accent);">${Number(c.match_score).toFixed(1)}%</span>
          </div>
          <span style="font-size:12px; color:var(--text-muted);">${esc(c.job_title)}</span>
          <span style="font-size:11.5px; color:var(--text-secondary);">${esc(c.experience_years)} yrs · ${esc(c.status)}</span>
        </a>
      `).join('');
      bubble.appendChild(wrap);
    }

    messagesEl.appendChild(bubble);
    messagesEl.scrollTop = messagesEl.scrollHeight;
  }

  async function sendQuery(text) {
    const q = text.trim();
    if (!q) return;
    appendBubble('user', q);
    inputEl.value = '';
    try {
      const res = await apiFetch('/api/chat', { method: 'POST', body: { message: q } });
      appendBubble('assistant', res.reply, res.candidates || []);
      if (res.suggestions && res.suggestions.length) {
        const sugEl = document.getElementById('dynamic-suggestions');
        sugEl.innerHTML = res.suggestions
          .map((s) => `<button type="button" class="prompt-btn">${esc(s)}</button>`)
          .join('');
        sugEl.querySelectorAll('.prompt-btn').forEach((b) => {
          b.addEventListener('click', () => sendQuery(b.textContent));
        });
      }
    } catch (err) {
      appendBubble('assistant', `Error: ${err.message}`);
    }
  }

  formEl.addEventListener('submit', (e) => {
    e.preventDefault();
    sendQuery(inputEl.value);
  });

  document.querySelectorAll('.static-prompt').forEach((btn) => {
    btn.addEventListener('click', () => sendQuery(btn.textContent));
  });
}

/* --------------------------------------------------------------------------
   Notifications & AWS Readiness Page Controller
   -------------------------------------------------------------------------- */

async function initNotificationsPage() {
  document.getElementById('send-test-sns-btn').addEventListener('click', async () => {
    const msg = document.getElementById('test-sns-message').value.trim();
    try {
      const res = await apiFetch('/api/notifications/test', {
        method: 'POST',
        body: { message: msg },
      });
      showToast(`Test SNS alert sent (${res.notification.delivery_mode}).`);
      document.getElementById('test-sns-message').value = '';
      loadNotifications();
    } catch (err) {
      showToast(err.message, 'error');
    }
  });

  document.getElementById('notif-filter-event').addEventListener('change', loadNotifications);

  document.getElementById('reset-demo-btn')?.addEventListener('click', async () => {
    if (!confirm('Reset Local Demo Mode JSON data back to initial realistic seed records?')) return;
    try {
      await apiFetch('/api/admin/reset-demo', { method: 'POST' });
      showToast('Demo dataset restored.');
      loadNotifications();
      loadSystemStatusPanel();
    } catch (err) {
      showToast(err.message, 'error');
    }
  });

  await Promise.all([loadSystemStatusPanel(), loadNotifications()]);
}

async function loadSystemStatusPanel() {
  try {
    const st = await apiFetch('/api/system/status');
    const isAws = st.mode === 'aws';
    document.getElementById('sys-mode-badge').innerHTML =
      `<span class="badge ${isAws ? 'badge-aws' : 'badge-local'}">${esc(st.mode_label)}</span>`;
    document.getElementById('sys-mode-reason').textContent = st.mode_reason;
    document.getElementById('sys-region').textContent = st.aws_region;
    document.getElementById('sys-tables').textContent =
      `${st.tables.jobs}, ${st.tables.candidates}, ${st.tables.activity_logs}`;
    document.getElementById('sys-topic').textContent = st.sns_topic_arn;
    document.getElementById('sys-auth').textContent = st.auth_method;
    document.getElementById('sys-parsers').textContent =
      `PDF: ${st.parsers_available.pdf ? 'Ready' : 'Missing'} · DOCX: ${st.parsers_available.docx ? 'Ready' : 'Missing'} · TXT/MD: Ready`;
    const resetBtn = document.getElementById('reset-demo-btn');
    if (resetBtn) resetBtn.style.display = isAws ? 'none' : 'inline-flex';
  } catch (err) {
    showToast(err.message, 'error');
  }
}

async function loadNotifications() {
  const evtType = document.getElementById('notif-filter-event').value;
  const qs = evtType ? `?event_type=${encodeURIComponent(evtType)}` : '';
  try {
    const data = await apiFetch(`/api/notifications${qs}`);
    const body = document.getElementById('notifications-tbody');
    if (!data.notifications.length) {
      body.innerHTML = `<tr><td colspan="5" class="empty-state">No notification logs found.</td></tr>`;
      return;
    }
    body.innerHTML = data.notifications.map((lg) => `
      <tr>
        <td style="white-space:nowrap;">${esc(formatDate(lg.event_timestamp))}</td>
        <td><span class="mono-badge">${esc(lg.event_type)}</span></td>
        <td>${esc(lg.message)}</td>
        <td><span class="badge ${lg.delivery_mode === 'AWS_SNS' ? 'badge-aws' : lg.delivery_mode === 'AWS_SNS_ERROR' ? 'badge-rejected' : 'badge-local'}">${esc(lg.delivery_mode)}</span></td>
        <td class="mono" style="font-size:12px;">${esc(lg.sns_message_id || '—')}</td>
      </tr>
    `).join('');
  } catch (err) {
    showToast(err.message, 'error');
  }
}

/* --------------------------------------------------------------------------
   Boot
   -------------------------------------------------------------------------- */

document.addEventListener('DOMContentLoaded', () => {
  initShell();
  const page = document.body.dataset.page;
  if (page === 'dashboard') initDashboardPage();
  else if (page === 'upload') initUploadPage();
  else if (page === 'candidates') initCandidatesPage();
  else if (page === 'candidate_detail') initCandidateDetailPage();
  else if (page === 'jobs') initJobsPage();
  else if (page === 'assistant') initAssistantPage();
  else if (page === 'notifications') initNotificationsPage();
});
