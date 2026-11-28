"""Local, read-only observer. Run: python3 -m observer.server --port 8781."""
from __future__ import annotations

import argparse
import json
import mimetypes
from http.server import BaseHTTPRequestHandler, ThreadingHTTPServer
from pathlib import Path
from urllib.parse import parse_qs, urlsplit

from observer.reader import list_runs, run_detail
from observer.cards import card_catalog, alias_index

STATIC = Path(__file__).with_name('static')
ASSETS = {'/': 'index.html', '/index.html': 'index.html',
          '/app.js': 'app.js', '/style.css': 'style.css',
          '/evolution.js': 'evolution.js', '/evolution.css': 'evolution.css',
          '/moments.js': 'moments.js', '/moments.css': 'moments.css',
          '/transfer.js': 'transfer.js', '/transfer.css': 'transfer.css',
          '/repair.js': 'repair.js',
          '/chain.js': 'chain.js',
          '/deck-transfer.js': 'deck-transfer.js',
          '/learning-story.js': 'learning-story.js',
          '/learning-story.css': 'learning-story.css',
          '/air-eval.js': 'air-eval.js',
          '/explorer.js': 'explorer.js'}


def handler_for(root: Path):
    class Handler(BaseHTTPRequestHandler):
        def log_request(self, code='-', size='-'):
            # Polling is continuous. Do not fill an unattended terminal's pipe
            # with successful access logs and block otherwise healthy requests.
            pass

        def _send(self, status, body, content_type='application/json; charset=utf-8'):
            self.send_response(status)
            self.send_header('Content-Type', content_type)
            self.send_header('Content-Length', str(len(body)))
            self.send_header('Cache-Control', 'no-store')
            self.send_header('X-Content-Type-Options', 'nosniff')
            self.send_header('Referrer-Policy', 'no-referrer')
            self.send_header('Content-Security-Policy',
                             "default-src 'self'; script-src 'self'; style-src 'self' 'unsafe-inline'; "
                             "img-src 'self' data: https://api.lorcana.ravensburger.com; connect-src 'self'; frame-ancestors 'none'; base-uri 'none'")
            self.end_headers()
            self.wfile.write(body)

        def _json(self, status, data):
            self._send(status, json.dumps(data, ensure_ascii=False, allow_nan=False).encode('utf-8'))

        def do_GET(self):
            # Bind and Host checks keep the observer local, including under DNS rebinding.
            host = self.headers.get('Host', '').split(':')[0].lower()
            if host not in ('127.0.0.1', 'localhost'):
                self._json(403, {'error': 'This observer accepts local requests only.'})
                return
            origin = self.headers.get('Origin')
            if origin and urlsplit(origin).hostname not in ('127.0.0.1', 'localhost'):
                self._json(403, {'error': 'Cross-origin requests are not supported.'})
                return
            parsed = urlsplit(self.path)
            try:
                if parsed.path == '/api/health':
                    self._json(200, {'status': 'ok', 'mode': 'read-only'})
                elif parsed.path == '/api/runs':
                    self._json(200, list_runs(root))
                elif parsed.path == '/api/cards':
                    cards = card_catalog(root)
                    self._json(200, {'cards': cards, 'aliases': alias_index(cards)})
                elif parsed.path == '/api/run':
                    values = parse_qs(parsed.query).get('id', [])
                    if len(values) != 1:
                        raise ValueError('Supply exactly one run id.')
                    self._json(200, run_detail(root, values[0]))
                elif parsed.path == '/api/moments':
                    from observer.moments import moments_index
                    values = parse_qs(parsed.query).get('run', [])
                    if len(values) > 1:
                        raise ValueError('Supply at most one run id.')
                    self._json(200, moments_index(root, values[0] if values else None))
                elif parsed.path == '/api/moment':
                    from observer.moments import moment_detail
                    values = parse_qs(parsed.query).get('id', [])
                    if len(values) != 1:
                        raise ValueError('Supply exactly one moment id.')
                    self._json(200, moment_detail(root, values[0]))
                elif parsed.path == '/api/run-report':
                    from observer.transfer_reader import morning_report
                    values = parse_qs(parsed.query).get('id', [])
                    if len(values) != 1:
                        raise ValueError('Supply exactly one run id.')
                    if values[0] == 'meta-learning-repair-20261127':
                        from observer.repair_reader import run_report
                        self._send(200, run_report(root), 'text/plain; charset=utf-8')
                    elif values[0] in {'deck-transfer-20261126', 'air-deck-discovery-20261127'}:
                        from observer.discovery_examples import morning_report as discovery_report
                        self._send(200, discovery_report(root, values[0]), 'text/plain; charset=utf-8')
                    else:
                        self._send(200, morning_report(root, values[0]), 'text/plain; charset=utf-8')
                elif parsed.path == '/api/run-findings':
                    values = parse_qs(parsed.query).get('id', [])
                    if values != ['meta-learning-repair-20261127']:
                        raise ValueError('No findings for that run.')
                    from observer.repair_reader import findings_report
                    self._send(200, findings_report(root), 'text/plain; charset=utf-8')
                elif parsed.path == '/api/argon-report':
                    values = parse_qs(parsed.query).get('id', [])
                    if values not in (['argon-repair-20261128'], ['argon-full-policy-20261128'], ['argon-head-only-20261128'], ['argon-value-head-20261128'], ['argon-expert-selfplay-20261128'], ['argon-frozen-critic-20261128'], ['argon-policy-only-20261128'], ['argon-no-weight-decay-20261128']):
                        raise ValueError('No Argon repair report for that run.')
                    if values in (['argon-policy-only-20261128'], ['argon-no-weight-decay-20261128']):
                        from observer.policy_only_reader import run_report as policy_report
                        self._send(200, policy_report(root, values[0]).encode('utf-8'), 'text/plain; charset=utf-8')
                    elif values == ['argon-frozen-critic-20261128']:
                        from observer.frozen_critic_reader import run_report as frozen_report
                        self._send(200, frozen_report(root).encode('utf-8'), 'text/plain; charset=utf-8')
                    elif values == ['argon-expert-selfplay-20261128']:
                        from observer.expert_reader import run_report as expert_report
                        self._send(200, expert_report(root).encode('utf-8'), 'text/plain; charset=utf-8')
                    elif values in (['argon-full-policy-20261128'], ['argon-head-only-20261128'], ['argon-value-head-20261128']):
                        from observer.full_policy_reader import run_report as argon_report
                        self._send(200, argon_report(root, values[0]).encode('utf-8'), 'text/plain; charset=utf-8')
                    else:
                        from observer.argon_reader import run_report as argon_report
                        self._send(200, argon_report(root), 'text/plain; charset=utf-8')
                elif parsed.path == '/api/chain-report':
                    values = parse_qs(parsed.query).get('id', [])
                    if values != ['air-learning-chain-20261127']:
                        raise ValueError('No chain report for that run.')
                    from observer.chain_reader import run_report as chain_report
                    self._send(200, chain_report(root), 'text/plain; charset=utf-8')
                elif parsed.path == '/api/learning-report':
                    from observer.learning_report import learning_report
                    self._send(200, learning_report(root), 'text/markdown; charset=utf-8')
                elif parsed.path in ASSETS:
                    path = STATIC / ASSETS[parsed.path]
                    content_type = mimetypes.guess_type(path.name)[0] or 'application/octet-stream'
                    self._send(200, path.read_bytes(), content_type + '; charset=utf-8')
                else:
                    self._json(404, {'error': 'Not found.'})
            except (ValueError, TypeError) as exc:
                self._json(400, {'error': str(exc)})
            except FileNotFoundError:
                self._json(404, {'error': 'Run or asset not found.'})
            except (BrokenPipeError, ConnectionResetError):
                # Navigation or a timed-out browser can close a request early.
                # A second response would just produce another broken pipe.
                return
            except (OSError, KeyError) as exc:
                self._json(503, {'error': 'Run output is temporarily unavailable.',
                                 'detail': type(exc).__name__})

        def do_POST(self):
            self._json(405, {'error': 'Read-only observer; no run controls.'})

    return Handler


def main():
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument('--root', type=Path, default=Path(__file__).resolve().parents[1])
    parser.add_argument('--port', type=int, default=8781)
    args = parser.parse_args()
    server = ThreadingHTTPServer(('127.0.0.1', args.port), handler_for(args.root.resolve()))
    print(f'Lorcana observer: http://127.0.0.1:{args.port}/ (read only)', flush=True)
    try:
        server.serve_forever()
    except KeyboardInterrupt:
        pass
    finally:
        server.server_close()


if __name__ == '__main__':
    main()
