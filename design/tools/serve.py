#!/usr/bin/env python3
"""Serve the design workspace to a browser, and keep it in sync.

    python3 design/tools/serve.py            # http://127.0.0.1:8765/

While it runs it also:
  * applies any message a coding agent drops into design/mailbox/inbox/,
  * rebuilds design/web/data/ when design/source/* changes,
  * pushes a server-sent event so the open page reloads its data.

So a designer keeps one tab open and an agent just writes messages. The
server binds to localhost only; it is a workshop tool, not a deployment.
"""

from __future__ import annotations

import argparse
import http.server
import json
import os
import queue
import sys
import threading
import time
import webbrowser

sys.path.insert(0, os.path.dirname(os.path.abspath(__file__)))

import build as build_tool  # noqa: E402
import mailbox as mailbox_tool  # noqa: E402
import workspace_lib as w  # noqa: E402

INDEX_PATH = '/design/web/index.html'
APP_PREFIX = '/app/'
POLL_SECONDS = 1.0

_subscribers: list = []
_subscribers_lock = threading.Lock()


def publish(event: dict) -> None:
    with _subscribers_lock:
        targets = list(_subscribers)
    for channel in targets:
        try:
            channel.put_nowait(event)
        except queue.Full:
            pass


def rebuild(reason: str) -> dict:
    bundle, issues = build_tool.build()
    build_tool.write_bundle(bundle)
    errors = sum(1 for i in issues if i['severity'] == 'error')
    print(f'[build] {reason}: {len(bundle["components"])} components, '
          f'{len(bundle["pending"])} pending, {errors} error(s)')
    return {'issues': issues, 'errors': errors}


class Watcher(threading.Thread):
    """Poll the source tree and the mailbox; apply, rebuild, notify."""

    daemon = True

    def __init__(self, auto_apply: bool = True):
        super().__init__(name='design-watcher')
        self.auto_apply = auto_apply
        self.stopped = threading.Event()
        self._source = w.source_mtime()
        self._mailbox = w.mailbox_mtime()

    def run(self) -> None:
        while not self.stopped.wait(POLL_SECONDS):
            try:
                self.tick()
            except Exception as exc:  # keep the server alive on any tooling error
                print(f'[watch] error: {exc}', file=sys.stderr)
                publish({'type': 'error', 'message': str(exc)})

    def tick(self) -> None:
        mailbox_mtime = w.mailbox_mtime()
        if mailbox_mtime > self._mailbox:
            self._mailbox = mailbox_mtime
            pending = w.list_messages('inbox')
            if pending and self.auto_apply:
                result = mailbox_tool.apply_inbox()
                for entry in result['applied']:
                    print(f"[mailbox] applied {entry['kind']}: {entry['subject']}")
                    for change in entry['changes']:
                        print(f'          + {change}')
                for entry in result['failed']:
                    print(f"[mailbox] FAILED {entry['kind']}: {entry['error']}",
                          file=sys.stderr)
                self._source = w.source_mtime()
                self._mailbox = w.mailbox_mtime()
                publish({'type': 'applied', 'applied': result['applied'],
                         'failed': result['failed']})
                return
            publish({'type': 'mailbox', 'pending': len(pending)})

        source_mtime = w.source_mtime()
        if source_mtime > self._source:
            self._source = source_mtime
            rebuild('source changed')
            publish({'type': 'rebuilt'})


class Handler(http.server.SimpleHTTPRequestHandler):
    """Static files from the repo root, plus a small JSON API under /api/."""

    watcher: Watcher

    def __init__(self, *args, **kwargs):
        super().__init__(*args, directory=w.REPO_ROOT, **kwargs)

    def translate_path(self, path):
        """Map /app/... onto the Flutter web build recorded by an app.build message."""
        route = path.split('?')[0].split('#')[0]
        if route.startswith(APP_PREFIX):
            app = build_tool.app_build()
            base = os.path.join(w.REPO_ROOT, app['path'])
            rest = route[len(APP_PREFIX):]
            # Reuse the base implementation for its traversal defences, then
            # re-root the result inside the build directory.
            inside = super().translate_path('/' + rest)
            relative = os.path.relpath(inside, w.REPO_ROOT)
            return os.path.join(base, relative) if relative != '.' else base
        return super().translate_path(path)

    # -- helpers ---------------------------------------------------------
    def send_json(self, payload, status: int = 200) -> None:
        body = json.dumps(payload, ensure_ascii=False).encode('utf-8')
        self.send_response(status)
        self.send_header('Content-Type', 'application/json; charset=utf-8')
        self.send_header('Content-Length', str(len(body)))
        self.send_header('Cache-Control', 'no-store')
        self.end_headers()
        self.wfile.write(body)

    def read_json_body(self):
        length = int(self.headers.get('Content-Length') or 0)
        if not length:
            return {}
        return json.loads(self.rfile.read(length).decode('utf-8'))

    def log_message(self, fmt, *args):  # quieter than the default access log
        if self.path.startswith('/api/') and not self.path.startswith('/api/events'):
            print(f'[http] {fmt % args}')

    # -- routes ----------------------------------------------------------
    def do_GET(self):  # noqa: N802 (http.server API)
        if self.path in ('/', '/index.html', '/design/', '/design/web/'):
            self.send_response(302)
            self.send_header('Location', INDEX_PATH)
            self.end_headers()
            return
        if self.path == '/app':
            self.send_response(302)
            self.send_header('Location', APP_PREFIX)
            self.end_headers()
            return
        if self.path.startswith(APP_PREFIX) and not build_tool.app_build()['present']:
            body = ('No web build yet. Build it and tell the workspace:\n\n'
                    '  fvm flutter build web --release --base-href /app/\n'
                    '  python3 design/tools/mailbox.py send --kind app.build \\\n'
                    '      --subject "Rebuilt the web app"\n').encode('utf-8')
            self.send_response(404)
            self.send_header('Content-Type', 'text/plain; charset=utf-8')
            self.send_header('Content-Length', str(len(body)))
            self.end_headers()
            self.wfile.write(body)
            return
        if self.path.startswith('/api/'):
            return self.api_get()
        return super().do_GET()

    def api_get(self):
        route = self.path.split('?')[0]
        if route == '/api/workspace':
            if not os.path.exists(w.BUNDLE_JSON):
                rebuild('bundle missing')
            return self.send_json(w.read_json(w.BUNDLE_JSON))
        if route == '/api/mailbox':
            return self.send_json(build_tool.mailbox_snapshot())
        if route == '/api/events':
            return self.stream_events()
        return self.send_json({'error': f'no such endpoint: {route}'}, 404)

    def do_POST(self):  # noqa: N802
        route = self.path.split('?')[0]
        try:
            if route == '/api/messages':
                return self.post_message()
            if route == '/api/apply':
                result = mailbox_tool.apply_inbox()
                publish({'type': 'applied', 'applied': result['applied'],
                         'failed': result['failed']})
                return self.send_json(result)
            if route == '/api/rebuild':
                outcome = rebuild('requested from the browser')
                publish({'type': 'rebuilt'})
                return self.send_json({'ok': True, 'issues': outcome['issues']})
        except (ValueError, KeyError, OSError) as exc:
            return self.send_json({'error': str(exc)}, 400)
        return self.send_json({'error': f'no such endpoint: {route}'}, 404)

    def post_message(self):
        data = self.read_json_body()
        kind = data.get('kind')
        if kind not in w.AGENT_KINDS:
            return self.send_json(
                {'error': f'the workspace may only send designer messages '
                          f'({", ".join(w.AGENT_KINDS)}); got {kind!r}'}, 400)
        if not (data.get('subject') or '').strip():
            return self.send_json({'error': 'a subject is required'}, 400)

        message = w.make_message(
            kind, subject=data['subject'].strip(), body=data.get('body', ''),
            payload=data.get('payload') or {}, sender='designer',
            refs=data.get('refs') or [])
        path = w.deliver(message)
        response = {'ok': True, 'message': message, 'path': w.rel(path), 'pinned': None}

        # "Pin" mirrors a colour proposal into the workspace as a pending
        # override, so the whole team sees it before the code catches up.
        if data.get('pin') and kind == 'token.proposal':
            pin = w.make_message(
                'tokens.patch',
                subject=f"[pinned] {message['subject']}",
                body=f"Pinned from designer proposal {message['id']}.",
                payload=message['payload'], sender='designer', refs=[message['id']])
            w.deliver(pin)
            result = mailbox_tool.apply_inbox()
            response['pinned'] = result
            publish({'type': 'applied', 'applied': result['applied'],
                     'failed': result['failed']})
        else:
            publish({'type': 'mailbox', 'pending': len(w.list_messages('inbox'))})
        return self.send_json(response)

    def stream_events(self):
        channel: queue.Queue = queue.Queue(maxsize=32)
        with _subscribers_lock:
            _subscribers.append(channel)
        self.send_response(200)
        self.send_header('Content-Type', 'text/event-stream')
        self.send_header('Cache-Control', 'no-store')
        self.send_header('Connection', 'keep-alive')
        self.end_headers()
        try:
            self.wfile.write(b': connected\n\n')
            self.wfile.flush()
            while True:
                try:
                    event = channel.get(timeout=15)
                    payload = json.dumps(event, ensure_ascii=False)
                    self.wfile.write(f'data: {payload}\n\n'.encode('utf-8'))
                except queue.Empty:
                    self.wfile.write(b': keep-alive\n\n')
                self.wfile.flush()
        except (BrokenPipeError, ConnectionResetError):
            pass
        finally:
            with _subscribers_lock:
                if channel in _subscribers:
                    _subscribers.remove(channel)


def main() -> int:
    parser = argparse.ArgumentParser(description=__doc__.split('\n')[0])
    parser.add_argument('--port', type=int, default=8765)
    parser.add_argument('--host', default='127.0.0.1')
    parser.add_argument('--no-auto-apply', action='store_true',
                        help='leave inbox messages for a manual `mailbox.py apply`')
    parser.add_argument('--open', action='store_true', help='open a browser tab')
    parser.add_argument('--seconds', type=float,
                        help='serve for N seconds then exit (used by the self-test)')
    args = parser.parse_args()

    w.ensure_mailbox()
    rebuild('startup')

    watcher = Watcher(auto_apply=not args.no_auto_apply)
    watcher.start()
    Handler.watcher = watcher

    server = http.server.ThreadingHTTPServer((args.host, args.port), Handler)
    url = f'http://{args.host}:{args.port}{INDEX_PATH}'
    print(f'\n  Sudaku design workspace  ->  {url}')
    print(f'  mailbox: {w.rel(w.MAILBOX_DIR)} '
          f"({'auto-apply on' if watcher.auto_apply else 'auto-apply off'})")
    print('  agent:   python3 design/tools/mailbox.py send --kind note --subject "..."')
    print('  stop:    Ctrl-C\n')
    if args.open:
        webbrowser.open(url)

    if args.seconds:
        threading.Timer(args.seconds, server.shutdown).start()
    try:
        server.serve_forever()
    except KeyboardInterrupt:
        print('\nstopping')
    finally:
        watcher.stopped.set()
        server.server_close()
    return 0


if __name__ == '__main__':
    raise SystemExit(main())
