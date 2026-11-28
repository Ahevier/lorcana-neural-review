"""Private HTTP transport for persistent native games; no Python referee.

Run this isolated preview separately. Existing play servers and training jobs
are never restarted or contacted by this module.
"""
import argparse
from http.cookies import SimpleCookie
from http.server import BaseHTTPRequestHandler, ThreadingHTTPServer
import json
import mimetypes
import os
import re
from pathlib import Path
import secrets
import time
from urllib.parse import parse_qs, urlsplit

from planner import ROOT, art
from planner.native_play import NativeApp, NativePlayError, model_choices, DECK_MODES, DISCOVERY_NOTE

RUNTIME = ROOT / 'planner/.runtime/native-play'
DEFAULT_WEB = ROOT / 'planner/native_web'


class NativeHandler(BaseHTTPRequestHandler):
    def log_message(self, *_):
        pass

    def authorized(self):
        bearer = self.headers.get('Authorization', '')
        if bearer.startswith('Bearer ') and secrets.compare_digest(bearer[7:], self.server.app.key):
            return True
        cookie = SimpleCookie(self.headers.get('Cookie', ''))
        name = self.server.cookie_name
        return bool(cookie.get(name) and secrets.compare_digest(
            cookie[name].value, self.server.app.key))

    def _cors(self):
        origin = self.headers.get('Origin')
        if origin in self.server.allowed_origins:
            self.send_header('Access-Control-Allow-Origin', origin)
            self.send_header('Vary', 'Origin')

    def respond(self, status, value):
        data = json.dumps(value, ensure_ascii=False).encode()
        self.send_response(status)
        self.send_header('Content-Type', 'application/json; charset=utf-8')
        self.send_header('Cache-Control', 'no-store')
        self.send_header('X-Content-Type-Options', 'nosniff')
        self._cors()
        self.send_header('Content-Length', str(len(data)))
        self.end_headers()
        self.wfile.write(data)

    def _file(self, path, mime=None):
        if not path.is_file():
            self.respond(404, {'error': 'Not found'})
            return
        data = path.read_bytes()
        self.send_response(200)
        self.send_header('Content-Type', mime or mimetypes.guess_type(str(path))[0] or 'application/octet-stream')
        self.send_header('Cache-Control', 'no-cache')
        self.send_header('X-Content-Type-Options', 'nosniff')
        self.send_header('Referrer-Policy', 'no-referrer')
        self.send_header('Content-Security-Policy',
                         "default-src 'self'; script-src 'self'; style-src 'self' 'unsafe-inline'; "
                         "img-src 'self' data:; connect-src 'self'; font-src 'self'; "
                         "object-src 'none'; base-uri 'self'")
        self.send_header('Content-Length', str(len(data)))
        self.end_headers()
        self.wfile.write(data)

    def _catalog(self):
        catalog = self.server.app.catalog
        return {'catalog': catalog.catalog['catalog_sha256'][:12],
                'counts': catalog.catalog.get('counts', {}),
                'cards': [catalog.card_def(c) for c in sorted(catalog.cards)]}

    def do_OPTIONS(self):
        origin = self.headers.get('Origin')
        headers = {h.strip().lower() for h in self.headers.get('Access-Control-Request-Headers', '').split(',') if h.strip()}
        if (origin not in self.server.allowed_origins or not urlsplit(self.path).path.startswith('/api/')
                or not headers <= {'content-type', 'authorization'}
                or self.headers.get('Access-Control-Request-Method') not in ('GET', 'POST')):
            self.respond(403, {'error': 'Origin or request is not allowed.'})
            return
        self.send_response(204)
        self._cors()
        self.send_header('Access-Control-Allow-Headers', 'Content-Type, Authorization')
        self.send_header('Access-Control-Allow-Methods', 'GET, POST, OPTIONS')
        self.end_headers()

    def do_GET(self):
        url = urlsplit(self.path)
        query = parse_qs(url.query)
        key = query.get('key', [''])[0]
        local = (self.client_address[0] in ('127.0.0.1', '::1')
                 and urlsplit('http://' + self.headers.get('Host', '')).hostname in ('localhost', '127.0.0.1', '::1')
                 and not any(self.headers.get(h) for h in ('CF-Connecting-IP', 'X-Forwarded-For', 'Forwarded')))
        if url.path == '/' and ((key and secrets.compare_digest(key, self.server.app.key))
                                or (local and not self.authorized())):
            self.send_response(303)
            self.send_header('Set-Cookie', self.server.cookie_name + '=' + self.server.app.key
                             + '; HttpOnly; SameSite=Lax; Path=/'
                             + ('; Secure' if self.headers.get('X-Forwarded-Proto') == 'https' else ''))
            self.send_header('Location', '/')
            self.end_headers()
            return
        if not self.authorized():
            self.respond(403, {'error': 'Open the private native play link.'})
            return
        if url.path == '/api/models':
            self.respond(200, {'models': model_choices()})
            return
        if url.path == '/api/health':
            self.respond(200, {'service': 'lorcana-native-play/1', 'local': True,
                               'offline_play': True, 'watch_mode': True, 'tournament_watch': True})
            return
        if url.path == '/api/offline':
            cards = self.server.app.catalog.cards
            images = self.server.app.catalog.images
            available = sum(bool((name := art.filename(images.get(cid)))
                                 and (art.ART / name).is_file()
                                 and (art.ART / name).stat().st_size > 0) for cid in cards)
            self.respond(200, {'mode': 'local', 'internet_required': False,
                               'local_server_required': True, 'cards': len(cards),
                               'art_available': available, 'art_missing': len(cards) - available})
            return
        if url.path == '/api/opponents':
            self.respond(200, {'opponents': [{'id': k, 'label': v} for k, v in DECK_MODES.items()]})
            return
        if url.path == '/api/discovery-decks':
            try:
                self.respond(200, {'decks': self.server.app.catalog.discovery(), 'note': DISCOVERY_NOTE})
            except NativePlayError as exc:
                self.respond(200, {'decks': [], 'note': DISCOVERY_NOTE, 'error': str(exc)})
            return
        if url.path == '/api/watch-decks':
            try:
                self.respond(200, {**self.server.app.catalog.watch_decks(),
                    'note': 'Collected tournament lists and bot-discovered decks are separate sources. '
                            'Both sides use the same frozen champion; these exhibitions do not train it.'})
            except NativePlayError as exc:
                self.respond(200, {'discovered': self.server.app.catalog.discovery(),
                                   'tournament': [], 'error': str(exc)})
            return
        if url.path in ('/api/table', '/api/moves'):
            table = self.server.app.games.get(query.get('id', [''])[0])
            if table is None:
                self.respond(404, {'error': 'This table has expired. Start a new game.'})
                return
            with table.lock:
                table.touched = time.time()
                snapshot = table.snapshot()
                if url.path == '/api/table':
                    self.respond(200, snapshot)
                else:
                    try:
                        since = int(query.get('since', ['0'])[0])
                    except ValueError:
                        since = 0
                    self.respond(200, {'moves': [m for m in snapshot['moves'] if m['n'] > since],
                                       'cards': snapshot['cards']})
            return
        if url.path == '/api/catalog':
            self.respond(200, self._catalog())
            return
        if url.path == '/catalog.js':
            data = ('window.PlayCatalog=' + json.dumps(self._catalog(), ensure_ascii=False) + ';\n').encode()
            self.send_response(200)
            self.send_header('Content-Type', 'text/javascript; charset=utf-8')
            self.send_header('Cache-Control', 'no-cache')
            self.send_header('Content-Length', str(len(data)))
            self.end_headers()
            self.wfile.write(data)
            return
        if url.path.startswith('/art/'):
            name = url.path[len('/art/'):]
            if art.NAME.fullmatch(name):
                self._file(art.ART / name, art.TYPES[name.rsplit('.', 1)[-1]])
            else:
                self.respond(404, {'error': 'Not found'})
            return
        relative = 'index.html' if url.path == '/' else url.path.lstrip('/')
        candidate = (self.server.web_dir / relative).resolve()
        if (candidate.parent != self.server.web_dir.resolve()
                or candidate.suffix not in ('.html', '.js', '.css', '.svg', '.webmanifest', '.png', '.jpg', '.webp')):
            self.respond(404, {'error': 'Not found'})
            return
        self._file(candidate)

    def do_POST(self):
        if not self.authorized():
            self.respond(403, {'error': 'Reopen the private native play link.'})
            return
        origin = self.headers.get('Origin')
        if origin and urlsplit(origin).netloc != self.headers.get('Host') and origin not in self.server.allowed_origins:
            self.respond(403, {'error': 'Origin mismatch.'})
            return
        try:
            size = int(self.headers.get('Content-Length', '0'))
            if not 0 < size <= 32000:
                raise NativePlayError('Request is too large or empty.')
            payload = json.loads(self.rfile.read(size))
            if not isinstance(payload, dict):
                raise NativePlayError('Request must be an object.')
            route = urlsplit(self.path).path
            if route == '/api/new':
                gid, table = self.server.app.create(payload)
                self.respond(200, {'id': gid, **table.snapshot()})
                return
            if route == '/api/close':
                self.server.app.close_watch(payload.get('id'), payload.get('revision'))
                self.respond(200, {'closed': True})
                return
            table = self.server.app.games.get(payload.get('id'))
            if table is None:
                self.respond(404, {'error': 'Table expired. Start a new game.'})
                return
            commands = {'/api/mulligan': 'mulligan', '/api/action': 'act', '/api/advance': 'advance'}
            if route not in commands:
                raise NativePlayError('That native game command is unavailable.')
            with table.lock:
                if type(payload.get('revision')) is not int or payload['revision'] != table.revision:
                    self.respond(409, {'error': 'The table changed. Refresh before choosing again.'})
                    return
                snapshot = table.command(commands[route], payload)
            self.respond(200, snapshot)
        except (NativePlayError, ValueError, KeyError, TypeError) as exc:
            self.respond(400, {'error': str(exc)})


def make_server(app, port=8772, web_dir=DEFAULT_WEB, allowed_origins=(),
                cookie_name='native_table_access'):
    if not isinstance(cookie_name, str) or not re.fullmatch(r'[A-Za-z0-9_-]{1,80}', cookie_name):
        raise ValueError('Invalid local session cookie name')
    server = ThreadingHTTPServer(('127.0.0.1', port), NativeHandler)
    server.app, server.web_dir = app, Path(web_dir)
    server.allowed_origins = set(allowed_origins)
    server.cookie_name = cookie_name
    return server


def main():
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument('--port', type=int, default=8772)
    parser.add_argument('--web-dir', type=Path, default=DEFAULT_WEB)
    parser.add_argument('--runtime-dir', type=Path, default=RUNTIME)
    parser.add_argument('--cookie-name', default='native_table_access')
    args = parser.parse_args()
    args.runtime_dir.mkdir(parents=True, exist_ok=True)
    os.chmod(args.runtime_dir, 0o700)
    private = args.runtime_dir / 'private.json'
    if not private.exists():
        private.write_text(json.dumps({'key': secrets.token_urlsafe(24)}))
        os.chmod(private, 0o600)
    app = NativeApp()
    app.key = json.loads(private.read_text())['key']
    server = make_server(app, args.port, args.web_dir, cookie_name=args.cookie_name)
    print(f'Native play ready: http://localhost:{args.port}/ (separate local service)', flush=True)
    try:
        server.serve_forever()
    finally:
        server.server_close()
        app.close()


if __name__ == '__main__':
    main()
