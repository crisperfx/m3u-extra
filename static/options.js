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

window.addEventListener('languagechange', () => {
  savedEl.textContent = T('options.saved');
  const unshackleSavedEl = document.getElementById('unshackleSaved');
  if (unshackleSavedEl) unshackleSavedEl.textContent = T('options.saved');
});

// Options tabs
const optionsTabs = Array.from(document.querySelectorAll('[data-options-tab]'));
const optionsPanels = {
  app: document.getElementById('options-tab-app'),
  unshackle: document.getElementById('options-tab-unshackle'),
};
function switchOptionsTab(name) {
  const target = optionsPanels[name] ? name : 'app';
  optionsTabs.forEach(btn => {
    const active = btn.dataset.optionsTab === target;
    btn.classList.toggle('active', active);
    btn.setAttribute('aria-selected', active ? 'true' : 'false');
  });
  Object.entries(optionsPanels).forEach(([key, panel]) => {
    if (panel) panel.hidden = key !== target;
  });
  if (target === 'unshackle') loadUnshackleConfig();
}
optionsTabs.forEach(btn => btn.addEventListener('click', () => switchOptionsTab(btn.dataset.optionsTab)));

// Unshackle YAML editor
const unshackleEditorEl = document.getElementById('unshackleConfigEditor');
const unshackleErrorEl = document.getElementById('unshackleError');
const unshackleSavedEl = document.getElementById('unshackleSaved');
const unshacklePathEl = document.getElementById('unshackleConfigPath');
const reloadUnshackleBtn = document.getElementById('reloadUnshackleConfig');
const saveUnshackleBtn = document.getElementById('saveUnshackleConfig');
let unshackleData = {};
let unshackleLoaded = false;
let unshackleSaveTimer = null;

function showUnshackleSaved() {
  if (!unshackleSavedEl) return;
  unshackleSavedEl.hidden = false;
  if (unshackleSaveTimer) clearTimeout(unshackleSaveTimer);
  unshackleSaveTimer = setTimeout(() => { unshackleSavedEl.hidden = true; }, 2000);
}

function isPlainObject(value) {
  return value && typeof value === 'object' && !Array.isArray(value);
}

function cloneValue(value) {
  return JSON.parse(JSON.stringify(value));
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

function scalarEditor(value, path, onStructureChange) {
  const type = typeOfValue(value);
  if (type === 'boolean') {
    const wrap = document.createElement('label');
    wrap.className = 'yaml-inline';
    const input = document.createElement('input');
    input.type = 'checkbox';
    input.className = 'toggle';
    input.checked = Boolean(value);
    input.addEventListener('change', () => { pathSet(unshackleData, path, input.checked); });
    const text = document.createElement('span');
    text.className = 'yaml-label';
    text.textContent = input.checked ? 'true' : 'false';
    input.addEventListener('change', () => { text.textContent = input.checked ? 'true' : 'false'; });
    wrap.append(input, text);
    return wrap;
  }
  if (type === 'number') {
    const input = document.createElement('input');
    input.type = 'number';
    input.step = 'any';
    input.className = 'yaml-input';
    input.value = String(value);
    input.addEventListener('input', () => {
      const raw = input.value;
      if (raw === '' || raw === '-' || raw === '.' || raw === '-.') return;
      const num = Number(raw);
      if (!Number.isNaN(num)) pathSet(unshackleData, path, num);
    });
    input.addEventListener('change', () => {
      const raw = input.value.trim();
      if (raw === '') { pathSet(unshackleData, path, 0); input.value = '0'; return; }
      const num = Number(raw);
      if (!Number.isNaN(num)) { pathSet(unshackleData, path, num); input.value = String(num); }
    });
    return input;
  }
  const isMultiline = type === 'string' && String(value).includes('\n');
  const input = document.createElement(isMultiline ? 'textarea' : 'input');
  if (!isMultiline) input.type = 'text';
  input.className = isMultiline ? 'yaml-textarea' : 'yaml-input';
  if (value === null) {
    input.placeholder = 'null';
    input.value = '';
  } else {
    input.value = String(value ?? '');
  }
  input.addEventListener('input', () => {
    if (value === null && input.value === '') { pathSet(unshackleData, path, null); return; }
    pathSet(unshackleData, path, input.value);
  });
  return input;
}

function makeButton(label, className, onClick) {
  const btn = document.createElement('button');
  btn.type = 'button';
  btn.className = className;
  btn.textContent = label;
  btn.addEventListener('click', onClick);
  return btn;
}

function renderValue(value, path, keyLabel, onStructureChange, allowDelete) {
  const type = typeOfValue(value);
  const wrap = document.createElement('div');
  wrap.className = type === 'map' || (type === 'list' && value.some(v => isPlainObject(v) || Array.isArray(v))) ? 'yaml-group' : 'yaml-field';

  if (type === 'map') {
    const head = document.createElement('div');
    head.className = 'yaml-group-head';
    const title = document.createElement('h4');
    title.className = 'yaml-group-title';
    title.textContent = keyLabel;
    head.append(title);
    const actions = document.createElement('div');
    actions.className = 'yaml-actions';
    actions.append(makeButton(T('options.yamlAddField'), 'btn subtle tiny yaml-btn', () => addMapField(path)));
    if (allowDelete) actions.append(makeButton(T('action.delete'), 'btn danger tiny yaml-btn', () => { pathDelete(unshackleData, path); onStructureChange(); }));
    head.append(actions);
    wrap.append(head);

    const fields = document.createElement('div');
    fields.className = 'yaml-fields';
    const entries = Object.entries(value);
    if (!entries.length) {
      const empty = document.createElement('div');
      empty.className = 'yaml-empty';
      empty.textContent = T('options.yamlEmpty');
      fields.append(empty);
    }
    entries.forEach(([childKey, childValue]) => {
      const childPath = path.concat(childKey);
      const childType = typeOfValue(childValue);
      if (childType === 'map' || (childType === 'list' && (childValue.length === 0 || childValue.some(v => isPlainObject(v) || Array.isArray(v))))) {
        fields.append(renderValue(childValue, childPath, childKey, onStructureChange, true));
      } else {
        const field = document.createElement('div');
        field.className = 'yaml-field';
        const row = document.createElement('div');
        row.className = 'yaml-field-row';
        const label = document.createElement('label');
        label.className = 'yaml-label';
        label.textContent = childKey;
        row.append(label);
        const right = document.createElement('div');
        right.className = 'yaml-inline';
        if (childType === 'boolean') right.append(scalarEditor(childValue, childPath, onStructureChange));
        right.append(makeButton(T('action.delete'), 'btn danger tiny yaml-btn', () => { pathDelete(unshackleData, childPath); onStructureChange(); }));
        row.append(right);
        field.append(row);
        if (childType !== 'boolean') field.append(scalarEditor(childValue, childPath, onStructureChange));
        fields.append(field);
      }
    });
    wrap.append(fields);
    return wrap;
  }

  if (type === 'list') {
    const head = document.createElement('div');
    head.className = 'yaml-group-head';
    const title = document.createElement('h4');
    title.className = 'yaml-group-title';
    title.textContent = keyLabel;
    head.append(title);
    const actions = document.createElement('div');
    actions.className = 'yaml-actions';
    actions.append(makeButton(T('options.yamlAddItem'), 'btn subtle tiny yaml-btn', () => addListItem(path)));
    if (allowDelete) actions.append(makeButton(T('action.delete'), 'btn danger tiny yaml-btn', () => { pathDelete(unshackleData, path); onStructureChange(); }));
    head.append(actions);
    wrap.append(head);

    const list = document.createElement('div');
    list.className = 'yaml-list';
    if (!value.length) {
      const empty = document.createElement('div');
      empty.className = 'yaml-empty';
      empty.textContent = T('options.yamlEmptyList');
      list.append(empty);
    }
    value.forEach((item, index) => {
      const itemPath = path.concat(index);
      const itemType = typeOfValue(item);
      const row = document.createElement('div');
      row.className = 'yaml-list-item';
      if (itemType === 'map' || itemType === 'list') {
        row.append(renderValue(item, itemPath, `${keyLabel}[${index}]`, onStructureChange, false));
      } else {
        row.append(scalarEditor(item, itemPath, onStructureChange));
      }
      row.append(makeButton(T('action.delete'), 'btn danger tiny yaml-btn', () => { pathDelete(unshackleData, itemPath); onStructureChange(); }));
      list.append(row);
    });
    wrap.append(list);
    return wrap;
  }

  // scalar
  const row = document.createElement('div');
  row.className = 'yaml-field-row';
  const label = document.createElement('label');
  label.className = 'yaml-label';
  label.textContent = keyLabel;
  row.append(label);
  const actions = document.createElement('div');
  actions.className = 'yaml-inline';
  if (type === 'boolean') actions.append(scalarEditor(value, path, onStructureChange));
  if (allowDelete) actions.append(makeButton(T('action.delete'), 'btn danger tiny yaml-btn', () => { pathDelete(unshackleData, path); onStructureChange(); }));
  row.append(actions);
  wrap.append(row);
  if (type !== 'boolean') wrap.append(scalarEditor(value, path, onStructureChange));
  return wrap;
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

function addMapField(path) {
  const target = pathGet(unshackleData, path);
  if (!isPlainObject(target)) return;
  const name = window.prompt(T('options.yamlKeyPrompt'));
  if (name === null) return;
  const key = name.trim();
  if (!key) return;
  if (Object.prototype.hasOwnProperty.call(target, key)) {
    window.alert(T('options.yamlKeyExists'));
    return;
  }
  const type = promptType('string');
  if (type === null) return;
  target[key] = defaultForType(type);
  renderUnshackleEditor();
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
  // for object template, clone keys with defaults
  if (type === 'map' && target.length > 0 && isPlainObject(target[target.length - 1])) {
    const template = {};
    Object.entries(target[target.length - 1]).forEach(([k, v]) => { template[k] = defaultForType(typeOfValue(v)); });
    target.push(template);
  } else {
    target.push(defaultForType(type));
  }
  renderUnshackleEditor();
}

function renderUnshackleEditor() {
  if (!unshackleEditorEl) return;
  unshackleEditorEl.textContent = '';
  if (!isPlainObject(unshackleData)) {
    unshackleData = {};
  }
  unshackleEditorEl.append(renderValue(unshackleData, [], 'unshackle.yaml', renderUnshackleEditor, false));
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
    if (unshacklePathEl) unshacklePathEl.textContent = data.path || '/unshackle/unshackle.yaml';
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
    if (unshacklePathEl) unshacklePathEl.textContent = data.path || '/unshackle/unshackle.yaml';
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

loadOptions();
