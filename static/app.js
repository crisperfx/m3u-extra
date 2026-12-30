const commandEl = document.getElementById('command');
const startBtn = document.getElementById('start');
const queueBtn = document.getElementById('queueJob');
const startQueueBtn = document.getElementById('startQueue');
const stopBtn = document.getElementById('stop');
const openLogBtn = document.getElementById('openLog');
const errorEl = document.getElementById('error');
const healthEl = document.getElementById('health');
const busyJobsEl = document.getElementById('busy-jobs');
const busyJobCount = document.getElementById('busy-job-count');
const busyJobsPagerEl = document.getElementById('busy-jobs-pager');
const finishedJobsEl = document.getElementById('finished-jobs');
const finishedJobCount = document.getElementById('finished-job-count');
const finishedJobsPagerEl = document.getElementById('finished-jobs-pager');
const queueEl = document.getElementById('queue');
const queuePanel = document.getElementById('queuePanel');
const queueCount = document.getElementById('queue-count');
const youtubeQueueEl = document.getElementById('youtube-queue');
const youtubeQueuePanel = document.getElementById('youtubeQueuePanel');
const youtubeQueueCount = document.getElementById('youtube-queue-count');
const youtubeStartQueueBtn = document.getElementById('youtube-startQueue');
const filesEl = document.getElementById('files');
const fileCount = document.getElementById('file-count');
const refreshFilesBtn = document.getElementById('refreshFiles');
const tabButtons = Array.from(document.querySelectorAll('.tab'));
const keyDbBtn = document.getElementById('keyDb');
const keyDbList = document.getElementById('keyDbList');
const keyDbError = document.getElementById('keyDbError');
const keyDbProvidersEl = document.getElementById('keyDbProviders');
const refreshKeyDbBtn = document.getElementById('refreshKeyDb');
const keyDbSearchEl = document.getElementById('keyDbSearch');
const keyDbSortEl = document.getElementById('keyDbSort');
const taskListsEl = document.getElementById('taskLists');
const filesPanelEl = document.getElementById('filesPanel');
const tabPanels = {
  ndl: document.getElementById('panel-ndl'),
  youtube: document.getElementById('panel-youtube'),
  terminal: document.getElementById('panel-terminal'),
  keys: document.getElementById('panel-keys')
};
const terminalFrame = document.getElementById('terminal-frame');
const terminalHint = document.getElementById('terminal-hint');
const terminalLinkWrap = document.getElementById('terminal-link-wrap');
const terminalLink = document.getElementById('terminal-link');

const youtubeUrlEl = document.getElementById('youtube-url');
const youtubeTitleEl = document.getElementById('youtube-title');
const youtubeQualityEl = document.getElementById('youtube-quality');
const youtubeContainerEl = document.getElementById('youtube-container');
const youtubeAudioEl = document.getElementById('youtube-audio');
const youtubeSubtitlesEl = document.getElementById('youtube-subtitles');
const youtubeSubtitleLangsEl = document.getElementById('youtube-subtitle-langs');
const youtubeSubtitleLangsField = document.getElementById('youtube-subtitle-langs-field');
const youtubeStartBtn = document.getElementById('youtube-start');
const youtubeQueueBtn = document.getElementById('youtube-queueJob');
const youtubeErrorEl = document.getElementById('youtube-error');

const NETFLIX_TV_URL = "https://www.netflix.com/tv2";

const T = (key, vars) => (window.t ? window.t(key, vars) : key);
const TP = value => (window.tp ? window.tp(value) : value);
const TR = value => (window.tr ? window.tr(value) : value);

let activeJobId = null;
let lastJobs = [];
let lastFiles = [];
let keyDbData = null;
let keyDbProviderFilter = 'all';
let keyDbSearch = '';
let keyDbSort = 'title-asc';
let activeTab = 'ndl';
let terminalLoaded = false;
let editingJobId = null;
const queueDrafts = {};
const collapsedJobs = new Set();
const jobStatuses = new Map();
let busyPage = 0;
let finishedPage = 0;
let healthOk = null;
let healthKey = 'health.connecting';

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
  if (job.status === 'interrupted') return 'err';
  return '';
}

function providerLabel(provider) {
  const labels = {
    'vrt-max': 'VRT MAX',
    netflix: 'Netflix',
    streamz: 'Streamz',
    'vtm-go': 'VTM GO',
    'play-tv': 'Play.tv',
    'prime-video': 'Prime Video',
    'disney-plus': 'Disney+',
    youtube: 'VideoHub',
    other: 'Overig'
  };
  return labels[provider] || '';
}

function providerBadge(job) {
  const label = providerLabel(job && job.provider);
  if (!label) return null;
  const badge = document.createElement('span');
  badge.className = `chip provider provider-${(job.provider || 'other').replace(/[^a-z0-9-]/g, '')}`;
  badge.textContent = label;
  badge.title = label;
  return badge;
}

async function copyText(text) {
  if (navigator.clipboard && window.isSecureContext) {
    try {
      await navigator.clipboard.writeText(text);
      return;
    } catch (e) {
      // Fall through to the legacy copy path for plain http LAN access.
    }
  }
  const area = document.createElement('textarea');
  area.value = text;
  area.setAttribute('readonly', '');
  area.style.position = 'fixed';
  area.style.opacity = '0';
  document.body.append(area);
  area.select();
  const ok = document.execCommand('copy');
  area.remove();
  if (!ok) throw new Error(T('action.copyFailed'));
}

function otpBadge(job) {
  const otp = job && job.otp;
  if (!otp || !otp.required) return null;
  if (job.status === 'done') return null;
  const wrap = document.createElement('div');
  wrap.className = 'otp-badge';
  wrap.setAttribute('role', 'status');

  const label = document.createElement('span');
  label.className = 'otp-label';
  label.textContent = T('job.otpRequired');

  const code = document.createElement('code');
  code.className = 'otp-code';
  code.textContent = otp.code || T('job.otpWaiting');

  const copy = document.createElement('button');
  copy.type = 'button';
  copy.className = 'btn tiny';
  copy.textContent = T('action.copy');
  copy.onclick = async () => {
    if (!otp.code) return;
    try {
      await copyText(otp.code);
      copy.textContent = T('action.copied');
      setTimeout(() => { copy.textContent = T('action.copy'); }, 1500);
    } catch (e) {
      showError(e.message);
    }
  };

  const link = document.createElement('a');
  link.className = 'btn tiny';
  link.href = otp.url || NETFLIX_TV_URL;
  link.target = '_blank';
  link.rel = 'noopener noreferrer';
  link.textContent = T('job.otpOpen');

  const hint = document.createElement('span');
  hint.className = 'otp-hint';
  hint.textContent = otp.code ? T('job.otpHint') : T('job.otpWaiting');

  wrap.append(label, code, copy, link, hint);
  return wrap;
}

function formatBytes(bytes) {
  if (!Number.isFinite(bytes) || bytes < 0) return '-';
  const units = ['B', 'KB', 'MB', 'GB', 'TB'];
  let i = 0;
  let value = bytes;
  while (value >= 1024 && i < units.length - 1) { value /= 1024; i++; }
  return `${value.toFixed(i ? 1 : 0)} ${units[i]}`;
}

function formatTime(seconds) {
  if (!seconds) return '-';
  return new Date(seconds * 1000).toLocaleString();
}

function showError(message) {
  errorEl.textContent = TR(message) || '';
}

async function api(path, options) {
  const response = await fetch(path, options);
  let data = null;
  try { data = await response.json(); } catch (e) { data = null; }
  if (!response.ok) throw new Error((data && data.error) || `HTTP ${response.status}`);
  return data;
}

function setActiveJob(job) {
  activeJobId = job ? job.id : null;
  openLogBtn.disabled = !job;
  stopBtn.disabled = !job;
  openLogBtn.dataset.job = job ? job.id : '';
}

async function removeJob(job) {
  if (!confirm(T('confirm.deleteJob'))) return;
  try {
    if (job.status === 'running') {
      await api(`/api/jobs/${job.id}/cancel`, { method: 'POST' });
      let removed = false;
      for (let i = 0; i < 20; i += 1) {
        await new Promise(resolve => setTimeout(resolve, 250));
        try {
          await api(`/api/jobs/${job.id}`, { method: 'DELETE' });
          removed = true;
          break;
        } catch (e) {
          if (i === 19) throw e;
        }
      }
      if (!removed) return;
    } else {
      await api(`/api/jobs/${job.id}`, { method: 'DELETE' });
    }
    await refreshJobs();
  } catch (e) {
    showError(e.message);
  }
}

function renderJobItem(job, isFinishedList) {
  const li = document.createElement('li');
  li.className = 'job';
  const top = document.createElement('div');
  top.className = 'job-top';
  if (!jobStatuses.has(job.id)) {
    if (isFinishedList || job.status !== 'running') collapsedJobs.add(job.id);
    jobStatuses.set(job.id, job.status);
  } else if (job.status === 'running' && jobStatuses.get(job.id) !== 'running' && !isFinishedList) {
    collapsedJobs.delete(job.id);
    jobStatuses.set(job.id, job.status);
  } else if (job.status !== jobStatuses.get(job.id)) {
    if (['done', 'failed', 'cancelled', 'interrupted'].includes(job.status)) collapsedJobs.add(job.id);
    jobStatuses.set(job.id, job.status);
  }
  const collapsed = collapsedJobs.has(job.id);
  const toggle = document.createElement('button');
  toggle.className = 'job-toggle';
  toggle.textContent = collapsed ? '+' : '-';
  toggle.title = T('action.toggleDetails');
  toggle.setAttribute('aria-expanded', String(!collapsed));
  toggle.onclick = () => {
    if (collapsed) collapsedJobs.delete(job.id); else collapsedJobs.add(job.id);
    renderJobs(lastJobs);
  };
  const title = document.createElement('span');
  title.className = 'job-title';
  title.textContent = job.kind === 'youtube' ? `VideoHub - ${job.title || job.url}` : (job.title || job.command);
  title.title = job.command;
  const phase = document.createElement('span');
  phase.className = `job-phase chip ${statusClass(job)}`;
  phase.textContent = phaseLabel(job);
  const pctTop = document.createElement('span');
  pctTop.className = `job-pct${job.progress == null ? '' : ' has-value'}`;
  pctTop.textContent = job.progress == null ? T('common.dash') : `${job.progress}%`;
  const provider = providerBadge(job);
  top.append(toggle, title);
  if (provider) top.append(provider);
  top.append(phase, pctTop);
  const details = document.createElement('div');
  details.className = 'job-details';
  details.hidden = collapsed;
  const drm = job.drm || null;
  if (drm) {
    const row = document.createElement('div');
    row.className = 'drm-status-row';
    const mk = (label, state) => {
      const item = document.createElement('span');
      item.className = `drm-chip ${state || 'skip'}`;
      const icon = document.createElement('span');
      icon.className = 'drm-icon';
      icon.textContent = state === 'ok' ? '\u2714' : state === 'fail' ? '\u2716' : '\u2013';
      const text = document.createElement('span');
      text.textContent = label;
      item.append(icon, text);
      return item;
    };
    const keyCount = Math.max(Number(drm.keys) || 0, (job.keys || []).length);
    const overall = (drm.widevine === 'ok' || drm.playready === 'ok' || keyCount > 0)
      ? 'ok'
      : ((drm.widevine === 'fail' || drm.playready === 'fail') ? 'fail' : 'skip');
    row.append(mk('DRM', overall), mk('Widevine', drm.widevine), mk('PlayReady', drm.playready));
    const keysChip = document.createElement('span');
    keysChip.className = `drm-chip keys ${keyCount > 0 ? 'ok' : 'fail'}`;
    const kIcon = document.createElement('span');
    kIcon.className = 'drm-icon';
    kIcon.textContent = keyCount > 0 ? '\u2714' : '\u2716';
    const kText = document.createElement('span');
    kText.textContent = `${T('job.keys')}: ${keyCount}`;
    keysChip.append(kIcon, kText);
    row.append(keysChip);
    details.append(row);
  }
  const meta = document.createElement('div');
  meta.className = 'job-meta';
  const time = document.createElement('span');
  time.textContent = formatTime(job.created);
  meta.append(time);
  if (job.detail) {
    const detail = document.createElement('span');
    detail.className = 'job-detail';
    detail.textContent = job.detail.length > 60 ? `${job.detail.slice(0, 60)}...` : job.detail;
    detail.title = job.detail;
    meta.append(detail);
  }
  const mini = document.createElement('span');
  mini.className = 'mini';
  const fill = document.createElement('i');
  fill.style.width = `${job.progress == null ? 0 : job.progress}%`;
  mini.append(fill);
  meta.append(mini);
  const actions = document.createElement('div');
  actions.className = 'job-actions';
  if (job.status !== 'queued') {
    const logBtn = document.createElement('button');
    logBtn.className = 'btn tiny';
    logBtn.textContent = T('action.log');
    logBtn.onclick = () => window.open(`/log/${job.id}`, '_blank');
    actions.append(logBtn);
  }
  if (job.status === 'running') {
    const stopJobBtn = document.createElement('button');
    stopJobBtn.className = 'btn tiny danger';
    stopJobBtn.textContent = T('action.stop');
    stopJobBtn.onclick = async () => {
      try { await api(`/api/jobs/${job.id}/cancel`, { method: 'POST' }); await refreshJobs(); }
      catch (e) { showError(e.message); }
    };
    actions.append(stopJobBtn);
  }
  if (job.status === 'failed' || job.status === 'interrupted') {
    const retryBtn = document.createElement('button');
    retryBtn.className = 'btn tiny';
    retryBtn.textContent = T('action.retry');
    retryBtn.onclick = async () => {
      retryBtn.disabled = true;
      try {
        await api(`/api/jobs/${job.id}/retry`, { method: 'POST' });
        await refreshJobs();
      } catch (e) {
        showError(e.message);
        retryBtn.disabled = false;
      }
    };
    actions.append(retryBtn);
  }
  const delBtn = document.createElement('button');
  delBtn.className = 'btn tiny danger';
  delBtn.textContent = T('action.delete');
  delBtn.onclick = () => removeJob(job);
  actions.append(delBtn);
  meta.append(actions);
  details.append(meta);
  const streamBlock = window.renderSelectedStreams ? window.renderSelectedStreams(job) : null;
  if (streamBlock) details.append(streamBlock);
  const activeBlock = window.renderActiveStream ? window.renderActiveStream(job) : null;
  if (activeBlock) details.append(activeBlock);
  const progressBlock = window.renderStreamProgress ? window.renderStreamProgress(job) : null;
  if (progressBlock) details.append(progressBlock);
  const otpBlock = otpBadge(job);
  if (otpBlock) li.append(otpBlock);
  li.append(top, details);
  return li;
}

function renderPager(el, total, page, pageSize, onPage) {
  if (!el) return;
  el.innerHTML = '';
  const totalPages = Math.max(1, Math.ceil(total / pageSize));
  if (totalPages <= 1) return;
  const prev = document.createElement('button');
  prev.className = 'btn tiny';
  prev.type = 'button';
  prev.textContent = '‹';
  prev.disabled = page <= 0;
  prev.onclick = () => onPage(page - 1);
  const info = document.createElement('span');
  info.className = 'pager-info';
  info.textContent = `${page + 1} / ${totalPages}`;
  const next = document.createElement('button');
  next.className = 'btn tiny';
  next.type = 'button';
  next.textContent = '›';
  next.disabled = page >= totalPages - 1;
  next.onclick = () => onPage(page + 1);
  el.append(prev, info, next);
}

function paginate(all, page, pageSize) {
  const totalPages = Math.max(1, Math.ceil(all.length / pageSize));
  const clamped = Math.min(Math.max(page, 0), totalPages - 1);
  return { items: all.slice(clamped * pageSize, clamped * pageSize + pageSize), page: clamped, totalPages };
}

function renderJobs(jobs) {
  const maxTasks = (window.__maxTasksSetting != null ? window.__maxTasksSetting : 5);
  const kind = activeTab === 'youtube' ? 'youtube' : 'ndl';
  const list = jobs.filter(j => (j.kind || 'ndl') === kind);
  const busyAll = list.filter(j => ['running', 'queued', 'needs_selection'].includes(j.status));
  const finishedAll = list.filter(j => ['done', 'failed', 'cancelled', 'interrupted'].includes(j.status));
  const busy = paginate(busyAll, busyPage, maxTasks);
  const finished = paginate(finishedAll, finishedPage, maxTasks);
  busyPage = busy.page;
  finishedPage = finished.page;
  busyJobsEl.innerHTML = '';
  finishedJobsEl.innerHTML = '';
  busyJobCount.textContent = busyAll.length ? `(${busyAll.length})` : '';
  finishedJobCount.textContent = finishedAll.length ? `(${finishedAll.length})` : '';
  if (!busy.items.length) busyJobsEl.innerHTML = `<li class="empty">${T('empty.noJobs')}</li>`;
  else {
    for (const job of busy.items) {
      busyJobsEl.appendChild(renderJobItem(job, false));
    }
  }
  if (!finished.items.length) finishedJobsEl.innerHTML = `<li class="empty">${T('empty.noJobs')}</li>`;
  else {
    for (const job of finished.items) {
      finishedJobsEl.appendChild(renderJobItem(job, true));
    }
  }
  renderPager(busyJobsPagerEl, busyAll.length, busyPage, maxTasks, (page) => {
    busyPage = page;
    renderJobs(lastJobs);
  });
  renderPager(finishedJobsPagerEl, finishedAll.length, finishedPage, maxTasks, (page) => {
    finishedPage = page;
    renderJobs(lastJobs);
  });
}

const QUEUE_FIELDS = [
  ['video', 'stream.video'],
  ['audio', 'stream.audio'],
  ['subtitle', 'stream.subtitle']
];

function parseExternalSubtitleInput(value) {
  return [...new Set(String(value || '')
    .split(/[,\s]+/)
    .map(item => item.trim().toLowerCase())
    .filter(Boolean))];
}

const LANGUAGE_ALIASES = Object.freeze({
  nl: 'nl', nld: 'nl', dut: 'nl', 'nl-nl': 'nl',
  'nl-be': 'nl-be', vlaams: 'nl-be', flemish: 'nl-be',
  en: 'en', eng: 'en',
  fr: 'fr', fra: 'fr', fre: 'fr',
  de: 'de', deu: 'de', ger: 'de',
  es: 'es', spa: 'es',
  it: 'it', ita: 'it',
  pt: 'pt', por: 'pt',
  ja: 'ja', jpn: 'ja',
  ko: 'ko', kor: 'ko',
  zh: 'zh', zho: 'zh', chi: 'zh',
  ru: 'ru', rus: 'ru',
  ar: 'ar', ara: 'ar',
  hi: 'hi', hin: 'hi'
});

const LANGUAGE_PATTERNS = Object.freeze({
  nl: ['^nl$', '^nld$', '^dut$', '^nl-NL$'],
  'nl-be': ['^nl-BE$'],
  en: ['^en(-[A-Za-z0-9]+)?$', '^eng$'],
  fr: ['^fr(-[A-Za-z0-9]+)?$', '^fra$', '^fre$'],
  de: ['^de(-[A-Za-z0-9]+)?$', '^deu$', '^ger$'],
  es: ['^es(-[A-Za-z0-9]+)?$', '^spa$'],
  it: ['^it(-[A-Za-z0-9]+)?$', '^ita$'],
  pt: ['^pt(-[A-Za-z0-9]+)?$', '^por$'],
  ja: ['^ja(-[A-Za-z0-9]+)?$', '^jpn$'],
  ko: ['^ko(-[A-Za-z0-9]+)?$', '^kor$'],
  zh: ['^zh(-[A-Za-z0-9]+)?$', '^zho$', '^chi$'],
  ru: ['^ru(-[A-Za-z0-9]+)?$', '^rus$'],
  ar: ['^ar(-[A-Za-z0-9]+)?$', '^ara$'],
  hi: ['^hi(-[A-Za-z0-9]+)?$', '^hin$']
});

const LANGUAGE_PATTERN_OWNERS = (() => {
  const owners = {};
  for (const [code, patterns] of Object.entries(LANGUAGE_PATTERNS)) {
    for (const pattern of patterns) owners[pattern] = code;
  }
  return Object.freeze(owners);
})();

function canonicalLanguageCode(value) {
  const code = String(value || '').trim().toLowerCase();
  if (!code) return '';
  return LANGUAGE_ALIASES[code] || LANGUAGE_ALIASES[code.split('-', 1)[0]] || '';
}

function decodeLanguageSelector(value) {
  const text = String(value || '').trim();
  if (!text || text === 'for=all') {
    return { supported: true, canonical: new Set(), extra: [], modifier: '' };
  }
  const match = text.match(/^lang=(.*?)(:for=(?:best\d*|worst\d*|all))?$/i);
  if (!match) {
    return { supported: false, canonical: new Set(), extra: [], modifier: '' };
  }
  const canonical = new Set();
  const extra = [];
  for (const raw of match[1].split('|')) {
    const pattern = raw.trim();
    if (!pattern) continue;
    const owner = LANGUAGE_PATTERN_OWNERS[pattern];
    if (owner) {
      canonical.add(owner);
      continue;
    }
    const exact = pattern.match(/^\^([A-Za-z]{2,3}(-[A-Za-z0-9]+)?)\$$/);
    if (!exact) {
      return { supported: false, canonical: new Set(), extra: [], modifier: '' };
    }
    const mapped = canonicalLanguageCode(exact[1]);
    if (mapped) canonical.add(mapped);
    else extra.push(exact[1]);
  }
  return { supported: true, canonical, extra, modifier: match[2] || '' };
}

function availableQueueStreamItems(job, kind) {
  const streams = job.streams || {};
  const selected = (streams[kind] || []).filter(item => item.track != null);
  const available = ((streams.available_streams || {})[kind] || []).filter(item => item.track != null);
  return available.length ? available : selected;
}

function configuredQueueStreamItems(job, kind) {
  return ((job.streams || {})[kind] || []).filter(item => item.track != null);
}

function queueStreamKey(kind, item) {
  const raw = String((item && item.raw) || '').trim();
  if (raw) return `${kind}|${raw}`;
  return [kind, item && item.track, item && item.resolution, item && item.language_code,
    item && item.language, item && item.details, item && item.name]
    .map(value => String(value == null ? '' : value)).join('|');
}

function queueStreamTrackLookup(job, kind) {
  const lookup = new Map();
  for (const item of [...availableQueueStreamItems(job, kind), ...configuredQueueStreamItems(job, kind)]) {
    if (item.track == null) continue;
    lookup.set(queueStreamKey(kind, item), String(item.track));
  }
  return lookup;
}

function selectedTrackIds(job, kind, items) {
  const text = String((job.selectors || {})[kind] || '').trim();
  const idMatch = text.match(/id=\^\(([^)]+)\)\$/);
  if (idMatch) {
    const ids = new Set(idMatch[1].split('|').map(value => value.replace(/\\/g, '')));
    return items.filter(item => ids.has(String(item.track))).map(item => String(item.track));
  }
  const selected = ((job.streams || {})[kind] || []).filter(item => item.track != null);
  if (selected.length) {
    const ids = new Set(selected.map(item => String(item.track)));
    return items.filter(item => ids.has(String(item.track))).map(item => String(item.track));
  }
  if (!text || text === 'for=all') return items.map(item => String(item.track));
  const language = decodeLanguageSelector(text);
  if (language.supported && (language.canonical.size || language.extra.length)) {
    const wanted = new Set([...language.canonical, ...language.extra.map(code => code.toLowerCase())]);
    return items.filter(item => {
      const code = String(item.language_code || '').toLowerCase();
      const language = String(item.language || '').toLowerCase();
      const canonicalCode = canonicalLanguageCode(code);
      const canonicalName = canonicalLanguageCode(language);
      return wanted.has(canonicalCode) || wanted.has(canonicalName) || wanted.has(code) || wanted.has(language);
    }).map(item => String(item.track));
  }
  const resolution = text.match(/^res=\^([0-9]{3,4}[xX][0-9]{3,4})\$$/);
  if (resolution) {
    const wanted = resolution[1].toLowerCase();
    return items.filter(item => String(item.resolution || '').toLowerCase() === wanted).map(item => String(item.track));
  }
  return items.map(item => String(item.track));
}

function streamDisplay(kind, stream) {
  const main = kind === 'video'
    ? (stream.resolution || stream.name || T('stream.video'))
    : ((stream.language ? `${stream.language}${stream.language_code ? ` (${stream.language_code})` : ''}` : stream.name) || T('common.unknown'));
  const bits = [];
  if (stream.details) bits.push(stream.details);
  if (stream.track) bits.push(`${T('stream.track')} ${stream.track}`);
  return bits.length ? `${main} · ${bits.join(' · ')}` : main;
}

function initialTracks(job) {
  const result = {};
  for (const [kind] of QUEUE_FIELDS) {
    result[kind] = configuredQueueStreamItems(job, kind).map(item => queueStreamKey(kind, item));
  }
  return result;
}

function buildQueueEditor(job) {
  const wrap = document.createElement('div');
  wrap.className = 'queue-editor';
  const heading = document.createElement('div');
  heading.className = 'queue-editor-title';
  heading.textContent = T('edit.title');
  wrap.append(heading);
  if (job.status === 'needs_selection') {
    const probeHint = document.createElement('div');
    probeHint.className = 'edit-hint';
    probeHint.textContent = T('edit.probeHint');
    wrap.append(probeHint);
  }

  const hasTracks = QUEUE_FIELDS.some(([kind]) => availableQueueStreamItems(job, kind).length > 0);
  const draft = queueDrafts[job.id] || (hasTracks
    ? { mode: 'tracks', tracks: initialTracks(job) }
    : { mode: 'selector', ...(job.selectors || {}) });
  if (!draft.all) draft.all = {};
  if (draft.showAll == null) draft.showAll = false;
  if (draft.external_subtitles == null) {
    draft.external_subtitles = [...new Set((job.external_subtitles || [])
      .map(item => String(item.languageCode || '').trim())
      .filter(Boolean))].join(', ');
  }
  queueDrafts[job.id] = draft;

  const quick = document.createElement('div');
  quick.className = 'track-quick';
  const availableTotal = QUEUE_FIELDS.reduce((total, [kind]) => total + availableQueueStreamItems(job, kind).length, 0);
  const configuredTotal = QUEUE_FIELDS.reduce((total, [kind]) => total + configuredQueueStreamItems(job, kind).length, 0);
  if (job.engine === 'unshackle' && availableTotal > configuredTotal) {
    draft.showAll = true;
  }
  if (job.engine === 'unshackle') {
    if (job.status === 'queued' || job.status === 'needs_selection') {
      const moreBtn = document.createElement('button');
      moreBtn.type = 'button';
      moreBtn.className = 'btn tiny subtle';
      moreBtn.textContent = T('action.moreStreams');
      moreBtn.onclick = async () => {
        moreBtn.disabled = true;
        try {
          await api(`/api/jobs/${job.id}/more-streams`, { method: 'POST' });
          delete queueDrafts[job.id];
          editingJobId = null;
          await refreshJobs();
        } catch (e) {
          showError(e.message);
          moreBtn.disabled = false;
        }
      };
      quick.append(moreBtn);
    }
  } else if (draft.mode === 'tracks' && availableTotal > configuredTotal) {
    const moreBtn = document.createElement('button');
    moreBtn.type = 'button';
    moreBtn.className = `btn tiny subtle${draft.showAll ? ' active' : ''}`;
    moreBtn.textContent = T(draft.showAll ? 'action.lessStreams' : 'action.moreStreams');
    moreBtn.setAttribute('aria-pressed', String(draft.showAll));
    moreBtn.onclick = () => {
      draft.showAll = !draft.showAll;
      queueDrafts[job.id] = draft;
      renderQueue(lastJobs);
    };
    quick.append(moreBtn);
  }
  for (const [kind, labelKey] of [['audio', 'action.allAudio'], ['subtitle', 'action.allSubs']]) {
    const active = draft.mode === 'tracks' ? !!draft.all[kind] : draft[kind] === 'for=all';
    const btn = document.createElement('button');
    btn.type = 'button';
    btn.className = `btn tiny subtle${active ? ' active' : ''}`;
    btn.textContent = T(labelKey);
    btn.setAttribute('aria-pressed', String(active));
    btn.onclick = () => {
      if (draft.mode === 'tracks') {
        draft.all[kind] = !draft.all[kind];
      } else {
        draft[kind] = draft[kind] === 'for=all' ? '' : 'for=all';
      }
      queueDrafts[job.id] = draft;
      renderQueue(lastJobs);
    };
    quick.append(btn);
  }
  wrap.append(quick);

  const externalField = document.createElement('label');
  externalField.className = 'queue-field';
  const externalLabel = document.createElement('span');
  externalLabel.textContent = T('edit.externalSubs');
  const externalInput = document.createElement('input');
  externalInput.type = 'text';
  externalInput.value = draft.external_subtitles || '';
  externalInput.placeholder = T('edit.externalSubsPlaceholder');
  externalInput.oninput = () => {
    draft.external_subtitles = externalInput.value;
    queueDrafts[job.id] = draft;
  };
  externalField.append(externalLabel, externalInput);
  wrap.append(externalField);

  if (draft.mode === 'tracks' && hasTracks) {
    const hint = document.createElement('div');
    hint.className = 'edit-hint';
    hint.textContent = T('edit.hint');
    wrap.append(hint);
    let renderedGroups = 0;
    for (const [kind, labelKey] of QUEUE_FIELDS) {
      const items = draft.showAll ? availableQueueStreamItems(job, kind) : configuredQueueStreamItems(job, kind);
      if (!items.length) continue;
      if (!draft.tracks) draft.tracks = {};
      if (!Array.isArray(draft.tracks[kind])) draft.tracks[kind] = initialTracks(job)[kind] || [];
      renderedGroups += 1;
      const group = document.createElement('div');
      group.className = 'track-group';
      const label = document.createElement('div');
      label.className = 'track-group-title';
      label.textContent = T(labelKey);
      group.append(label);
      if (draft.all[kind]) {
        const allNote = document.createElement('div');
        allNote.className = 'edit-hint';
        allNote.textContent = T('edit.allHint');
        group.append(allNote);
      }
      for (const item of items) {
        const id = queueStreamKey(kind, item);
        const row = document.createElement('label');
        row.className = 'track-row';
        const box = document.createElement('input');
        box.type = 'checkbox';
        box.checked = !!draft.all[kind] || draft.tracks[kind].includes(id);
        box.onchange = () => {
          const values = new Set(draft.all[kind] ? items.map(item => queueStreamKey(kind, item)) : draft.tracks[kind]);
          draft.all[kind] = false;
          if (box.checked) values.add(id); else values.delete(id);
          draft.tracks[kind] = [...values];
          queueDrafts[job.id] = draft;
          renderQueue(lastJobs);
        };
        const text = document.createElement('span');
        text.textContent = streamDisplay(kind, item);
        row.append(box, text);
        group.append(row);
      }
      wrap.append(group);
    }
    if (!renderedGroups) {
      const empty = document.createElement('div');
      empty.className = 'edit-hint';
      empty.textContent = T('edit.noConfigured');
      wrap.append(empty);
    }
  } else {
    draft.mode = 'selector';
    const fields = document.createElement('div');
    fields.className = 'queue-fields';
    for (const [key, labelKey] of QUEUE_FIELDS) {
      const field = document.createElement('label');
      field.className = 'queue-field';
      const label = document.createElement('span');
      label.textContent = T(labelKey);
      const input = document.createElement('input');
      input.type = 'text';
      input.value = draft[key] || '';
      input.placeholder = T('edit.placeholder');
      input.oninput = () => {
        draft[key] = input.value;
        queueDrafts[job.id] = draft;
      };
      field.append(label, input);
      fields.append(field);
    }
    wrap.append(fields);
  }

  const actions = document.createElement('div');
  actions.className = 'queue-actions';
  const saveBtn = document.createElement('button');
  saveBtn.className = 'btn tiny primary';
  saveBtn.textContent = T('action.save');
  saveBtn.onclick = async () => {
    saveBtn.disabled = true;
    const payload = draft.mode === 'tracks'
      ? {
          tracks: Object.fromEntries(QUEUE_FIELDS
            .filter(([kind]) => Array.isArray((draft.tracks || {})[kind]))
            .map(([kind]) => {
              const lookup = queueStreamTrackLookup(job, kind);
              const tracks = [];
              for (const key of draft.tracks[kind]) {
                const track = lookup.get(key);
                if (track != null && !tracks.includes(track)) tracks.push(track);
              }
              return [kind, tracks];
            })),
          selectors: Object.fromEntries(
            ['audio', 'subtitle']
              .filter(kind => draft.all[kind])
              .map(kind => [kind, 'for=all'])
          )
        }
      : Object.fromEntries(QUEUE_FIELDS.map(([kind]) => [kind, draft[kind] || '']));
    payload.external_subtitles = parseExternalSubtitleInput(draft.external_subtitles);
    try {
      await api(`/api/jobs/${job.id}/streams`, {
        method: 'POST',
        headers: { 'Content-Type': 'application/json' },
        body: JSON.stringify(payload)
      });
      delete queueDrafts[job.id];
      editingJobId = null;
      await refreshJobs();
    } catch (e) {
      showError(e.message);
      saveBtn.disabled = false;
    }
  };
  const cancelBtn = document.createElement('button');
  cancelBtn.className = 'btn tiny subtle';
  cancelBtn.textContent = T('action.cancel');
  cancelBtn.onclick = () => {
    delete queueDrafts[job.id];
    editingJobId = null;
    renderQueue(lastJobs);
  };
  actions.append(saveBtn, cancelBtn);
  wrap.append(actions);
  return wrap;
}

function buildYoutubeQueueEditor(job) {
  const wrap = document.createElement('div');
  wrap.className = 'queue-editor';
  const heading = document.createElement('div');
  heading.className = 'queue-editor-title';
  heading.textContent = T('youtube.editOptions');
  const hint = document.createElement('div');
  hint.className = 'edit-hint';
  hint.textContent = T('youtube.queueEditHint');
  wrap.append(heading, hint);

  const options = job.youtube || {};
  const draft = {
    title: job.title || '',
    quality: options.quality || 'best',
    audio: options.audio || 'best',
    subtitles: options.subtitles || 'none',
    subtitle_langs: options.subtitle_langs || 'nl.*,en.*',
    container: options.container || 'mkv'
  };
  const fields = document.createElement('div');
  fields.className = 'queue-fields';

  function field(labelKey) {
    const label = document.createElement('label');
    label.className = 'queue-field';
    const text = document.createElement('span');
    text.textContent = T(labelKey);
    label.append(text);
    fields.append(label);
    return label;
  }

  function addInput(labelKey, key) {
    const label = field(labelKey);
    const input = document.createElement('input');
    input.type = 'text';
    input.value = draft[key];
    input.oninput = () => { draft[key] = input.value; };
    label.append(input);
    return input;
  }

  function addSelect(labelKey, key, entries) {
    const label = field(labelKey);
    const select = document.createElement('select');
    for (const [value, text] of entries) {
      const option = document.createElement('option');
      option.value = value;
      option.textContent = text;
      select.append(option);
    }
    select.value = draft[key];
    select.onchange = () => { draft[key] = select.value; };
    label.append(select);
    return select;
  }

  addInput('youtube.title', 'title');
  addSelect('youtube.quality', 'quality', [
    ['best', T('youtube.best')],
    ['2160', '2160p'],
    ['1440', '1440p'],
    ['1080', '1080p'],
    ['720', '720p'],
    ['480', '480p'],
    ['360', '360p'],
    ['audio', T('youtube.audioOnly')]
  ]);
  addSelect('youtube.audio', 'audio', [
    ['best', T('youtube.audioBest')],
    ['all', T('youtube.audioAll')]
  ]);
  const subtitleSelect = addSelect('youtube.subtitles', 'subtitles', [
    ['none', T('youtube.subtitlesNone')],
    ['embed', T('youtube.subtitlesEmbed')],
    ['all', T('youtube.subtitlesAll')]
  ]);
  const langsInput = addInput('youtube.subtitleLangs', 'subtitle_langs');
  const langsField = langsInput.closest('.queue-field');
  const syncLangs = () => { langsField.hidden = draft.subtitles !== 'embed'; };
  subtitleSelect.addEventListener('change', syncLangs);
  syncLangs();
  addSelect('youtube.container', 'container', [['mkv', 'MKV'], ['mp4', 'MP4']]);
  wrap.append(fields);

  const actions = document.createElement('div');
  actions.className = 'queue-actions';
  const saveBtn = document.createElement('button');
  saveBtn.className = 'btn tiny primary';
  saveBtn.textContent = T('action.save');
  saveBtn.onclick = async () => {
    saveBtn.disabled = true;
    try {
      await api(`/api/jobs/${job.id}/youtube`, {
        method: 'POST',
        headers: { 'Content-Type': 'application/json' },
        body: JSON.stringify(draft)
      });
      editingJobId = null;
      await refreshJobs();
    } catch (e) {
      showError(e.message);
      saveBtn.disabled = false;
    }
  };
  const cancelBtn = document.createElement('button');
  cancelBtn.className = 'btn tiny subtle';
  cancelBtn.textContent = T('action.cancel');
  cancelBtn.onclick = () => {
    editingJobId = null;
    renderQueue(lastJobs);
  };
  actions.append(saveBtn, cancelBtn);
  wrap.append(actions);
  return wrap;
}

function renderQueueList(jobs, kind, panel, listEl, countEl) {
  const waiting = jobs.filter(job => (job.kind || 'ndl') === kind && (job.status === 'queued' || job.status === 'needs_selection'));
  if (!panel || !listEl || !countEl) return;
  panel.hidden = activeTab !== kind || waiting.length === 0;
  countEl.textContent = waiting.length ? `(${waiting.length})` : '';
  listEl.innerHTML = '';
  for (const job of waiting) {
    const li = document.createElement('li');
    li.className = 'queue-item';
    const row = document.createElement('div');
    row.className = 'queue-row';
    const title = document.createElement('span');
    title.className = 'queue-title';
    title.textContent = kind === 'youtube' ? (job.title || job.url) : (job.title || job.command);
    title.title = job.command;
    const phase = document.createElement('span');
    phase.className = `job-phase chip ${statusClass(job)}`;
    phase.textContent = phaseLabel(job);
    const removeBtn = document.createElement('button');
    removeBtn.className = 'btn tiny danger';
    removeBtn.textContent = T('action.removeQueue');
    removeBtn.onclick = async () => {
      removeBtn.disabled = true;
      try {
        await api(`/api/jobs/${job.id}`, { method: 'DELETE' });
        delete queueDrafts[job.id];
        if (editingJobId === job.id) editingJobId = null;
        await refreshJobs();
      } catch (e) {
        showError(e.message);
        removeBtn.disabled = false;
      }
    };
    row.append(title);
    const provider = providerBadge(job);
    if (provider) row.append(provider);
    row.append(phase);
    const editBtn = document.createElement('button');
    editBtn.className = 'btn tiny subtle';
    editBtn.textContent = kind === 'youtube' ? T('youtube.editAction') : T('action.editStreams');
    editBtn.onclick = () => {
      editingJobId = editingJobId === job.id ? null : job.id;
      renderQueue(lastJobs);
    };
    row.append(editBtn);
    row.append(removeBtn);
    li.append(row);
    const otpBlock = otpBadge(job);
    if (otpBlock) li.append(otpBlock);
    if (editingJobId === job.id) {
      li.append(kind === 'youtube' ? buildYoutubeQueueEditor(job) : buildQueueEditor(job));
    }
    listEl.append(li);
  }
}

function renderQueue(jobs) {
  renderQueueList(jobs, 'ndl', queuePanel, queueEl, queueCount);
  renderQueueList(jobs, 'youtube', youtubeQueuePanel, youtubeQueueEl, youtubeQueueCount);
}

function renderFiles(files) {
  const fileKind = activeTab === 'youtube' ? 'youtube' : 'ndl';
  const visible = files.filter(file => (file.kind || 'ndl') === fileKind);
  filesEl.innerHTML = '';
  fileCount.textContent = visible.length ? `(${visible.length})` : '';
  if (!visible.length) {
    filesEl.innerHTML = `<li class="empty">${T('empty.noFiles')}</li>`;
    return;
  }
  for (const file of visible) {
    const li = document.createElement('li');
    const row = document.createElement('div');
    row.className = 'file-row';
    const name = document.createElement('a');
    name.className = 'name';
    const url = file.name.split('/').map(encodeURIComponent).join('/');
    name.href = `/api/files/${url}`;
    name.textContent = file.name;
    name.title = file.name;
    const size = document.createElement('span');
    size.className = 'size';
    size.textContent = formatBytes(file.size);
    const remove = document.createElement('button');
    remove.className = 'btn tiny danger';
    remove.textContent = T('action.delete');
    remove.onclick = async () => {
      if (!confirm(T('confirm.deleteFile', { name: file.name }))) return;
      try { await api(`/api/files/${url}`, { method: 'DELETE' }); await refreshFiles(); }
      catch (e) { showError(e.message); }
    };
    row.append(name, size, remove);
    li.append(row);
    filesEl.append(li);
  }
}

async function refreshJobs() {
  try {
    const jobs = await api('/api/jobs');
    lastJobs = jobs;
    renderJobs(jobs);
    if (!editingJobId) renderQueue(jobs);
    setActiveJob(jobs.find(job => job.status === 'running') || null);
  } catch (e) {
    showError(e.message);
  }
}

async function refreshFiles() {
  try {
    lastFiles = await api('/api/files');
    renderFiles(lastFiles);
  } catch (e) { showError(e.message); }
}

async function submitJob(queue) {
  showError('');
  const command = commandEl.value.trim();
  if (!command) { showError(T('error.pasteCommand')); return; }
  const isMobile = window.matchMedia('(max-width: 720px)').matches;
  startBtn.disabled = true;
  queueBtn.disabled = true;
  try {
    await api('/api/jobs', {
      method: 'POST',
      headers: { 'Content-Type': 'application/json' },
      body: JSON.stringify({ command, queue })
    });
    await refreshJobs();
    if (isMobile && busyJobsEl) busyJobsEl.scrollIntoView({ behavior: 'smooth', block: 'start' });
  } catch (e) {
    showError(e.message);
  } finally {
    startBtn.disabled = false;
    queueBtn.disabled = false;
  }
}

startBtn.onclick = () => submitJob(false);
queueBtn.onclick = () => submitJob(true);

function showYoutubeError(message) {
  if (youtubeErrorEl) youtubeErrorEl.textContent = message || '';
}

async function ensureTerminal() {
  if (terminalLoaded || !terminalFrame || !terminalHint) return;
  try {
    const config = await api('/api/terminal/config');
    if (!config.enabled) {
      terminalHint.textContent = T('terminal.disabled');
      terminalHint.hidden = false;
      return;
    }
    const url = config.url || `${window.location.protocol}//${window.location.hostname}:${config.port || 7681}/`;
    terminalFrame.src = url;
    terminalFrame.hidden = false;
    if (terminalLink && terminalLinkWrap) {
      terminalLink.href = url;
      terminalLink.textContent = url;
      terminalLinkWrap.hidden = false;
    }
    terminalLoaded = true;
  } catch (e) {
    terminalHint.textContent = e.message;
    terminalHint.hidden = false;
  }
}

function providerOrderIndex(provider) {
  const order = ['netflix', 'streamz', 'vtm-go', 'play-tv', 'prime-video', 'disney-plus', 'vrt-max', 'youtube', 'other'];
  return order.indexOf(provider) !== -1 ? order.indexOf(provider) : order.length;
}

function providerMatches(item, provider) {
  return String((item && item.provider) || 'other') === provider;
}

function sortKeyDbTitles(entries, provider) {
  const needle = String(keyDbSearch || '').trim().toLowerCase();
  let sorted = entries.slice().map(entry => {
    const keys = (entry && entry.keys) || [];
    return { ...entry, keys: keys.slice() };
  });

  if (provider !== 'all') {
    sorted = sorted
      .filter(entry => (entry.keys || []).some(item => providerMatches(item, provider)))
      .map(entry => ({
        ...entry,
        keys: (entry.keys || []).filter(item => providerMatches(item, provider)),
      }));
  }

  if (needle) {
    sorted = sorted
      .map(entry => {
        const title = String((entry && entry.title) || '');
        const titleMatch = title.toLowerCase().includes(needle);
        const keys = (entry.keys || []).filter(item => {
          if (titleMatch) return true;
          const hay = [
            item && item.kid,
            item && item.key,
            item && item.manifest,
            item && item.provider,
            providerLabel(String((item && item.provider) || 'other')),
          ].map(value => String(value || '').toLowerCase()).join(' ');
          return hay.includes(needle);
        });
        return { ...entry, keys };
      })
      .filter(entry => (entry.keys || []).length > 0 || String((entry && entry.title) || '').toLowerCase().includes(needle));
  }

  const byTitle = (a, b) => String(a.title || '').localeCompare(String(b.title || ''), undefined, { sensitivity: 'base' });
  const byProvider = (a, b) => {
    const pa = providerOrderIndex(String((a.keys[0] && a.keys[0].provider) || 'other'));
    const pb = providerOrderIndex(String((b.keys[0] && b.keys[0].provider) || 'other'));
    if (pa !== pb) return pa - pb;
    return byTitle(a, b);
  };
  const byKeys = (a, b) => ((a.keys || []).length - (b.keys || []).length) || byTitle(a, b);

  if (keyDbSort === 'title-desc') sorted.sort((a, b) => byTitle(b, a));
  else if (keyDbSort === 'keys-desc') sorted.sort((a, b) => byKeys(b, a));
  else if (keyDbSort === 'keys-asc') sorted.sort((a, b) => byKeys(a, b));
  else if (keyDbSort === 'provider') sorted.sort(byProvider);
  else sorted.sort(byTitle);

  return sorted;
}

function renderKeyDbProviders(data) {
  if (!keyDbProvidersEl) return;
  keyDbProvidersEl.textContent = '';
  const titles = Array.isArray(data && data.titles) ? data.titles : [];
  const providers = new Set(['all']);
  titles.forEach(entry => {
    (entry.keys || []).forEach(item => {
      const p = String((item && item.provider) || 'other');
      if (p) providers.add(p);
    });
  });
  const order = ['netflix', 'streamz', 'vtm-go', 'play-tv', 'prime-video', 'disney-plus', 'vrt-max', 'youtube', 'other'];
  const sorted = [...providers].filter(p => p !== 'all').sort((a, b) => providerOrderIndex(a) - providerOrderIndex(b) || a.localeCompare(b));

  const allBtn = document.createElement('button');
  allBtn.type = 'button';
  allBtn.className = `btn subtle key-db-filter${keyDbProviderFilter === 'all' ? ' active' : ''}`;
  allBtn.textContent = T('keyDb.all');
  allBtn.title = T('keyDb.all');
  allBtn.onclick = () => {
    keyDbProviderFilter = 'all';
    renderKeyDb(keyDbData);
  };
  keyDbProvidersEl.append(allBtn);

  sorted.forEach(provider => {
    const btn = document.createElement('button');
    btn.type = 'button';
    btn.className = `btn subtle key-db-filter${keyDbProviderFilter === provider ? ' active' : ''}`;
    btn.textContent = providerLabel(provider);
    btn.title = providerLabel(provider);
    btn.onclick = () => {
      keyDbProviderFilter = provider;
      renderKeyDb(keyDbData);
    };
    keyDbProvidersEl.append(btn);
  });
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

const KEY_DB_COPY_ICON = '<svg viewBox="0 0 16 16" width="13" height="13" aria-hidden="true" fill="none" stroke="currentColor" stroke-width="1.4"><rect x="5" y="5" width="9" height="9" rx="1.5"/><path d="M11 5V3.5A1.5 1.5 0 0 0 9.5 2h-6A1.5 1.5 0 0 0 2 3.5v6A1.5 1.5 0 0 0 3.5 11H5"/></svg>';

function keyDbCopyButton(value, label) {
  const btn = document.createElement('button');
  btn.type = 'button';
  btn.className = 'btn subtle tiny key-db-copy';
  btn.title = label;
  btn.setAttribute('aria-label', label);
  btn.innerHTML = KEY_DB_COPY_ICON;
  btn.addEventListener('click', async () => {
    try {
      await copyToClipboard(value);
      btn.title = T('action.copied');
      btn.textContent = T('action.copied');
      setTimeout(() => {
        btn.title = label;
        btn.innerHTML = KEY_DB_COPY_ICON;
      }, 1200);
    } catch (e) {
      if (keyDbError) keyDbError.textContent = TR(e.message) || e.message;
    }
  });
  return btn;
}

function renderKeyDb(data) {
  if (!keyDbList) return;
  keyDbData = data;
  renderKeyDbProviders(data);
  keyDbList.textContent = '';
  const titles = sortKeyDbTitles(Array.isArray(data && data.titles) ? data.titles : [], keyDbProviderFilter);
  if (!titles.length) {
    const empty = document.createElement('li');
    empty.className = 'empty';
    empty.textContent = T('keyDb.empty');
    keyDbList.append(empty);
    return;
  }
  titles.forEach(entry => {
    const title = String((entry && entry.title) || '');
    const keys = (entry && entry.keys) || [];
    const li = document.createElement('li');
    li.className = 'key-db-item';
    const card = document.createElement('details');
    card.className = 'key-db-card';
    const head = document.createElement('summary');
    head.className = 'key-db-head';
    const name = document.createElement('span');
    name.className = 'key-db-title';
    name.textContent = title;
    const count = document.createElement('span');
    count.className = 'key-db-count';
    count.textContent = String(keys.length);
    head.append(name);
    const providers = new Set();
    keys.forEach(item => {
      providers.add(String((item && item.provider) || 'other'));
    });
    providers.forEach(p => head.append(providerBadge({provider: p})));
    head.append(count);
    card.append(head);
    const body = document.createElement('div');
    body.className = 'key-db-body';
    const manifests = [...new Set(keys.map(item => String((item && item.manifest) || '').trim()).filter(Boolean))];
    manifests.forEach(manifest => {
      const row = document.createElement('div');
      row.className = 'key-db-row key-db-manifest-row';
      const label = document.createElement('span');
      label.className = 'key-db-manifest-label';
      label.textContent = T('keyDb.manifest');
      const value = document.createElement('span');
      value.className = 'key-db-manifest';
      value.textContent = manifest;
      value.title = manifest;
      row.append(label, value, keyDbCopyButton(manifest, T('keyDb.copyManifest')));
      body.append(row);
    });
    keys.forEach(item => {
      const kid = String((item && item.kid) || '');
      const key = String((item && item.key) || '');
      const provider = String((item && item.provider) || 'other');
      const pair = `${kid}:${key}`;
      const row = document.createElement('div');
      row.className = 'key-db-row';
      const value = document.createElement('span');
      value.className = 'key-db-value';
      value.textContent = `${kid}:${key}`;
      const providerLabelEl = document.createElement('span');
      const providerText = providerLabel(provider);
      if (providerText) {
        providerLabelEl.className = 'key-db-provider';
        providerLabelEl.textContent = providerText;
        providerLabelEl.title = providerText;
      }
      row.append(value, providerLabelEl, keyDbCopyButton(pair, T('keyDb.copyKey')));
      body.append(row);
    });
    card.append(body);
    li.append(card);
    keyDbList.append(li);
  });
}

async function refreshKeyDb() {
  try {
    const data = await api('/api/keys');
    if (keyDbError) keyDbError.textContent = '';
    renderKeyDb(data);
  } catch (e) {
    if (keyDbError) keyDbError.textContent = TR(e.message) || e.message;
  }
}

function switchTab(name) {
  const target = ['youtube', 'terminal', 'keys'].includes(name) ? name : 'ndl';
  activeTab = target;
  tabButtons.forEach(button => {
    const active = button.dataset.tab === target;
    button.classList.toggle('active', active);
    button.setAttribute('aria-selected', active ? 'true' : 'false');
  });
  Object.entries(tabPanels).forEach(([key, panel]) => {
    if (panel) panel.hidden = key !== target;
  });
  const showTasks = target !== 'keys';
  if (taskListsEl) taskListsEl.hidden = !showTasks;
  if (filesPanelEl) filesPanelEl.hidden = !showTasks;
  try { localStorage.setItem('streamstudio-tab', target); } catch (e) {}
  if (target === 'terminal') ensureTerminal();
  if (target === 'keys') refreshKeyDb();
  busyPage = 0;
  finishedPage = 0;
  renderJobs(lastJobs);
  renderQueue(lastJobs);
  renderFiles(lastFiles);
}

async function fillYoutubeTitle() {
  const url = youtubeUrlEl.value.trim();
  if (!url) return;
  try {
    const data = await api(`/api/youtube/info?url=${encodeURIComponent(url)}`);
    if (data.url) youtubeUrlEl.value = data.url;
    if (data.title && !youtubeTitleEl.value.trim()) youtubeTitleEl.value = data.title;
    showYoutubeError('');
  } catch (e) {
    showYoutubeError(e.message);
  }
}

function syncYoutubeSubtitleLangs() {
  if (youtubeSubtitleLangsField) {
    youtubeSubtitleLangsField.hidden = youtubeSubtitlesEl.value !== 'embed';
  }
}

async function submitYoutube(queue) {
  showYoutubeError('');
  const url = youtubeUrlEl.value.trim();
  if (!url) { showYoutubeError(T('error.pasteYoutube')); return; }
  youtubeStartBtn.disabled = true;
  youtubeQueueBtn.disabled = true;
  try {
    await api('/api/youtube/jobs', {
      method: 'POST',
      headers: { 'Content-Type': 'application/json' },
      body: JSON.stringify({
        url,
        title: youtubeTitleEl.value.trim(),
        quality: youtubeQualityEl.value,
        container: youtubeContainerEl.value,
        audio: youtubeAudioEl.value,
        subtitles: youtubeSubtitlesEl.value,
        subtitle_langs: youtubeSubtitleLangsEl.value.trim(),
        queue
      })
    });
    await refreshJobs();
    if (window.matchMedia('(max-width: 720px)').matches && busyJobsEl) {
      busyJobsEl.scrollIntoView({ behavior: 'smooth', block: 'start' });
    }
  } catch (e) {
    showYoutubeError(e.message);
  } finally {
    youtubeStartBtn.disabled = false;
    youtubeQueueBtn.disabled = false;
  }
}

tabButtons.forEach(button => {
  button.onclick = () => switchTab(button.dataset.tab);
});
if (keyDbBtn) keyDbBtn.onclick = () => switchTab('keys');
if (refreshKeyDbBtn) refreshKeyDbBtn.onclick = () => refreshKeyDb();
if (keyDbSearchEl) {
  keyDbSearchEl.addEventListener('input', () => {
    keyDbSearch = keyDbSearchEl.value || '';
    renderKeyDb(keyDbData);
  });
}
if (keyDbSortEl) {
  keyDbSortEl.addEventListener('change', () => {
    keyDbSort = keyDbSortEl.value || 'title-asc';
    renderKeyDb(keyDbData);
  });
}
youtubeStartBtn.onclick = () => submitYoutube(false);
youtubeQueueBtn.onclick = () => submitYoutube(true);
youtubeSubtitlesEl.addEventListener('change', syncYoutubeSubtitleLangs);
syncYoutubeSubtitleLangs();
youtubeUrlEl.addEventListener('blur', fillYoutubeTitle);
youtubeUrlEl.addEventListener('change', fillYoutubeTitle);
try {
  switchTab(localStorage.getItem('streamstudio-tab') || 'ndl');
} catch (e) {
  switchTab('ndl');
}

async function startQueue(url, button) {
  button.disabled = true;
  try {
    await api(url, { method: 'POST' });
    await refreshJobs();
  } catch (e) {
    showError(e.message);
  } finally {
    button.disabled = false;
  }
}

startQueueBtn.onclick = () => startQueue('/api/jobs/queue/start', startQueueBtn);
if (youtubeStartQueueBtn) {
  youtubeStartQueueBtn.onclick = () => startQueue('/api/youtube/jobs/queue/start', youtubeStartQueueBtn);
}

stopBtn.onclick = async () => {
  if (!activeJobId) return;
  stopBtn.disabled = true;
  try { await api(`/api/jobs/${activeJobId}/cancel`, { method: 'POST' }); await refreshJobs(); }
  catch (e) { showError(e.message); }
};

openLogBtn.onclick = () => {
  if (openLogBtn.dataset.job) window.open(`/log/${openLogBtn.dataset.job}`, '_blank');
};
refreshFilesBtn.onclick = refreshFiles;

function renderHealth() {
  healthEl.textContent = T(healthKey);
  healthEl.className = `chip ${healthOk ? 'ok' : 'err'}`;
}

api('/api/health')
  .then(data => {
    healthOk = data.ok;
    healthKey = data.ok ? 'health.connected' : 'health.error';
    renderHealth();
  })
  .catch(() => {
    healthOk = false;
    healthKey = 'health.unreachable';
    renderHealth();
  });

window.addEventListener('languagechange', () => {
  if (healthOk !== null) renderHealth();
  refreshJobs();
  refreshFiles();
});

async function loadAppSettings() {
  try {
    const res = await fetch('/api/settings');
    const data = await res.json();
    window.__maxTasksSetting = data.max_tasks || 5;
  } catch (e) {
    window.__maxTasksSetting = 5;
  }
}
loadAppSettings().then(() => {
  refreshJobs();
  refreshFiles();
});
setInterval(refreshJobs, 2500);
setInterval(refreshFiles, 6000);
