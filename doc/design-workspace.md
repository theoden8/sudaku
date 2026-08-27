# Design Workspace

A local, dependency-free workspace for design work on Sudaku, plus a gitignored
mailbox that lets a coding agent and a designer update each other's side of the
work without editing each other's files.

Quickstart and command reference: [`design/README.md`](../design/README.md).
This document covers the architecture, the data model and the message protocol.

## Why it is shaped this way

- **The Dart code is the source of truth for colour.** `lib/main.dart` holds
  `AppColors` and the four `SudokuTheme` factories. The workspace *derives*
  `design/source/tokens.json` from that file, so a design system that disagrees
  with the app is impossible; CI enforces it.
- **The designer does not need a Flutter toolchain.** The frontend is plain
  HTML/CSS/JS served by `python3`. It opens from `file://` too.
- **The channel between the two sides is local and disposable.** The mailbox is
  gitignored: it carries work in flight, never project history. What survives is
  in `design/source/` (committed) and in the app code itself.

## Pieces

```
lib/main.dart ──extract_tokens.py──▶ design/source/tokens.json ─┐
                                     design/source/overrides.json│
                                     design/source/components.json─── build.py ──▶ design/web/data/
                                     design/source/screens.json  ─┘                     │
                                                                                        ▼
   coding agent ──mailbox.py send──▶ design/mailbox/inbox/ ──apply──▶ source/     design/web (browser)
   coding agent ◀──mailbox.py read── design/mailbox/outbox/ ◀──POST /api/messages──┘
```

### `design/source/` — committed

| File | Written by | Contents |
|------|-----------|----------|
| `tokens.json` | `extract_tokens.py` only | Palette constants and all four themes, resolved to CSS hex, with the Dart expression, comment and line number each value came from. |
| `overrides.json` | `tokens.patch` messages | Proposed colours that are *not* in `lib/main.dart` yet. Rendered as "pending" and cleared automatically by `resync`. |
| `components.json` | hand-authored, `components.upsert` messages | The component library and the contrast pairs the audit checks. |
| `screens.json` | hand-authored, `screens.upsert`/`snapshot` messages | Screen inventory, breakpoints, the demo puzzle used by previews, and screenshot paths. |

### `design/web/` — the frontend

Plain DOM, five views (Tokens, Components, Screens, Mailbox, Handbook), no
build step and no dependencies. `js/previews.js` renders app surfaces from
`--t-*` CSS custom properties injected per theme, so every preview reflects the
current token values — including values the designer is only trying out.

`design/web/data/` (gitignored) holds the built bundle in two forms:
`workspace.json` for the server and `workspace.js` for `file://`, where a
browser will not `fetch()` a local JSON file. `build.py --standalone` adds a
third: `workspace-standalone.html`, the whole workspace — styles, scripts and
bundle — inlined into one shareable file. It sets `window.__SUDAKU_SNAPSHOT__`,
which puts the frontend in read-only mode: no polling, no live reload, and the
compose form is replaced by the commands that do the sending.

### `design/tools/`

| Tool | Job |
|------|-----|
| `workspace_lib.py` | Paths, colour maths (compositing, WCAG contrast), message envelopes, mailbox IO. |
| `extract_tokens.py` | Parses `AppColors`, the four theme factories and the `MaterialApp` `ThemeData` blocks. Understands `Color(0xAARRGGBB)`, `Colors.blue[100]`, `Colors.black54`, `AppColors.x`, `.withOpacity()` and the values the `SudokuTheme` constructor derives. `--check` fails if `tokens.json` is stale. |
| `build.py` | Resolves tokens per theme (applying overrides), runs the contrast audit, cross-references token → component/screen usage, validates every reference, writes the bundle. `--check` validates without writing. |
| `mailbox.py` | The message CLI, and the engine that applies inbox messages to `design/source/`. |
| `serve.py` | Localhost server: static files from the repo root (so `screenshots/` resolve), a small JSON API, server-sent events for live reload, and a watcher that auto-applies inbox messages. |
| `export_cards.py` | Exports the library as standalone Claude Design cards: each one inlines the stylesheet, the slice of the bundle it needs and the real renderers, with a first-line `@dsCard` group marker. Writes `cards.json` alongside, carrying the name, group, subtitle and viewport for `register_assets`. |
| `selftest.py` | Runs the entire loop against a throwaway copy of the workspace. |

## Message protocol

One JSON file per message, in `design/mailbox/<folder>/<id>.<kind>.json`:

```json
{
  "id": "20260825T221115Z-4cbf46",
  "created": "2026-08-25T22:11:15Z",
  "from": "agent",
  "to": "workspace",
  "kind": "tokens.patch",
  "subject": "Lift disabled numpad contrast on dark paper",
  "body": "Designer flagged 1.58:1 on dark-paper disabled keys.",
  "payload": { "themes": { "dark-paper": { "numpadDisabledFg": "#6E6E7A" } } },
  "refs": [], "attachments": []
}
```

Ids sort chronologically, which is also the order messages are applied in.

### Folders

| Folder | Direction | Drained by |
|--------|-----------|-----------|
| `inbox/` | agent → workspace | `mailbox.py apply` (or `serve.py` automatically) |
| `outbox/` | designer → agent | `mailbox.py read`, then `mailbox.py ack <id>` |
| `processed/` | — | archive of applied/acked messages, with their result |
| `failed/` | — | inbox messages that could not be applied, with the error |
| `attachments/` | — | files copied in by `--attach` |
| `log.jsonl`, `state.json` | — | audit trail and cursor state |

### Kinds addressed to the workspace

| Kind | Payload | Effect |
|------|---------|--------|
| `tokens.patch` | `{"palette": {name: hex\|null}, "themes": {themeId: {role: hex\|null}}, "reason": "…"}` | Writes `overrides.json`. `null` clears an override. Rejects unknown tokens, unknown themes and malformed colours. |
| `components.upsert` | `{"components": [...], "remove": [ids], "contrastPairs": [...], "removeContrastPairs": [ids]}` | Upserts by `id`. |
| `screens.upsert` | `{"screens": [...], "remove": [ids], "breakpoints": [...], "sample": {...}}` | Upserts by `id`. |
| `snapshot` | `{"screens": {screenId: {themeId: "screenshots/…png"}}}` | Attaches screenshot-tour output. Paths must be repo-relative. |
| `resync` | `{"source": "lib/main.dart"}` | Re-extracts tokens, reports every colour that moved, and clears overrides the code now satisfies. |
| `app.build` | `{"path": "build/web", "commit": "…", "flutter": "3.38.6"}` | Points the workspace at a Flutter web build. Refuses absolute paths, paths that escape the repo, and directories without an `index.html`. |
| `note` | — | Appears in the designer's feed; changes nothing. |

### Kinds addressed to the agent

`design.request`, `token.proposal`, `component.feedback`, `approval`,
`app.rebuild`. The
workspace only ever sends these — the browser cannot write to `design/source/`
except through the one explicit path below.

### The pending-override loop

This is the part worth understanding, because it keeps the design system and
the app honest with each other:

1. A designer tries a colour in the Tokens view. It is a browser-local preview.
2. They send it as a `token.proposal`. With "pin" checked, the server also
   delivers a matching `tokens.patch` to the inbox and applies it, so the value
   shows in the workspace as **pending** — visibly ahead of the code.
3. The agent implements it in `lib/main.dart` and sends `resync`.
4. `resync` re-extracts the tokens; every override whose value now matches the
   code is dropped. The badge disappears on its own — nobody has to remember to
   clean up, and `tokens.json` never drifts from Dart.

A pending override that never lands stays visible, which is the point: it is a
design decision waiting on code.

## The live app

The component previews are HTML approximations - close enough to judge colour
and hierarchy, but not the app. The app itself reaches the designer as a Flutter
web build:

1. The agent runs `fvm flutter build web --release --base-href /app/`.
2. It sends an `app.build` message naming the path (and ideally the commit).
3. `serve.py` mounts that directory at `/app/`; the workspace header grows an
   **Open the app** link, and the Handbook says which commit is running.
4. A designer who wants it refreshed sends `app.rebuild` - the workspace cannot
   run Flutter itself, so this is a request to the agent like any other.

The pointer lives in the mailbox state, not in `design/source/`: a build is
local, gitignored output, and `build.py` re-checks on every build whether the
directory is still there rather than trusting the record.

Web has no `dart:ffi`, so `lib/sudoku_native.dart` is a conditional export -
the FFI binding where `dart:io` exists, a stub on web (see `doc/solver.md`).
The stub returns what a failed native call already returned, so the app falls
back to the bundled puzzle files and reports difficulty as unknown. CI builds
the web app on every PR, which is what keeps that split honest.

## Publishing to a Claude Design project

The workspace is the working surface; a design-system project on claude.ai is
where the library gets browsed alongside other projects. `export_cards.py`
bridges the two without a second source of truth - the cards are generated from
the same bundle and rendered by the same code, so re-running the export after a
`resync` is all it takes to republish. Nothing in the workspace depends on the
export; it is a one-way publish.

## Adding to the workspace

- **A new component preview**: add the spec to `design/source/components.json`
  (or send `components.upsert`), then add a renderer with the same `preview` id
  to `RENDERERS` in `design/web/js/previews.js` and to `KNOWN_PREVIEWS` in
  `design/tools/build.py`. Without a renderer the card falls back to swatches.
- **A new contrast pair**: add it to `contrastPairs` in `components.json`; the
  audit and the inspector pick it up automatically.
- **A new theme role**: add it to `SudokuTheme` in `lib/main.dart` and re-run
  `extract_tokens.py`. The workspace follows; nothing here needs editing.
- **A new message kind**: add it to `MESSAGE_KINDS` in `workspace_lib.py` and,
  for workspace-bound kinds, a handler in `HANDLERS` in `mailbox.py`.

## Tests

`design/tools/selftest.py` runs ten end-to-end checks — extraction freshness,
build validity, patch → pending → resync reconciliation, upserts, snapshots,
invalid-message handling, the designer round-trip, and the `file://` bundle —
against a temporary copy of the workspace, so it never touches real state.

CI runs it alongside `extract_tokens.py --check` and `build.py --check` in the
`build-web` job of `.github/workflows/build.yml`.

## Security note

`serve.py` binds `127.0.0.1` and serves the repository read-only over HTTP; the
only writes it accepts are messages addressed to the agent (plus the explicit
"pin" path above). It is a workshop tool for one machine, not a deployment.
