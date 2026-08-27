/* Workspace state: the bundle, the selected theme, unsent local edits, and the
   live connection to design/tools/serve.py.

   Two modes:
     served  - fetch /api/*, live updates over SSE, messages POST to the mailbox
     offline - index.html opened from disk; data comes from data/workspace.js and
               messages are downloaded as files for the designer to drop in. */
(function (global) {
  'use strict';

  const listeners = new Set();

  // Storage can be missing or throw outright (private windows, some file://
  // and sandboxed contexts), so every read and write is guarded.
  function readSetting(key, fallback) {
    try { return localStorage.getItem(key) || fallback; } catch (error) { return fallback; }
  }
  function writeSetting(key, value) {
    try { localStorage.setItem(key, value); } catch (error) { /* not persisted */ }
  }

  const Store = {
    bundle: null,
    theme: readSetting('sudaku.theme', 'light-modern'),
    view: location.hash.replace('#', '') || 'tokens',
    snapshot: Boolean(global.__SUDAKU_SNAPSHOT__),  // one-file export, no server
    online: false,      // the local server answered
    live: false,        // the event stream is connected
    edits: {},          // themeId -> { role: '#RRGGBB' } - preview only, unsent
    selection: null,    // { scope, name } currently in the inspector
    filter: '',
    componentGroup: '',
    composePrefill: null,
    compareThemes: false,
  };

  function subscribe(fn) { listeners.add(fn); return () => listeners.delete(fn); }
  function emit(reason) { listeners.forEach((fn) => fn(reason)); }

  async function api(path, options) {
    const response = await fetch(path, Object.assign({ headers: {} }, options));
    const text = await response.text();
    let payload = {};
    try { payload = text ? JSON.parse(text) : {}; } catch (err) { payload = { raw: text }; }
    if (!response.ok) throw new Error(payload.error || `${response.status} ${response.statusText}`);
    return payload;
  }

  async function load() {
    try {
      if (Store.snapshot) throw new Error('snapshot');
      Store.bundle = await api('/api/workspace');
      Store.online = true;
    } catch (err) {
      if (!global.__SUDAKU_WORKSPACE__) {
        throw new Error(
          'No workspace data. Run: python3 design/tools/build.py (then reload), '
          + 'or start python3 design/tools/serve.py.');
      }
      Store.bundle = global.__SUDAKU_WORKSPACE__;
      Store.online = false;
    }
    if (!Store.bundle.themes.some((theme) => theme.id === Store.theme)) {
      Store.theme = Store.bundle.themes[0].id;
    }
    emit('load');
    return Store.bundle;
  }

  async function refreshMailbox() {
    if (!Store.online) return;
    Store.bundle.mailbox = await api('/api/mailbox');
    emit('mailbox');
  }

  function connect(onEvent) {
    if (!Store.online || !global.EventSource) return null;
    const stream = new EventSource('/api/events');
    stream.onmessage = async (event) => {
      let payload = {};
      try { payload = JSON.parse(event.data); } catch (err) { return; }
      if (payload.type === 'rebuilt' || payload.type === 'applied') {
        await load();
      } else if (payload.type === 'mailbox') {
        await refreshMailbox();
      }
      if (onEvent) onEvent(payload);
    };
    // EventSource reconnects on its own; a dropped stream does not mean the
    // server is gone, so only the live indicator goes dark.
    stream.onopen = () => { Store.live = true; emit('connection'); };
    stream.onerror = () => { Store.live = false; emit('connection'); };
    return stream;
  }

  /* --- theme lookups ---------------------------------------------------- */

  function theme(themeId = Store.theme) {
    return Store.bundle.themes.find((entry) => entry.id === themeId) || Store.bundle.themes[0];
  }

  function tokenEntry(name, themeId = Store.theme) {
    const active = theme(themeId);
    return (active && active.tokens[name]) || Store.bundle.palette.tokens[name] || null;
  }

  /** Resolved colour, honouring unsent local edits. */
  function tokenValue(name, themeId = Store.theme) {
    const edited = (Store.edits[themeId] || {})[name];
    if (edited) return edited;
    const entry = tokenEntry(name, themeId);
    return entry ? entry.value : null;
  }

  function isThemeRole(name) {
    return Store.bundle.roles.includes(name)
      || ['background', 'surface', 'primary', 'secondary'].includes(name);
  }

  function editCount() {
    return Object.values(Store.edits).reduce((total, roles) => total + Object.keys(roles).length, 0);
  }

  function setEdit(themeId, name, value) {
    const scope = isThemeRole(name) ? themeId : 'palette';
    const bucket = Store.edits[scope] || (Store.edits[scope] = {});
    const base = tokenEntry(name, themeId);
    if (!value || (base && base.value === value)) delete bucket[name];
    else bucket[name] = value;
    if (!Object.keys(bucket).length) delete Store.edits[scope];
    emit('edits');
  }

  function editValue(name, themeId = Store.theme) {
    const scope = isThemeRole(name) ? themeId : 'palette';
    return (Store.edits[scope] || {})[name] || null;
  }

  function clearEdits() { Store.edits = {}; emit('edits'); }

  /** Local edits shaped like a tokens.patch / token.proposal payload. */
  function editsAsPayload(reason) {
    const payload = { palette: {}, themes: {} };
    for (const [scope, roles] of Object.entries(Store.edits)) {
      if (scope === 'palette') Object.assign(payload.palette, roles);
      else payload.themes[scope] = Object.assign({}, roles);
    }
    if (!Object.keys(payload.palette).length) delete payload.palette;
    if (!Object.keys(payload.themes).length) delete payload.themes;
    if (reason) payload.reason = reason;
    return payload;
  }

  /* --- actions ---------------------------------------------------------- */

  async function send(message) {
    if (!Store.online) {
      const stamp = new Date().toISOString().replace(/[-:]/g, '').slice(0, 15);
      UI.download(`${stamp}Z-draft.${message.kind}.json`, JSON.stringify(
        Object.assign({ from: 'designer', to: 'agent', created: new Date().toISOString() },
          message), null, 2));
      return { offline: true };
    }
    const result = await api('/api/messages', {
      method: 'POST',
      headers: { 'Content-Type': 'application/json' },
      body: JSON.stringify(message),
    });
    await refreshMailbox();
    return result;
  }

  async function rebuild() {
    if (!Store.online) throw new Error('Rebuilding needs the local server (serve.py).');
    await api('/api/rebuild', { method: 'POST' });
    await load();
  }

  async function applyInbox() {
    if (!Store.online) throw new Error('Applying needs the local server (serve.py).');
    const result = await api('/api/apply', { method: 'POST' });
    await load();
    return result;
  }

  global.Store = Store;
  global.Data = {
    subscribe, emit, load, connect, refreshMailbox, theme, tokenEntry, tokenValue,
    readSetting, writeSetting,
    isThemeRole, setEdit, editValue, clearEdits, editCount, editsAsPayload,
    send, rebuild, applyInbox,
  };
})(window);
