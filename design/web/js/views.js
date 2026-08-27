/* The five workspace views plus the token inspector. */
(function (global) {
  'use strict';

  const { el, qs, clear, toast, ago, dab } = UI;

  function themeSwatch(name, themeId, options = {}) {
    const value = Data.tokenValue(name, themeId);
    const entry = Data.tokenEntry(name, themeId);
    const edited = Data.editValue(name, themeId);
    const pending = entry && entry.pending;
    const node = el('div', {
      class: `swatch ${value ? '' : 'empty'} ${pending || edited ? 'pending' : ''}`,
      title: value ? `${name} - ${value}${pending ? ' (pending override)' : ''}${edited ? ' (local edit)' : ''}` : `${name} is not set in this theme`,
      onclick: value || options.always ? () => Views.select(name, themeId) : null,
    }, el('i', { style: { background: value || 'transparent' } }));
    if (!options.bare) {
      return el('div', { class: 'swatch-cell' }, node,
        el('div', { class: 'hex' }, value || 'unset'));
    }
    return node;
  }

  function tokenChips(names, themeId) {
    return el('div', { class: 'chiprow' }, (names || []).map((name) => el('button', {
      class: 'chip', type: 'button', onclick: () => Views.select(name, themeId),
    }, dab(Data.tokenValue(name, themeId)), name)));
  }

  function sourceLinks(paths) {
    if (!paths || !paths.length) return null;
    return el('div', { class: 'srcline' }, paths.join(' · '));
  }

  /* --- tokens ----------------------------------------------------------- */

  function contrastSection(themeId) {
    const rows = (Store.bundle.contrast[themeId] || []).slice()
      .sort((a, b) => a.ratio - b.ratio);
    const failures = rows.filter((row) => row.grade === 'fail').length;
    const table = el('table', { class: 'grid-table' },
      el('thead', {}, el('tr', {},
        el('th', {}, 'Pair'), el('th', {}, 'Foreground'), el('th', {}, 'Background'),
        el('th', {}, 'Ratio'), el('th', {}, 'WCAG'))),
      el('tbody', {}, rows.map((row) => el('tr', {},
        el('td', {}, el('div', {}, row.label),
          row.why ? el('small', { class: 'faint' }, row.why) : null),
        el('td', { class: 'name' }, el('span', { class: 'chiprow' },
          el('button', { class: 'chip', type: 'button', onclick: () => Views.select(row.fg, themeId) },
            dab(row.fgValue), row.fg))),
        el('td', { class: 'name' }, el('span', { class: 'chiprow' },
          el('button', { class: 'chip', type: 'button', onclick: () => Views.select(row.bg, themeId) },
            dab(row.bgValue), row.bg))),
        el('td', { class: `grade ${row.grade}` }, `${row.ratio.toFixed(2)}:1`),
        el('td', {}, el('span', { class: `pill ${row.grade === 'fail' ? 'bad' : 'ok'}` },
          row.grade === 'fail' ? 'fail' : row.grade),
          row.largeText ? el('small', { class: 'faint' }, ' large') : null)))));

    return el('section', { class: 'section' },
      el('h2', {}, 'Contrast audit',
        el('span', { class: 'count' },
          `${rows.length} pairs · ${failures} below the WCAG floor in ${Data.theme(themeId).label}`)),
      el('div', { class: 'card' }, table));
  }

  function rolesSection(themeId) {
    const bundle = Store.bundle;
    const filter = Store.filter.toLowerCase();
    const themes = bundle.themes;
    const roles = ['background', 'surface', 'primary', 'secondary'].concat(bundle.roles)
      .filter((role) => !filter || role.toLowerCase().includes(filter));

    const head = el('tr', {}, el('th', {}, 'Role'),
      themes.map((theme) => el('th', {
        style: theme.id === themeId ? { color: 'var(--ws-accent)' } : null,
      }, theme.label)),
      el('th', {}, 'Source'), el('th', {}, 'Used by'));

    const body = roles.map((role) => {
      const entry = Data.tokenEntry(role, themeId) || {};
      const usage = bundle.usage[role] || { components: [], screens: [], contrast: [] };
      const usedBy = usage.components.length + usage.screens.length;
      return el('tr', {},
        el('td', { class: 'name' }, role,
          entry.comment ? el('div', { class: 'faint', style: { fontWeight: 400 } }, entry.comment) : null),
        themes.map((theme) => el('td', {}, themeSwatch(role, theme.id))),
        el('td', { class: 'faint mono', style: { maxWidth: '190px' } }, entry.expr || ''),
        el('td', { class: 'faint' }, usedBy ? `${usedBy} spec${usedBy === 1 ? '' : 's'}` : '—'));
    });

    return el('section', { class: 'section' },
      el('h2', {}, 'Semantic roles',
        el('span', { class: 'count' }, `${roles.length} roles × ${themes.length} themes`)),
      el('div', { class: 'card', style: { overflowX: 'auto' } },
        el('table', { class: 'grid-table' }, el('thead', {}, head), el('tbody', {}, body))));
  }

  function paletteSection(themeId) {
    const bundle = Store.bundle;
    const filter = Store.filter.toLowerCase();
    return el('section', { class: 'section' },
      el('h2', {}, 'Palette',
        el('span', { class: 'count' }, `AppColors in ${bundle.workspace.tokenSource}`)),
      bundle.palette.groups.map((group) => {
        const names = group.tokens.filter((name) => !filter || name.toLowerCase().includes(filter));
        if (!names.length) return null;
        return el('div', { class: 'card', style: { marginBottom: '12px' } },
          el('h3', {}, group.label),
          el('div', { class: 'palette-grid' }, names.map((name) => {
            const entry = bundle.palette.tokens[name];
            return el('div', {
              class: 'palette-item', onclick: () => Views.select(name, themeId),
            },
              el('div', { class: `swatch ${entry.pending ? 'pending' : ''}` },
                el('i', { style: { background: Data.tokenValue(name, themeId) } })),
              el('b', {}, name),
              el('span', {}, Data.tokenValue(name, themeId)),
              entry.comment ? el('div', { class: 'faint', style: { fontSize: '11px' } }, entry.comment) : null);
          })));
      }));
  }

  function tokensView(container) {
    const themeId = Store.theme;
    clear(container);
    container.appendChild(el('header', {},
      el('h2', {}, 'Tokens'),
      el('p', { class: 'muted' },
        'Every colour in the app, read straight out of ',
        el('code', {}, Store.bundle.workspace.tokenSource),
        '. Click a swatch to inspect it, try a value, and send the change to the coding agent.')));

    container.appendChild(el('div', { class: 'toolbar' },
      el('input', {
        type: 'search', placeholder: 'Filter tokens…', value: Store.filter,
        oninput: (event) => { Store.filter = event.target.value; Views.render(); },
      }),
      Store.bundle.pending.length
        ? el('span', { class: 'pill warn' }, `${Store.bundle.pending.length} pending override(s)`)
        : null));

    container.appendChild(contrastSection(themeId));
    container.appendChild(rolesSection(themeId));
    container.appendChild(paletteSection(themeId));
  }

  /* --- components ------------------------------------------------------- */

  function componentCard(component) {
    const themes = Store.compareThemes ? Store.bundle.themes : [Data.theme(Store.theme)];
    return el('article', { class: 'card component-card', id: `component-${component.id}` },
      el('header', {},
        el('h3', {}, component.name),
        el('span', { class: 'pill' }, component.group || 'Component')),
      el('div', { class: 'summary' }, component.summary),
      themes.length > 1
        ? el('div', { class: 'four-up' }, themes.map((theme) =>
          Previews.preview(component, theme.id, { label: theme.label })))
        : Previews.preview(component, themes[0].id),
      component.states && component.states.length
        ? el('div', { class: 'states' }, component.states.map((state) => el('div', {},
          el('b', {}, state.label), el('span', {}, state.note || ''))))
        : null,
      component.notes && component.notes.length
        ? el('ul', { class: 'changes' }, component.notes.map((note) => el('li', {}, note)))
        : null,
      tokenChips(component.tokens, Store.theme),
      sourceLinks(component.source),
      el('div', { style: { marginTop: '10px' } },
        el('button', {
          class: 'btn ghost small', type: 'button',
          onclick: () => Views.compose({
            kind: 'component.feedback',
            subject: `${component.name}: `,
            body: `Component: ${component.id}\nTheme: ${Store.theme}\n\n`,
            payload: { component: component.id, theme: Store.theme },
          }),
        }, 'Request a change')));
  }

  function componentsView(container) {
    clear(container);
    const groups = Array.from(new Set(Store.bundle.components.map((c) => c.group || 'Other')));
    container.appendChild(el('header', {},
      el('h2', {}, 'Components'),
      el('p', { class: 'muted' },
        'Live previews built from the current token values — including anything you are trying out locally. '
        + 'They approximate the Flutter widgets closely enough to judge colour, contrast and hierarchy.')));

    container.appendChild(el('div', { class: 'toolbar' },
      el('select', {
        onchange: (event) => { Store.componentGroup = event.target.value; Views.render(); },
      }, [el('option', { value: '' }, 'All groups')].concat(groups.map((group) =>
        el('option', { value: group, selected: Store.componentGroup === group }, group)))),
      el('label', { class: 'switch' },
        el('input', {
          type: 'checkbox', checked: Store.compareThemes,
          onchange: (event) => { Store.compareThemes = event.target.checked; Views.render(); },
        }), 'Compare all four themes')));

    const visible = Store.bundle.components.filter((component) =>
      !Store.componentGroup || (component.group || 'Other') === Store.componentGroup);
    container.appendChild(el('div', { class: 'cards' }, visible.map(componentCard)));
  }

  /* --- screens ---------------------------------------------------------- */

  function screenCard(screen) {
    const shots = Object.entries(screen.screenshots || {});
    return el('article', { class: 'card', id: `screen-${screen.id}` },
      el('header', { style: { display: 'flex', gap: '8px', alignItems: 'baseline' } },
        el('h3', { style: { flex: 1 } }, screen.name),
        el('span', { class: 'srcline' }, screen.file)),
      el('p', { class: 'summary muted' }, screen.summary),
      el('dl', { style: { margin: '0 0 8px', fontSize: '12.5px' } },
        el('dt', { class: 'faint' }, 'Portrait'), el('dd', {}, screen.layout && screen.layout.portrait),
        el('dt', { class: 'faint' }, 'Landscape'), el('dd', {}, screen.layout && screen.layout.landscape)),
      screen.states && screen.states.length
        ? el('div', { class: 'chiprow' }, screen.states.map((state) =>
          el('span', { class: 'chip', style: { cursor: 'default' } }, state)))
        : null,
      screen.components && screen.components.length
        ? el('div', { class: 'chiprow' }, screen.components.map((id) => el('button', {
          class: 'chip', type: 'button',
          onclick: () => Views.go('components', `component-${id}`),
        }, '↗ ', id)))
        : null,
      shots.length
        ? el('div', { class: 'shot-strip' }, shots.map(([themeId, path]) => el('figure', {},
          el('img', { src: `/${path}`, alt: `${screen.name} in ${themeId}`, loading: 'lazy' }),
          el('figcaption', {}, themeId))))
        : el('div', { class: 'empty-state' },
          'No screenshots attached. Run the screenshot tour, then have the agent send a ',
          el('code', {}, 'snapshot'), ' message.'),
      tokenChips(screen.tokens, Store.theme),
      el('div', { style: { marginTop: '10px' } },
        el('button', {
          class: 'btn ghost small', type: 'button',
          onclick: () => Views.compose({
            kind: 'design.request',
            subject: `${screen.name}: `,
            body: `Screen: ${screen.id} (${screen.file})\nTheme: ${Store.theme}\n\n`,
            payload: { screen: screen.id, theme: Store.theme },
          }),
        }, 'Request a change')));
  }

  function screensView(container) {
    clear(container);
    container.appendChild(el('header', {},
      el('h2', {}, 'Screens'),
      el('p', { class: 'muted' },
        'What each screen is for, how it reflows, and which states it has to survive. '
        + 'Mirrors ', el('code', {}, 'doc/interface.md'), '.')));

    container.appendChild(el('section', { class: 'section' },
      el('h2', {}, 'Breakpoints'),
      el('div', { class: 'card' }, el('table', { class: 'grid-table' },
        el('thead', {}, el('tr', {}, el('th', {}, 'Target'), el('th', {}, 'Size'), el('th', {}, 'Why it matters'))),
        el('tbody', {}, (Store.bundle.breakpoints || []).map((point) => el('tr', {},
          el('td', {}, point.label),
          el('td', { class: 'mono' }, `${point.width}×${point.height}`),
          el('td', { class: 'faint' }, point.note))))))));

    container.appendChild(el('div', { class: 'cards' }, Store.bundle.screens.map(screenCard)));
  }

  /* --- mailbox ---------------------------------------------------------- */

  function payloadDiff(message) {
    const payload = message.payload || {};
    const rows = [];
    const push = (scope, name, value) => {
      const before = scope === 'palette'
        ? (Store.bundle.palette.tokens[name] || {}).baseValue
        : ((Data.theme(scope) || { tokens: {} }).tokens[name] || {}).baseValue;
      rows.push(el('div', { class: 'diffrow' },
        el('span', { class: 'faint' }, `${scope}.${name}`),
        dab(before), el('span', { class: 'faint' }, before || '—'),
        '→', dab(value), el('span', {}, value || 'cleared')));
    };
    for (const [name, value] of Object.entries(payload.palette || {})) push('palette', name, value);
    for (const [themeId, roles] of Object.entries(payload.themes || {})) {
      for (const [name, value] of Object.entries(roles || {})) push(themeId, name, value);
    }
    if (!rows.length && Object.keys(payload).length) {
      rows.push(el('pre', { class: 'mono faint', style: { whiteSpace: 'pre-wrap', margin: '6px 0 0' } },
        JSON.stringify(payload, null, 2)));
    }
    return rows;
  }

  function messageCard(message) {
    const result = message.result || {};
    const status = result.status === 'applied' ? 'applied'
      : result.status === 'failed' ? 'failed'
        : message._folder === 'processed' ? 'applied' : 'pending';
    return el('article', { class: `message ${status}` },
      el('header', {},
        el('b', {}, message.subject || '(no subject)'),
        el('span', { class: 'kind' }, message.kind),
        el('span', { class: 'faint' }, ago(message.created))),
      message.body ? el('div', { class: 'body' }, message.body) : null,
      payloadDiff(message),
      result.changes && result.changes.length
        ? el('ul', { class: 'changes' }, result.changes.map((change) => el('li', {}, change)))
        : null,
      result.error ? el('div', { class: 'pill bad', style: { marginTop: '6px' } }, result.error) : null,
      message._folder === 'outbox'
        ? el('div', { class: 'srcline', style: { marginTop: '6px' } },
          `agent: python3 design/tools/mailbox.py ack ${message.id}`)
        : null);
  }

  function mailboxView(container) {
    clear(container);
    const mailbox = Store.bundle.mailbox || { inbox: [], outbox: [], processed: [], failed: [] };
    const inbox = mailbox.inbox || [];
    const outbox = mailbox.outbox || [];
    const history = (mailbox.processed || []).slice().reverse().slice(0, 12);
    const failed = mailbox.failed || [];

    container.appendChild(el('header', {},
      el('h2', {}, 'Mailbox'),
      el('p', { class: 'muted' },
        'A gitignored folder both sides can write to. The agent drops updates into ',
        el('code', {}, 'inbox/'), ' and this workspace applies them; your requests go to ',
        el('code', {}, 'outbox/'), ' for the agent to pick up.')));

    container.appendChild(el('div', { class: 'card', style: { marginBottom: '16px' } },
      el('h3', {}, 'The loop'),
      el('ol', { class: 'muted', style: { margin: 0, paddingLeft: '18px', fontSize: '13px' } },
        el('li', {}, 'You inspect a token or component and send a request or proposal.'),
        el('li', {}, 'The agent runs ', el('code', {}, 'mailbox.py read --claim'), ' and changes the Dart code.'),
        el('li', {}, 'The agent sends ', el('code', {}, 'resync'), ' (or a patch); the workspace re-extracts and rebuilds.'),
        el('li', {}, 'This page updates itself — pending proposals that landed in code stop being pending.'))));

    const columns = el('div', { class: 'mail-columns' },
      el('section', {},
        el('h3', {}, 'From the agent ',
          inbox.length ? el('span', { class: 'pill warn' }, `${inbox.length} waiting`) : null),
        inbox.length
          ? [inbox.map(messageCard), Store.online
            ? el('button', {
              class: 'btn', type: 'button',
              onclick: async () => {
                try {
                  const result = await Data.applyInbox();
                  toast(`Applied ${result.applied.length} message(s)`, 'ok');
                  Views.render();
                } catch (error) { toast(error.message, 'bad'); }
              },
            }, 'Apply now')
            : null]
          : el('div', { class: 'empty-state' }, 'Nothing waiting. Applied messages appear in history below.'),
        failed.length ? el('h3', { style: { marginTop: '16px' } }, 'Failed') : null,
        failed.map(messageCard)),
      el('section', {},
        el('h3', {}, 'To the agent ',
          outbox.length ? el('span', { class: 'pill' }, `${outbox.length} open`) : null),
        outbox.length
          ? outbox.slice().reverse().map(messageCard)
          : el('div', { class: 'empty-state' }, 'Nothing sent yet.')));

    container.appendChild(columns);
    container.appendChild(el('div', { id: 'compose-slot', style: { marginTop: '18px' } }));
    Views.renderCompose(Store.composePrefill);

    if (history.length) {
      container.appendChild(el('section', { class: 'section', style: { marginTop: '20px' } },
        el('h2', {}, 'History', el('span', { class: 'count' }, `${history.length} most recent`)),
        history.map(messageCard)));
    }
  }

  function renderCompose(prefill) {
    const slot = qs('#compose-slot');
    if (!slot) return;
    clear(slot);

    if (Store.snapshot) {
      // A one-file export has no mailbox behind it; say what to run instead.
      slot.appendChild(el('div', { class: 'card' },
        el('h3', {}, 'Sending needs the workspace itself'),
        el('p', { class: 'muted' },
          'This is a snapshot, so there is no mailbox behind it. Run the workspace '
          + 'from the repository to send requests and proposals:'),
        el('pre', { class: 'mono' }, 'python3 design/tools/serve.py'),
        el('p', { class: 'muted' }, 'Or write a message straight from a terminal:'),
        el('pre', { class: 'mono' },
          'python3 design/tools/mailbox.py send --kind design.request \\\n'
          + '    --subject "Softer selection tint on paper" \\\n'
          + '    --body "Selected cells swallow the digit at small sizes."')));
      return;
    }
    const form = document.importNode(qs('#tpl-compose').content, true);
    slot.appendChild(form);

    const kindSelect = qs('#compose-kind');
    const kinds = Object.entries(Store.bundle.messageKinds)
      .filter(([, meta]) => meta.audience === 'agent');
    for (const [kind, meta] of kinds) {
      kindSelect.appendChild(el('option', { value: kind }, `${kind} — ${meta.description}`));
    }
    const active = (prefill && prefill.kind) || 'design.request';
    kindSelect.value = active;
    if (prefill) {
      qs('#compose-subject').value = prefill.subject || '';
      qs('#compose-body').value = prefill.body || '';
    }

    function refreshPayload() {
      const slotNode = clear(qs('#compose-payload'));
      const edits = Data.editCount();
      if (kindSelect.value === 'token.proposal') {
        if (!edits) {
          slotNode.appendChild(el('div', { class: 'muted' },
            'Try values in the Tokens view first — your local edits are attached here as the proposal payload.'));
          return;
        }
        const payload = Data.editsAsPayload();
        slotNode.appendChild(el('div', {}, el('b', {}, `${edits} proposed value(s)`)));
        for (const [scope, roles] of Object.entries(Object.assign({}, payload.themes,
          payload.palette ? { palette: payload.palette } : {}))) {
          for (const [name, value] of Object.entries(roles)) {
            const before = scope === 'palette'
              ? (Store.bundle.palette.tokens[name] || {}).value
              : ((Data.theme(scope) || { tokens: {} }).tokens[name] || {}).value;
            slotNode.appendChild(el('div', { class: 'diffrow' },
              el('span', { class: 'faint' }, `${scope}.${name}`),
              dab(before), el('span', { class: 'faint' }, before || '—'), '→',
              dab(value), el('span', {}, value)));
          }
        }
        slotNode.appendChild(el('label', { class: 'switch', style: { marginTop: '10px' } },
          el('input', { type: 'checkbox', id: 'compose-pin', checked: true }),
          'Also pin these in the workspace as pending overrides'));
      } else if (prefill && prefill.payload) {
        slotNode.appendChild(el('div', { class: 'mono faint' }, JSON.stringify(prefill.payload)));
      }
    }
    kindSelect.addEventListener('change', refreshPayload);
    refreshPayload();

    function collect() {
      const kind = kindSelect.value;
      const payload = kind === 'token.proposal'
        ? Data.editsAsPayload(qs('#compose-subject').value)
        : ((prefill && prefill.payload) || {});
      return {
        kind,
        subject: qs('#compose-subject').value.trim(),
        body: qs('#compose-body').value,
        payload,
        pin: kind === 'token.proposal' && qs('#compose-pin') ? qs('#compose-pin').checked : false,
      };
    }

    qs('#compose-download').addEventListener('click', () => {
      const message = collect();
      if (!message.subject) { toast('Give it a subject first', 'bad'); return; }
      UI.download(`draft.${message.kind}.json`, JSON.stringify(message, null, 2));
      toast('Downloaded. Drop it into design/mailbox/outbox/ and the agent will see it.');
    });

    qs('#compose-form').addEventListener('submit', async (event) => {
      event.preventDefault();
      const message = collect();
      if (!message.subject) { toast('Give it a subject first', 'bad'); return; }
      if (message.kind === 'token.proposal' && !Object.keys(message.payload).length) {
        toast('No local token edits to propose', 'bad');
        return;
      }
      try {
        const result = await Data.send(message);
        if (result.offline) {
          toast('Offline: message downloaded instead. Drop it in design/mailbox/outbox/.');
        } else {
          toast('Sent to the agent', 'ok');
          if (message.pin) Data.clearEdits();
        }
        Store.composePrefill = null;
        Views.render();
      } catch (error) {
        toast(error.message, 'bad');
      }
    });

    qs('#compose-note').textContent = Store.online
      ? '' : 'Offline: the page will hand you a file to drop into the mailbox.';
  }

  /* --- handbook --------------------------------------------------------- */

  function handbookView(container) {
    clear(container);
    const bundle = Store.bundle;
    container.appendChild(el('header', {},
      el('h2', {}, 'Handbook'),
      el('p', { class: 'muted' },
        'How this workspace is wired, what each message kind does, and what the build is currently complaining about.')));

    container.appendChild(el('section', { class: 'section' },
      el('h2', {}, 'Where things live'),
      el('div', { class: 'card' }, el('table', { class: 'grid-table' },
        el('tbody', {}, [
          ['design/source/tokens.json', 'Generated from lib/main.dart. Never hand-edited.'],
          ['design/source/overrides.json', 'Proposed colours not in the Dart code yet — the "pending" badges.'],
          ['design/source/components.json', 'This component library, including the contrast pairs.'],
          ['design/source/screens.json', 'Screen inventory, breakpoints and the demo puzzle.'],
          ['design/web/data/', 'The built bundle this page reads. Gitignored.'],
          ['design/mailbox/', 'The agent channel. Gitignored.'],
          ['build/web/', 'The Flutter web app, served at /app/ when a build exists. Gitignored.'],
        ].map(([path, what]) => el('tr', {},
          el('td', { class: 'name' }, path), el('td', { class: 'faint' }, what))))))));

    const app = bundle.app || {};
    container.appendChild(el('section', { class: 'section' },
      el('h2', {}, 'The live app'),
      el('div', { class: 'card' },
        app.present && !Store.snapshot
          ? el('p', {}, 'A Flutter web build is mounted at ',
            el('a', { href: '/app/', target: '_blank', rel: 'noopener' }, '/app/'),
            app.builtAt ? ` — built ${ago(app.builtAt)}` : '',
            app.commit ? ` from ${app.commit.slice(0, 8)}` : '', '.')
          : el('p', { class: 'muted' }, Store.snapshot
            ? 'The live app needs the workspace itself — a snapshot has nothing to serve it. '
              + 'Run it from the repository:'
            : 'No web build yet. The previews here approximate the Flutter widgets; '
              + 'the real app is one build away:'),
        app.present && !Store.snapshot ? null : el('pre', { class: 'mono' },
          'fvm flutter build web --release --base-href /app/\n'
          + 'python3 design/tools/mailbox.py send --kind app.build \\\n'
          + '    --subject "Rebuilt the web app"'),
        el('p', { class: 'muted' },
          'Ask for a rebuild with an ', el('code', {}, 'app.rebuild'),
          ' message from the Mailbox view.'))));

    container.appendChild(el('section', { class: 'section' },
      el('h2', {}, 'Message kinds'),
      el('div', { class: 'card' }, el('table', { class: 'grid-table' },
        el('thead', {}, el('tr', {}, el('th', {}, 'Kind'), el('th', {}, 'Direction'), el('th', {}, 'Effect'))),
        el('tbody', {}, Object.entries(bundle.messageKinds).map(([kind, meta]) => el('tr', {},
          el('td', { class: 'name' }, kind),
          el('td', {}, meta.audience === 'workspace' ? 'agent → workspace' : 'designer → agent'),
          el('td', { class: 'faint' }, meta.description))))))));

    if (bundle.pending.length) {
      container.appendChild(el('section', { class: 'section' },
        el('h2', {}, 'Pending overrides',
          el('span', { class: 'count' }, 'proposed, not in lib/main.dart yet')),
        el('div', { class: 'card' }, bundle.pending.map((entry) => el('div', { class: 'diffrow' },
          el('span', { class: 'faint' }, `${entry.scope}.${entry.key}`),
          dab(entry.from), el('span', { class: 'faint' }, entry.from || '—'), '→',
          dab(entry.to), el('span', {}, entry.to),
          entry.reason ? el('span', { class: 'faint' }, `· ${entry.reason}`) : null)))));
    }

    container.appendChild(el('section', { class: 'section' },
      el('h2', {}, 'Build report',
        el('span', { class: 'count' }, `generated ${ago(bundle.generatedAt)}`)),
      el('div', { class: 'card' }, bundle.issues.length
        ? bundle.issues.map((issue) => el('div', { class: 'diffrow' },
          el('span', { class: `pill ${issue.severity === 'error' ? 'bad' : 'warn'}` }, issue.severity),
          el('span', { class: 'name' }, issue.where), el('span', { class: 'faint' }, issue.message)))
        : el('div', { class: 'empty-state' }, 'No issues. Every token reference resolves.'))));
  }

  /* --- inspector -------------------------------------------------------- */

  function inspector(node) {
    const selection = Store.selection;
    if (!selection) { node.hidden = true; return; }
    node.hidden = false;
    clear(node);

    const { name, themeId } = selection;
    const isRole = Data.isThemeRole(name);
    const entry = Data.tokenEntry(name, themeId) || {};
    const current = Data.tokenValue(name, themeId);
    const edited = Data.editValue(name, themeId);

    node.appendChild(el('h3', {}, name,
      el('button', {
        class: 'btn ghost small', style: { marginLeft: 'auto' },
        onclick: () => { Store.selection = null; Views.render(); },
      }, 'Close')));
    node.appendChild(el('div', { class: 'muted', style: { fontSize: '12px' } },
      isRole ? `Theme role · ${Data.theme(themeId).label}` : 'Shared palette constant'));

    node.appendChild(el('div', {
      class: 'big-swatch', style: { background: current || 'transparent' },
    }));

    const hexInput = el('input', { type: 'text', value: current || '', spellcheck: 'false' });
    const colorInput = el('input', { type: 'color', value: (current || '#000000').slice(0, 7) });
    const commit = (value) => {
      if (!/^#([0-9a-fA-F]{6}|[0-9a-fA-F]{8})$/.test(value)) return;
      Data.setEdit(themeId, name, value.toUpperCase());
      Views.render();
    };
    colorInput.addEventListener('input', (event) => { hexInput.value = event.target.value.toUpperCase(); });
    colorInput.addEventListener('change', (event) => commit(event.target.value));
    hexInput.addEventListener('change', (event) => commit(event.target.value.trim()));
    node.appendChild(el('div', { class: 'row' }, colorInput, hexInput));

    if (edited) {
      node.appendChild(el('div', { class: 'row' },
        el('span', { class: 'pill warn' }, 'local edit, unsent'),
        el('button', {
          class: 'btn ghost small',
          onclick: () => { Data.setEdit(themeId, name, null); Views.render(); },
        }, 'Revert')));
    }
    if (entry.pending) {
      node.appendChild(el('div', { class: 'row' },
        el('span', { class: 'pill warn' }, 'pending override'),
        el('span', { class: 'faint' }, (entry.proposal || {}).reason || '')));
    }

    node.appendChild(el('button', {
      class: 'btn primary', style: { width: '100%', marginBottom: '14px' },
      onclick: () => Views.compose({
        kind: 'token.proposal',
        subject: `${name}: new value for ${isRole ? Data.theme(themeId).label : 'the palette'}`,
        body: `Token: ${name}\nTheme: ${isRole ? themeId : 'palette'}\nFrom: ${entry.value}\n\nWhy: `,
      }),
    }, Data.editCount() ? `Propose ${Data.editCount()} edit(s) to the agent` : 'Propose a change'));

    const details = el('dl', {});
    details.appendChild(el('dt', {}, 'In code'));
    details.appendChild(el('dd', { class: 'mono' }, entry.expr || '—'));
    if (entry.baseValue && entry.baseValue !== current) {
      details.appendChild(el('dt', {}, 'Current in app'));
      details.appendChild(el('dd', { class: 'mono' }, entry.baseValue));
    }
    if (entry.comment) {
      details.appendChild(el('dt', {}, 'Note'));
      details.appendChild(el('dd', {}, entry.comment));
    }
    if (entry.line) {
      details.appendChild(el('dt', {}, 'Source'));
      details.appendChild(el('dd', { class: 'mono' }, `${Store.bundle.workspace.tokenSource}:${entry.line}`));
    }
    node.appendChild(details);

    if (isRole) {
      node.appendChild(el('h3', {}, 'Across themes'));
      node.appendChild(el('div', { class: 'stage-row', style: { gridTemplateColumns: '1fr 1fr' } },
        Store.bundle.themes.map((theme) => el('div', {},
          el('div', { class: 'stage-label' }, theme.label),
          themeSwatch(name, theme.id)))));
    }

    const affected = (Store.bundle.contrast[themeId] || [])
      .filter((row) => row.fg === name || row.bg === name);
    if (affected.length) {
      node.appendChild(el('h3', { style: { marginTop: '14px' } }, 'Contrast'));
      node.appendChild(el('div', {}, affected.map((row) => el('div', { class: 'diffrow' },
        el('span', { class: `grade ${row.grade}` }, `${row.ratio.toFixed(2)}:1`),
        el('span', { class: 'faint' }, row.label)))));
    }

    const usage = Store.bundle.usage[name];
    if (usage && (usage.components.length || usage.screens.length)) {
      node.appendChild(el('h3', { style: { marginTop: '14px' } }, 'Used by'));
      node.appendChild(el('div', { class: 'chiprow' },
        usage.components.map((id) => el('button', {
          class: 'chip', type: 'button', onclick: () => Views.go('components', `component-${id}`),
        }, id)),
        usage.screens.map((id) => el('button', {
          class: 'chip', type: 'button', onclick: () => Views.go('screens', `screen-${id}`),
        }, id))));
    }
  }

  const Views = {
    tokens: tokensView,
    components: componentsView,
    screens: screensView,
    mailbox: mailboxView,
    handbook: handbookView,
    inspector,
    renderCompose,
    select(name, themeId) {
      Store.selection = { name, themeId: themeId || Store.theme };
      Views.render();
    },
    compose(prefill) {
      Store.composePrefill = prefill;
      Views.go('mailbox');
      setTimeout(() => {
        const subject = qs('#compose-subject');
        if (subject) { subject.focus(); subject.setSelectionRange(subject.value.length, subject.value.length); }
      }, 30);
    },
    go(view, anchor) {
      Store.view = view;
      Views.render();
      if (anchor) {
        const target = document.getElementById(anchor);
        if (target) target.scrollIntoView({ behavior: 'smooth', block: 'start' });
      }
    },
    render() { global.App.render(); },
  };

  global.Views = Views;
})(window);
