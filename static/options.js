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

function yamlSelectControl(value, path, options) {
  const select = document.createElement('select');
  select.className = 'yaml-select';
  const current = String(value ?? '');
  const matched = options.find(option => String(option) === current);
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
    custom.textContent = current;
    custom.selected = true;
    select.append(custom);
  }
  select.addEventListener('change', () => {
    const index = Number(select.value);
    const resolved = index < options.length ? options[index] : current;
    pathSet(unshackleData, path, resolved);
    markUnshackleDirty();
  });
  return select;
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

function yamlMetaBlock(full) {
  const meta = yamlMeta(full);
  if (!meta) return null;
  const parts = [];
  if (meta.type) parts.push(`${T('options.yamlType')}: ${meta.type}`);
  if (meta.options) parts.push(`${T('options.yamlOptions')}: ${meta.options}`);
  if (meta.default) parts.push(`${T('options.yamlDefault')}: ${meta.default}`);
  if (meta.widget) parts.push(`${T('options.yamlWidget')}: ${meta.widget}`);
  if (!parts.length && !meta.note) return null;
  const wrap = document.createElement('div');
  if (parts.length) {
    const metaEl = document.createElement('div');
    metaEl.className = 'yaml-meta';
    metaEl.textContent = parts.join(' · ');
    wrap.append(metaEl);
  }
  if (meta.note) {
    const note = document.createElement('div');
    note.className = 'yaml-note';
    note.textContent = meta.note;
    note.hidden = !yamlAdvanced;
    wrap.append(note);
  }
  return wrap;
}

function scalarControl(value, path, key, meta) {
  const type = typeOfValue(value);
  if (type === 'boolean') {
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
  if (type === 'number') {
    const input = document.createElement('input');
    input.type = 'number';
    input.step = Number.isInteger(value) ? '1' : 'any';
    input.className = 'yaml-input';
    input.value = String(value);
    input.addEventListener('input', () => {
      const raw = input.value;
      if (raw === '' || raw === '-' || raw === '.' || raw === '-.') return;
      const num = Number(raw);
      if (!Number.isNaN(num)) { pathSet(unshackleData, path, num); markUnshackleDirty(); }
    });
    input.addEventListener('change', () => {
      const raw = input.value.trim();
      if (raw === '') { pathSet(unshackleData, path, 0); input.value = '0'; markUnshackleDirty(); return; }
      const num = Number(raw);
      if (!Number.isNaN(num)) { pathSet(unshackleData, path, num); input.value = String(num); markUnshackleDirty(); }
    });
    return input;
  }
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
  if (meta && meta.widget === 'select') {
    const options = parseYamlOptionList(meta.options);
    if (options && options.length) return yamlSelectControl(value, path, options);
  }
  if (meta && (meta.widget === 'password' || meta.sensitive === true || meta.sensitive === 'true') && type === 'string') {
    return yamlPasswordControl(value, path);
  }
  const str = String(value ?? '');
  const isMultiline = str.length > 100 || str.includes('\n');
  if (secretKey.test(key || '')) return yamlPasswordControl(value, path);
  const input = document.createElement(isMultiline ? 'textarea' : 'input');
  if (!isMultiline) input.type = 'text';
  input.className = isMultiline ? 'yaml-textarea' : 'yaml-input';
  input.value = str;
  input.addEventListener('input', () => { pathSet(unshackleData, path, input.value); markUnshackleDirty(); });
  return input;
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
    const list = document.createElement('div');
    list.className = 'yaml-list';
    const entries = value
      .map((item, index) => arrayEntryNode(item, path.concat(index), index, filter))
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
  const control = document.createElement('div');
  control.className = 'yaml-control yaml-inline';
  control.append(scalarControl(value, path, key, yamlMeta(full)));
  if (path.length > 1 && type === 'boolean') {
    control.append(makeButton(T('action.delete'), 'btn danger tiny yaml-btn', () => {
      pathDelete(unshackleData, path);
      markUnshackleDirty();
      renderUnshackleEditor();
    }));
  }
  row.append(label, control);
  if (path.length > 1 && type !== 'boolean') {
    row.classList.add('has-delete');
    row.append(makeButton(T('action.delete'), 'btn danger tiny yaml-btn', () => {
      pathDelete(unshackleData, path);
      markUnshackleDirty();
      renderUnshackleEditor();
    }));
  }
  field.append(row);
  const description = yamlDescription(full);
  if (description) field.append(description);
  const meta = yamlMetaBlock(full);
  if (meta) field.append(meta);
  return field;
}

function arrayEntryNode(value, path, index, filter) {
  const item = document.createElement('div');
  item.className = 'yaml-list-item';
  const title = document.createElement('div');
  title.className = 'yaml-list-title';
  const name = document.createElement('span');
  name.textContent = `${T('options.yamlItem')} ${index + 1}`;
  title.append(name, makeButton(T('action.delete'), 'btn danger tiny yaml-btn', () => {
    pathDelete(unshackleData, path);
    markUnshackleDirty();
    renderUnshackleEditor();
  }));
  const body = document.createElement('div');
  body.className = 'yaml-list-body';
  if (isPlainObject(value)) {
    Object.entries(value).forEach(([childKey, childValue]) => {
      const child = fieldNode(childKey, childValue, path.concat(childKey), filter);
      if (child) body.append(child);
    });
  } else if (Array.isArray(value)) {
    value.forEach((childValue, childIndex) => {
      const child = arrayEntryNode(childValue, path.concat(childIndex), childIndex, filter);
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
  markUnshackleDirty();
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
