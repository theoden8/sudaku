#!/usr/bin/env python3
"""Extract design tokens from lib/main.dart into design/source/tokens.json.

The Flutter code is the single source of truth for colour: `AppColors` holds
the raw palette and the four `SudokuTheme` factories map it onto semantic
roles. This script reads both and normalises everything into CSS-ready hex so
the design workspace never has a hand-maintained copy that can drift.

    python3 design/tools/extract_tokens.py            # rewrite tokens.json
    python3 design/tools/extract_tokens.py --check    # fail if out of date

Output is deterministic (no timestamps) so `--check` is a plain diff.
"""

from __future__ import annotations

import argparse
import json
import os
import re
import sys

sys.path.insert(0, __file__.rsplit('/', 1)[0])

import workspace_lib as w  # noqa: E402

# --------------------------------------------------------------------------
# Flutter colour vocabulary
# --------------------------------------------------------------------------

# Material 2 swatches, limited to the families the app actually references.
MATERIAL_SWATCHES = {
    'blue': {50: '#E3F2FD', 100: '#BBDEFB', 200: '#90CAF9', 300: '#64B5F6',
             400: '#42A5F5', 500: '#2196F3', 600: '#1E88E5', 700: '#1976D2',
             800: '#1565C0', 900: '#0D47A1'},
    'green': {50: '#E8F5E9', 100: '#C8E6C9', 200: '#A5D6A7', 300: '#81C784',
              400: '#66BB6A', 500: '#4CAF50', 600: '#43A047', 700: '#388E3C',
              800: '#2E7D32', 900: '#1B5E20'},
    'yellow': {50: '#FFFDE7', 100: '#FFF9C4', 200: '#FFF59D', 300: '#FFF176',
               400: '#FFEE58', 500: '#FFEB3B', 600: '#FDD835', 700: '#FBC02D',
               800: '#F9A825', 900: '#F57F17'},
    'orange': {50: '#FFF3E0', 100: '#FFE0B2', 200: '#FFCC80', 300: '#FFB74D',
               400: '#FFA726', 500: '#FF9800', 600: '#FB8C00', 700: '#F57C00',
               800: '#EF6C00', 900: '#E65100'},
    'red': {50: '#FFEBEE', 100: '#FFCDD2', 200: '#EF9A9A', 300: '#E57373',
            400: '#EF5350', 500: '#F44336', 600: '#E53935', 700: '#D32F2F',
            800: '#C62828', 900: '#B71C1C'},
    'purple': {50: '#F3E5F5', 100: '#E1BEE7', 200: '#CE93D8', 300: '#BA68C8',
               400: '#AB47BC', 500: '#9C27B0', 600: '#8E24AA', 700: '#7B1FA2',
               800: '#6A1B9A', 900: '#4A148C'},
    'cyan': {50: '#E0F7FA', 100: '#B2EBF2', 200: '#80DEEA', 300: '#4DD0E1',
             400: '#26C6DA', 500: '#00BCD4', 600: '#00ACC1', 700: '#0097A7',
             800: '#00838F', 900: '#006064'},
    'grey': {50: '#FAFAFA', 100: '#F5F5F5', 200: '#EEEEEE', 300: '#E0E0E0',
             400: '#BDBDBD', 500: '#9E9E9E', 600: '#757575', 700: '#616161',
             800: '#424242', 900: '#212121'},
}

# Flutter's opacity-suffixed monochrome constants.
MONOCHROME = {
    'black': '#000000', 'black87': '#000000DE', 'black54': '#0000008A',
    'black45': '#00000073', 'black38': '#00000061', 'black26': '#00000042',
    'black12': '#0000001F',
    'white': '#FFFFFF', 'white70': '#FFFFFFB3', 'white60': '#FFFFFF99',
    'white54': '#FFFFFF8A', 'white38': '#FFFFFF61', 'white30': '#FFFFFF4D',
    'white24': '#FFFFFF3D', 'white12': '#FFFFFF1F', 'white10': '#FFFFFF1A',
    'transparent': '#00000000',
}

# Theme factory -> workspace theme id.
THEME_FACTORIES = {
    'getLightModernTheme': ('light-modern', 'Light · Modern', 'light', 'modern'),
    'getDarkModernTheme': ('dark-modern', 'Dark · Modern', 'dark', 'modern'),
    'getLightPenAndPaperTheme': ('light-paper', 'Light · Pen & Paper', 'light', 'paper'),
    'getDarkPenAndPaperTheme': ('dark-paper', 'Dark · Pen & Paper', 'dark', 'paper'),
}

# Keys the SudokuTheme constructor body computes rather than taking verbatim
# (see the constructor in lib/main.dart): (key, expression, fallback source).
DERIVED_KEYS = [
    ('buttonForeground', 'Colors.black', None),
    ('buttonBackground', 'this.blue', 'blue'),
    ('buttonSelectedBackground', 'this.green', 'green'),
    ('constraintOneOf', 'constraintOneOfColor ?? green.withOpacity(0.4)', 'green'),
    ('constraintEqual', 'constraintEqualColor ?? purple.withOpacity(0.4)', 'purple'),
    ('constraintAllDiff', 'constraintAllDiffColor ?? blue.withOpacity(0.4)', 'blue'),
]

# Constructor arguments that are not colours.
NON_COLOR_ARGS = {
    'onThemeModeChange', 'onThemeStyleChange', 'currentStyle', 'currentMode',
    'isSketchedStyle',
}


class ExtractError(RuntimeError):
    pass


# --------------------------------------------------------------------------
# Expression evaluation
# --------------------------------------------------------------------------

def _balanced(text: str) -> bool:
    depth = 0
    for ch in text:
        if ch in '([{':
            depth += 1
        elif ch in ')]}':
            depth -= 1
            if depth < 0:
                return False
    return depth == 0


def evaluate(expr: str, palette: dict) -> str | None:
    """Evaluate a Dart colour expression into '#RRGGBB[AA]' (or None)."""
    text = expr.strip().rstrip(',').strip()
    text = re.sub(r'^const\s+', '', text)
    text = text.rstrip('!').strip()        # Dart null-assertion suffix
    while text.startswith('(') and text.endswith(')') and _balanced(text[1:-1]):
        text = text[1:-1].strip()

    if text in ('null', ''):
        return None

    opacity = re.match(r'^(.*)\.withOpacity\(\s*([0-9.]+)\s*\)$', text, re.S)
    if opacity:
        base = evaluate(opacity.group(1), palette)
        if base is None:
            return None
        r, g, b, _ = w.parse_color(base)
        return w.format_color(r, g, b, float(opacity.group(2)))

    argb = re.match(r'^Color\(\s*0x([0-9a-fA-F]{8})\s*\)$', text)
    if argb:
        raw = argb.group(1)
        a = int(raw[0:2], 16) / 255.0
        r, g, b = (int(raw[i:i + 2], 16) for i in (2, 4, 6))
        return w.format_color(r, g, b, a)

    shaded = re.match(r'^Colors\.(\w+)(?:\[(\d+)\]|\.shade(\d+))$', text)
    if shaded:
        family = shaded.group(1)
        shade = int(shaded.group(2) or shaded.group(3))
        if family not in MATERIAL_SWATCHES:
            raise ExtractError(f'unknown Material swatch: {text}')
        if shade not in MATERIAL_SWATCHES[family]:
            raise ExtractError(f'unknown shade in: {text}')
        return MATERIAL_SWATCHES[family][shade]

    plain = re.match(r'^Colors\.(\w+)$', text)
    if plain:
        name = plain.group(1)
        if name in MONOCHROME:
            return MONOCHROME[name]
        if name in MATERIAL_SWATCHES:
            return MATERIAL_SWATCHES[name][500]
        raise ExtractError(f'unknown Colors constant: {text}')

    app = re.match(r'^AppColors\.(\w+)$', text)
    if app:
        name = app.group(1)
        if name not in palette:
            raise ExtractError(f'unknown AppColors constant: {text}')
        return palette[name]['value']

    raise ExtractError(f'unsupported colour expression: {text!r}')


# --------------------------------------------------------------------------
# Dart parsing
# --------------------------------------------------------------------------

def split_arguments(body: str) -> list:
    """Split a Dart argument list on top-level commas."""
    args, depth, current = [], 0, []
    for ch in body:
        if ch in '([{':
            depth += 1
        elif ch in ')]}':
            depth -= 1
        if ch == ',' and depth == 0:
            args.append(''.join(current))
            current = []
        else:
            current.append(ch)
    if ''.join(current).strip():
        args.append(''.join(current))
    return args


def strip_comment(text: str):
    """Split a source line into (code, trailing comment)."""
    idx = text.find('//')
    if idx == -1:
        return text, ''
    return text[:idx], text[idx + 2:].strip()


def parse_palette(source: str) -> tuple:
    """Parse `class AppColors { ... }` into tokens plus their comment groups."""
    match = re.search(r'class AppColors\s*\{(.*?)\n\}', source, re.S)
    if not match:
        raise ExtractError('class AppColors not found in the Dart source')
    start_line = source[:match.start(1)].count('\n') + 1

    tokens, groups = {}, []
    pending_group = None
    for offset, raw in enumerate(match.group(1).split('\n')):
        line_no = start_line + offset
        code, comment = strip_comment(raw)
        code = code.strip()
        if not code:
            # A standalone comment introduces the group that follows it.
            if comment:
                pending_group = comment
            continue
        decl = re.match(r'static const Color (\w+)\s*=\s*(.+);$', code)
        if not decl:
            continue
        name, expr = decl.group(1), decl.group(2)
        if pending_group or not groups:
            groups.append({'label': pending_group or 'Palette', 'tokens': []})
            pending_group = None
        groups[-1]['tokens'].append(name)
        tokens[name] = {
            'value': evaluate(expr, tokens),
            'expr': expr.strip(),
            'comment': comment,
            'line': line_no,
        }
    if not tokens:
        raise ExtractError('no AppColors constants parsed')
    return tokens, groups


def strip_body_comments(body: str) -> tuple:
    """Remove `//` comments from an argument list, keeping them per argument.

    A comment trailing `key: value,` belongs to that key; a comment on its own
    line belongs to the key on the next line. Stripping has to happen per line,
    otherwise a trailing comment would swallow the arguments that follow it.
    """
    code_lines, comments, pending = [], {}, None
    for raw in body.split('\n'):
        code, comment = strip_comment(raw)
        key_here = re.match(r'\s*(\w+)\s*:', code)
        if key_here and pending:
            comments[key_here.group(1)] = pending
            pending = None
        if comment:
            if key_here:
                comments[key_here.group(1)] = comment
            else:
                pending = comment
        code_lines.append(code)
    return '\n'.join(code_lines), comments


def parse_theme_factory(source: str, factory: str, palette: dict) -> dict:
    """Parse one `SudokuTheme getXTheme() => SudokuTheme(...)` factory."""
    head = re.search(r'SudokuTheme %s\(\)\s*=>\s*SudokuTheme\(' % factory, source)
    if not head:
        raise ExtractError(f'theme factory {factory} not found')
    line_no = source[:head.start()].count('\n') + 1

    depth, index = 1, head.end()
    while depth and index < len(source):
        if source[index] in '([{':
            depth += 1
        elif source[index] in ')]}':
            depth -= 1
        index += 1
    body, comments = strip_body_comments(source[head.end():index - 1])

    colors, extras = {}, {}
    for argument in split_arguments(body):
        pair = re.match(r'\s*(\w+)\s*:\s*(.+)\s*$', argument, re.S)
        if not pair:
            continue
        key, expr = pair.group(1), pair.group(2).strip()
        if key in NON_COLOR_ARGS:
            if key == 'isSketchedStyle':
                extras[key] = expr.strip() == 'true'
            continue
        colors[key] = {
            'value': evaluate(expr, palette),
            'expr': re.sub(r'\s+', ' ', expr).strip(),
            'comment': comments.get(key, ''),
            'derived': False,
        }

    # Values the constructor computes from the arguments above.
    for key, expr, fallback in DERIVED_KEYS:
        explicit = f'{key}Color'
        if explicit in colors:
            entry = colors.pop(explicit)
            entry['derived'] = True
            entry['expr'] = f"{explicit}: {entry['expr']}"
            colors[key] = entry
        elif fallback is None:
            colors[key] = {'value': evaluate(expr, palette), 'expr': expr,
                           'comment': '', 'derived': True}
        else:
            base = colors.get(fallback, {}).get('value')
            opacity = re.search(r'withOpacity\(([0-9.]+)\)', expr)
            value = base
            if base and opacity:
                r, g, b, _ = w.parse_color(base)
                value = w.format_color(r, g, b, float(opacity.group(1)))
            colors[key] = {'value': value, 'expr': expr, 'comment': '', 'derived': True}

    return {'line': line_no, 'colors': colors, 'extras': extras}


def parse_material_surfaces(source: str, palette: dict) -> dict:
    """Read scaffold/colorScheme colours out of the MaterialApp ThemeData."""
    blocks = {
        'light': re.search(r'theme: ThemeData\.light\(\)\.copyWith\((.*?)\n      \),',
                           source, re.S),
        'dark': re.search(r'darkTheme: ThemeData\.dark\(\)\.copyWith\((.*?)\n      \),',
                          source, re.S),
    }
    surfaces = {'light': {}, 'dark': {}}
    keys = {'scaffoldBackgroundColor': 'background', 'primary': 'primary',
            'secondary': 'secondary', 'surface': 'surface'}
    for brightness, block in blocks.items():
        if not block:
            raise ExtractError(f'{brightness} ThemeData block not found')
        for dart_key, token in keys.items():
            found = re.search(
                r'%s:\s*isPenAndPaper \? ([\w.]+) : ([\w.]+)' % dart_key, block.group(1))
            if not found:
                raise ExtractError(f'{dart_key} not found in {brightness} ThemeData')
            surfaces[brightness][token] = {
                'paper': evaluate(found.group(1), palette),
                'modern': evaluate(found.group(2), palette),
            }
    return surfaces


# --------------------------------------------------------------------------
# Assembly
# --------------------------------------------------------------------------

def extract(source_path: str) -> dict:
    source = w.read_text(source_path)
    palette, groups = parse_palette(source)
    surfaces = parse_material_surfaces(source, palette)

    themes = {}
    key_order: list = []
    for factory, (theme_id, label, brightness, style) in THEME_FACTORIES.items():
        parsed = parse_theme_factory(source, factory, palette)
        for key in parsed['colors']:
            if key not in key_order:
                key_order.append(key)
        themes[theme_id] = {
            'label': label,
            'brightness': brightness,
            'style': style,
            'factory': factory,
            'line': parsed['line'],
            'sketched': bool(parsed['extras'].get('isSketchedStyle', False)),
            'surfaces': {name: pair[style]
                         for name, pair in surfaces[brightness].items()},
            'colors': parsed['colors'],
        }

    # `cellBackground: null` means "inherit the Material scaffold colour".
    for theme in themes.values():
        cell = theme['colors'].get('cellBackground')
        if cell and cell['value'] is None:
            cell['value'] = theme['surfaces']['background']
            cell['comment'] = (cell['comment'] or
                               'null in Dart: falls back to the scaffold background')
            cell['derived'] = True

    return {
        '$schema': 'design/source/tokens.schema.md',
        '$generatedBy': 'design/tools/extract_tokens.py',
        'source': w.rel(source_path),
        'note': 'Generated from the Dart source. Do not edit by hand - send a '
                'tokens.patch message or change lib/main.dart and re-extract.',
        'palette': {'groups': groups, 'tokens': palette},
        'themeKeyOrder': key_order,
        'themes': {tid: themes[tid] for tid in w.THEME_IDS},
    }


def main() -> int:
    parser = argparse.ArgumentParser(description=__doc__.split('\n')[0])
    parser.add_argument('--source', default=w.DART_THEME_SOURCE,
                        help='Dart file holding AppColors and the theme factories')
    parser.add_argument('--out', default=w.TOKENS_FILE, help='tokens.json path')
    parser.add_argument('--check', action='store_true',
                        help='exit non-zero if the output is stale (no write)')
    args = parser.parse_args()

    try:
        tokens = extract(args.source)
    except ExtractError as exc:
        print(f'extract_tokens: {exc}', file=sys.stderr)
        return 2

    rendered = json.dumps(tokens, indent=2, ensure_ascii=False) + '\n'
    if args.check:
        current = w.read_text(args.out) if os.path.exists(args.out) else ''
        if current != rendered:
            print(f'extract_tokens: {w.rel(args.out)} is out of date with '
                  f'{w.rel(args.source)}; run: python3 design/tools/extract_tokens.py',
                  file=sys.stderr)
            return 1
        print(f'extract_tokens: {w.rel(args.out)} is up to date')
        return 0

    w.write_text(args.out, rendered)
    count = len(tokens['palette']['tokens'])
    per_theme = len(tokens['themeKeyOrder'])
    print(f'extract_tokens: wrote {w.rel(args.out)} '
          f'({count} palette tokens, {per_theme} roles x {len(tokens["themes"])} themes)')
    return 0


if __name__ == '__main__':
    raise SystemExit(main())
