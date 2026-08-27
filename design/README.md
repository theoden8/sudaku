# Sudaku design workspace

A local web workspace for working on how Sudaku looks, and a gitignored mailbox
so a coding agent and a designer can hand work back and forth without either of
them editing the other's files.

Nothing here ships in the app. It needs `python3` and a browser — no npm, no
Flutter, no network.

## Start it

```bash
python3 design/tools/serve.py          # http://127.0.0.1:8765/
```

That builds the workspace, opens the mailbox, and keeps both in sync: any
message an agent drops into `design/mailbox/inbox/` is applied and the open tab
updates itself.

Need to hand it to someone who will not run Python at all?
`python3 design/tools/build.py --standalone` writes
`design/web/data/workspace-standalone.html`: the entire workspace inlined into
one file, browsable anywhere. Sending messages needs the real thing.

A link carries its state: `…/index.html?theme=dark-paper&view=components` opens
the workspace where you want someone else to look.

No server? `python3 design/tools/build.py` and then open
`design/web/index.html` straight from disk. Everything is readable that way;
sending a message hands you a JSON file to drop into the mailbox instead.

## What a designer gets

| View | What it is for |
|------|----------------|
| **Tokens** | Every colour the app uses, in all four themes, with a WCAG contrast audit, provenance back to `lib/main.dart`, and a colour picker that previews changes live before you propose them. |
| **Components** | Live previews of the grid, cells, numpad, constraint list and panel, menu buttons, dialogs, tutorial pages and trophy cards — drawn from the current token values, in one theme or all four side by side. |
| **Screens** | What each screen is for, how it reflows portrait/landscape, the states it has to survive, and screenshots once the screenshot tour has run. |
| **Mailbox** | What the agent changed, and the form for sending requests and colour proposals back. |
| **Handbook** | The file map, the message protocol, pending proposals and the current build report. |

## What a coding agent does

```bash
# 1. read what the designer asked for
python3 design/tools/mailbox.py read --claim

# 2. change the app (lib/main.dart, lib/SudokuScreen.dart, ...)

# 3. tell the workspace, and rebuild it
python3 design/tools/mailbox.py send --kind resync \
    --subject "Lifted disabled numpad contrast" \
    --body "Both paper themes; the pair now passes AA."
python3 design/tools/mailbox.py apply       # serve.py does this on its own

# 4. close the request
python3 design/tools/mailbox.py ack <message-id> --note "shipped in <commit>"
```

Other things an agent can send (`--kind`):

| Kind | Effect on the workspace |
|------|-------------------------|
| `tokens.patch` | Records proposed colours as *pending*, without touching the Dart code. |
| `components.upsert` | Adds, replaces or removes component specs. |
| `screens.upsert` | Same for screens, breakpoints and the demo puzzle. |
| `snapshot` | Attaches screenshot-tour output to a screen, per theme. |
| `resync` | Re-extracts tokens from `lib/main.dart` and retires proposals the code now satisfies. |
| `note` | Just says something in the designer's feed. |

Payloads are JSON, passed with `--payload` or `--payload-file`:

```bash
python3 design/tools/mailbox.py send --kind tokens.patch \
  --subject "Try a warmer paper background" \
  --payload '{"themes": {"light-paper": {"cellBackground": "#FBF7F0"}},
              "reason": "The current cream reads grey next to the ink."}'
```

## The live app

The previews approximate the Flutter widgets. For the real thing, build the app
for web and tell the workspace where it landed:

```bash
fvm flutter build web --release --base-href /app/
python3 design/tools/mailbox.py send --kind app.build \
    --subject "Rebuilt the web app" --payload '{"commit": "'$(git rev-parse HEAD)'"}'
python3 design/tools/mailbox.py apply      # serve.py does this on its own
```

`serve.py` then mounts it at `/app/` and an **Open the app** link appears in the
workspace header. A designer who wants it refreshed sends an `app.rebuild`
message; only the agent can actually run the build.

The web build has no native solver — `dart:ffi` does not exist there — so
puzzles come from the bundled files and difficulty reads as unknown. Everything
about layout, colour and interaction is the real app.

## Sending it to Claude Design

`python3 design/tools/export_cards.py` writes the library out as standalone
cards (`design/web/data/cards/`): one per component showing all four themes, one
per theme's semantic roles, the palette, and the cross-theme contrast audit.
Each card is a self-contained page that runs the workspace's own renderers, so a
card cannot drift from what the workspace shows. Upload them to a design-system
project with the DesignSync tool: `list_projects` / `create_project`, then
`finalize_plan`, `write_files`, `register_assets` (paths and card metadata are
in the generated `cards.json`).

## Layout

```
design/
  source/          committed source of truth
    tokens.json      generated from lib/main.dart - never hand-edit
    overrides.json   proposed colours not in the code yet ("pending")
    components.json  component library + contrast audit pairs
    screens.json     screen inventory, breakpoints, demo puzzle
  web/             the designer frontend (plain HTML/CSS/JS)
    data/            generated bundle - gitignored
  tools/
    extract_tokens.py  lib/main.dart -> tokens.json
    build.py           source/ -> web/data/
    mailbox.py         send / list / apply / read / ack
    serve.py           local server: static files, API, live reload, auto-apply
    selftest.py        end-to-end test of the whole loop
  mailbox/         gitignored agent <-> designer channel
```

Full protocol and data model: [`doc/design-workspace.md`](../doc/design-workspace.md).

## Checks

```bash
python3 design/tools/extract_tokens.py --check   # tokens match lib/main.dart
python3 design/tools/build.py --check            # every token reference resolves
python3 design/tools/selftest.py                 # the loop, end to end
```

CI runs all three (`build-web` job in `.github/workflows/build.yml`), so
a theme colour that moves in Dart without the workspace being re-extracted
fails the build.
