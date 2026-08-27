"""Shared helpers for the Sudaku design workspace tooling.

Everything here is Python-3 standard library only: the workspace has to be
usable by a designer who has nothing installed beyond `python3`, and by a
coding agent running in a bare CI container.

Layout (see doc/design-workspace.md):

    design/source/     hand-authored + agent-patched source of truth (committed)
    design/web/        the designer-facing frontend (committed)
    design/web/data/   generated bundle consumed by the frontend (gitignored)
    design/mailbox/    agent <-> designer message channel (gitignored)
"""

from __future__ import annotations

import json
import os
import re
import secrets
import time
from datetime import datetime, timezone

# --------------------------------------------------------------------------
# Paths
# --------------------------------------------------------------------------

TOOLS_DIR = os.path.dirname(os.path.abspath(__file__))
DESIGN_DIR = os.path.dirname(TOOLS_DIR)
REPO_ROOT = os.path.dirname(DESIGN_DIR)

SOURCE_DIR = os.path.join(DESIGN_DIR, 'source')
WEB_DIR = os.path.join(DESIGN_DIR, 'web')
DATA_DIR = os.path.join(WEB_DIR, 'data')
MAILBOX_DIR = os.path.join(DESIGN_DIR, 'mailbox')

TOKENS_FILE = os.path.join(SOURCE_DIR, 'tokens.json')
COMPONENTS_FILE = os.path.join(SOURCE_DIR, 'components.json')
SCREENS_FILE = os.path.join(SOURCE_DIR, 'screens.json')

BUNDLE_JSON = os.path.join(DATA_DIR, 'workspace.json')
BUNDLE_JS = os.path.join(DATA_DIR, 'workspace.js')

DART_THEME_SOURCE = os.path.join(REPO_ROOT, 'lib', 'main.dart')

# Mailbox sub-directories. `inbox` is read by the workspace (messages the
# coding agent sends in), `outbox` is read by the coding agent (requests the
# designer sends out).
MAILBOX_DIRS = ('inbox', 'outbox', 'processed', 'failed', 'attachments')

# The four theme combinations the app ships, using the same ids as the
# screenshot tour (doc/screenshots.md).
THEME_IDS = ('light-modern', 'dark-modern', 'light-paper', 'dark-paper')

MAILBOX_LOG = os.path.join(MAILBOX_DIR, 'log.jsonl')
MAILBOX_STATE = os.path.join(MAILBOX_DIR, 'state.json')


def mailbox_path(*parts: str) -> str:
    return os.path.join(MAILBOX_DIR, *parts)


def ensure_mailbox() -> str:
    """Create the (gitignored) mailbox tree if it is not there yet."""
    for name in MAILBOX_DIRS:
        os.makedirs(mailbox_path(name), exist_ok=True)
    readme = mailbox_path('README.txt')
    if not os.path.exists(readme):
        write_text(readme, MAILBOX_README)
    return MAILBOX_DIR


MAILBOX_README = """\
This directory is the local, gitignored message channel between the design
workspace and a coding agent working on the Flutter app.

  inbox/        messages addressed to the workspace (written by the agent)
  outbox/       messages addressed to the agent (written by the designer)
  processed/    inbox messages that have been applied, with their result
  failed/       inbox messages that could not be applied, with the error
  attachments/  binary payloads referenced by messages
  log.jsonl     append-only audit trail of everything the mailbox did
  state.json    cursor state (last applied message, claimed outbox messages)

Nothing here is committed. Delete the whole directory to start clean:
`python3 design/tools/mailbox.py init` recreates it.
"""


# --------------------------------------------------------------------------
# IO
# --------------------------------------------------------------------------

def read_json(path: str, default=None):
    if not os.path.exists(path):
        if default is None:
            raise FileNotFoundError(path)
        return default
    with open(path, 'r', encoding='utf-8') as fh:
        return json.load(fh)


def write_json(path: str, payload, *, sort_keys: bool = False) -> None:
    os.makedirs(os.path.dirname(path), exist_ok=True)
    text = json.dumps(payload, indent=2, ensure_ascii=False, sort_keys=sort_keys)
    write_text(path, text + '\n')


def write_text(path: str, text: str) -> None:
    os.makedirs(os.path.dirname(path), exist_ok=True)
    tmp = path + '.tmp'
    with open(tmp, 'w', encoding='utf-8') as fh:
        fh.write(text)
    os.replace(tmp, path)


def read_text(path: str) -> str:
    with open(path, 'r', encoding='utf-8') as fh:
        return fh.read()


def rel(path: str) -> str:
    """Repo-relative path, for human-readable log/CLI output."""
    try:
        return os.path.relpath(path, REPO_ROOT)
    except ValueError:
        return path


# --------------------------------------------------------------------------
# Time / ids
# --------------------------------------------------------------------------

def utc_now() -> str:
    return datetime.now(timezone.utc).strftime('%Y-%m-%dT%H:%M:%SZ')


def message_id() -> str:
    stamp = datetime.now(timezone.utc).strftime('%Y%m%dT%H%M%S')
    return f'{stamp}Z-{secrets.token_hex(3)}'


# --------------------------------------------------------------------------
# Colors
#
# Tokens are stored as CSS-compatible hex: #RRGGBB or #RRGGBBAA. Flutter's
# ARGB values and `withOpacity()` calls are normalised into that form by
# extract_tokens.py so the frontend can drop them straight into CSS.
# --------------------------------------------------------------------------

HEX_RE = re.compile(r'^#(?:[0-9a-fA-F]{6}|[0-9a-fA-F]{8})$')


def is_color(value) -> bool:
    return isinstance(value, str) and bool(HEX_RE.match(value))


def parse_color(value: str):
    """'#RRGGBB[AA]' -> (r, g, b, a) with a in 0..1."""
    if not is_color(value):
        raise ValueError(f'not a color: {value!r}')
    raw = value[1:]
    r, g, b = (int(raw[i:i + 2], 16) for i in (0, 2, 4))
    a = int(raw[6:8], 16) / 255.0 if len(raw) == 8 else 1.0
    return r, g, b, a


def format_color(r: int, g: int, b: int, a: float = 1.0) -> str:
    r, g, b = (max(0, min(255, int(round(v)))) for v in (r, g, b))
    if a >= 0.999:
        return f'#{r:02X}{g:02X}{b:02X}'
    alpha = max(0, min(255, int(round(a * 255))))
    return f'#{r:02X}{g:02X}{b:02X}{alpha:02X}'


def composite(fg: str, bg: str) -> str:
    """Alpha-composite `fg` over an opaque `bg`."""
    fr, fg_, fb, fa = parse_color(fg)
    br, bg_, bb, _ = parse_color(bg)
    return format_color(
        fr * fa + br * (1 - fa),
        fg_ * fa + bg_ * (1 - fa),
        fb * fa + bb * (1 - fa),
        1.0,
    )


def relative_luminance(color: str) -> float:
    r, g, b, _ = parse_color(color)

    def channel(v: int) -> float:
        s = v / 255.0
        return s / 12.92 if s <= 0.04045 else ((s + 0.055) / 1.055) ** 2.4

    return 0.2126 * channel(r) + 0.7152 * channel(g) + 0.0722 * channel(b)


def contrast_ratio(fg: str, bg: str) -> float:
    """WCAG 2.1 contrast ratio; translucent foregrounds are composited first."""
    flat_fg = composite(fg, bg) if parse_color(fg)[3] < 1.0 else fg
    l1, l2 = relative_luminance(flat_fg), relative_luminance(bg)
    lo, hi = sorted((l1, l2))
    return round((hi + 0.05) / (lo + 0.05), 2)


def wcag_grade(ratio: float, large_text: bool = False) -> str:
    if large_text:
        return 'AAA' if ratio >= 4.5 else 'AA' if ratio >= 3.0 else 'fail'
    return 'AAA' if ratio >= 7.0 else 'AA' if ratio >= 4.5 else 'fail'


# --------------------------------------------------------------------------
# Source documents
# --------------------------------------------------------------------------

def load_source() -> dict:
    """Load the three source-of-truth documents."""
    return {
        'tokens': read_json(TOKENS_FILE),
        'components': read_json(COMPONENTS_FILE),
        'screens': read_json(SCREENS_FILE),
    }


def source_mtime() -> float:
    return max(
        os.path.getmtime(p)
        for p in (TOKENS_FILE, COMPONENTS_FILE, SCREENS_FILE)
        if os.path.exists(p)
    )


# --------------------------------------------------------------------------
# Messages
# --------------------------------------------------------------------------

#: kind -> (audience, one-line description)
MESSAGE_KINDS = {
    # agent -> workspace (land in inbox/, applied by `mailbox.py apply`)
    'tokens.patch': ('workspace', 'Set or remove palette / per-theme color tokens'),
    'components.upsert': ('workspace', 'Add, replace or remove component specs'),
    'screens.upsert': ('workspace', 'Add, replace or remove screen specs'),
    'snapshot': ('workspace', 'Attach screenshot paths to screens, per theme'),
    'resync': ('workspace', 'Re-extract tokens from lib/main.dart, then rebuild'),
    'app.build': ('workspace', 'Point the workspace at a fresh Flutter web build of the app'),
    'note': ('workspace', 'Plain message shown in the designer feed'),
    # designer -> agent (land in outbox/, read by `mailbox.py read`)
    'design.request': ('agent', 'Freeform change request from the designer'),
    'token.proposal': ('agent', 'Proposed token values, same shape as tokens.patch'),
    'component.feedback': ('agent', 'Feedback pinned to one component'),
    'approval': ('agent', 'Designer sign-off on a component, screen or theme'),
    'app.rebuild': ('agent', 'Ask for the web app to be rebuilt from current code'),
}

WORKSPACE_KINDS = tuple(k for k, (aud, _) in MESSAGE_KINDS.items() if aud == 'workspace')
AGENT_KINDS = tuple(k for k, (aud, _) in MESSAGE_KINDS.items() if aud == 'agent')


def make_message(kind: str, *, subject: str, body: str = '', payload=None,
                 sender: str | None = None, refs=None, attachments=None) -> dict:
    if kind not in MESSAGE_KINDS:
        raise ValueError(f'unknown message kind {kind!r}; '
                         f'expected one of {", ".join(sorted(MESSAGE_KINDS))}')
    audience = MESSAGE_KINDS[kind][0]
    return {
        'id': message_id(),
        'created': utc_now(),
        'from': sender or ('agent' if audience == 'workspace' else 'designer'),
        'to': audience,
        'kind': kind,
        'subject': subject,
        'body': body or '',
        'payload': payload if payload is not None else {},
        'refs': list(refs or []),
        'attachments': list(attachments or []),
    }


def message_filename(message: dict) -> str:
    safe_kind = re.sub(r'[^a-z0-9.]+', '-', message['kind'].lower())
    return f"{message['id']}.{safe_kind}.json"


def deliver(message: dict) -> str:
    """Write a message into the mailbox folder its audience reads."""
    ensure_mailbox()
    folder = 'inbox' if message['to'] == 'workspace' else 'outbox'
    path = mailbox_path(folder, message_filename(message))
    write_json(path, message)
    log_event('deliver', message_id=message['id'], kind=message['kind'],
              to=message['to'], path=rel(path))
    return path


def list_messages(folder: str) -> list:
    """Messages in one mailbox folder, oldest first (ids sort chronologically)."""
    directory = mailbox_path(folder)
    if not os.path.isdir(directory):
        return []
    out = []
    for name in sorted(os.listdir(directory)):
        if not name.endswith('.json'):
            continue
        path = os.path.join(directory, name)
        try:
            message = read_json(path)
        except (json.JSONDecodeError, OSError) as exc:
            out.append({
                'id': name, 'kind': 'invalid', 'subject': f'Unreadable message: {exc}',
                'from': 'unknown', 'to': 'workspace', 'created': '', 'body': '',
                'payload': {}, 'refs': [], 'attachments': [], '_file': name,
                '_folder': folder,
            })
            continue
        message['_file'] = name
        message['_folder'] = folder
        out.append(message)
    return out


def mailbox_mtime() -> float:
    """Newest mtime across the mailbox folders, or 0 when there is no mailbox."""
    newest = 0.0
    for folder in MAILBOX_DIRS:
        directory = mailbox_path(folder)
        if not os.path.isdir(directory):
            continue
        newest = max(newest, os.path.getmtime(directory))
        for name in os.listdir(directory):
            path = os.path.join(directory, name)
            try:
                newest = max(newest, os.path.getmtime(path))
            except OSError:
                pass
    return newest


# --------------------------------------------------------------------------
# Mailbox state + log
# --------------------------------------------------------------------------

def load_state() -> dict:
    return read_json(MAILBOX_STATE, default={'lastApplied': None, 'claimed': {}})


def save_state(state: dict) -> None:
    ensure_mailbox()
    write_json(MAILBOX_STATE, state)


def log_event(event: str, **fields) -> None:
    ensure_mailbox()
    record = {'ts': utc_now(), 'event': event}
    record.update(fields)
    with open(MAILBOX_LOG, 'a', encoding='utf-8') as fh:
        fh.write(json.dumps(record, ensure_ascii=False) + '\n')


def tail_log(limit: int = 50) -> list:
    if not os.path.exists(MAILBOX_LOG):
        return []
    with open(MAILBOX_LOG, 'r', encoding='utf-8') as fh:
        lines = fh.readlines()[-limit:]
    out = []
    for line in lines:
        try:
            out.append(json.loads(line))
        except json.JSONDecodeError:
            continue
    return out


# --------------------------------------------------------------------------
# Misc
# --------------------------------------------------------------------------

def stopwatch():
    start = time.monotonic()
    return lambda: round((time.monotonic() - start) * 1000)
