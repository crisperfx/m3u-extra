const uploaderEl = document.getElementById('uploaderTag');
const resolutionEl = document.getElementById('resolutionTag');
const folderMoviesEl = document.getElementById('folderMovies');
const folderSeriesEl = document.getElementById('folderSeries');
const folderUploaderEl = document.getElementById('folderUploaderTag');
const folderResolutionEl = document.getElementById('folderResolutionTag');
const avoidDvVideoEl = document.getElementById('avoidDvVideo');
const autoStartEl = document.getElementById('autoStart');
const maxTasksEl = document.getElementById('maxTasks');
const saveBtn = document.getElementById('saveOptions');
const clearHistoryBtn = document.getElementById('clearHistory');
const errorEl = document.getElementById('error');
const savedEl = document.getElementById('saved');

const T = key => (window.t ? window.t(key) : key);
const TR = value => (window.tr ? window.tr(value) : value);

let savedTimer = null;

function showSaved() {
  savedEl.hidden = false;
  if (savedTimer) clearTimeout(savedTimer);
  savedTimer = setTimeout(() => { savedEl.hidden = true; }, 2000);
}

async function loadOptions() {
  try {
    const response = await fetch('/api/settings');
    const data = await response.json();
    uploaderEl.value = data.uploader_tag || '';
    resolutionEl.checked = data.resolution_tag !== false;
    folderMoviesEl.checked = data.folder_movies !== false;
    folderSeriesEl.checked = data.folder_series === true;
    folderUploaderEl.checked = data.folder_uploader_tag === true;
    folderResolutionEl.checked = data.folder_resolution_tag === true;
    avoidDvVideoEl.checked = data.avoid_dv_video !== false;
    autoStartEl.checked = data.auto_start !== false;
    maxTasksEl.value = String(data.max_tasks || 5);
    savedEl.hidden = true;
  } catch (e) {
    errorEl.textContent = e.message;
  }
}

saveBtn.onclick = async () => {
  errorEl.textContent = '';
  saveBtn.disabled = true;
  try {
    const response = await fetch('/api/settings', {
      method: 'POST',
      headers: { 'Content-Type': 'application/json' },
      body: JSON.stringify({
        uploader_tag: uploaderEl.value,
        resolution_tag: resolutionEl.checked,
        folder_movies: folderMoviesEl.checked,
        folder_series: folderSeriesEl.checked,
        folder_uploader_tag: folderUploaderEl.checked,
        folder_resolution_tag: folderResolutionEl.checked,
        avoid_dv_video: avoidDvVideoEl.checked,
        auto_start: autoStartEl.checked,
        max_tasks: parseInt(maxTasksEl.value, 10)
      })
    });
    const data = await response.json();
    if (!response.ok) throw new Error(data.error || `HTTP ${response.status}`);
    uploaderEl.value = data.uploader_tag || '';
    showSaved();
  } catch (e) {
    errorEl.textContent = TR(e.message);
  } finally {
    saveBtn.disabled = false;
  }
};

if (clearHistoryBtn) {
  clearHistoryBtn.onclick = async () => {
    if (!confirm(T('confirm.clearHistory'))) return;
    clearHistoryBtn.disabled = true;
    try {
      const response = await fetch('/api/jobs', { method: 'DELETE' });
      if (!response.ok) throw new Error(`HTTP ${response.status}`);
      showSaved();
    } catch (e) {
      errorEl.textContent = TR(e.message);
    } finally {
      clearHistoryBtn.disabled = false;
    }
  };
}

// Options tabs and shared configurator chrome
const optionsTabs = Array.from(document.querySelectorAll('[data-options-tab]'));
const optionsPanels = {
  app: document.getElementById('options-tab-app'),
  unshackle: document.getElementById('options-tab-unshackle'),
};
const optionsCrumbEl = document.getElementById('optionsCrumb');
const optionsResetSearchBtn = document.getElementById('optionsResetSearch');
const appStatusEl = document.getElementById('appStatus');
const appSearchEl = document.getElementById('appSearch');
const yamlNoticeEl = document.getElementById('yamlSecretNotice');
const yamlNoticeDismissBtn = document.getElementById('yamlSecretDismiss');
const yamlAdvancedEl = document.getElementById('yamlAdvanced');
const yamlSearchEl = document.getElementById('yamlSearch');
const yamlSectionNavEl = document.getElementById('yamlSectionNav');
const reloadUnshackleBtn = document.getElementById('reloadUnshackleConfig');
const yamlAddBackdrop = document.getElementById('yamlAddBackdrop');
const yamlAddBlocksEl = document.getElementById('yamlAddBlocks');
const yamlAddPathEl = document.getElementById('yamlAddPath');
const yamlAddDescriptionEl = document.getElementById('yamlAddDescription');
const yamlAddMetaEl = document.getElementById('yamlAddMeta');
const yamlAddControlEl = document.getElementById('yamlAddControl');
const yamlAddNoteEl = document.getElementById('yamlAddNote');
const yamlAddConfirmBtn = document.getElementById('yamlAddConfirm');
const yamlAddCancelBtn = document.getElementById('yamlAddCancel');
const yamlAddCloseBtn = document.getElementById('yamlAddClose');
let activeOptionsTab = 'app';

function labelize(value) {
  return String(value).replace(/[_-]/g, ' ').replace(/\b\w/g, c => c.toUpperCase());
}

function filterAppOptions() {
  if (!appSearchEl) return;
  const query = appSearchEl.value.trim().toLowerCase();
  const groups = Array.from(document.querySelectorAll('#options-tab-app .options-group'));
  let visible = 0;
  let total = 0;
  groups.forEach(group => {
    const heading = group.querySelector('.section-head h3');
    const hint = group.querySelector('.group-hint');
    const rows = Array.from(group.querySelectorAll('.option-item'));
    const headingMatch = query && (heading?.textContent || '').toLowerCase().includes(query)
      || (hint?.textContent || '').toLowerCase().includes(query);
    let groupVisible = 0;
    rows.forEach(row => {
      total += 1;
      const show = !query || headingMatch || row.textContent.toLowerCase().includes(query);
      row.hidden = !show;
      if (show) { groupVisible += 1; visible += 1; }
    });
    group.hidden = Boolean(query) && groupVisible === 0;
  });
  const emptyEl = document.getElementById('appEmpty');
  if (emptyEl) emptyEl.hidden = visible > 0;
  if (appStatusEl) appStatusEl.textContent = query ? `${visible}/${total}` : '';
  if (optionsResetSearchBtn) optionsResetSearchBtn.hidden = !query;
}

function switchOptionsTab(name) {
  const target = optionsPanels[name] ? name : 'app';
  activeOptionsTab = target;
  optionsTabs.forEach(btn => {
    const active = btn.dataset.optionsTab === target;
    btn.classList.toggle('active', active);
    btn.setAttribute('aria-selected', active ? 'true' : 'false');
  });
  Object.entries(optionsPanels).forEach(([key, panel]) => {
    if (panel) panel.hidden = key !== target;
  });
  if (reloadUnshackleBtn) reloadUnshackleBtn.hidden = target !== 'unshackle';
  if (optionsCrumbEl) optionsCrumbEl.textContent = labelize(T(target === 'app' ? 'options.tabApp' : 'options.tabUnshackle')).toUpperCase();
  renderYamlNav();
  if (optionsResetSearchBtn) optionsResetSearchBtn.hidden = !(target === 'app' ? appSearchEl?.value : yamlSearchEl?.value);
  if (target === 'unshackle') loadUnshackleConfig();
}
optionsTabs.forEach(btn => btn.addEventListener('click', () => switchOptionsTab(btn.dataset.optionsTab)));
if (appSearchEl) appSearchEl.addEventListener('input', filterAppOptions);

// YAML editor
const unshackleEditorEl = document.getElementById('unshackleConfigEditor');
const unshackleErrorEl = document.getElementById('unshackleError');
const unshackleSavedEl = document.getElementById('unshackleSaved');
const unshacklePathEl = document.getElementById('unshackleConfigPath');
const saveUnshackleBtn = document.getElementById('saveUnshackleConfig');
const secretKey = /(api[_-]?key|token|secret|password|passwd|credential|username|client[_-]?id)/i;
let unshackleSections = [];
let unshackleDescriptions = {};
let unshackleMetadata = {};
let unshackleData = {};
let unshackleLoaded = false;
let unshackleSaveTimer = null;
let unshackleActive = '__overview';
let unshackleQuery = '';
let yamlAdvanced = false;
let yamlAddTarget = '';
let yamlAddBlocks = [];
let yamlAddSelected = null;
let yamlAddDraft = null;

function showUnshackleSaved() {
  if (!unshackleSavedEl) return;
  unshackleSavedEl.hidden = false;
  if (unshackleSaveTimer) clearTimeout(unshackleSaveTimer);
  unshackleSaveTimer = setTimeout(() => { unshackleSavedEl.hidden = true; }, 2000);
}

function markUnshackleDirty() {
  if (unshackleSavedEl) unshackleSavedEl.hidden = true;
}

function isPlainObject(value) {
  return value && typeof value === 'object' && !Array.isArray(value);
}

function cloneValue(value) {
  return JSON.parse(JSON.stringify(value));
}

function countLeaves(value) {
  if (Array.isArray(value)) return value.reduce((sum, item) => sum + countLeaves(item), 0);
  if (isPlainObject(value)) return Object.values(value).reduce((sum, item) => sum + countLeaves(item), 0);
  return 1;
}

function iconFor(key) {
  const icons = {
    debug: '◉', muxing: '▣', credentials: '♙', directories: '▤', cdm: '◈',
    remote_services: '⇄', key_vaults: '▣', remote_cdm: '◉', downloader: '⇩',
    aria2c: '⇩', n_m3u8dl_re: '⇩', network: '⌁', dl: '⚙', headers: '≡',
    filenames: '▤', subtitle: '▤', output_template: '✎'
  };
  return icons[key] || '⚙';
}

function defaultForType(type) {
  if (type === 'boolean') return false;
  if (type === 'number') return 0;
  if (type === 'list') return [];
  if (type === 'map') return {};
  if (type === 'null') return null;
  return '';
}

function typeOfValue(value) {
  if (value === null) return 'null';
  if (Array.isArray(value)) return 'list';
  if (typeof value === 'boolean') return 'boolean';
  if (typeof value === 'number') return 'number';
  if (isPlainObject(value)) return 'map';
  return 'string';
}

function pathGet(root, path) {
  let cur = root;
  for (const key of path) {
    if (cur == null) return undefined;
    cur = cur[key];
  }
  return cur;
}

function pathSet(root, path, value) {
  if (!path.length) return value;
  let cur = root;
  for (let i = 0; i < path.length - 1; i += 1) cur = cur[path[i]];
  cur[path[path.length - 1]] = value;
  return root;
}

function pathDelete(root, path) {
  if (!path.length) return root;
  let cur = root;
  for (let i = 0; i < path.length - 1; i += 1) cur = cur[path[i]];
  const last = path[path.length - 1];
  if (Array.isArray(cur)) cur.splice(Number(last), 1);
  else if (cur && typeof cur === 'object') delete cur[last];
  return root;
}

function pathMove(root, path, offset) {
  if (!path.length) return;
  const index = Number(path[path.length - 1]);
  const list = pathGet(root, path.slice(0, -1));
  if (!Array.isArray(list)) return;
  const target = index + offset;
  if (target < 0 || target >= list.length) return;
  const [item] = list.splice(index, 1);
  list.splice(target, 0, item);
  markUnshackleDirty();
  renderUnshackleEditor();
}

function makeButton(label, className, onClick) {
  const btn = document.createElement('button');
  btn.type = 'button';
  btn.className = className;
  btn.textContent = label;
  btn.addEventListener('click', onClick);
  return btn;
}

function parseYamlOptionList(text) {
  const raw = String(text ?? '').trim();
  if (!raw.startsWith('[') || !raw.endsWith(']')) return null;
  const inner = raw.slice(1, -1).trim();
  if (!inner) return [];
  const parts = [];
  let current = '';
  let quote = null;
  for (let i = 0; i < inner.length; i += 1) {
    const char = inner[i];
    if (quote) {
      if (char === quote) quote = null;
      else current += char;
    } else if (char === '"' || char === "'") {
      quote = char;
    } else if (char === ',') {
      parts.push(current.trim());
      current = '';
    } else {
      current += char;
    }
  }
  if (current.trim()) parts.push(current.trim());
  return parts.map(part => {
    const value = part.trim();
    if ((value.startsWith('"') && value.endsWith('"')) || (value.startsWith("'") && value.endsWith("'"))) {
      return value.slice(1, -1);
    }
    if (value === 'true') return true;
    if (value === 'false') return false;
    if (value === 'null' || value === '~') return null;
    const number = Number(value);
    return Number.isNaN(number) ? value : number;
  });
}

function yamlOptionValues(meta) {
  if (meta && Array.isArray(meta.options_list)) return meta.options_list;
  return parseYamlOptionList(meta && meta.options);
}

function yamlExampleValues(meta) {
  const raw = String((meta && meta.examples) ?? '').trim();
  if (!raw) return [];
  if (raw.startsWith('[') && raw.endsWith(']')) {
    const parsed = parseYamlOptionList(raw);
    if (parsed) return parsed.map(String);
  }
  return raw.split(/[,;]/).map(part => part.trim()).filter(Boolean);
}

function yamlPlaceholderValues(meta) {
  const raw = String((meta && meta.placeholders) ?? '').trim();
  if (!raw) return [];
  if (raw.startsWith('[') && raw.endsWith(']')) {
    const parsed = parseYamlOptionList(raw);
    if (parsed) return parsed.map(String);
  }
  return raw.split(/[,;]/).map(part => part.trim()).filter(Boolean);
}

function yamlSuggestions(meta) {
  if (!meta) return [];
  const fromOptions = yamlOptionValues(meta);
  const source = fromOptions && fromOptions.length ? fromOptions : yamlExampleValues(meta);
  return source.map(String).filter((item, index, arr) => arr.indexOf(item) === index);
}

function yamlEffectiveWidget(value, key, meta) {
  if (meta && meta.widget) return String(meta.widget).toLowerCase();
  if (meta && (meta.sensitive === true || meta.sensitive === 'true')) return 'password';
  if (secretKey.test(key || '')) return 'password';
  const type = typeOfValue(value);
  if (type === 'boolean') return 'toggle';
  if (type === 'number') return 'number';
  if (type === 'map') return 'group';
  if (type === 'list') {
    if (Array.isArray(value) && value.length && isPlainObject(value[0])) return 'repeater';
    return 'textlist';
  }
  return 'text';
}

function yamlDefaultValue(text) {
  const raw = String(text ?? '').trim();
  if (!raw) return '';
  if (raw === 'true') return true;
  if (raw === 'false') return false;
  if (raw === 'null' || raw === '~') return null;
  if (/^-?\d+(\.\d+)?$/.test(raw)) return Number(raw);
  if ((raw.startsWith('"') && raw.endsWith('"')) || (raw.startsWith("'") && raw.endsWith("'"))) return raw.slice(1, -1);
  return raw;
}

function yamlResetButton(path, meta) {
  if (!meta || meta.default === undefined || meta.default === null || meta.default === '') return null;
  const button = makeButton('↺', 'btn subtle tiny yaml-btn', () => {
    pathSet(unshackleData, path, cloneValue(yamlDefaultValue(meta.default)));
    markUnshackleDirty();
    renderUnshackleEditor();
  });
  button.title = T('options.yamlReset');
  button.setAttribute('aria-label', T('options.yamlReset'));
  return button;
}

function yamlNoteBlock(full) {
  const meta = yamlMeta(full);
  if (!meta || !meta.note) return null;
  const note = document.createElement('div');
  note.className = 'yaml-note';
  note.textContent = meta.note;
  note.hidden = !yamlAdvanced;
  return note;
}

function yamlToggleControl(value, path) {
  const wrap = document.createElement('label');
  wrap.className = 'yaml-inline';
  const input = document.createElement('input');
  input.type = 'checkbox';
  input.className = 'toggle';
  input.checked = Boolean(value);
  input.addEventListener('change', () => {
    pathSet(unshackleData, path, input.checked);
    markUnshackleDirty();
  });
  wrap.append(input);
  return wrap;
}

function yamlSelectControl(value, path, options) {
  const select = document.createElement('select');
  select.className = 'yaml-select';
  const matched = options.find(option => option === value);
  options.forEach((option, index) => {
    const element = document.createElement('option');
    element.value = String(index);
    element.textContent = String(option);
    element.selected = Boolean(matched && option === matched);
    select.append(element);
  });
  if (!matched) {
    const custom = document.createElement('option');
    custom.value = String(options.length);
    custom.textContent = String(value ?? '');
    custom.selected = true;
    select.append(custom);
  }
  select.addEventListener('change', () => {
    const index = Number(select.value);
    const resolved = index < options.length ? options[index] : value;
    pathSet(unshackleData, path, resolved);
    markUnshackleDirty();
  });
  return select;
}

function yamlComboboxControl(value, path, meta) {
  const wrap = document.createElement('div');
  wrap.className = 'yaml-combo';
  const input = document.createElement('input');
  input.type = 'text';
  input.className = 'yaml-input';
  input.value = String(value ?? '');
  input.autocomplete = 'off';
  const list = document.createElement('datalist');
  const id = `yaml-datalist-${Math.random().toString(36).slice(2)}`;
  input.setAttribute('list', id);
  yamlSuggestions(meta).forEach(suggestion => {
    const option = document.createElement('option');
    option.value = suggestion;
    list.append(option);
  });
  input.addEventListener('input', () => {
    pathSet(unshackleData, path, input.value);
    markUnshackleDirty();
  });
  wrap.append(input, list);
  return wrap;
}

function yamlNumberControl(value, path, meta) {
  const wrap = document.createElement('div');
  wrap.className = 'yaml-number';
  const input = document.createElement('input');
  input.type = 'number';
  input.className = 'yaml-input';
  const numeric = Number(value);
  input.value = String(Number.isFinite(numeric) ? numeric : '');
  const integer = typeof value === 'number' && Number.isInteger(value);
  input.step = integer ? '1' : 'any';
  const min = meta && meta.min !== undefined ? Number(meta.min) : null;
  const max = meta && meta.max !== undefined ? Number(meta.max) : null;
  if (Number.isFinite(min)) input.min = String(min);
  if (Number.isFinite(max)) input.max = String(max);
  const apply = () => {
    const raw = input.value.trim();
    if (raw === '' || raw === '-' || raw === '.' || raw === '-.') return;
    const parsed = Number(raw);
    if (!Number.isFinite(parsed)) { input.value = String(value); return; }
    let resolved = parsed;
    if (Number.isFinite(min) && resolved < min) resolved = min;
    if (Number.isFinite(max) && resolved > max) resolved = max;
    pathSet(unshackleData, path, resolved);
    input.value = String(resolved);
    markUnshackleDirty();
  };
  input.addEventListener('change', apply);
  wrap.append(input);
  if (meta && meta.unit) {
    const unit = document.createElement('span');
    unit.className = 'yaml-unit';
    unit.textContent = meta.unit;
    wrap.append(unit);
  }
  return wrap;
}

function yamlUrlControl(value, path) {
  const wrap = document.createElement('div');
  wrap.className = 'yaml-url';
  const input = document.createElement('input');
  input.type = 'url';
  input.className = 'yaml-input';
  input.spellcheck = false;
  input.value = String(value ?? '');
  let lastGood = String(value ?? '');
  const error = document.createElement('span');
  error.className = 'yaml-error';
  error.hidden = true;
  const validate = () => {
    const raw = input.value.trim();
    if (raw === '') {
      lastGood = '';
      error.hidden = true;
      pathSet(unshackleData, path, '');
      markUnshackleDirty();
      return;
    }
    try {
      new URL(raw);
    } catch (e) {
      error.textContent = T('options.yamlInvalidUrl');
      error.hidden = false;
      input.value = lastGood;
      return;
    }
    lastGood = raw;
    error.hidden = true;
    pathSet(unshackleData, path, raw);
    markUnshackleDirty();
  };
  input.addEventListener('change', validate);
  wrap.append(input, error);
  return wrap;
}

function yamlPathControl(value, path) {
  const input = document.createElement('input');
  input.type = 'text';
  input.className = 'yaml-input';
  input.spellcheck = false;
  input.value = String(value ?? '');
  input.addEventListener('input', () => {
    pathSet(unshackleData, path, input.value);
    markUnshackleDirty();
  });
  return input;
}

function yamlTextControl(value, path) {
  const str = String(value ?? '');
  const isMultiline = str.length > 100 || str.includes('\n');
  const input = document.createElement(isMultiline ? 'textarea' : 'input');
  if (!isMultiline) input.type = 'text';
  input.className = isMultiline ? 'yaml-textarea' : 'yaml-input';
  input.spellcheck = false;
  input.value = str;
  input.addEventListener('input', () => {
    pathSet(unshackleData, path, input.value);
    markUnshackleDirty();
  });
  return input;
}

function yamlTemplateControl(value, path, meta) {
  const wrap = document.createElement('div');
  wrap.className = 'yaml-template';
  const input = document.createElement('input');
  input.type = 'text';
  input.className = 'yaml-input';
  input.value = String(value ?? '');
  const insert = token => {
    const start = input.selectionStart ?? input.value.length;
    const end = input.selectionEnd ?? input.value.length;
    const next = input.value.slice(0, start) + token + input.value.slice(end);
    input.value = next;
    input.setSelectionRange(start + token.length, start + token.length);
    pathSet(unshackleData, path, next);
    markUnshackleDirty();
    input.focus();
  };
  yamlPlaceholderValues(meta).forEach(placeholder => {
    wrap.append(makeButton(placeholder, 'btn subtle tiny yaml-btn', () => insert(placeholder)));
  });
  input.addEventListener('input', () => {
    pathSet(unshackleData, path, input.value);
    markUnshackleDirty();
  });
  wrap.append(input);
  return wrap;
}

function yamlPasswordControl(value, path) {
  const wrap = document.createElement('div');
  wrap.className = 'yaml-secret';
  const input = document.createElement('input');
  input.type = 'password';
  input.className = 'yaml-input';
  input.value = String(value ?? '');
  input.autocomplete = 'off';
  input.addEventListener('input', () => {
    pathSet(unshackleData, path, input.value);
    markUnshackleDirty();
  });
  const reveal = makeButton(T('options.yamlShow'), 'btn subtle tiny yaml-btn', () => {
    input.type = input.type === 'password' ? 'text' : 'password';
    reveal.textContent = input.type === 'password' ? T('options.yamlShow') : T('options.yamlHide');
  });
  wrap.append(input, reveal);
  return wrap;
}

function yamlNoteBlock(full) {
  const meta = yamlMeta(full);
  if (!meta || !meta.note) return null;
  const note = document.createElement('div');
  note.className = 'yaml-note';
  note.textContent = meta.note;
  note.hidden = !yamlAdvanced;
  return note;
}

function scalarControl(value, path, key, meta) {
  if (value === null) {
    const select = document.createElement('select');
    select.className = 'yaml-select';
    const nullOption = document.createElement('option');
    nullOption.value = 'null';
    nullOption.textContent = 'null';
    nullOption.selected = true;
    const textOption = document.createElement('option');
    textOption.value = 'string';
    textOption.textContent = T('options.yamlTextType');
    select.append(nullOption, textOption);
    select.addEventListener('change', () => {
      pathSet(unshackleData, path, select.value === 'null' ? null : '');
      markUnshackleDirty();
      renderUnshackleEditor();
    });
    return select;
  }
  const widget = yamlEffectiveWidget(value, key, meta);
  if (widget === 'toggle') return yamlToggleControl(value, path);
  if (widget === 'select') {
    const options = yamlOptionValues(meta);
    if (options && options.length) return yamlSelectControl(value, path, options);
    return yamlComboboxControl(value, path, meta);
  }
  if (widget === 'combobox') return yamlComboboxControl(value, path, meta);
  if (widget === 'number') return yamlNumberControl(value, path, meta);
  if (widget === 'password') return yamlPasswordControl(value, path);
  if (widget === 'url') return yamlUrlControl(value, path);
  if (widget === 'path') return yamlPathControl(value, path);
  if (widget === 'path-list') return yamlPathControl(value, path);
  if (widget === 'template') return yamlTemplateControl(value, path, meta);
  return yamlTextControl(value, path);
}

function matchesFilter(key, fullPath, value, filter) {
  return `${key} ${fullPath} ${typeof value === 'object' ? '' : String(value)}`.toLowerCase().includes(filter);
}

function yamlMeta(full) {
  return unshackleMetadata && unshackleMetadata[full] ? unshackleMetadata[full] : null;
}

function yamlDescriptionText(full) {
  const meta = yamlMeta(full);
  if (meta && meta.description) return meta.description;
  return unshackleDescriptions && unshackleDescriptions[full] ? unshackleDescriptions[full] : null;
}

function yamlDescription(full) {
  const text = yamlDescriptionText(full);
  if (!text) return null;
  const desc = document.createElement('div');
  desc.className = 'group-hint';
  desc.textContent = text;
  return desc;
}

function sectionHeader(titleKey, value, path, allowDelete, addLabel, onAdd, descriptionText) {
  const head = document.createElement('div');
  head.className = 'section-head';
  const left = document.createElement('div');
  const title = document.createElement('h4');
  title.textContent = labelize(titleKey);
  left.append(title);
  if (path.length) {
    const pathEl = document.createElement('span');
    pathEl.className = 'yaml-path';
    pathEl.textContent = path.map(String).join('.');
    left.append(pathEl);
  }
  if (descriptionText) {
    const description = document.createElement('span');
    description.className = 'yaml-heading-desc';
    description.textContent = descriptionText;
    left.append(description);
  }
  const actions = document.createElement('div');
  actions.className = 'yaml-actions';
  if (onAdd) actions.append(makeButton(addLabel, 'btn subtle tiny yaml-btn', onAdd));
  if (allowDelete) {
    actions.append(makeButton(T('action.delete'), 'btn danger tiny yaml-btn', () => {
      pathDelete(unshackleData, path);
      markUnshackleDirty();
      renderUnshackleEditor();
    }));
  }
  head.append(left, actions);
  return head;
}

function fieldNode(key, value, path, filter) {
  const full = path.map(String).join('.');
  if (filter && !matchesFilter(key, full, value, filter)) return null;
  const type = typeOfValue(value);
  const wrap = document.createElement('div');
  wrap.className = 'yaml-group';
  if (path.length > 1) wrap.classList.add('yaml-nested');

  if (type === 'map') {
    const fields = document.createElement('div');
    fields.className = 'yaml-fields';
    const children = Object.entries(value)
      .map(([childKey, childValue]) => fieldNode(childKey, childValue, path.concat(childKey), filter))
      .filter(Boolean);
    if (filter && !children.length) return null;
    wrap.append(sectionHeader(key, value, path, path.length > 1, T('options.yamlAddField'), () => addMapField(path), yamlDescriptionText(full)));
    if (!children.length) {
      const empty = document.createElement('div');
      empty.className = 'yaml-empty';
      empty.textContent = T('options.yamlEmpty');
      fields.append(empty);
    }
    children.forEach(child => fields.append(child));
    wrap.append(fields);
    return wrap;
  }

  if (type === 'list') {
    const meta = yamlMeta(full);
    const reorderable = yamlEffectiveWidget(value, key, meta) === 'repeater';
    const list = document.createElement('div');
    list.className = 'yaml-list';
    const entries = value
      .map((item, index) => arrayEntryNode(item, path.concat(index), index, filter, reorderable))
      .filter(Boolean);
    if (filter && !entries.length) return null;
    wrap.append(sectionHeader(key, value, path, path.length > 1, T('options.yamlAddItem'), () => addListItem(path), yamlDescriptionText(full)));
    if (!entries.length) {
      const empty = document.createElement('div');
      empty.className = 'yaml-empty';
      empty.textContent = T('options.yamlEmptyList');
      list.append(empty);
    }
    entries.forEach(entry => list.append(entry));
    wrap.append(list);
    return wrap;
  }

  const field = document.createElement('div');
  field.className = 'yaml-field';
  const row = document.createElement('div');
  row.className = 'yaml-field-row';
  const label = document.createElement('label');
  label.className = 'yaml-label';
  label.textContent = labelize(key);
  const pathEl = document.createElement('span');
  pathEl.className = 'yaml-path';
  pathEl.textContent = full;
  label.append(pathEl);
  const meta = yamlMeta(full);
  const control = document.createElement('div');
  control.className = 'yaml-control yaml-inline';
  control.append(scalarControl(value, path, key, meta));
  const reset = yamlResetButton(path, meta);
  if (path.length > 1 && type === 'boolean') {
    if (reset) control.append(reset);
    control.append(makeButton(T('action.delete'), 'btn danger tiny yaml-btn', () => {
      pathDelete(unshackleData, path);
      markUnshackleDirty();
      renderUnshackleEditor();
    }));
  }
  row.append(label, control);
  if (path.length > 1 && type !== 'boolean') {
    row.classList.add('has-delete');
    if (reset) row.append(reset);
    row.append(makeButton(T('action.delete'), 'btn danger tiny yaml-btn', () => {
      pathDelete(unshackleData, path);
      markUnshackleDirty();
      renderUnshackleEditor();
    }));
  }
  field.append(row);
  const description = yamlDescription(full);
  if (description) field.append(description);
  const note = yamlNoteBlock(full);
  if (note) field.append(note);
  return field;
}

function arrayEntryNode(value, path, index, filter, reorderable) {
  const item = document.createElement('div');
  item.className = 'yaml-list-item';
  const title = document.createElement('div');
  title.className = 'yaml-list-title';
  const name = document.createElement('span');
  name.textContent = `${T('options.yamlItem')} ${index + 1}`;
  const actions = document.createElement('div');
  actions.className = 'yaml-list-actions';
  if (reorderable) {
    actions.append(makeButton('↑', 'btn subtle tiny yaml-btn', () => pathMove(unshackleData, path, -1)));
    actions.append(makeButton('↓', 'btn subtle tiny yaml-btn', () => pathMove(unshackleData, path, 1)));
  }
  actions.append(makeButton(T('action.delete'), 'btn danger tiny yaml-btn', () => {
    pathDelete(unshackleData, path);
    markUnshackleDirty();
    renderUnshackleEditor();
  }));
  title.append(name, actions);
  const body = document.createElement('div');
  body.className = 'yaml-list-body';
  if (isPlainObject(value)) {
    Object.entries(value).forEach(([childKey, childValue]) => {
      const child = fieldNode(childKey, childValue, path.concat(childKey), filter);
      if (child) body.append(child);
    });
  } else if (Array.isArray(value)) {
    value.forEach((childValue, childIndex) => {
      const child = arrayEntryNode(childValue, path.concat(childIndex), childIndex, filter, false);
      if (child) body.append(child);
    });
  } else {
    const control = document.createElement('div');
    control.className = 'yaml-control yaml-inline';
    control.append(scalarControl(value, path, String(path[path.length - 2] || ''), yamlMeta(path.map(String).join('.'))));
    body.append(control);
  }
  if (filter && !body.childNodes.length) return null;
  item.append(title, body);
  return item;
}

function renderYamlNav() {
  if (!yamlSectionNavEl) return;
  yamlSectionNavEl.textContent = '';
  if (activeOptionsTab !== 'unshackle') return;
  const keys = Object.keys(unshackleData);
  const makeNavBtn = (sectionKey, icon, label, count) => {
    const btn = document.createElement('button');
    btn.type = 'button';
    btn.className = 'yaml-nav-btn' + (unshackleActive === sectionKey ? ' active' : '');
    const iconEl = document.createElement('span');
    iconEl.className = 'nav-icon';
    iconEl.textContent = icon;
    const textEl = document.createElement('span');
    textEl.textContent = label;
    const countEl = document.createElement('span');
    countEl.className = 'count';
    countEl.textContent = String(count);
    btn.append(iconEl, textEl, countEl);
    btn.addEventListener('click', () => {
      unshackleActive = sectionKey;
      unshackleQuery = '';
      if (yamlSearchEl) yamlSearchEl.value = '';
      renderUnshackleEditor();
    });
    return btn;
  };
  const sections = Array.isArray(unshackleSections) && unshackleSections.length
    ? unshackleSections
    : [{ title: 'Config', keys: Object.keys(unshackleData) }];
  yamlSectionNavEl.append(makeNavBtn('__overview', '◈', T('options.yamlOverview'), countLeaves(unshackleData)));
  sections.forEach(section => {
    const count = (section.keys || []).reduce((sum, key) => sum + countLeaves(unshackleData[key]), 0);
    yamlSectionNavEl.append(makeNavBtn(section.title, '§', section.title, count));
  });
}

function buildSectionBlock(title, nodes) {
  const block = document.createElement('div');
  block.className = 'yaml-group';
  const head = document.createElement('div');
  head.className = 'section-head';
  const h = document.createElement('h4');
  h.textContent = title;
  head.append(h);
  block.append(head);
  const fields = document.createElement('div');
  fields.className = 'yaml-fields';
  nodes.forEach(node => fields.append(node));
  block.append(fields);
  return block;
}

function collectSectionBlocks(query) {
  const blocks = [];
  const seen = new Set();
  unshackleSections.forEach(section => {
    const keys = section.keys || [];
    const nodes = keys
      .map(key => fieldNode(key, unshackleData[key], [key], query))
      .filter(Boolean);
    if (nodes.length) blocks.push({ title: section.title, nodes });
    keys.forEach(key => seen.add(key));
  });
  const unsectioned = Object.keys(unshackleData).filter(key => !seen.has(key));
  const extraNodes = unsectioned
    .map(key => fieldNode(key, unshackleData[key], [key], query))
    .filter(Boolean);
  if (extraNodes.length) blocks.push({ title: T('options.yamlOverview'), nodes: extraNodes });
  return blocks;
}

function renderUnshackleEditor() {
  if (!unshackleEditorEl) return;
  renderYamlNav();
  const isOverview = unshackleActive === '__overview';
  if (!isOverview && unshackleSections.length && !unshackleSections.some(s => s.title === unshackleActive)) {
    unshackleActive = unshackleSections[0].title;
  }
  const activeSection = Array.isArray(unshackleSections)
    ? unshackleSections.find(s => s.title === unshackleActive)
    : null;
  const sectionTitleEl = document.getElementById('yamlSectionTitle');
  if (sectionTitleEl) {
    if (unshackleQuery) sectionTitleEl.textContent = T('options.yamlSearchResults');
    else if (isOverview) sectionTitleEl.textContent = T('options.yamlOverview');
    else sectionTitleEl.textContent = activeSection ? activeSection.title : unshackleActive;
  }
  unshackleEditorEl.textContent = '';
  if (!isPlainObject(unshackleData)) unshackleData = {};
  let blocks = [];
  let nodes = [];
  if (unshackleQuery || isOverview) {
    blocks = collectSectionBlocks(unshackleQuery);
    nodes = blocks.flatMap(block => block.nodes);
  } else {
    const keys = activeSection
      ? (activeSection.keys || [])
      : (unshackleData[unshackleActive] !== undefined ? [unshackleActive] : []);
    nodes = keys
      .map(key => fieldNode(key, unshackleData[key], [key], unshackleQuery))
      .filter(Boolean);
  }
  if (!nodes.length) {
    const empty = document.createElement('div');
    empty.className = 'yaml-empty';
    empty.textContent = unshackleQuery ? T('options.yamlNoResults') : T('options.yamlEmpty');
    unshackleEditorEl.append(empty);
  } else if (unshackleQuery || isOverview) {
    blocks.forEach(block => unshackleEditorEl.append(buildSectionBlock(block.title, block.nodes)));
  } else {
    nodes.forEach(node => unshackleEditorEl.append(node));
  }
  if (optionsResetSearchBtn) optionsResetSearchBtn.hidden = !(unshackleQuery || (activeOptionsTab === 'app' && appSearchEl?.value));
}

function promptType(defaultType = 'string') {
  const raw = window.prompt(T('options.yamlTypePrompt'), defaultType);
  if (raw === null) return null;
  const v = raw.trim().toLowerCase();
  if (['string', 'text'].includes(v)) return 'string';
  if (['number', 'int', 'float'].includes(v)) return 'number';
  if (['boolean', 'bool', 'truefalse'].includes(v)) return 'boolean';
  if (['list', 'array'].includes(v)) return 'list';
  if (['map', 'object', 'dict'].includes(v)) return 'map';
  if (['null', 'none'].includes(v)) return 'null';
  return 'string';
}

function yamlAvailableBlocks(targetPath) {
  const prefix = targetPath ? `${targetPath}.` : '';
  return Object.keys(unshackleMetadata)
    .filter(full => full.startsWith(prefix) && full !== targetPath)
    .map(full => ({ full, meta: unshackleMetadata[full] }))
    .sort((a, b) => a.full.localeCompare(b.full));
}

function yamlBlockMetaLine(meta) {
  const bits = [];
  if (meta.widget) bits.push(String(meta.widget));
  if (meta.type) bits.push(String(meta.type));
  const options = Array.isArray(meta.options_list) ? meta.options_list : parseYamlOptionList(meta.options);
  if (options && options.length) bits.push(`${options.length} options`);
  return bits.join(' · ');
}

function yamlRenderBlockList() {
  yamlAddBlocksEl.textContent = '';
  if (!yamlAddBlocks.length) {
    const empty = document.createElement('div');
    empty.className = 'yaml-empty';
    empty.textContent = T('options.yamlNoBlocks');
    yamlAddBlocksEl.append(empty);
    return;
  }
  const groups = new Map();
  yamlAddBlocks.forEach(block => {
    const rest = block.full.slice(yamlAddTarget.length + 1).split('.');
    const group = rest[0] || '';
    if (!groups.has(group)) groups.set(group, []);
    groups.get(group).push(block);
  });
  Array.from(groups.keys()).sort().forEach(group => {
    const header = document.createElement('div');
    header.className = 'yaml-block-group';
    header.textContent = group;
    yamlAddBlocksEl.append(header);
    groups.get(group).forEach(block => {
      const item = document.createElement('button');
      item.type = 'button';
      item.className = 'yaml-block-item' + (yamlAddSelected && yamlAddSelected.full === block.full ? ' active' : '');
      const key = document.createElement('span');
      key.className = 'yaml-block-key';
      key.textContent = block.full.slice(yamlAddTarget.length + 1);
      const desc = document.createElement('span');
      desc.className = 'yaml-block-desc';
      desc.textContent = block.meta.description || '';
      const meta = document.createElement('span');
      meta.className = 'yaml-block-meta';
      meta.textContent = yamlBlockMetaLine(block.meta);
      item.append(key, desc, meta);
      item.addEventListener('click', () => {
        yamlAddSelected = block;
        yamlAddBlocksEl.querySelectorAll('.yaml-block-item').forEach(el => el.classList.remove('active'));
        item.classList.add('active');
        renderYamlAddForm();
      });
      yamlAddBlocksEl.append(item);
    });
  });
}

function renderYamlAddForm() {
  if (!yamlAddSelected) {
    yamlAddPathEl.textContent = '';
    yamlAddDescriptionEl.textContent = '';
    yamlAddMetaEl.textContent = '';
    yamlAddControlEl.textContent = '';
    yamlAddNoteEl.hidden = true;
    if (yamlAddConfirmBtn) yamlAddConfirmBtn.disabled = true;
    return;
  }
  const block = yamlAddSelected;
  const meta = block.meta;
  yamlAddPathEl.textContent = block.full;
  yamlAddDescriptionEl.textContent = meta.description || '';
  const options = Array.isArray(meta.options_list) ? meta.options_list : parseYamlOptionList(meta.options);
  const bits = [];
  if (meta.type) bits.push(`${T('options.yamlType')}: ${meta.type}`);
  if (meta.widget) bits.push(`${T('options.yamlWidget')}: ${meta.widget}`);
  if (options && options.length) bits.push(`${T('options.yamlOptions')}: ${options.map(String).join(', ')}`);
  if (meta.default !== undefined && meta.default !== '') bits.push(`${T('options.yamlDefault')}: ${meta.default}`);
  yamlAddMetaEl.textContent = bits.join(' · ');
  yamlAddNoteEl.textContent = meta.note || '';
  yamlAddNoteEl.hidden = !meta.note;
  const existing = pathGet(unshackleData, block.full.split('.'));
  yamlAddDraft = { value: existing === undefined ? yamlDefaultValue(meta.default) : cloneValue(existing) };
  yamlAddValueControl(meta, yamlAddDraft);
  yamlAddControlEl.textContent = '';
  yamlAddControlEl.append(yamlAddDraft.root);
  if (yamlAddConfirmBtn) yamlAddConfirmBtn.disabled = false;
}

function yamlAddValueControl(meta, draft) {
  const widget = String(meta.widget || '').toLowerCase();
  const options = Array.isArray(meta.options_list) ? meta.options_list : parseYamlOptionList(meta.options);
  const fallback = yamlDefaultValue(meta.default);
  const root = document.createElement('div');
  root.className = 'yaml-add-control';
  const set = value => { draft.value = value; };

  const combobox = () => {
    const wrap = document.createElement('div');
    wrap.className = 'yaml-combo';
    const input = document.createElement('input');
    input.type = 'text';
    input.className = 'yaml-input';
    input.value = draft.value === undefined || draft.value === null ? '' : String(draft.value);
    input.autocomplete = 'off';
    const list = document.createElement('datalist');
    const id = `yaml-add-datalist-${Math.random().toString(36).slice(2)}`;
    input.setAttribute('list', id);
    yamlSuggestions(meta).forEach(suggestion => {
      const option = document.createElement('option');
      option.value = suggestion;
      list.append(option);
    });
    input.addEventListener('input', () => set(input.value));
    wrap.append(input, list);
    root.append(wrap);
  };

  if (widget === 'select' && options && options.length) {
    const select = document.createElement('select');
    select.className = 'yaml-select';
    let matched = options.find(option => option === fallback);
    if (!matched && draft.value !== undefined && options.find(option => option === draft.value)) matched = draft.value;
    options.forEach((option, index) => {
      const element = document.createElement('option');
      element.value = String(index);
      element.textContent = String(option);
      element.selected = Boolean(matched !== undefined && option === matched);
      select.append(element);
    });
    if (!matched) {
      const custom = document.createElement('option');
      custom.value = String(options.length);
      custom.textContent = draft.value === undefined || draft.value === null ? '' : String(draft.value);
      custom.selected = true;
      select.append(custom);
    }
    select.addEventListener('change', () => {
      const index = Number(select.value);
      set(index < options.length ? options[index] : draft.value);
    });
    root.append(select);
  } else if (widget === 'combobox' || (widget === 'select' && (!options || !options.length))) {
    combobox();
  } else if (widget === 'toggle' && (typeof fallback === 'boolean' || String(meta.type || '').includes('boolean'))) {
    const label = document.createElement('label');
    label.className = 'yaml-inline';
    const input = document.createElement('input');
    input.type = 'checkbox';
    input.className = 'toggle';
    input.checked = draft.value === true;
    input.addEventListener('change', () => set(input.checked));
    label.append(input);
    root.append(label);
  } else if (widget === 'password' || meta.sensitive === true) {
    const wrap = document.createElement('div');
    wrap.className = 'yaml-secret';
    const input = document.createElement('input');
    input.type = 'password';
    input.className = 'yaml-input';
    input.value = meta.sensitive === true ? '' : String(draft.value === undefined || draft.value === null ? '' : draft.value);
    input.autocomplete = 'off';
    input.addEventListener('input', () => set(input.value));
    const reveal = makeButton(T('options.yamlShow'), 'btn subtle tiny yaml-btn', () => {
      input.type = input.type === 'password' ? 'text' : 'password';
      reveal.textContent = input.type === 'password' ? T('options.yamlShow') : T('options.yamlHide');
    });
    wrap.append(input, reveal);
    root.append(wrap);
  } else if (widget === 'number') {
    const wrap = document.createElement('div');
    wrap.className = 'yaml-number';
    const input = document.createElement('input');
    input.type = 'number';
    input.className = 'yaml-input';
    const numeric = Number(draft.value);
    input.value = String(Number.isFinite(numeric) ? numeric : '');
    const min = meta.min !== undefined ? Number(meta.min) : null;
    const max = meta.max !== undefined ? Number(meta.max) : null;
    if (Number.isFinite(min)) input.min = String(min);
    if (Number.isFinite(max)) input.max = String(max);
    input.addEventListener('change', () => {
      const raw = input.value.trim();
      if (raw === '') { set(''); return; }
      const parsed = Number(raw);
      if (!Number.isFinite(parsed)) { input.value = String(draft.value ?? ''); return; }
      let resolved = parsed;
      if (Number.isFinite(min) && resolved < min) resolved = min;
      if (Number.isFinite(max) && resolved > max) resolved = max;
      set(resolved);
      input.value = String(resolved);
    });
    wrap.append(input);
    if (meta.unit) {
      const unit = document.createElement('span');
      unit.className = 'yaml-unit';
      unit.textContent = meta.unit;
      wrap.append(unit);
    }
    root.append(wrap);
  } else if (widget === 'map' || widget === 'group') {
    const empty = document.createElement('div');
    empty.className = 'yaml-empty';
    empty.textContent = T('options.yamlEmptyContainer');
    root.append(empty);
    draft.value = {};
  } else if (widget === 'list' || widget === 'repeater') {
    const empty = document.createElement('div');
    empty.className = 'yaml-empty';
    empty.textContent = T('options.yamlEmptyContainer');
    root.append(empty);
    draft.value = [];
  } else if (widget === 'url') {
    const wrap = document.createElement('div');
    wrap.className = 'yaml-url';
    const input = document.createElement('input');
    input.type = 'url';
    input.className = 'yaml-input';
    input.spellcheck = false;
    const initial = draft.value === undefined || draft.value === null ? '' : String(draft.value);
    input.value = initial;
    let lastGood = initial;
    const error = document.createElement('span');
    error.className = 'yaml-error';
    error.hidden = true;
    const validate = () => {
      const raw = input.value.trim();
      if (raw === '') { lastGood = ''; error.hidden = true; set(''); return; }
      try {
        new URL(raw);
      } catch (e) {
        error.textContent = T('options.yamlInvalidUrl');
        error.hidden = false;
        input.value = lastGood;
        return;
      }
      lastGood = raw;
      error.hidden = true;
      set(raw);
    };
    input.addEventListener('change', validate);
    wrap.append(input, error);
    root.append(wrap);
  } else if (widget === 'template') {
    const wrap = document.createElement('div');
    wrap.className = 'yaml-template';
    const input = document.createElement('input');
    input.type = 'text';
    input.className = 'yaml-input';
    const initial = draft.value === undefined || draft.value === null ? '' : String(draft.value);
    input.value = initial;
    const insert = token => {
      const start = input.selectionStart ?? input.value.length;
      const end = input.selectionEnd ?? input.value.length;
      const next = input.value.slice(0, start) + token + input.value.slice(end);
      input.value = next;
      input.setSelectionRange(start + token.length, start + token.length);
      set(next);
      input.focus();
    };
    yamlPlaceholderValues(meta).forEach(placeholder => {
      wrap.append(makeButton(placeholder, 'btn subtle tiny yaml-btn', () => insert(placeholder)));
    });
    input.addEventListener('input', () => set(input.value));
    wrap.append(input);
    root.append(wrap);
  } else {
    const str = draft.value === undefined || draft.value === null ? '' : String(draft.value);
    const isMultiline = str.length > 100 || str.includes('\n');
    const input = document.createElement(isMultiline ? 'textarea' : 'input');
    if (!isMultiline) input.type = 'text';
    input.className = isMultiline ? 'yaml-textarea' : 'yaml-input';
    input.spellcheck = false;
    input.value = str;
    input.addEventListener('input', () => set(input.value));
    root.append(input);
  }
  draft.root = root;
  return draft;
}

function yamlEnsurePath(root, segments) {
  let cur = root;
  for (const segment of segments) {
    const value = cur[segment];
    if (value === undefined || value === null) {
      cur[segment] = {};
      cur = cur[segment];
    } else if (isPlainObject(value)) {
      cur = value;
    } else {
      return null;
    }
  }
  return cur;
}

function openYamlAddModal(targetPath) {
  yamlAddTarget = targetPath || '';
  yamlAddBlocks = yamlAvailableBlocks(yamlAddTarget);
  yamlAddSelected = yamlAddBlocks[0] || null;
  yamlRenderBlockList();
  renderYamlAddForm();
  if (yamlAddBackdrop) yamlAddBackdrop.hidden = false;
  document.body.classList.add('yaml-modal-open');
  if (yamlAddConfirmBtn) yamlAddConfirmBtn.disabled = !yamlAddSelected;
  const first = yamlAddBlocksEl.querySelector('.yaml-block-item');
  if (first) first.focus();
}

function closeYamlAddModal() {
  if (!yamlAddBackdrop || yamlAddBackdrop.hidden) return;
  yamlAddBackdrop.hidden = true;
  document.body.classList.remove('yaml-modal-open');
  yamlAddSelected = null;
  yamlAddDraft = null;
}

function confirmYamlAdd() {
  if (!yamlAddSelected || !yamlAddDraft) return;
  const segments = yamlAddSelected.full.split('.');
  const parent = yamlEnsurePath(unshackleData, segments.slice(0, -1));
  if (parent === null) return;
  pathSet(unshackleData, segments, cloneValue(yamlAddDraft.value));
  markUnshackleDirty();
  renderUnshackleEditor();
  closeYamlAddModal();
}

function addMapField(path) {
  openYamlAddModal(path.join('.'));
}

function addListItem(path) {
  const target = pathGet(unshackleData, path);
  if (!Array.isArray(target)) return;
  let type = 'string';
  if (target.length > 0) {
    type = typeOfValue(target[target.length - 1]);
  } else {
    const picked = promptType('string');
    if (picked === null) return;
    type = picked;
  }
  if (type === 'map' && target.length > 0 && isPlainObject(target[target.length - 1])) {
    const template = {};
    Object.entries(target[target.length - 1]).forEach(([k, v]) => { template[k] = defaultForType(typeOfValue(v)); });
    target.push(template);
  } else {
    target.push(defaultForType(type));
  }
  markUnshackleDirty();
  renderUnshackleEditor();
}

async function loadUnshackleConfig(force = false) {
  if (!unshackleEditorEl) return;
  if (unshackleLoaded && !force) return;
  unshackleErrorEl.textContent = '';
  unshackleSavedEl.hidden = true;
  try {
    const response = await fetch('/api/unshackle/config');
    const data = await response.json();
    if (!response.ok) throw new Error(data.error || `HTTP ${response.status}`);
    unshackleData = isPlainObject(data.data) ? cloneValue(data.data) : {};
    unshackleSections = Array.isArray(data.sections) ? data.sections : [];
    unshackleDescriptions = isPlainObject(data.descriptions) ? data.descriptions : {};
    unshackleMetadata = isPlainObject(data.metadata) ? data.metadata : {};
    if (!unshackleLoaded && unshackleSections.length) {
      unshackleActive = unshackleSections[0].title;
    }
    if (unshacklePathEl) unshacklePathEl.textContent = data.path || '';
    if (data.exists === false) {
      unshackleErrorEl.textContent = T('options.unshackleMissing');
    }
    unshackleLoaded = true;
    renderUnshackleEditor();
  } catch (e) {
    unshackleErrorEl.textContent = TR(e.message);
  }
}

async function saveUnshackleConfig() {
  if (!saveUnshackleBtn) return;
  unshackleErrorEl.textContent = '';
  saveUnshackleBtn.disabled = true;
  try {
    const response = await fetch('/api/unshackle/config', {
      method: 'POST',
      headers: { 'Content-Type': 'application/json' },
      body: JSON.stringify({ data: unshackleData })
    });
    const data = await response.json();
    if (!response.ok) throw new Error(data.error || `HTTP ${response.status}`);
    unshackleData = isPlainObject(data.data) ? cloneValue(data.data) : {};
    if (unshacklePathEl) unshacklePathEl.textContent = data.path || '';
    unshackleLoaded = true;
    renderUnshackleEditor();
    showUnshackleSaved();
  } catch (e) {
    unshackleErrorEl.textContent = TR(e.message);
  } finally {
    saveUnshackleBtn.disabled = false;
  }
}

if (reloadUnshackleBtn) reloadUnshackleBtn.addEventListener('click', () => loadUnshackleConfig(true));
if (saveUnshackleBtn) saveUnshackleBtn.addEventListener('click', saveUnshackleConfig);
if (yamlAddBackdrop) {
  yamlAddBackdrop.addEventListener('mousedown', event => {
    if (event.target === yamlAddBackdrop) closeYamlAddModal();
  });
  document.addEventListener('keydown', event => {
    if (event.key === 'Escape' && !yamlAddBackdrop.hidden) closeYamlAddModal();
  });
}
if (yamlAddCancelBtn) yamlAddCancelBtn.addEventListener('click', closeYamlAddModal);
if (yamlAddCloseBtn) yamlAddCloseBtn.addEventListener('click', closeYamlAddModal);
if (yamlAddConfirmBtn) yamlAddConfirmBtn.addEventListener('click', confirmYamlAdd);
if (yamlSearchEl) {
  yamlSearchEl.addEventListener('input', () => {
    unshackleQuery = yamlSearchEl.value.trim().toLowerCase();
    renderUnshackleEditor();
  });
}
function applyYamlAdvanced() {
  yamlAdvanced = yamlAdvancedEl ? yamlAdvancedEl.checked : false;
  renderUnshackleEditor();
}
if (yamlAdvancedEl) {
  try {
    yamlAdvanced = localStorage.getItem('crisperfx.yamlAdvanced') === '1';
  } catch (e) {
    yamlAdvanced = false;
  }
  yamlAdvancedEl.checked = yamlAdvanced;
  yamlAdvancedEl.addEventListener('change', () => {
    try {
      localStorage.setItem('crisperfx.yamlAdvanced', yamlAdvancedEl.checked ? '1' : '0');
    } catch (e) {}
    applyYamlAdvanced();
  });
}
if (optionsResetSearchBtn) {
  optionsResetSearchBtn.addEventListener('click', () => {
    if (activeOptionsTab === 'app') {
      if (appSearchEl) appSearchEl.value = '';
      filterAppOptions();
    } else {
      unshackleQuery = '';
      if (yamlSearchEl) yamlSearchEl.value = '';
      renderUnshackleEditor();
    }
  });
}

window.addEventListener('languagechange', () => {
  savedEl.textContent = T('options.saved');
  if (yamlNoticeDismissBtn) yamlNoticeDismissBtn.setAttribute('aria-label', T('options.yamlSecretDismiss'));
  const unshackleSavedEl = document.getElementById('unshackleSaved');
  if (unshackleSavedEl) unshackleSavedEl.textContent = T('options.saved');
  if (optionsCrumbEl) optionsCrumbEl.textContent = labelize(T(activeOptionsTab === 'app' ? 'options.tabApp' : 'options.tabUnshackle')).toUpperCase();
  filterAppOptions();
  renderUnshackleEditor();
});

function initYamlNotice() {
  if (!yamlNoticeEl) return;
  if (yamlNoticeDismissBtn) {
    const label = T('options.yamlSecretDismiss');
    yamlNoticeDismissBtn.setAttribute('aria-label', label);
    yamlNoticeDismissBtn.title = label;
    yamlNoticeDismissBtn.addEventListener('click', () => {
      yamlNoticeEl.hidden = true;
      try { localStorage.setItem('crisperfx.yamlSecretNoticeDismissed', '1'); } catch (e) {}
    });
  }
  try {
    if (localStorage.getItem('crisperfx.yamlSecretNoticeDismissed') === '1') yamlNoticeEl.hidden = true;
  } catch (e) {}
}
initYamlNotice();

switchOptionsTab('app');
loadOptions();
