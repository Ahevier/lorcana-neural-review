"""Start the local offline table without replacing any existing play service.

Run from this checkout: python3 -B -m planner.offline_play
The browser, rules engine, model and card art all stay on this computer.
"""
import argparse
import json
import os
from pathlib import Path
import subprocess
import sys
import time
import urllib.error
import urllib.request
import webbrowser

from planner import ROOT, art
from planner.native_play import CARDNET_BINARY, WATCH_BINARY, NativeCatalog, model_choices

PORT = 8774
RUNTIME = ROOT / 'planner/.runtime/offline-champion'
WATCH_PORT = 8775
WATCH_RUNTIME = ROOT / 'planner/.runtime/watch-play'


def readiness():
    """Check local files only. Never download or select a training checkpoint."""
    models = model_choices()
    recommended = next((m for m in models if m.get('recommended')), None)
    if not recommended or not recommended.get('available'):
        raise RuntimeError('The offline CardNet model is unavailable. No replacement bot was selected.')
    if not CARDNET_BINARY.is_file() or not os.access(CARDNET_BINARY, os.X_OK):
        raise RuntimeError('The offline CardNet runtime is unavailable. No replacement bot was selected.')
    catalog = NativeCatalog()
    decks = catalog.discovery()
    missing = []
    for cid in catalog.cards:
        name = art.filename(catalog.images.get(cid))
        if not name or not (art.ART / name).is_file() or (art.ART / name).stat().st_size == 0:
            missing.append(cid)
    assets = ROOT / 'planner/native_web'
    for name in ('index.html', 'table.js', 'table.css', 'icon.svg'):
        if not (assets / name).is_file():
            raise RuntimeError('The local play page is incomplete: ' + name)
    return {'model': recommended['checkpoint_id'], 'cards': len(catalog.cards),
            'art_available': len(catalog.cards) - len(missing), 'art_missing': len(missing),
            'discovery_decks': len(decks)}


def service_status(port, runtime):
    """Recognize our service using its private local key, without printing it."""
    try:
        key = json.loads((runtime / 'private.json').read_text())['key']
        request = urllib.request.Request(f'http://127.0.0.1:{port}/api/health',
                                         headers={'Authorization': 'Bearer ' + key})
        opener = urllib.request.build_opener(urllib.request.ProxyHandler({}))
        with opener.open(request, timeout=1) as response:
            value = json.load(response)
        return value.get('service') == 'lorcana-native-play/1' and value.get('offline_play') is True
    except (OSError, ValueError, KeyError, urllib.error.URLError):
        return False


def start(port=PORT, runtime=RUNTIME, *, open_browser=True):
    ready = readiness()
    runtime = Path(runtime)
    runtime.mkdir(parents=True, exist_ok=True)
    os.chmod(runtime, 0o700)
    url = f'http://127.0.0.1:{port}/'
    if not service_status(port, runtime):
        with (runtime / 'server.log').open('ab') as log:
            proc = subprocess.Popen([sys.executable, '-B', '-m', 'planner.native_play_server',
                                     '--port', str(port), '--runtime-dir', str(runtime),
                                     '--cookie-name', 'native_table_access_' + str(port)],
                                    cwd=ROOT, stdin=subprocess.DEVNULL, stdout=log, stderr=log,
                                    start_new_session=True)
        for _ in range(50):
            if service_status(port, runtime):
                (runtime / 'server.pid').write_text(str(proc.pid) + '\n')
                break
            if proc.poll() is not None:
                raise RuntimeError(f'Could not start the offline table. See {runtime / "server.log"}. '
                                   'Any existing play server was left running.')
            time.sleep(.1)
        else:
            proc.terminate()
            raise RuntimeError('The local table did not become ready. Existing services were left running.')
    print(f'Offline table: {url}\nBot: {ready["model"]}\n'
          f'Local card art: {ready["art_available"]}/{ready["cards"]}', flush=True)
    if ready['art_missing']:
        print('Some pictures are unavailable locally; those cards still work as text tiles.', flush=True)
    if open_browser:
        webbrowser.open(url)
    return url, ready


def start_watch(*, open_browser=False):
    """Run the spectator service separately so existing human games stay alive."""
    if not WATCH_BINARY.is_file() or not os.access(WATCH_BINARY, os.X_OK):
        raise RuntimeError('The local spectator runtime is unavailable.')
    url, ready = start(WATCH_PORT, WATCH_RUNTIME, open_browser=False)
    if open_browser:
        webbrowser.open(url + '#watch')
    return url + '#watch', ready


def main():
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument('--port', type=int, default=PORT)
    parser.add_argument('--no-browser', action='store_true')
    parser.add_argument('--check', action='store_true', help='verify offline files without starting a server')
    args = parser.parse_args()
    try:
        if args.check:
            print(json.dumps(readiness(), indent=2))
        else:
            start(args.port, open_browser=not args.no_browser)
            if args.port == PORT:
                start_watch()
    except (OSError, ValueError, RuntimeError) as exc:
        print(str(exc), file=sys.stderr)
        return 1
    return 0


if __name__ == '__main__':
    raise SystemExit(main())
