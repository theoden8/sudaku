#!/usr/bin/env python3
"""End-to-end test for the design workspace tooling.

Runs the whole agent <-> workspace loop against a throwaway copy of
design/source and a throwaway mailbox, so it never touches the real workspace:

    python3 design/tools/selftest.py

Exits non-zero on the first failure. CI runs this next to
`build.py --check` and `extract_tokens.py --check`.
"""

from __future__ import annotations

import json
import os
import shutil
import sys
import tempfile
import traceback

sys.path.insert(0, os.path.dirname(os.path.abspath(__file__)))

import build as build_tool  # noqa: E402
import extract_tokens  # noqa: E402
import mailbox as mailbox_tool  # noqa: E402
import workspace_lib as w  # noqa: E402

CHECKS = []
FAILURES = []


def check(name):
    def decorate(fn):
        CHECKS.append((name, fn))
        return fn
    return decorate


def expect(condition, message):
    if not condition:
        raise AssertionError(message)


def redirect_to(sandbox: str) -> None:
    """Point every tool at a sandbox copy of the workspace."""
    source = os.path.join(sandbox, 'source')
    data = os.path.join(sandbox, 'web', 'data')
    w.SOURCE_DIR = source
    w.TOKENS_FILE = os.path.join(source, 'tokens.json')
    w.COMPONENTS_FILE = os.path.join(source, 'components.json')
    w.SCREENS_FILE = os.path.join(source, 'screens.json')
    w.DATA_DIR = data
    w.BUNDLE_JSON = os.path.join(data, 'workspace.json')
    w.BUNDLE_JS = os.path.join(data, 'workspace.js')
    w.MAILBOX_DIR = os.path.join(sandbox, 'mailbox')
    w.MAILBOX_LOG = os.path.join(w.MAILBOX_DIR, 'log.jsonl')
    w.MAILBOX_STATE = os.path.join(w.MAILBOX_DIR, 'state.json')
    mailbox_tool.OVERRIDES_FILE = os.path.join(source, 'overrides.json')
    w.ensure_mailbox()


def send_and_apply(kind: str, subject: str, payload=None, body: str = '') -> dict:
    w.deliver(w.make_message(kind, subject=subject, payload=payload or {}, body=body))
    return mailbox_tool.apply_inbox()


# --------------------------------------------------------------------------
# Checks
# --------------------------------------------------------------------------

@check('tokens.json matches lib/main.dart')
def check_tokens_fresh(context):
    extracted = extract_tokens.extract(context['dart'])
    committed = w.read_json(w.TOKENS_FILE)
    expect(extracted == committed,
           'design/source/tokens.json is stale; run python3 design/tools/extract_tokens.py')


@check('build produces a valid bundle')
def check_build(context):
    bundle, issues = build_tool.build()
    errors = [issue for issue in issues if issue['severity'] == 'error']
    expect(not errors, f'build reported errors: {errors}')
    expect(len(bundle['themes']) == 4, 'expected four themes')
    expect(bundle['components'], 'expected components in the bundle')
    expect(bundle['contrast'], 'expected a contrast audit')
    for theme in bundle['themes']:
        for role in ('background', 'cellForeground', 'numpadAvailable'):
            expect(theme['tokens'][role]['value'], f'{theme["id"]}.{role} has no value')


@check('tokens.patch becomes a pending override')
def check_tokens_patch(context):
    result = send_and_apply('tokens.patch', 'Test override',
                            {'themes': {'dark-paper': {'numpadDisabledFg': '#6E6E7A'}},
                             'reason': 'selftest'})
    expect(not result['failed'], f'apply failed: {result["failed"]}')
    bundle, _ = build_tool.build()
    pending = [entry for entry in bundle['pending'] if entry['key'] == 'numpadDisabledFg']
    expect(pending, 'the override did not show up as pending')
    expect(pending[0]['to'] == '#6E6E7A', 'pending override has the wrong value')
    theme = next(t for t in bundle['themes'] if t['id'] == 'dark-paper')
    expect(theme['tokens']['numpadDisabledFg']['value'] == '#6E6E7A',
           'the resolved token did not pick the override up')
    context['patched_contrast'] = next(
        row for row in bundle['contrast']['dark-paper'] if row['id'] == 'numpad-disabled')


@check('the contrast audit follows the override')
def check_contrast_moves(context):
    row = context['patched_contrast']
    expect(row['ratio'] > 3.0, f'expected the lifted ratio, got {row["ratio"]}')
    expect(row['grade'] != 'fail', 'expected the pair to stop failing')


@check('resync retires an override the Dart code caught up with')
def check_resync(context):
    patched = os.path.join(context['sandbox'], 'main_patched.dart')
    source = w.read_text(context['dart'])
    needle = 'numpadDisabledFg: const Color(0xFF383840)'
    expect(needle in source, 'the fixture line moved; update selftest.py')
    w.write_text(patched, source.replace(needle, 'numpadDisabledFg: const Color(0xFF6E6E7A)'))

    result = send_and_apply('resync', 'Landed in Dart', {'source': patched})
    expect(not result['failed'], f'resync failed: {result["failed"]}')
    changes = result['applied'][0]['changes']
    expect(any('override cleared' in change for change in changes),
           f'resync did not reconcile the override: {changes}')
    bundle, _ = build_tool.build()
    expect(not bundle['pending'], 'the override is still pending after resync')

    # Put the extracted tokens back so later checks see the committed values.
    w.write_text(w.TOKENS_FILE, json.dumps(
        extract_tokens.extract(context['dart']), indent=2, ensure_ascii=False) + '\n')


@check('components.upsert adds and removes specs')
def check_components(context):
    spec = {'id': 'selftest-widget', 'name': 'Selftest widget', 'group': 'Test',
            'summary': 'Added by the self-test.', 'tokens': ['cellForeground'],
            'states': [], 'notes': [], 'source': []}
    result = send_and_apply('components.upsert', 'Add a widget', {'components': [spec]})
    expect(not result['failed'], f'upsert failed: {result["failed"]}')
    bundle, issues = build_tool.build()
    expect(any(c['id'] == 'selftest-widget' for c in bundle['components']),
           'the component was not added')
    expect(not [i for i in issues if i['severity'] == 'error'],
           f'the added component broke validation: {issues}')

    result = send_and_apply('components.upsert', 'Remove it', {'remove': ['selftest-widget']})
    expect(not result['failed'], f'removal failed: {result["failed"]}')
    bundle, _ = build_tool.build()
    expect(not any(c['id'] == 'selftest-widget' for c in bundle['components']),
           'the component was not removed')


@check('snapshot attaches screenshots to a screen')
def check_snapshot(context):
    result = send_and_apply('snapshot', 'Attach a screenshot', {
        'screens': {'sudoku': {'light-modern': 'screenshots/03-constraint-list-light-modern.png'}}})
    expect(not result['failed'], f'snapshot failed: {result["failed"]}')
    screens = w.read_json(w.SCREENS_FILE)['screens']
    sudoku = next(screen for screen in screens if screen['id'] == 'sudoku')
    expect(sudoku['screenshots'].get('light-modern'), 'the screenshot path was not stored')
    send_and_apply('snapshot', 'Detach it', {'screens': {'sudoku': {'light-modern': None}}})


@check('a bad message lands in failed/ without breaking the workspace')
def check_bad_message(context):
    result = send_and_apply('tokens.patch', 'Nonsense',
                            {'themes': {'dark-paper': {'noSuchRole': '#FFFFFF'}}})
    expect(result['failed'], 'the invalid patch was accepted')
    expect('noSuchRole' in result['failed'][0]['error'], 'unhelpful error message')
    expect(len(w.list_messages('failed')) == 1, 'the message was not moved to failed/')
    expect(not w.list_messages('inbox'), 'the inbox was not drained')
    bundle, issues = build_tool.build()
    expect(not [i for i in issues if i['severity'] == 'error'],
           'the failed message left the source invalid')

    result = send_and_apply('tokens.patch', 'Bad colour',
                            {'palette': {'gold': 'not-a-colour'}})
    expect(result['failed'], 'a malformed colour was accepted')


@check('designer messages round-trip through outbox and ack')
def check_designer_roundtrip(context):
    message = w.make_message('design.request', subject='Softer selection tint',
                             body='From the self-test.')
    w.deliver(message)
    outbox = w.list_messages('outbox')
    expect(len(outbox) == 1, 'the designer message did not reach outbox/')
    expect(outbox[0]['to'] == 'agent', 'the message was addressed to the wrong side')

    result = mailbox_tool.apply_inbox()
    expect(not result['applied'] and not result['failed'],
           'apply consumed a message meant for the agent')

    class Args:
        id = message['id']
        note = 'handled by the self-test'
    expect(mailbox_tool.cmd_ack(Args()) == 0, 'ack failed')
    expect(not w.list_messages('outbox'), 'the message stayed in outbox/ after ack')
    archived = [m for m in w.list_messages('processed') if m['id'] == message['id']]
    expect(archived and archived[0]['result']['status'] == 'handled',
           'the acked message was not archived with its result')


@check('app.build points the workspace at a web build, and refuses bad ones')
def check_app_build(context):
    # design/web holds an index.html, so it stands in for a real build directory
    # without needing a Flutter toolchain in the sandbox.
    result = send_and_apply('app.build', 'Record a build',
                            {'path': 'design/web', 'commit': 'deadbeefcafe1234',
                             'flutter': '3.38.6'})
    expect(not result['failed'], f'app.build failed: {result["failed"]}')
    bundle, _ = build_tool.build()
    app = bundle['app']
    expect(app['present'], 'the recorded build is not reported as present')
    expect(app['path'] == 'design/web', f'wrong path recorded: {app["path"]}')
    expect(app['commit'] == 'deadbeefcafe1234', 'the commit was not recorded')
    expect(app['url'] == '/app/', 'the app should be served at /app/')

    result = send_and_apply('app.build', 'Missing build', {'path': 'no/such/build'})
    expect(result['failed'], 'a missing build directory was accepted')

    result = send_and_apply('app.build', 'Escaping path', {'path': '/etc'})
    expect(result['failed'], 'an absolute path was accepted')


@check('the built bundle is also emitted for file:// use')
def check_bundle_js(context):
    bundle, _ = build_tool.build()
    build_tool.write_bundle(bundle)
    expect(os.path.exists(w.BUNDLE_JS), 'workspace.js was not written')
    text = w.read_text(w.BUNDLE_JS)
    expect(text.startswith('window.__SUDAKU_WORKSPACE__ = {'), 'unexpected workspace.js shape')
    expect(json.loads(text[len('window.__SUDAKU_WORKSPACE__ = '):].rstrip().rstrip(';')),
           'workspace.js does not contain valid JSON')


# --------------------------------------------------------------------------

def main() -> int:
    real_source = w.SOURCE_DIR
    dart = w.DART_THEME_SOURCE
    sandbox = tempfile.mkdtemp(prefix='sudaku-design-selftest-')
    shutil.copytree(real_source, os.path.join(sandbox, 'source'))
    redirect_to(sandbox)
    context = {'sandbox': sandbox, 'dart': dart}

    print(f'design workspace self-test  (sandbox: {sandbox})')
    try:
        for name, fn in CHECKS:
            try:
                fn(context)
                print(f'  ok    {name}')
            except Exception as exc:  # noqa: BLE001 - report and keep going
                FAILURES.append((name, exc))
                print(f'  FAIL  {name}: {exc}')
                if os.environ.get('DESIGN_SELFTEST_TRACE'):
                    traceback.print_exc()
    finally:
        shutil.rmtree(sandbox, ignore_errors=True)

    print(f'\n{len(CHECKS) - len(FAILURES)}/{len(CHECKS)} checks passed')
    return 1 if FAILURES else 0


if __name__ == '__main__':
    raise SystemExit(main())
