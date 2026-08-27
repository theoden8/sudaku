/* Bootstrap: nav, theme picker, live connection, render loop. */
(function (global) {
  'use strict';

  const { el, qs, qsa, clear, toast } = UI;

  function renderThemePicker() {
    const holder = clear(qs('#theme-picker'));
    for (const theme of Store.bundle.themes) {
      const background = Data.tokenValue('background', theme.id);
      const ink = Data.tokenValue('cellForeground', theme.id) || Data.tokenValue('foreground', theme.id);
      holder.appendChild(el('button', {
        class: 'theme-chip', type: 'button',
        'aria-pressed': String(theme.id === Store.theme),
        onclick: () => {
          Store.theme = theme.id;
          Data.writeSetting('sudaku.theme', theme.id);
          if (Store.selection) Store.selection.themeId = theme.id;
          render();
        },
      },
        el('span', {
          class: 'swatch-pair',
          style: { background: `linear-gradient(115deg, ${background} 55%, ${ink} 55%)` },
        }),
        theme.label));
    }
  }

  function renderStatus() {
    const status = qs('#status');
    status.className = `status ${Store.online ? (Store.live ? 'live' : 'busy') : ''}`;
    qs('#status-text').textContent = Store.online
      ? (Store.live ? 'live' : 'connected')
      : (Store.snapshot ? 'snapshot' : 'static build');
    if (Store.snapshot) {
      status.title = 'A one-file export of the workspace. Everything is browsable; '
        + 'applying and sending messages needs design/tools/serve.py.';
    } else status.title = Store.online
      ? 'Connected to design/tools/serve.py: mailbox messages apply themselves and this page follows along.'
      : 'Opened without the local server. Run python3 design/tools/serve.py for live updates and message sending.';

    const built = Store.bundle.generatedAt;
    qs('#built-at').textContent = `built ${UI.ago(built)} · ${Store.bundle.themes.length} themes · `
      + `${Store.bundle.components.length} components`;

    const inbox = ((Store.bundle.mailbox || {}).inbox || []).length;
    const outbox = ((Store.bundle.mailbox || {}).outbox || []).length;
    const pill = qs('#pending-pill');
    pill.hidden = !inbox;
    pill.className = 'pill warn';
    pill.textContent = inbox ? `${inbox} message${inbox === 1 ? '' : 's'} waiting` : '';
    qs('#rail-mail-count').textContent = outbox || inbox
      ? `${inbox} in · ${outbox} out` : 'agent channel';

    // Rebuilding is a server action; a snapshot has nothing to rebuild.
    qs('#btn-rebuild').hidden = Store.snapshot;

    // The app link only works while serve.py is mounting the build at /app/.
    const app = Store.bundle.app || {};
    const appLink = qs('#app-link');
    appLink.hidden = !(app.present && Store.online);
    appLink.title = app.builtAt
      ? `Flutter web build${app.commit ? ' ' + app.commit.slice(0, 8) : ''}, built ${UI.ago(app.builtAt)}`
      : 'The Flutter web build of Sudaku, served by this workspace';

    const edits = Data.editCount();
    const summary = qs('#edit-summary');
    summary.hidden = !edits;
    summary.textContent = `${edits} local edit${edits === 1 ? '' : 's'} (preview only)`;
    qs('#btn-reset-edits').hidden = !edits;
  }

  function render() {
    document.documentElement.dataset.view = Store.view;
    qsa('#rail button').forEach((button) => {
      button.classList.toggle('active', button.dataset.view === Store.view);
    });
    qsa('main .view').forEach((section) => {
      const active = section.dataset.view === Store.view;
      section.hidden = !active;
      if (active) Views[Store.view](section);
    });
    renderThemePicker();
    renderStatus();
    Views.inspector(qs('#inspector'));
  }

  async function start() {
    try {
      await Data.load();
    } catch (error) {
      document.body.appendChild(el('div', { class: 'card', style: { margin: '40px auto', maxWidth: '560px' } },
        el('h2', {}, 'No workspace data yet'),
        el('p', {}, error.message),
        el('pre', { class: 'mono' }, 'python3 design/tools/serve.py')));
      return;
    }

    qsa('#rail button').forEach((button) => {
      button.addEventListener('click', () => { Store.view = button.dataset.view; location.hash = Store.view; render(); });
    });
    qs('#btn-rebuild').addEventListener('click', async () => {
      try { await Data.rebuild(); toast('Rebuilt from design/source', 'ok'); render(); }
      catch (error) { toast(error.message, 'bad'); }
    });
    qs('#btn-reset-edits').addEventListener('click', () => { Data.clearEdits(); render(); });
    global.addEventListener('hashchange', () => {
      const view = location.hash.replace('#', '');
      if (Views[view]) { Store.view = view; render(); }
    });

    Data.subscribe((reason) => { if (reason !== 'render') render(); });
    Data.connect((event) => {
      if (event.type === 'applied' && event.applied && event.applied.length) {
        toast(`Agent update applied: ${event.applied.map((entry) => entry.subject).join(', ')}`, 'ok');
      }
      if (event.type === 'error') toast(event.message, 'bad');
    });

    // ?theme=dark-paper&view=components makes a workspace link shareable.
    const params = new URLSearchParams(location.search);
    const requested = params.get('theme');
    if (requested && Store.bundle.themes.some((theme) => theme.id === requested)) {
      Store.theme = requested;
    }
    const requestedView = params.get('view');
    if (requestedView && Views[requestedView]) Store.view = requestedView;
    if (!Views[Store.view]) Store.view = 'tokens';
    render();
  }

  global.App = { render, start };
  document.addEventListener('DOMContentLoaded', start);
})(window);
