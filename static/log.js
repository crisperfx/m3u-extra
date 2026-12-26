const jobId = document.body.dataset.jobId;
const logEl = document.getElementById('log');
const logStatus = document.getElementById('log-status');
const phaseEl = document.getElementById('phase');
const progressBar = document.getElementById('progressBar');
const progressText = document.getElementById('progressText');
const jobTitle = document.getElementById('jobTitle');
const streamsEl = document.getElementById('jobStreams');
const progressEl = document.getElementById('jobProgress');
const autoscrollEl = document.getElementById('autoscroll');
const errorEl = document.getElementById('error');
const copyLog = document.getElementById('copyLog');
const copyCommand = document.getElementById('copyCommand');
const jobCommand = document.getElementById('jobCommand');
const topBtn = document.getElementById('backToTop');

const T = (key, vars) => (window.t ? window.t(key, vars) : key);
const TP = value => (window.tp ? window.tp(value) : value);
const TR = value => (window.tr ? window.tr(value) : value);

let logText = '';
let logStarted = false;
let lastJob = null;
let lastStatusKey = '';
let statusTimer = null;
let layoutTimer = null;

function phaseLabel(job) {
  if (!job) return T('common.dash');
  const raw = job.phase || job.status;
  return raw ? TP(raw) : T('common.dash');
}

function statusClass(job) {
  if (!job) return '';
  if (job.status === 'queued' || job.status === 'needs_selection') return 'warn';
  if (job.status === 'running') return job.phase === 'muxing' || job.phase === 'decrypting' ? 'warn' : 'active';
  if (job.status === 'done') return 'ok';
  if (job.status === 'failed') return 'err';
  return '';
}

function followLog() {
  if (!autoscrollEl.checked) return;
  logEl.scrollTop = logEl.scrollHeight;
}

function refreshLayout() {
  document.body.classList.toggle('layout-refresh');
  void document.body.offsetHeight;
  document.body.classList.toggle('layout-refresh');
  void document.documentElement.offsetHeight;
}

function scheduleLayoutRefresh() {
  if (layoutTimer) clearTimeout(layoutTimer);
  layoutTimer = setTimeout(() => {
    layoutTimer = null;
    refreshLayout();
  }, 200);
}

function statusKey(job) {
  return JSON.stringify([
    job.title,
    job.phase,
    job.status,
    job.progress,
    job.detail,
    job.streams,
    job.progress_streams,
    job.active_stream
  ]);
}

function updateStatus(job) {
  if (!job) return;
  const key = statusKey(job);
  if (key === lastStatusKey) return;
  lastStatusKey = key;
  streamsEl.replaceChildren();
  const streamBlock = window.renderSelectedStreams ? window.renderSelectedStreams(job) : null;
  if (streamBlock) streamsEl.append(streamBlock);
  progressEl.replaceChildren();
  const progressBlock = window.renderStreamProgress ? window.renderStreamProgress(job) : null;
  if (progressBlock) progressEl.append(progressBlock);
  phaseEl.textContent = phaseLabel(job);
  logStatus.textContent = phaseLabel(job);
  logStatus.className = `chip ${statusClass(job)}`;
  const value = job.progress == null ? 0 : job.progress;
  progressBar.style.width = `${value}%`;
  progressText.textContent = job.progress == null ? T('common.dash') : `${job.progress}%`;
}

function setJob(job) {
  if (!job) return;
  lastJob = job;
  updateStatus(job);
  const title = job.title || (job.command ? job.command.slice(0, 90) : T('log.jobFallback', { id: jobId }));
  if (jobTitle.textContent !== title) jobTitle.textContent = title;
  const command = job.command ? String(job.command) : '';
  if (jobCommand.textContent !== command) jobCommand.textContent = command;
}

async function refreshStatus() {
  try {
    const response = await fetch(`/api/jobs/${jobId}`);
    if (!response.ok) return;
    setJob(await response.json());
  } catch (e) {
    errorEl.textContent = TR(e.message);
  }
}

let lastLogText = null;

async function refreshLog() {
  try {
    const response = await fetch(`/api/jobs/${jobId}/log`);
    if (!response.ok) return;
    const data = await response.json();
    if (typeof data.log === 'string' && data.log !== lastLogText) {
      lastLogText = data.log;
      logText = data.log;
      logStarted = true;
      logEl.textContent = data.log;
      followLog();
      scheduleLayoutRefresh();
    }
    if (data.info) {
      setJob(data.info);
      if (['done', 'failed', 'cancelled'].includes(data.info.status) && statusTimer) {
        clearInterval(statusTimer);
        statusTimer = null;
      }
    }
  } catch (e) {
    errorEl.textContent = TR(e.message);
  }
}

async function copyToClipboard(value) {
  const text = String(value ?? '');
  if (navigator.clipboard && typeof navigator.clipboard.writeText === 'function') {
    try {
      await navigator.clipboard.writeText(text);
      return true;
    } catch (e) {
      // Fall through to the legacy path; non-secure contexts leave clipboard undefined.
    }
  }
  const area = document.createElement('textarea');
  area.value = text;
  area.setAttribute('readonly', '');
  area.style.position = 'fixed';
  area.style.top = '0';
  area.style.left = '-9999px';
  document.body.append(area);
  area.select();
  area.setSelectionRange(0, area.value.length);
  let ok = false;
  try {
    ok = document.execCommand('copy') === true;
  } catch (e) {
    ok = false;
  } finally {
    area.remove();
  }
  if (!ok) throw new Error(T('action.copyFailed'));
  return true;
}

copyLog.onclick = async () => {
  try {
    await copyToClipboard(logText);
    copyLog.textContent = T('action.copied');
    setTimeout(() => { copyLog.textContent = T('action.copyLog'); }, 1200);
  } catch (e) {
    errorEl.textContent = TR(e.message);
  }
};

copyCommand.onclick = async () => {
  try {
    await copyToClipboard(jobCommand.textContent);
    copyCommand.textContent = T('action.copied');
    setTimeout(() => { copyCommand.textContent = T('action.copyCommand'); }, 1200);
  } catch (e) {
    errorEl.textContent = TR(e.message);
  }
};

function updateTopButton() {
  topBtn.classList.toggle('visible', window.scrollY > 120);
}

window.addEventListener('scroll', updateTopButton, { passive: true });
topBtn.onclick = () => window.scrollTo(0, 0);
updateTopButton();

window.addEventListener('languagechange', () => {
  if (lastJob) setJob(lastJob);
  copyLog.textContent = T('action.copyLog');
  copyCommand.textContent = T('action.copyCommand');
});

window.addEventListener('load', refreshLayout);

statusTimer = setInterval(refreshLog, 1500);
refreshLog();
refreshStatus();
