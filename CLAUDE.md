# CLAUDE.md

This file provides guidance to Claude Code (claude.ai/code) when working with code in this repository.

## Project Overview

Sudaku is a constraint-based Sudoku **assistant**, not a solver. Users remain in full control of solving strategy while the app automates mechanical bookkeeping through constraint propagation. The app supports 4×4, 9×9, and 16×16 puzzles.

## Build Commands

This project uses FVM (Flutter Version Manager). Always prefix flutter commands with `fvm`:

```bash
# Setup
fvm flutter pub get --enforce-lockfile

# Run tests
fvm flutter test                          # All tests
fvm flutter test test/sudoku_test.dart    # Single test file

# Lint
fvm flutter analyze

# Run app
fvm flutter run

# Build
fvm flutter build apk --release --flavor fdroid    # Android
fvm flutter build linux --release                   # Linux
fvm flutter build web --release --base-href /app/  # Web (design workspace serves it at /app/)
fvm flutter build macos --release                   # macOS

# FFI integration tests (Linux)
xvfb-run fvm flutter test integration_test/ffi_test.dart -d linux
```

Design workspace (Python 3 only, no Flutter needed):

```bash
python3 design/tools/serve.py                    # workspace at 127.0.0.1:8765
python3 design/tools/mailbox.py read --claim     # designer requests
python3 design/tools/mailbox.py send --kind resync --subject "..."
python3 design/tools/extract_tokens.py --check   # tokens vs lib/main.dart
python3 design/tools/build.py --check            # validate design source
python3 design/tools/selftest.py                 # end-to-end loop test
python3 design/tools/export_cards.py             # cards for a Claude Design project
python3 design/tools/mailbox.py send --kind app.build --subject "..."   # after a web build
```

## Documentation

**Read `doc/` first** for detailed architecture and feature documentation:
- `sudoku.md` - Core puzzle state and grid operations
- `sudoku-assist.md` - Constraint system (AllDiff, OneOf, Equal), domain filtering, rollback
- `interface.md` - UI screens, themes, responsive layout, tutorial flow
- `persistence.md` - Auto-save and SharedPreferences storage
- `gamification.md` - Trophy room, achievements, puzzle import
- `solver.md` - Native FFI library for puzzle generation and difficulty estimation
- `design-workspace.md` - Designer web workspace and the gitignored agent mailbox

## Code Structure

Core logic in `lib/`:
- **Sudoku.dart** - Puzzle state, change history, undo/redo
- **SudokuAssist.dart** - Constraint system with propagation
- **SudokuDomain.dart** - Domain representation using BitArray
- **sudoku_native.dart** - FFI wrapper for native C solver
- **DebugLog.dart** - In-app log buffer capturing debugPrint/framework/async errors (no console on release)
- **DebugLogScreen.dart** - On-device viewer for the log buffer (opened from the ⋮ menu)

Native C code in `native/` - Algorithm X (dancing links) for generation/difficulty.

Design workspace in `design/` - see `doc/design-workspace.md`:
- **source/** - committed design source (`tokens.json` is generated from `lib/main.dart`)
- **web/** - the designer-facing frontend (plain HTML/CSS/JS)
- **tools/** - extraction, build, mailbox and server scripts
- **mailbox/** - gitignored agent <-> designer channel

**Any change to theme colours in `lib/main.dart` must be followed by**
`python3 design/tools/extract_tokens.py` (or a `resync` mailbox message) - CI
fails when `design/source/tokens.json` is stale.

## Maintaining Documentation

When making changes to the codebase, update the relevant `doc/` files and this file to keep documentation in sync with the code.
