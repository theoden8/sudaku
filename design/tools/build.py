#!/usr/bin/env python3
"""Build the design workspace bundle the web frontend reads.

Reads design/source/*.json, resolves every colour token per theme (applying
any pending overrides), runs the contrast audit, cross-references which
component and screen uses which token, and writes design/web/data/.

    python3 design/tools/build.py            # build
    python3 design/tools/build.py --check    # validate only, non-zero on errors

The generated bundle is gitignored: source/ is the thing that gets committed.
"""

from __future__ import annotations

import argparse
import json
import os
import sys

sys.path.insert(0, os.path.dirname(os.path.abspath(__file__)))

import workspace_lib as w  # noqa: E402

WORKSPACE_VERSION = 1

# Preview renderers implemented in design/web/js/previews.js. A component may
# name one of these; anything else falls back to a token-swatch preview.
KNOWN_PREVIEWS = {
    'grid', 'cell-states', 'numpad', 'constraint-list', 'constraint-panel',
    'size-cards', 'primary-button', 'logo', 'dialog', 'tutorial-help',
    'achievement-card', 'app-bar',
}

# Surface roles come from the MaterialApp ThemeData rather than SudokuTheme.
SURFACE_ROLES = ('background', 'surface', 'primary', 'secondary')


class Issue(dict):
    def __init__(self, severity: str, where: str, message: str):
        super().__init__(severity=severity, where=where, message=message)


def load_overrides() -> dict:
    return w.read_json(
        os.path.join(w.SOURCE_DIR, 'overrides.json'),
        default={'version': 1, 'palette': {}, 'themes': {}},
    )


def resolve_themes(tokens: dict, overrides: dict, issues: list) -> tuple:
    """Build the per-theme token table, folding in pending overrides."""
    roles = list(tokens['themeKeyOrder'])
    palette = {}
    for name, entry in tokens['palette']['tokens'].items():
        override = overrides.get('palette', {}).get(name)
        palette[name] = {
            'value': (override or {}).get('value', entry['value']),
            'baseValue': entry['value'],
            'expr': entry['expr'],
            'comment': entry.get('comment', ''),
            'line': entry.get('line'),
            'pending': bool(override),
            'proposal': override or None,
        }

    themes, pending = [], []
    for theme_id, theme in tokens['themes'].items():
        theme_overrides = overrides.get('themes', {}).get(theme_id, {})
        resolved = {}
        for role in SURFACE_ROLES:
            value = theme['surfaces'].get(role)
            override = theme_overrides.get(role)
            resolved[role] = {
                'value': (override or {}).get('value', value),
                'baseValue': value,
                'expr': f'ThemeData.{theme["brightness"]} -> {role}',
                'comment': 'Material scaffold / colorScheme colour',
                'derived': True,
                'pending': bool(override),
                'proposal': override or None,
            }
        for role in roles:
            entry = theme['colors'].get(role)
            if entry is None:
                # Optional constructor argument this theme leaves unset.
                resolved[role] = {
                    'value': None, 'baseValue': None, 'expr': 'not set',
                    'comment': 'Optional in SudokuTheme; this theme omits it.',
                    'derived': False, 'pending': False, 'proposal': None,
                }
                continue
            override = theme_overrides.get(role)
            resolved[role] = {
                'value': (override or {}).get('value', entry['value']),
                'baseValue': entry['value'],
                'expr': entry['expr'],
                'comment': entry.get('comment', ''),
                'derived': entry.get('derived', False),
                'pending': bool(override),
                'proposal': override or None,
            }
        for role, override in theme_overrides.items():
            if role not in resolved:
                issues.append(Issue('warning', f'overrides.themes.{theme_id}',
                                    f'override for unknown role {role!r}'))
                continue
            pending.append({
                'scope': theme_id, 'key': role,
                'from': resolved[role]['baseValue'], 'to': override.get('value'),
                'reason': override.get('reason', ''), 'message': override.get('from'),
                'created': override.get('created'),
            })
        themes.append({
            'id': theme_id,
            'label': theme['label'],
            'brightness': theme['brightness'],
            'style': theme['style'],
            'sketched': theme['sketched'],
            'factory': theme['factory'],
            'line': theme['line'],
            'tokens': resolved,
        })

    for name, override in overrides.get('palette', {}).items():
        if name not in palette:
            issues.append(Issue('warning', 'overrides.palette',
                                f'override for unknown palette token {name!r}'))
            continue
        pending.append({
            'scope': 'palette', 'key': name,
            'from': palette[name]['baseValue'], 'to': override.get('value'),
            'reason': override.get('reason', ''), 'message': override.get('from'),
            'created': override.get('created'),
        })

    return themes, palette, roles, pending


def lookup(theme: dict, palette: dict, name: str):
    """Resolve a token name against a theme's roles, then the shared palette."""
    entry = theme['tokens'].get(name) or palette.get(name)
    return entry['value'] if entry else None


def audit_contrast(themes: list, palette: dict, pairs: list, issues: list) -> dict:
    results = {}
    for theme in themes:
        rows = []
        for pair in pairs:
            fg = lookup(theme, palette, pair['fg'])
            bg = lookup(theme, palette, pair['bg'])
            if fg is None or bg is None:
                missing = pair['fg'] if fg is None else pair['bg']
                issues.append(Issue(
                    'warning', f"contrastPairs.{pair['id']}",
                    f'{theme["id"]}: token {missing!r} has no value, pair skipped'))
                continue
            flat_bg = bg if w.parse_color(bg)[3] >= 1.0 else w.composite(
                bg, lookup(theme, palette, 'background') or '#FFFFFF')
            ratio = w.contrast_ratio(fg, flat_bg)
            rows.append({
                'id': pair['id'], 'label': pair['label'], 'why': pair.get('why', ''),
                'fg': pair['fg'], 'bg': pair['bg'],
                'fgValue': fg, 'bgValue': flat_bg,
                'largeText': bool(pair.get('largeText')),
                'ratio': ratio,
                'grade': w.wcag_grade(ratio, bool(pair.get('largeText'))),
            })
        results[theme['id']] = rows
    return results


def cross_reference(components: list, screens: list, pairs: list) -> dict:
    usage: dict = {}

    def note(token: str, kind: str, ref: str):
        entry = usage.setdefault(token, {'components': [], 'screens': [], 'contrast': []})
        if ref not in entry[kind]:
            entry[kind].append(ref)

    for component in components:
        for token in component.get('tokens', []):
            note(token, 'components', component['id'])
        for state in component.get('states', []):
            for token in state.get('tokens', []):
                note(token, 'components', component['id'])
    for screen in screens:
        for token in screen.get('tokens', []):
            note(token, 'screens', screen['id'])
    for pair in pairs:
        note(pair['fg'], 'contrast', pair['id'])
        note(pair['bg'], 'contrast', pair['id'])
    return usage


def validate(source: dict, themes: list, palette: dict, issues: list) -> None:
    known = set(palette) | set(SURFACE_ROLES)
    for theme in themes:
        known |= set(theme['tokens'])

    components = source['components']['components']
    screens = source['screens']['screens']
    seen_ids = set()

    for component in components:
        where = f"components.{component.get('id', '?')}"
        for field in ('id', 'name', 'summary'):
            if not component.get(field):
                issues.append(Issue('error', where, f'missing required field {field!r}'))
        if component.get('id') in seen_ids:
            issues.append(Issue('error', where, 'duplicate component id'))
        seen_ids.add(component.get('id'))
        preview = component.get('preview')
        if preview and preview not in KNOWN_PREVIEWS:
            issues.append(Issue('warning', where,
                                f'unknown preview renderer {preview!r}; '
                                'the frontend will fall back to swatches'))
        for token in component.get('tokens', []):
            if token not in known:
                issues.append(Issue('error', where, f'unknown token {token!r}'))
        for state in component.get('states', []):
            for token in state.get('tokens', []):
                if token not in known:
                    issues.append(Issue(
                        'error', f"{where}.{state.get('id')}", f'unknown token {token!r}'))
        for path in component.get('source', []):
            if not os.path.exists(os.path.join(w.REPO_ROOT, path)):
                issues.append(Issue('warning', where, f'source file not found: {path}'))

    screen_ids = set()
    component_ids = {c.get('id') for c in components}
    for screen in screens:
        where = f"screens.{screen.get('id', '?')}"
        if screen.get('id') in screen_ids:
            issues.append(Issue('error', where, 'duplicate screen id'))
        screen_ids.add(screen.get('id'))
        if screen.get('file') and not os.path.exists(
                os.path.join(w.REPO_ROOT, screen['file'])):
            issues.append(Issue('warning', where, f"file not found: {screen['file']}"))
        for token in screen.get('tokens', []):
            if token not in known:
                issues.append(Issue('error', where, f'unknown token {token!r}'))
        for ref in screen.get('components', []):
            if ref not in component_ids:
                issues.append(Issue('error', where, f'unknown component {ref!r}'))
        for theme_id, path in (screen.get('screenshots') or {}).items():
            if theme_id not in w.THEME_IDS:
                issues.append(Issue('warning', where, f'unknown theme id {theme_id!r}'))
            if not os.path.exists(os.path.join(w.REPO_ROOT, path)):
                issues.append(Issue('warning', where,
                                    f'screenshot missing on disk: {path}'))

    for pair in source['components'].get('contrastPairs', []):
        where = f"contrastPairs.{pair.get('id', '?')}"
        for side in ('fg', 'bg'):
            if pair.get(side) not in known:
                issues.append(Issue('error', where, f'unknown token {pair.get(side)!r}'))


def app_build() -> dict:
    """Where the Flutter web build is, and whether it is actually there.

    Recorded by an `app.build` message; the directory is gitignored output, so
    the pointer can outlive the build and `present` is checked every build.
    """
    recorded = (w.load_state().get('appBuild') or {}) if os.path.isdir(w.MAILBOX_DIR) else {}
    path = recorded.get('path', 'build/web')
    present = os.path.exists(os.path.join(w.REPO_ROOT, path, 'index.html'))
    return {
        'path': path,
        'present': present,
        'url': '/app/',
        'commit': recorded.get('commit', ''),
        'flutter': recorded.get('flutter', ''),
        'builtAt': recorded.get('builtAt', ''),
        'recorded': bool(recorded),
    }


def mailbox_snapshot() -> dict:
    """Point-in-time mailbox view, so the bundle works without the server."""
    if not os.path.isdir(w.MAILBOX_DIR):
        return {'inbox': [], 'outbox': [], 'processed': [], 'failed': [], 'log': [],
                'present': False}
    snapshot = {folder: w.list_messages(folder)
                for folder in ('inbox', 'outbox', 'processed', 'failed')}
    snapshot['log'] = w.tail_log(40)
    snapshot['present'] = True
    return snapshot


def build(include_mailbox: bool = True) -> tuple:
    issues: list = []
    source = w.load_source()
    overrides = load_overrides()

    themes, palette, roles, pending = resolve_themes(source['tokens'], overrides, issues)
    validate(source, themes, palette, issues)

    pairs = source['components'].get('contrastPairs', [])
    contrast = audit_contrast(themes, palette, pairs, issues)
    usage = cross_reference(source['components']['components'],
                            source['screens']['screens'], pairs)

    bundle = {
        'generatedAt': w.utc_now(),
        'version': WORKSPACE_VERSION,
        'workspace': {
            'name': 'Sudaku design workspace',
            'tokenSource': source['tokens']['source'],
            'docs': ['doc/design-workspace.md', 'doc/interface.md'],
        },
        'roles': roles,
        'themes': themes,
        'palette': {'groups': source['tokens']['palette']['groups'], 'tokens': palette},
        'components': source['components']['components'],
        'contrastPairs': pairs,
        'contrast': contrast,
        'usage': usage,
        'screens': source['screens']['screens'],
        'breakpoints': source['screens'].get('breakpoints', []),
        'sample': source['screens'].get('sample', {}),
        'pending': pending,
        'issues': issues,
        'messageKinds': {kind: {'audience': audience, 'description': description}
                         for kind, (audience, description) in w.MESSAGE_KINDS.items()},
        'app': app_build(),
        'mailbox': mailbox_snapshot() if include_mailbox else {'present': False},
    }
    return bundle, issues


def write_bundle(bundle: dict) -> None:
    w.write_json(w.BUNDLE_JSON, bundle)
    payload = json.dumps(bundle, ensure_ascii=False)
    # Also emit a JS module so the workspace opens straight from file:// where
    # fetch() of a local JSON file is blocked by the browser.
    w.write_text(w.BUNDLE_JS, f'window.__SUDAKU_WORKSPACE__ = {payload};\n')


def write_standalone(bundle: dict, path: str) -> None:
    """Inline the whole workspace into one HTML file.

    Useful for handing the workspace to someone who cannot run the server:
    one file, no assets, no network. Sending mailbox messages needs the
    server, so the snapshot says so instead of offering a dead form.
    """
    html = w.read_text(os.path.join(w.WEB_DIR, 'index.html'))

    def guard(text: str) -> str:
        # A literal </script> inside inlined content would end the block early.
        return text.replace('</script', r'<\/script')

    css = w.read_text(os.path.join(w.WEB_DIR, 'css', 'app.css'))
    html = html.replace('<link rel="stylesheet" href="css/app.css">',
                        f'<style>\n{css}\n</style>')

    payload = json.dumps(bundle, ensure_ascii=False).replace('</', r'<\/')
    html = html.replace(
        '<script src="data/workspace.js" onerror="window.__BUNDLE_SCRIPT_MISSING__=true"></script>',
        f'<script>window.__SUDAKU_WORKSPACE__ = {payload};\n'
        'window.__SUDAKU_SNAPSHOT__ = true;</script>')

    for name in ('ui', 'data', 'previews', 'views', 'app'):
        source = w.read_text(os.path.join(w.WEB_DIR, 'js', f'{name}.js'))
        html = html.replace(f'<script src="js/{name}.js"></script>',
                            f'<script>\n{guard(source)}\n</script>')

    w.write_text(path, html)


def report(issues: list) -> None:
    for issue in issues:
        stream = sys.stderr if issue['severity'] == 'error' else sys.stdout
        print(f"  {issue['severity']:<7} {issue['where']}: {issue['message']}", file=stream)


def main() -> int:
    parser = argparse.ArgumentParser(description=__doc__.split('\n')[0])
    parser.add_argument('--check', action='store_true',
                        help='validate without writing; non-zero exit on errors')
    parser.add_argument('--quiet', action='store_true')
    parser.add_argument('--standalone', nargs='?', const=os.path.join(
        w.DATA_DIR, 'workspace-standalone.html'), metavar='PATH',
        help='also write the whole workspace as one self-contained HTML file')
    args = parser.parse_args()

    elapsed = w.stopwatch()
    bundle, issues = build(include_mailbox=not args.check)
    errors = [i for i in issues if i['severity'] == 'error']

    if args.check:
        if issues:
            print(f'build --check: {len(issues)} issue(s)')
            report(issues)
        if errors:
            return 1
        print('build --check: design workspace source is valid')
        return 0

    write_bundle(bundle)
    if args.standalone:
        write_standalone(bundle, args.standalone)
        if not args.quiet:
            print(f'build: {w.rel(args.standalone)} (self-contained snapshot)')
    if not args.quiet:
        print(f'build: {w.rel(w.BUNDLE_JSON)} '
              f'({len(bundle["themes"])} themes, {len(bundle["components"])} components, '
              f'{len(bundle["screens"])} screens, {len(bundle["pending"])} pending '
              f'override(s)) in {elapsed()}ms')
        if issues:
            report(issues)
    return 1 if errors else 0


if __name__ == '__main__':
    raise SystemExit(main())
