/* Live previews of app surfaces, drawn from the same tokens the Flutter app
   uses. These are approximations for judging colour, contrast and hierarchy -
   not pixel-accurate renderings of Flutter's layout. */
(function (global) {
  'use strict';

  const { el } = UI;
  const SURFACE_ROLES = ['background', 'surface', 'primary', 'secondary'];

  /** Push a theme's resolved tokens onto an element as --t-* custom properties. */
  function applyThemeVars(node, themeId) {
    const bundle = Store.bundle;
    const theme = Data.theme(themeId);
    for (const name of Object.keys(bundle.palette.tokens)) {
      node.style.setProperty(`--t-${name}`, Data.tokenValue(name, themeId) || 'transparent');
    }
    for (const name of Object.keys(theme.tokens)) {
      const value = Data.tokenValue(name, themeId);
      if (value) node.style.setProperty(`--t-${name}`, value);
    }
    const gridLine = theme.style === 'paper'
      ? Data.tokenValue(theme.brightness === 'light' ? 'paperGridLine' : 'paperDarkGridLine', themeId)
      : Data.tokenValue('foreground', themeId);
    node.style.setProperty('--t-line', gridLine || 'currentColor');
    node.classList.toggle('is-paper', theme.style === 'paper');
    node.classList.toggle('is-modern', theme.style === 'modern');
    return node;
  }

  function stage(themeId, ...children) {
    const node = el('div', { class: 'stage' }, ...children);
    return applyThemeVars(node, themeId);
  }

  function tint(name, themeId) {
    return Data.tokenValue(name, themeId) || 'transparent';
  }

  /* --- grid ------------------------------------------------------------- */

  function buildGrid(sample, themeId, options = {}) {
    const size = sample.size || 3;
    const side = size * size;
    const puzzle = sample.puzzle || '.'.repeat(side * side);
    const solution = (sample.solution || []).join('');
    const constraintFor = new Map();
    for (const constraint of sample.constraints || []) {
      for (const cell of constraint.cells) constraintFor.set(cell, constraint);
    }
    const filled = new Set(sample.filled || []);
    const inferred = new Set(sample.inferred || []);
    const selected = new Set(sample.selected || []);
    const lesson = new Set(options.lesson === false ? [] : (sample.lesson || []));
    const domains = sample.domains || {};

    const grid = el('div', {
      class: 'sk-grid',
      style: { gridTemplateColumns: `repeat(${side}, 1fr)`, maxWidth: (options.width || 340) + 'px' },
    });

    for (let index = 0; index < side * side; index += 1) {
      const row = Math.floor(index / side);
      const column = index % side;
      const classes = ['sk-cell'];
      if (column % size === size - 1) classes.push('box-r');
      if (row % size === size - 1) classes.push('box-b');
      if (column === side - 1) classes.push('edge-r');
      if (row === side - 1) classes.push('edge-b');

      const given = puzzle[index] && puzzle[index] !== '.';
      if (given) classes.push('given');
      if (selected.has(index)) classes.push('selected');
      if (inferred.has(index)) classes.push('inferred');
      if (lesson.has(index)) classes.push('lesson');

      let content = null;
      if (given) content = puzzle[index];
      else if (filled.has(index) || inferred.has(index)) content = solution[index] || '';
      else if (domains[index]) {
        content = el('span', { class: 'domain' },
          Array.from({ length: side }, (_, value) => el('i', {},
            domains[index].includes(value + 1) ? String(value + 1) : '')));
      }

      const cell = el('div', { class: classes.join(' ') });
      const constraint = constraintFor.get(index);
      if (constraint) {
        cell.appendChild(el('span', {
          class: 'tint',
          style: { background: tint(constraint.token, themeId) },
          title: `${constraint.label} - cells ${constraint.cells.join(', ')}`,
        }));
      }
      if (content) cell.appendChild(el('span', { style: { position: 'relative' } }, content));
      grid.appendChild(cell);
    }
    return grid;
  }

  /* --- renderers -------------------------------------------------------- */

  const RENDERERS = {
    grid(component, themeId) {
      return [buildGrid(Store.bundle.sample, themeId)];
    },

    'cell-states'(component, themeId) {
      const shape = {
        empty: {}, given: { cls: 'given', text: '4' }, filled: { text: '7' },
        inferred: { cls: 'inferred', text: '3' },
        domain: { domain: [2, 5, 9] },
        selected: { cls: 'selected', text: '7' },
        constrained: { cls: '', text: '6', tintToken: 'constraintAllDiff' },
        lesson: { cls: 'lesson', text: '' },
      };
      const cells = (component.states || []).map((state) => {
        const spec = shape[state.id] || {};
        const cell = el('div', { class: `sk-cell standalone ${spec.cls || ''}` });
        if (spec.tintToken) {
          cell.appendChild(el('span', { class: 'tint', style: { background: tint(spec.tintToken, themeId) } }));
        }
        if (spec.domain) {
          cell.appendChild(el('span', { class: 'domain' },
            Array.from({ length: 9 }, (_, value) => el('i', {},
              spec.domain.includes(value + 1) ? String(value + 1) : ''))));
        } else if (spec.text) {
          cell.appendChild(el('span', { style: { position: 'relative' } }, spec.text));
        }
        return el('div', {},
          el('div', { class: 'stage-label' }, state.label),
          cell,
          state.note ? el('div', { class: 'faint', style: { fontSize: '11px', marginTop: '4px' } }, state.note) : null);
      });
      return [el('div', {
        class: 'stage-row',
        style: { gridTemplateColumns: 'repeat(auto-fit, minmax(96px, 1fr))' },
      }, cells)];
    },

    numpad(component, themeId) {
      const layout = [
        ['1', 'available'], ['2', 'available'], ['3', 'forbidden'],
        ['4', 'selected'], ['5', 'unconstrained'], ['6', 'available'],
        ['7', 'disabled'], ['8', 'forbidden'], ['9', 'availableActive'],
      ];
      const paint = {
        available: ['numpadAvailable', 'numpadTextOnColored'],
        availableActive: ['numpadAvailableActive', 'numpadTextOnColored'],
        forbidden: ['numpadForbidden', 'numpadTextOnColored'],
        forbiddenActive: ['numpadForbiddenActive', 'numpadTextOnColored'],
        unconstrained: ['numpadUnconstrained', 'numpadTextOnColored'],
        selected: ['numpadSelected', 'numpadTextOnLight'],
        disabled: ['numpadDisabledBg', 'numpadDisabledFg'],
      };
      const pad = el('div', { class: 'sk-pad' }, layout.map(([label, state]) => {
        const [background, foreground] = paint[state];
        return el('div', {
          class: 'sk-key',
          title: state,
          style: { background: tint(background, themeId), color: tint(foreground, themeId) },
        }, label);
      }));
      const legend = el('div', { class: 'chiprow', style: { justifyContent: 'center' } },
        (component.states || []).map((state) => el('span', { class: 'chip' },
          UI.dab(tint((paint[state.id] || ['numpadAvailable'])[0], themeId)), state.label)));
      return [pad, legend];
    },

    'constraint-list'(component, themeId) {
      const constraints = Store.bundle.sample.constraints || [];
      const row = (label, cells, tokenName, extraClass, enabled) => el('div', {
        class: `sk-constraint ${extraClass || ''}`,
      },
        el('span', { class: 'tag', style: { background: tint(tokenName, themeId) } }),
        el('span', { class: 'who' }, el('b', {}, label), el('span', {}, cells)),
        el('span', { class: `sk-box ${enabled ? 'on' : ''}` }),
        el('span', { class: 'sk-x' }, '\u00d7'));

      const rows = constraints.map((constraint) => row(
        constraint.label,
        `cells ${constraint.cells.join(', ')}`,
        constraint.token,
        constraint.status === 'selected' ? 'selected' : '',
        true));
      rows.push(row('Equivalence', 'disabled - effects rolled back',
        'constraintEqual', 'disabled', false));
      return [el('div', { class: 'sk-list' }, rows)];
    },

    'constraint-panel'(component, themeId) {
      const option = (label, kind) => el('div', { class: `sk-option ${kind || ''}` }, label);
      return [el('div', { class: 'sk-panel' },
        el('div', { class: 'sk-panel-head' }, '3 cells selected'),
        option('One of'),
        option('Equivalence'),
        option('All different', 'highlight'),
        option('Eliminate'),
        el('div', { class: 'sk-panel-head', style: { marginTop: '6px' } }, 'with one cell selected'),
        option('Equivalence', 'off'),
        option('All different', 'off'))];
    },

    'size-cards'(component, themeId) {
      const cards = [
        { size: 2, label: '4×4', hint: 'Easy', from: 'success', to: 'successLight' },
        { size: 3, label: '9×9', hint: 'Classic', from: 'accent', to: 'accentLight', selected: true },
        { size: 4, label: '16×16', hint: 'Challenge', from: 'constraintPurple', to: 'constraintPurpleLight' },
      ];
      return [el('div', { class: 'stage-row' }, cards.map((card) => el('div', {
        class: `sk-sizecard ${card.selected ? 'selected' : ''}`,
        style: {
          background: `linear-gradient(135deg, ${tint(card.from, themeId)}, ${tint(card.to, themeId)})`,
          opacity: card.selected ? 1 : 0.7,
          boxShadow: `0 ${card.selected ? 8 : 4}px ${card.selected ? 20 : 10}px color-mix(in srgb, ${tint(card.from, themeId)} ${card.selected ? 50 : 30}%, transparent)`,
        },
      },
        card.selected ? el('span', { class: 'tick' }, '✓') : null,
        el('span', { class: 'mini', style: { gridTemplateColumns: `repeat(${card.size}, 1fr)` } },
          Array.from({ length: card.size * card.size }, () => el('i'))),
        el('b', {}, card.label),
        el('span', {}, card.hint))))];
    },

    'primary-button'(component, themeId) {
      const pill = (label, from, to, opacity) => el('div', {
        class: 'sk-pill',
        style: {
          background: `linear-gradient(135deg, ${tint(from, themeId)}, ${tint(to, themeId)})`,
          opacity: opacity || 1,
          boxShadow: `0 10px 25px color-mix(in srgb, ${tint(from, themeId)} 40%, transparent)`,
        },
      }, el('span', { style: { letterSpacing: 0 } }, '▶'), label);
      return [el('div', { style: { display: 'grid', gap: '12px', maxWidth: '260px', margin: '0 auto' } },
        pill('PLAY', 'primaryPurple', 'secondaryPurple'),
        pill('CONTINUE', 'success', 'successLight'),
        pill('PLAY', 'primaryPurple', 'secondaryPurple', 0.7))];
    },

    logo(component, themeId) {
      return [el('div', { style: { textAlign: 'center' } },
        el('div', { class: 'sk-logo' }, Array.from({ length: 9 }, () => el('i'))),
        el('div', { class: 'sk-appbar', style: { justifyContent: 'center' } },
          el('span', { class: 'sub' }, 'Tap to begin')))];
    },

    dialog(component, themeId) {
      return [el('div', { class: 'sk-dialog' },
        el('h4', {}, 'Theme'),
        el('p', {}, 'Brightness'),
        el('div', { class: 'sk-chips' },
          el('span', { class: 'sk-chip on' }, 'Light'),
          el('span', { class: 'sk-chip' }, 'Dark'),
          el('span', { class: 'sk-chip' }, 'Auto')),
        el('p', {}, 'Style'),
        el('div', { class: 'sk-chips' },
          el('span', { class: 'sk-chip on' }, 'Modern'),
          el('span', { class: 'sk-chip' }, 'Paper')),
        el('div', { class: 'sk-dialog-actions' },
          el('span', { class: 'skip' }, 'Cancel'),
          el('div', { class: 'nav' }, el('span', {}, 'Done'))))];
    },

    'tutorial-help'(component, themeId) {
      return [el('div', { class: 'sk-dialog' },
        el('div', {
          style: {
            width: '38px', height: '38px', borderRadius: '50%', margin: '0 auto 10px',
            display: 'grid', placeItems: 'center', fontSize: '18px',
            background: tint('blue', themeId), color: tint('buttonForeground', themeId),
          },
        }, '?'),
        el('h4', { style: { textAlign: 'center' } }, 'What is a Constraint?'),
        el('p', {}, 'A constraint is a rule about a group of cells. The assistant keeps it true for you, eliminating values as you solve.'),
        el('div', { class: 'sk-dots' }, el('i', { class: 'on' }), el('i'), el('i')),
        el('div', { class: 'sk-dialog-actions' },
          el('span', { class: 'skip' }, 'Skip Tutorial'),
          el('div', { class: 'nav' }, el('span', {}, 'Back'), el('span', {}, 'Next'))))];
    },

    'achievement-card'(component, themeId) {
      const medal = (background) => el('span', {
        class: 'medal', style: { background, color: tint('numpadTextOnColored', themeId) },
      }, '★');
      return [el('div', { style: { display: 'grid', gap: '8px' } },
        el('div', { class: 'sk-ach' }, medal(tint('gold', themeId)),
          el('span', {}, el('b', {}, 'Constraint Master'), el('small', {}, 'Used all three constraint types'))),
        el('div', { class: 'sk-ach' }, medal(tint('mutedSecondary', themeId)),
          el('span', { style: { flex: 1 } }, el('b', {}, 'Getting Hooked'), el('small', {}, '3 / 10 puzzles solved'),
            el('span', { class: 'bar' }, el('i', { style: { width: '30%' } })))),
        el('div', { class: 'sk-ach locked' }, medal(tint('disabledBg', themeId)),
          el('span', {}, el('b', {}, 'Classic Champion'), el('small', {}, 'Locked'))))];
    },

    'app-bar'(component, themeId) {
      return [el('div', { class: 'sk-appbar' },
        el('span', { class: 'icon' }, '←'),
        el('span', { class: 'title' }, 'Sudoku'),
        el('span', { class: 'icon' }, '↺'),
        el('span', { class: 'icon' }, '\u{1F3A8}'),
        el('span', { class: 'icon' }, '⋮'))];
    },
  };

  function fallback(component, themeId) {
    return [el('div', { class: 'chiprow' }, (component.tokens || []).map((name) => el('span', { class: 'chip' },
      UI.dab(Data.tokenValue(name, themeId)), name)))];
  }

  /** Render one component into a themed stage. */
  function preview(component, themeId = Store.theme, options = {}) {
    const renderer = RENDERERS[component.preview] || fallback;
    let children;
    try {
      children = renderer(component, themeId);
    } catch (error) {
      children = [el('div', { class: 'empty-state' }, `preview failed: ${error.message}`)];
    }
    const node = stage(themeId, options.label
      ? el('div', { class: 'stage-label' }, options.label) : null, children);
    return node;
  }

  global.Previews = { preview, stage, applyThemeVars, buildGrid, RENDERERS };
})(window);
