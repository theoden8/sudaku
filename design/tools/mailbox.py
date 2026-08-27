#!/usr/bin/env python3
"""Mailbox between the design workspace and a coding agent.

The mailbox lives in design/mailbox/ and is gitignored: it is a local channel,
not project history. Messages are single JSON files.

    inbox/   agent -> workspace   applied by `apply`, then archived
    outbox/  designer -> agent    read by `read`, archived by `ack`

Typical agent session:

    python3 design/tools/mailbox.py read --claim        # what does the designer want?
    ... change lib/main.dart, lib/SudokuScreen.dart ...
    python3 design/tools/mailbox.py send --kind resync \\
        --subject "Darker disabled numpad keys" --body "Bumped both themes."
    python3 design/tools/mailbox.py apply               # updates + rebuilds the workspace
    python3 design/tools/mailbox.py ack <outbox-id>     # close the designer's request

`design/tools/serve.py` runs `apply` for you whenever a message lands, so a
running workspace picks agent messages up on its own.
"""

from __future__ import annotations

import argparse
import json
import os
import shutil
import sys

sys.path.insert(0, os.path.dirname(os.path.abspath(__file__)))

import build as build_tool  # noqa: E402
import extract_tokens  # noqa: E402
import workspace_lib as w  # noqa: E402

OVERRIDES_FILE = os.path.join(w.SOURCE_DIR, 'overrides.json')


class ApplyError(RuntimeError):
    """A message could not be applied; it lands in failed/ with this text."""


# --------------------------------------------------------------------------
# Handlers: inbox message -> mutation of design/source/*
# --------------------------------------------------------------------------

def _check_color(value, where: str):
    if value is None:
        return None
    if not w.is_color(value):
        raise ApplyError(f'{where}: {value!r} is not a #RRGGBB or #RRGGBBAA colour')
    return value.upper()


def apply_tokens_patch(message: dict) -> list:
    """Record proposed colours in overrides.json (not in the Dart source)."""
    payload = message.get('payload') or {}
    tokens = w.read_json(w.TOKENS_FILE)
    overrides = w.read_json(OVERRIDES_FILE, default={'version': 1, 'palette': {},
                                                     'themes': {}})
    reason = payload.get('reason', message.get('subject', ''))
    changes = []

    for name, value in (payload.get('palette') or {}).items():
        if name not in tokens['palette']['tokens']:
            raise ApplyError(f'unknown palette token {name!r}')
        if value is None:
            if overrides['palette'].pop(name, None) is not None:
                changes.append(f'palette.{name}: override cleared')
            continue
        colour = _check_color(value, f'palette.{name}')
        overrides['palette'][name] = {
            'value': colour, 'from': message['id'], 'created': message['created'],
            'reason': reason,
        }
        changes.append(f"palette.{name}: "
                       f"{tokens['palette']['tokens'][name]['value']} -> {colour}")

    for theme_id, roles in (payload.get('themes') or {}).items():
        if theme_id not in tokens['themes']:
            raise ApplyError(f'unknown theme {theme_id!r}; '
                             f'expected one of {", ".join(w.THEME_IDS)}')
        theme_overrides = overrides['themes'].setdefault(theme_id, {})
        for role, value in (roles or {}).items():
            known = (role in tokens['themes'][theme_id]['colors']
                     or role in tokens['themes'][theme_id]['surfaces']
                     or role in tokens['themeKeyOrder'])
            if not known:
                raise ApplyError(f'unknown role {role!r} for theme {theme_id!r}')
            if value is None:
                if theme_overrides.pop(role, None) is not None:
                    changes.append(f'{theme_id}.{role}: override cleared')
                continue
            colour = _check_color(value, f'{theme_id}.{role}')
            current = (tokens['themes'][theme_id]['colors'].get(role, {}).get('value')
                       or tokens['themes'][theme_id]['surfaces'].get(role))
            theme_overrides[role] = {
                'value': colour, 'from': message['id'],
                'created': message['created'], 'reason': reason,
            }
            changes.append(f'{theme_id}.{role}: {current} -> {colour}')
        if not theme_overrides:
            overrides['themes'].pop(theme_id, None)

    if not changes:
        raise ApplyError('payload changed nothing; expected "palette" and/or "themes"')
    w.write_json(OVERRIDES_FILE, overrides)
    return changes


def _upsert(collection: list, entries: list, label: str) -> list:
    changes = []
    index = {item.get('id'): position for position, item in enumerate(collection)}
    for entry in entries:
        entry_id = entry.get('id')
        if not entry_id:
            raise ApplyError(f'{label} entry without an "id"')
        if entry_id in index:
            collection[index[entry_id]] = entry
            changes.append(f'{label} {entry_id}: replaced')
        else:
            collection.append(entry)
            index[entry_id] = len(collection) - 1
            changes.append(f'{label} {entry_id}: added')
    return changes


def _remove(collection: list, ids: list, label: str) -> list:
    changes = []
    for entry_id in ids:
        before = len(collection)
        collection[:] = [item for item in collection if item.get('id') != entry_id]
        if len(collection) == before:
            raise ApplyError(f'{label} {entry_id!r} not found')
        changes.append(f'{label} {entry_id}: removed')
    return changes


def apply_components_upsert(message: dict) -> list:
    payload = message.get('payload') or {}
    document = w.read_json(w.COMPONENTS_FILE)
    changes = _upsert(document['components'], payload.get('components', []), 'component')
    changes += _remove(document['components'], payload.get('remove', []), 'component')
    if 'contrastPairs' in payload:
        document.setdefault('contrastPairs', [])
        changes += _upsert(document['contrastPairs'], payload['contrastPairs'],
                           'contrast pair')
    if 'removeContrastPairs' in payload:
        changes += _remove(document['contrastPairs'], payload['removeContrastPairs'],
                           'contrast pair')
    if not changes:
        raise ApplyError('payload changed nothing; expected "components", "remove", '
                         '"contrastPairs" or "removeContrastPairs"')
    w.write_json(w.COMPONENTS_FILE, document)
    return changes


def apply_screens_upsert(message: dict) -> list:
    payload = message.get('payload') or {}
    document = w.read_json(w.SCREENS_FILE)
    changes = _upsert(document['screens'], payload.get('screens', []), 'screen')
    changes += _remove(document['screens'], payload.get('remove', []), 'screen')
    if 'breakpoints' in payload:
        changes += _upsert(document.setdefault('breakpoints', []),
                           payload['breakpoints'], 'breakpoint')
    if 'sample' in payload:
        document['sample'] = payload['sample']
        changes.append('sample: replaced')
    if not changes:
        raise ApplyError('payload changed nothing; expected "screens", "remove", '
                         '"breakpoints" or "sample"')
    w.write_json(w.SCREENS_FILE, document)
    return changes


def apply_snapshot(message: dict) -> list:
    """Attach screenshot-tour output to screens, per theme."""
    payload = message.get('payload') or {}
    entries = payload.get('screens') or {}
    if not entries:
        raise ApplyError('payload needs "screens": {screenId: {themeId: path}}')
    document = w.read_json(w.SCREENS_FILE)
    by_id = {screen['id']: screen for screen in document['screens']}
    changes = []
    for screen_id, shots in entries.items():
        if screen_id not in by_id:
            raise ApplyError(f'unknown screen {screen_id!r}')
        slots = by_id[screen_id].setdefault('screenshots', {})
        for theme_id, path in shots.items():
            if theme_id not in w.THEME_IDS:
                raise ApplyError(f'unknown theme {theme_id!r}')
            if path is None:
                if slots.pop(theme_id, None) is not None:
                    changes.append(f'{screen_id}/{theme_id}: screenshot cleared')
                continue
            if os.path.isabs(path) or path.startswith('..'):
                raise ApplyError(f'screenshot path must be repo-relative: {path}')
            slots[theme_id] = path
            exists = os.path.exists(os.path.join(w.REPO_ROOT, path))
            changes.append(f'{screen_id}/{theme_id}: {path}'
                           f'{"" if exists else " (not on disk yet)"}')
    if not changes:
        raise ApplyError('payload changed nothing')
    w.write_json(w.SCREENS_FILE, document)
    return changes


def apply_resync(message: dict) -> list:
    """Re-extract tokens from the Dart source and retire satisfied overrides."""
    payload = message.get('payload') or {}
    source_path = os.path.join(w.REPO_ROOT, payload.get('source', 'lib/main.dart'))
    if not os.path.exists(source_path):
        raise ApplyError(f'source not found: {w.rel(source_path)}')
    try:
        tokens = extract_tokens.extract(source_path)
    except extract_tokens.ExtractError as exc:
        raise ApplyError(f'token extraction failed: {exc}') from exc

    previous = w.read_json(w.TOKENS_FILE, default=None)
    w.write_text(w.TOKENS_FILE, json.dumps(tokens, indent=2, ensure_ascii=False) + '\n')

    changes = []
    if previous:
        for theme_id, theme in tokens['themes'].items():
            for role, entry in theme['colors'].items():
                before = (previous['themes'].get(theme_id, {})
                          .get('colors', {}).get(role, {}).get('value'))
                if before != entry['value']:
                    changes.append(f'{theme_id}.{role}: {before} -> {entry["value"]}')
        for name, entry in tokens['palette']['tokens'].items():
            before = previous['palette']['tokens'].get(name, {}).get('value')
            if before != entry['value']:
                changes.append(f'palette.{name}: {before} -> {entry["value"]}')

    # Any override the Dart source now satisfies is no longer pending.
    overrides = w.read_json(OVERRIDES_FILE, default={'version': 1, 'palette': {},
                                                     'themes': {}})
    reconciled = []
    for name in list(overrides.get('palette', {})):
        proposed = overrides['palette'][name].get('value')
        if tokens['palette']['tokens'].get(name, {}).get('value') == proposed:
            overrides['palette'].pop(name)
            reconciled.append(f'palette.{name}')
    for theme_id in list(overrides.get('themes', {})):
        roles = overrides['themes'][theme_id]
        theme = tokens['themes'].get(theme_id, {})
        for role in list(roles):
            landed = (theme.get('colors', {}).get(role, {}).get('value')
                      or theme.get('surfaces', {}).get(role))
            if landed == roles[role].get('value'):
                roles.pop(role)
                reconciled.append(f'{theme_id}.{role}')
        if not roles:
            overrides['themes'].pop(theme_id)
    w.write_json(OVERRIDES_FILE, overrides)

    if reconciled:
        changes.append('landed in code, override cleared: ' + ', '.join(reconciled))
    if not changes:
        changes.append(f'tokens re-extracted from {w.rel(source_path)}; no colour moved')
    return changes


def apply_app_build(message: dict) -> list:
    """Record where a Flutter web build lives, so the workspace can serve it.

    The build itself is gitignored output; only the pointer is kept, in the
    mailbox state. serve.py mounts it at /app/ and the workspace links to it.
    """
    payload = message.get('payload') or {}
    path = payload.get('path', 'build/web')
    if os.path.isabs(path) or path.startswith('..'):
        raise ApplyError(f'app build path must be repo-relative: {path}')
    target = os.path.join(w.REPO_ROOT, path)
    if not os.path.isdir(target):
        raise ApplyError(f'no build at {path}; run: '
                         'fvm flutter build web --base-href /app/')
    if not os.path.exists(os.path.join(target, 'index.html')):
        raise ApplyError(f'{path} has no index.html; it is not a web build')

    state = w.load_state()
    state['appBuild'] = {
        'path': path,
        'commit': payload.get('commit', ''),
        'flutter': payload.get('flutter', ''),
        'builtAt': payload.get('builtAt') or message['created'],
        'from': message['id'],
    }
    w.save_state(state)
    return [f'app build: {path}'
            + (f" @ {state['appBuild']['commit'][:8]}" if state['appBuild']['commit'] else '')
            + ' (served at /app/ while serve.py runs)']


def apply_note(message: dict) -> list:
    return ['note recorded; nothing to apply']


HANDLERS = {
    'tokens.patch': apply_tokens_patch,
    'components.upsert': apply_components_upsert,
    'screens.upsert': apply_screens_upsert,
    'snapshot': apply_snapshot,
    'resync': apply_resync,
    'app.build': apply_app_build,
    'note': apply_note,
}


# --------------------------------------------------------------------------
# apply
# --------------------------------------------------------------------------

def apply_inbox(limit: int | None = None, dry_run: bool = False,
                rebuild: bool = True) -> dict:
    """Apply pending inbox messages in arrival order, then rebuild the bundle."""
    w.ensure_mailbox()
    messages = w.list_messages('inbox')
    if limit:
        messages = messages[:limit]

    applied, failed = [], []
    for message in messages:
        kind = message.get('kind')
        handler = HANDLERS.get(kind)
        name = message.get('_file')
        try:
            if handler is None:
                raise ApplyError(
                    f'{kind!r} is not a workspace message kind; '
                    f'expected one of {", ".join(sorted(HANDLERS))}')
            if dry_run:
                applied.append({'id': message['id'], 'kind': kind,
                                'subject': message.get('subject', ''),
                                'changes': ['(dry run - not applied)']})
                continue
            changes = handler(message)
        except ApplyError as exc:
            failed.append({'id': message.get('id', name), 'kind': kind,
                           'subject': message.get('subject', ''), 'error': str(exc)})
            if not dry_run:
                message['result'] = {'status': 'failed', 'error': str(exc),
                                     'at': w.utc_now()}
                w.write_json(w.mailbox_path('failed', name), message)
                os.remove(w.mailbox_path('inbox', name))
                w.log_event('apply.failed', message_id=message.get('id'), kind=kind,
                            error=str(exc))
            continue

        message['result'] = {'status': 'applied', 'changes': changes, 'at': w.utc_now()}
        w.write_json(w.mailbox_path('processed', name), message)
        os.remove(w.mailbox_path('inbox', name))
        w.log_event('apply.ok', message_id=message['id'], kind=kind,
                    changes=len(changes))
        applied.append({'id': message['id'], 'kind': kind,
                        'subject': message.get('subject', ''), 'changes': changes})
        state = w.load_state()
        state['lastApplied'] = message['id']
        w.save_state(state)

    result = {'applied': applied, 'failed': failed, 'rebuilt': False, 'issues': []}
    if rebuild and not dry_run:
        bundle, issues = build_tool.build()
        build_tool.write_bundle(bundle)
        result['rebuilt'] = True
        result['issues'] = issues
    return result


# --------------------------------------------------------------------------
# CLI
# --------------------------------------------------------------------------

def cmd_init(args) -> int:
    path = w.ensure_mailbox()
    print(f'mailbox: ready at {w.rel(path)}')
    for folder in w.MAILBOX_DIRS:
        print(f'  {folder}/')
    return 0


def cmd_send(args) -> int:
    body = args.body or ''
    if args.body_file:
        body = w.read_text(args.body_file)
    payload = {}
    if args.payload:
        payload = json.loads(args.payload)
    elif args.payload_file:
        payload = json.loads(w.read_text(args.payload_file))

    attachments = []
    for path in args.attach or []:
        if not os.path.exists(path):
            print(f'mailbox: attachment not found: {path}', file=sys.stderr)
            return 2
        w.ensure_mailbox()
        target = w.mailbox_path('attachments', os.path.basename(path))
        shutil.copyfile(path, target)
        attachments.append(w.rel(target))

    message = w.make_message(args.kind, subject=args.subject, body=body,
                             payload=payload, sender=args.sender, refs=args.ref,
                             attachments=attachments)
    path = w.deliver(message)
    print(f"mailbox: {message['kind']} -> {w.rel(path)}")
    print(f"  id      {message['id']}")
    print(f"  to      {message['to']}")
    if message['to'] == 'workspace':
        print('  next    python3 design/tools/mailbox.py apply')
    return 0


def _print_message(message: dict, verbose: bool = False) -> None:
    marker = {'applied': 'ok', 'failed': '!!'}.get(
        (message.get('result') or {}).get('status'), '--')
    print(f"  [{marker}] {message['id']}  {message.get('kind', '?'):<18} "
          f"{message.get('subject', '')}")
    if verbose:
        print(f"        from {message.get('from')} -> {message.get('to')}  "
              f"{message.get('created')}")
        for line in (message.get('body') or '').strip().split('\n'):
            if line:
                print(f'        | {line}')
        if message.get('payload'):
            rendered = json.dumps(message['payload'], indent=2)
            for line in rendered.split('\n'):
                print(f'        > {line}')
        result = message.get('result') or {}
        for change in result.get('changes', []):
            print(f'        + {change}')
        if result.get('error'):
            print(f"        ! {result['error']}")


def cmd_list(args) -> int:
    w.ensure_mailbox()
    folders = w.MAILBOX_DIRS[:4] if args.folder == 'all' else (args.folder,)
    collected = {folder: w.list_messages(folder) for folder in folders}
    if args.json:
        print(json.dumps(collected, indent=2, ensure_ascii=False))
        return 0
    for folder in folders:
        messages = collected[folder]
        print(f'{folder}/ ({len(messages)})')
        for message in messages:
            _print_message(message, verbose=args.verbose)
        if not messages:
            print('  (empty)')
    return 0


def cmd_show(args) -> int:
    for folder in w.MAILBOX_DIRS[:4]:
        for message in w.list_messages(folder):
            if message['id'] == args.id or message['_file'] == args.id:
                print(json.dumps(message, indent=2, ensure_ascii=False))
                return 0
    print(f'mailbox: no message {args.id!r}', file=sys.stderr)
    return 1


def cmd_apply(args) -> int:
    result = apply_inbox(limit=args.limit, dry_run=args.dry_run)
    if not result['applied'] and not result['failed']:
        print('mailbox: inbox empty, nothing to apply')
        return 0
    for entry in result['applied']:
        print(f"applied {entry['id']} ({entry['kind']}): {entry['subject']}")
        for change in entry['changes']:
            print(f'  + {change}')
    for entry in result['failed']:
        print(f"FAILED  {entry['id']} ({entry['kind']}): {entry['error']}",
              file=sys.stderr)
    if result['rebuilt']:
        print(f'rebuilt {w.rel(w.BUNDLE_JSON)}')
    for issue in result['issues']:
        print(f"  {issue['severity']:<7} {issue['where']}: {issue['message']}")
    return 1 if result['failed'] else 0


def cmd_read(args) -> int:
    """Agent side: read what the designer sent."""
    w.ensure_mailbox()
    state = w.load_state()
    messages = w.list_messages('outbox')
    if args.unclaimed:
        messages = [m for m in messages if m['id'] not in state.get('claimed', {})]
    if args.json:
        print(json.dumps(messages, indent=2, ensure_ascii=False))
    else:
        if not messages:
            print('mailbox: no designer messages waiting')
        for message in messages:
            claimed = state.get('claimed', {}).get(message['id'])
            print(f"{message['id']}  {message['kind']}"
                  f"{'  [claimed ' + claimed + ']' if claimed else ''}")
            print(f"  subject  {message.get('subject', '')}")
            if message.get('body'):
                for line in message['body'].strip().split('\n'):
                    print(f'  | {line}')
            if message.get('payload'):
                for line in json.dumps(message['payload'], indent=2).split('\n'):
                    print(f'  > {line}')
            print(f"  ack      python3 design/tools/mailbox.py ack {message['id']}")
    if args.claim:
        claimed = state.setdefault('claimed', {})
        for message in messages:
            claimed[message['id']] = w.utc_now()
        w.save_state(state)
        w.log_event('claim', count=len(messages))
    return 0


def cmd_ack(args) -> int:
    w.ensure_mailbox()
    for message in w.list_messages('outbox'):
        if message['id'] not in (args.id, args.id.rstrip('/')) \
                and message['_file'] != args.id:
            continue
        name = message.pop('_file')
        message.pop('_folder', None)
        message['result'] = {'status': 'handled', 'at': w.utc_now(),
                             'note': args.note or ''}
        w.write_json(w.mailbox_path('processed', name), message)
        os.remove(w.mailbox_path('outbox', name))
        state = w.load_state()
        state.get('claimed', {}).pop(message['id'], None)
        w.save_state(state)
        w.log_event('ack', message_id=message['id'], note=args.note or '')
        print(f"mailbox: acknowledged {message['id']}")
        return 0
    print(f'mailbox: no outbox message {args.id!r}', file=sys.stderr)
    return 1


def cmd_status(args) -> int:
    w.ensure_mailbox()
    counts = {folder: len(w.list_messages(folder)) for folder in w.MAILBOX_DIRS[:4]}
    state = w.load_state()
    print('mailbox: ' + w.rel(w.MAILBOX_DIR))
    print(f"  inbox     {counts['inbox']:>3}  (agent -> workspace, pending apply)")
    print(f"  outbox    {counts['outbox']:>3}  (designer -> agent, pending ack)")
    print(f"  processed {counts['processed']:>3}")
    print(f"  failed    {counts['failed']:>3}")
    print(f"  last applied: {state.get('lastApplied') or 'never'}")
    if os.path.exists(w.BUNDLE_JSON):
        print(f"  bundle:       built {w.read_json(w.BUNDLE_JSON).get('generatedAt')}")
    else:
        print('  bundle:       missing - run python3 design/tools/build.py')
    recent = w.tail_log(args.log)
    if recent:
        print('  recent:')
        for entry in recent:
            extra = {k: v for k, v in entry.items() if k not in ('ts', 'event')}
            print(f"    {entry['ts']}  {entry['event']:<14} {extra}")
    return 0


def cmd_purge(args) -> int:
    if not args.yes:
        print('mailbox: refusing to purge without --yes', file=sys.stderr)
        return 2
    removed = 0
    folders = ('processed', 'failed') if not args.all else w.MAILBOX_DIRS
    for folder in folders:
        directory = w.mailbox_path(folder)
        if not os.path.isdir(directory):
            continue
        for name in os.listdir(directory):
            os.remove(os.path.join(directory, name))
            removed += 1
    w.log_event('purge', folders=list(folders), removed=removed)
    print(f'mailbox: removed {removed} file(s) from {", ".join(folders)}')
    return 0


def build_parser() -> argparse.ArgumentParser:
    parser = argparse.ArgumentParser(
        description=__doc__.split('\n')[0],
        formatter_class=argparse.RawDescriptionHelpFormatter,
        epilog='message kinds:\n' + '\n'.join(
            f'  {kind:<20} -> {audience:<9} {description}'
            for kind, (audience, description) in w.MESSAGE_KINDS.items()))
    sub = parser.add_subparsers(dest='command', required=True)

    sub.add_parser('init', help='create the mailbox directory tree').set_defaults(
        func=cmd_init)

    send = sub.add_parser('send', help='write a message into the mailbox')
    send.add_argument('--kind', required=True, choices=sorted(w.MESSAGE_KINDS))
    send.add_argument('--subject', required=True)
    send.add_argument('--body', default='')
    send.add_argument('--body-file')
    send.add_argument('--payload', help='inline JSON payload')
    send.add_argument('--payload-file', help='path to a JSON payload')
    send.add_argument('--sender', help='override the sender label')
    send.add_argument('--ref', action='append', help='id of a message this answers')
    send.add_argument('--attach', action='append', help='file to copy into attachments/')
    send.set_defaults(func=cmd_send)

    listing = sub.add_parser('list', help='list messages')
    listing.add_argument('--folder', default='all',
                         choices=['all', 'inbox', 'outbox', 'processed', 'failed'])
    listing.add_argument('--verbose', '-v', action='store_true')
    listing.add_argument('--json', action='store_true')
    listing.set_defaults(func=cmd_list)

    show = sub.add_parser('show', help='print one message as JSON')
    show.add_argument('id')
    show.set_defaults(func=cmd_show)

    apply_cmd = sub.add_parser('apply', help='apply inbox messages and rebuild')
    apply_cmd.add_argument('--dry-run', action='store_true')
    apply_cmd.add_argument('--limit', type=int)
    apply_cmd.set_defaults(func=cmd_apply)

    read = sub.add_parser('read', help='read designer messages (agent side)')
    read.add_argument('--claim', action='store_true', help='mark them as claimed')
    read.add_argument('--unclaimed', action='store_true', help='hide claimed messages')
    read.add_argument('--json', action='store_true')
    read.set_defaults(func=cmd_read)

    ack = sub.add_parser('ack', help='archive a designer message once handled')
    ack.add_argument('id')
    ack.add_argument('--note', help='what was done about it')
    ack.set_defaults(func=cmd_ack)

    status = sub.add_parser('status', help='counts, last apply, recent activity')
    status.add_argument('--log', type=int, default=5, help='log lines to show')
    status.set_defaults(func=cmd_status)

    purge = sub.add_parser('purge', help='empty processed/ and failed/')
    purge.add_argument('--yes', action='store_true')
    purge.add_argument('--all', action='store_true', help='empty every folder')
    purge.set_defaults(func=cmd_purge)

    return parser


def main() -> int:
    args = build_parser().parse_args()
    return args.func(args)


if __name__ == '__main__':
    raise SystemExit(main())
