#!/usr/bin/env python3
"""Export the component library as standalone cards for a Claude Design project.

Each card is a self-contained HTML page: the workspace stylesheet, the slice of
the bundle it needs, and the same renderers the workspace itself uses - so a
card can never drift from what the workspace shows. Cards carry a first-line
`@dsCard` marker naming the group they belong to.

    python3 design/tools/export_cards.py            # -> design/web/data/cards/
    python3 design/tools/export_cards.py --out DIR

Upload them with the DesignSync tool (list -> finalize_plan -> write_files).
"""

from __future__ import annotations

import argparse
import json
import os
import sys

sys.path.insert(0, os.path.dirname(os.path.abspath(__file__)))

import build as build_tool  # noqa: E402
import workspace_lib as w  # noqa: E402

CARD_CSS = """
  body { margin: 0; padding: 22px; }
  .card-head { margin-bottom: 16px; }
  .card-head h1 { font-size: 17px; margin: 0 0 2px; letter-spacing: -.01em; }
  .card-head p { margin: 0; color: var(--ws-ink-soft); font-size: 12.5px; }
  .card-head .src { font-size: 11.5px; color: var(--ws-ink-faint);
                    font-family: ui-monospace, Menlo, monospace; margin-top: 4px; }
  .quad { display: grid; gap: 12px; grid-template-columns: repeat(2, minmax(0, 1fr)); }
  .quad > div > .stage-label { margin-bottom: 5px; }
  .swatch-strip { display: grid; gap: 9px;
                  grid-template-columns: repeat(auto-fill, minmax(124px, 1fr)); }
  .group-title { font-size: 12px; font-weight: 700; margin: 14px 0 7px;
                 text-transform: uppercase; letter-spacing: .05em;
                 color: var(--ws-ink-faint); }
  .role-table td.sw { width: 74px; }
"""

# Card height depends on how tall the preview renders, twice over (2x2 themes).
PREVIEW_HEIGHTS = {
    'grid': 1060, 'cell-states': 900, 'tutorial-help': 900, 'dialog': 880,
    'constraint-panel': 880, 'numpad': 800, 'size-cards': 800,
    'constraint-list': 780, 'achievement-card': 760, 'primary-button': 780,
    'logo': 640, 'app-bar': 620,
}
DEFAULT_CARD_HEIGHT = 840

BOOTSTRAP = """
  Store.bundle = window.__SUDAKU_WORKSPACE__;
  Store.theme = Store.bundle.themes[0].id;
  var component = Store.bundle.components[0];
  var mount = document.getElementById('mount');
  var quad = UI.el('div', { class: 'quad' });
  Store.bundle.themes.forEach(function (theme) {
    quad.appendChild(UI.el('div', {},
      UI.el('div', { class: 'stage-label' }, theme.label),
      Previews.preview(component, theme.id)));
  });
  mount.appendChild(quad);
"""


def page(group: str, title: str, subtitle: str, source: str, css: str,
         body: str = '', scripts: str = '') -> str:
    return f"""<!-- @dsCard group="{group}" -->
<!doctype html>
<html lang="en">
<head>
<meta charset="utf-8">
<meta name="viewport" content="width=device-width, initial-scale=1">
<title>{title}</title>
<style>{css}</style>
<style>{CARD_CSS}</style>
</head>
<body>
<header class="card-head">
  <h1>{title}</h1>
  <p>{subtitle}</p>
  {f'<div class="src">{source}</div>' if source else ''}
</header>
<main id="mount">{body}</main>
{scripts}
</body>
</html>
"""


def swatch(value, label: str = '', note: str = '') -> str:
    tone = value or 'transparent'
    return (f'<div><div class="swatch"><i style="background:{tone}"></i></div>'
            f'<b style="display:block;font-size:12px;margin-top:5px">{label}</b>'
            f'<span style="font-size:11px;color:var(--ws-ink-faint);'
            f'font-family:ui-monospace,Menlo,monospace">{value or "unset"}</span>'
            f'{f"<div style=font-size:11px;color:var(--ws-ink-faint)>{note}</div>" if note else ""}'
            '</div>')


def component_cards(bundle: dict, scripts: dict) -> list:
    """One card per component, rendered in all four themes."""
    cards = []
    for component in bundle['components']:
        slim = {
            'generatedAt': bundle['generatedAt'],
            'roles': bundle['roles'],
            'themes': bundle['themes'],
            'palette': bundle['palette'],
            'sample': bundle['sample'],
            'components': [component],
        }
        payload = json.dumps(slim, ensure_ascii=False).replace('</', r'<\/')
        block = (f'<script>window.__SUDAKU_WORKSPACE__ = {payload};</script>\n'
                 f'<script>{scripts["ui"]}</script>\n'
                 f'<script>{scripts["data"]}</script>\n'
                 f'<script>{scripts["previews"]}</script>\n'
                 f'<script>{BOOTSTRAP}</script>')
        cards.append({
            'path': f'components/{component["id"]}.html',
            'group': component.get('group') or 'Components',
            'name': component['name'],
            'subtitle': component['summary'][:250],
            'viewport': {'width': 960, 'height': PREVIEW_HEIGHTS.get(
                component.get('preview'), DEFAULT_CARD_HEIGHT)},
            'html': page(component.get('group') or 'Components', component['name'],
                         component['summary'], ' · '.join(component.get('source', [])),
                         scripts['css'], scripts=block),
        })
    return cards


def palette_card(bundle: dict, css: str) -> dict:
    parts = []
    for group in bundle['palette']['groups']:
        parts.append(f'<div class="group-title">{group["label"]}</div>')
        parts.append('<div class="swatch-strip">')
        for name in group['tokens']:
            entry = bundle['palette']['tokens'][name]
            parts.append(swatch(entry['value'], name, entry.get('comment', '')))
        parts.append('</div>')
    return {
        'path': 'foundations/palette.html',
        'group': 'Foundations',
        'name': 'Palette',
        'subtitle': f'{len(bundle["palette"]["tokens"])} AppColors constants, by group',
        'viewport': {'width': 960, 'height': 1100},
        'html': page('Foundations', 'Palette',
                     'Every raw colour constant the app defines.',
                     bundle['workspace']['tokenSource'], css, body=''.join(parts)),
    }


def theme_cards(bundle: dict, css: str) -> list:
    cards = []
    for theme in bundle['themes']:
        rows = []
        for role in ['background', 'surface', 'primary', 'secondary'] + bundle['roles']:
            entry = theme['tokens'].get(role) or {}
            rows.append(
                f'<tr><td class="name">{role}</td>'
                f'<td class="sw"><div class="swatch"><i style="background:'
                f'{entry.get("value") or "transparent"}"></i></div></td>'
                f'<td class="mono faint">{entry.get("value") or "not set"}</td>'
                f'<td class="faint">{entry.get("comment", "")}</td></tr>')
        table = ('<table class="grid-table role-table"><thead><tr><th>Role</th>'
                 '<th></th><th>Value</th><th>Note</th></tr></thead><tbody>'
                 + ''.join(rows) + '</tbody></table>')
        cards.append({
            'path': f'foundations/theme-{theme["id"]}.html',
            'group': 'Foundations',
            'name': theme['label'],
            'subtitle': f'{len(bundle["roles"])} semantic roles, {theme["style"]} style',
            'viewport': {'width': 960, 'height': 1200},
            'html': page('Foundations', theme['label'],
                         f'Semantic roles for the {theme["label"]} theme.',
                         f'{bundle["workspace"]["tokenSource"]}:{theme["line"]} '
                         f'({theme["factory"]})', css, body=table),
        })
    return cards


def contrast_card(bundle: dict, css: str) -> dict:
    themes = bundle['themes']
    header = ''.join(f'<th>{theme["label"]}</th>' for theme in themes)
    by_theme = {theme['id']: {row['id']: row for row in bundle['contrast'][theme['id']]}
                for theme in themes}
    rows = []
    for pair in bundle['contrastPairs']:
        cells = []
        for theme in themes:
            row = by_theme[theme['id']].get(pair['id'])
            if not row:
                cells.append('<td class="faint">—</td>')
                continue
            cells.append(f'<td><span class="grade {row["grade"]}">{row["ratio"]:.2f}:1</span>'
                         f'<br><span class="pill '
                         f'{"bad" if row["grade"] == "fail" else "ok"}">{row["grade"]}</span></td>')
        rows.append(f'<tr><td>{pair["label"]}<div class="faint" style="font-size:11.5px">'
                    f'{pair.get("why", "")}</div></td>' + ''.join(cells) + '</tr>')
    table = (f'<table class="grid-table"><thead><tr><th>Pair</th>{header}</tr></thead>'
             f'<tbody>{"".join(rows)}</tbody></table>')
    failures = sum(1 for theme in themes for row in bundle['contrast'][theme['id']]
                   if row['grade'] == 'fail')
    return {
        'path': 'foundations/contrast.html',
        'group': 'Foundations',
        'name': 'Contrast audit',
        'subtitle': f'{len(bundle["contrastPairs"])} pairs x {len(themes)} themes, '
                    f'{failures} below the WCAG floor',
        'viewport': {'width': 1040, 'height': 1000},
        'html': page('Foundations', 'Contrast audit',
                     'WCAG 2.1 ratios for the pairs that carry meaning in the app. '
                     'Large-text pairs pass at 3:1, body text at 4.5:1.',
                     'design/source/components.json', css, body=table),
    }


def export(out_dir: str) -> list:
    bundle, _ = build_tool.build(include_mailbox=False)
    scripts = {
        'css': w.read_text(os.path.join(w.WEB_DIR, 'css', 'app.css')),
        'ui': w.read_text(os.path.join(w.WEB_DIR, 'js', 'ui.js')),
        'data': w.read_text(os.path.join(w.WEB_DIR, 'js', 'data.js')),
        'previews': w.read_text(os.path.join(w.WEB_DIR, 'js', 'previews.js')),
    }
    cards = ([palette_card(bundle, scripts['css'])]
             + theme_cards(bundle, scripts['css'])
             + [contrast_card(bundle, scripts['css'])]
             + component_cards(bundle, scripts))

    index = []
    for card in cards:
        w.write_text(os.path.join(out_dir, card['path']), card['html'])
        index.append({key: card[key] for key in
                      ('path', 'group', 'name', 'subtitle', 'viewport')})
    w.write_json(os.path.join(out_dir, 'cards.json'), {'cards': index})
    return index


def main() -> int:
    parser = argparse.ArgumentParser(description=__doc__.split('\n')[0])
    parser.add_argument('--out', default=os.path.join(w.DATA_DIR, 'cards'))
    args = parser.parse_args()
    index = export(args.out)
    print(f'export_cards: {len(index)} card(s) -> {w.rel(args.out)}')
    for card in index:
        print(f"  {card['group']:<12} {card['path']}")
    return 0


if __name__ == '__main__':
    raise SystemExit(main())
