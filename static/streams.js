(function () {
  const GROUPS = [
    ['video', 'stream.video'],
    ['audio', 'stream.audio'],
    ['subtitle', 'stream.subtitle']
  ];
  const KIND_LABELS = {
    video: 'stream.video',
    audio: 'stream.audio',
    subtitle: 'stream.subtitle'
  };
  const T = key => (window.t ? window.t(key) : key);
  const TL = (label, code) => (window.tl ? window.tl(label, code) : label);

  function mainText(key, stream) {
    if (key === 'video') return stream.resolution || stream.name || T('stream.video');
    const raw = stream.language || stream.name || T('common.unknown');
    const language = TL(raw, stream.language_code);
    return stream.language_code ? `${language} (${stream.language_code})` : language;
  }

  function extraText(key, stream) {
    const bits = [];
    if (stream.details) bits.push(stream.details);
    if (stream.track) bits.push(`${T('stream.track')} ${stream.track}`);
    return bits.join(' · ');
  }

  function build(job) {
    const streams = job && job.streams;
    if (!streams) return null;
    const available = (streams && streams.available_streams) || {};
    const sourceFor = (key) => {
      const selected = Array.isArray(streams[key]) ? streams[key] : [];
      const real = selected.filter(
        (stream) => stream && stream.track != null && String(stream.track).trim() !== ''
      );
      if (real.length || streams.list_selection) return real;
      const avail = Array.isArray(available[key]) ? available[key] : [];
      return avail.filter(
        (stream) => stream && stream.track != null && String(stream.track).trim() !== ''
      );
    };
    const rows = [];
    GROUPS.forEach(([key, labelKey]) => {
      sourceFor(key).forEach((stream) => {
        if (stream && stream.label === 'Video bitrate') return;
        rows.push({ key, label: T(labelKey), stream });
      });
    });
    const externalSeen = new Set();
    ((job && job.external_subtitles) || []).forEach((item) => {
      const code = String((item && item.languageCode) || '').trim();
      if (!code || externalSeen.has(code)) return;
      externalSeen.add(code);
      rows.push({
        key: 'subtitle',
        label: T('stream.subtitle'),
        stream: {
          name: `${T('stream.external')}: ${code}`,
          details: String((item && item.type) || '')
        }
      });
    });
    const keyRows = Array.isArray(job && job.keys) ? job.keys : [];
    if (!rows.length && !keyRows.length) return null;

    const container = document.createElement('div');
    container.className = 'streams-wrap';

    if (rows.length) {
      const wrap = document.createElement('div');
      wrap.className = 'streams';
      const heading = document.createElement('div');
      heading.className = 'streams-head';
      heading.textContent = T('stream.selected');
      wrap.append(heading);

      rows.forEach(({ key, label, stream }) => {
        const row = document.createElement('div');
        row.className = `stream-row ${key}`;
        if (stream.raw) row.title = stream.raw;

        const kind = document.createElement('span');
        kind.className = 'stream-kind';
        kind.textContent = label;

        const main = document.createElement('span');
        main.className = 'stream-main';
        main.textContent = mainText(key, stream);

        row.append(kind, main);
        const extraValue = extraText(key, stream);
        if (extraValue) {
          const extra = document.createElement('span');
          extra.className = 'stream-extra';
          extra.textContent = extraValue;
          row.append(extra);
        }
        wrap.append(row);
      });
      container.append(wrap);
    }

    if (keyRows.length) {
      const keysWrap = document.createElement('div');
      keysWrap.className = 'streams keys';
      const keysHeading = document.createElement('div');
      keysHeading.className = 'streams-head';
      keysHeading.textContent = 'KEY';
      keysWrap.append(keysHeading);

      keyRows.forEach((item) => {
        const row = document.createElement('div');
        row.className = 'stream-row key';
        const kind = document.createElement('span');
        kind.className = 'stream-kind';
        kind.textContent = 'KEY';
        const main = document.createElement('span');
        main.className = 'stream-main key-value';
        main.textContent = `${item.kid || ''}:${item.key || ''}`;
        row.append(kind, main);
        keysWrap.append(row);
      });
      container.append(keysWrap);
    }
    return container;
  }

  function progressText(item) {
    const label = item.label || '';
    const base = String(item.text || '').replace(/^\[download\]\s*/i, '').trim();
    if (base) {
      if (label && !base.includes(label)) return `${label} · ${base}`;
      return base;
    }
    const parts = [label, `${item.current}/${item.total}`, `${item.percent}%`, item.tail];
    return parts.filter(Boolean).join(' ');
  }

  function buildProgress(job) {
    if (!job || job.status !== 'running') return null;
    const streams = job.progress_streams;
    if (!streams) return null;
    const rows = [];
    GROUPS.forEach(([key, labelKey]) => {
      (streams[key] || []).forEach((item) => rows.push({ item, labelKey }));
    });
    if (!rows.length) return null;

    const wrap = document.createElement('div');
    wrap.className = 'streams progress-streams';
    const heading = document.createElement('div');
    heading.className = 'streams-head';
    heading.textContent = T('stream.progress');
    wrap.append(heading);

    rows.forEach(({ item, labelKey }) => {
      const kindKey = item.kind || labelKey.replace(/^stream\./, '');
      const row = document.createElement('div');
      row.className = `stream-row progress-row ${kindKey}`;
      const top = document.createElement('div');
      top.className = 'progress-row-top';
      const kind = document.createElement('span');
      kind.className = 'stream-kind';
      kind.textContent = T(KIND_LABELS[kindKey] || labelKey);
      const text = document.createElement('span');
      text.className = 'progress-line';
      text.textContent = progressText(item);
      const pct = document.createElement('span');
      pct.className = 'stream-pct';
      pct.textContent = `${item.percent}%`;
      top.append(kind, text, pct);
      const bar = document.createElement('div');
      bar.className = 'stream-bar';
      const fill = document.createElement('i');
      fill.style.width = `${Math.max(0, Math.min(100, item.percent || 0))}%`;
      bar.append(fill);
      row.append(top, bar);
      wrap.append(row);
    });
    return wrap;
  }

  function buildActive(job) {
    if (!job || job.status !== 'running') return null;
    const item = job.active_stream;
    if (!item) return null;
    const wrap = document.createElement('div');
    wrap.className = 'streams active-stream';
    const heading = document.createElement('div');
    heading.className = 'streams-head';
    heading.textContent = T('stream.active');
    const kindKey = item.kind || 'video';
    const row = document.createElement('div');
    row.className = `stream-row ${kindKey}`;
    const kind = document.createElement('span');
    kind.className = 'stream-kind';
    kind.textContent = T(KIND_LABELS[kindKey] || 'stream.video');
    const text = document.createElement('span');
    text.className = 'progress-line';
    text.textContent = progressText(item);
    const pct = document.createElement('span');
    pct.className = 'stream-pct';
    pct.textContent = `${item.percent}%`;
    row.append(kind, text, pct);
    const bar = document.createElement('div');
    bar.className = 'active-bar';
    const fill = document.createElement('i');
    fill.style.width = `${Math.max(0, Math.min(100, item.percent || 0))}%`;
    bar.append(fill);
    wrap.append(heading, row, bar);
    return wrap;
  }

  window.renderSelectedStreams = build;
  window.renderStreamProgress = buildProgress;
  window.renderActiveStream = buildActive;
})();
