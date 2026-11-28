"""Card art for offline play: download each playable card's picture once, then the
planner play page (planner/play_server.py) serves it from this Mac.

  python3 -B -m planner.art          # fetch any missing pictures (about 300 MB the first time)

Pictures come from the image links already in data/allCards.json (Ravensburger's
image server) and are stored in planner/.runtime/play/art/ under their original
file names. A card whose picture is missing simply shows as a text tile.
"""
import os
import re
import ssl
import sys
import time
import urllib.request
from concurrent.futures import ThreadPoolExecutor, as_completed

from planner import ROOT

# The python.org build of Python ships without CA certificates; macOS keeps its own
# bundle at /etc/ssl/cert.pem. Certificates are still verified either way.
SSL = ssl.create_default_context(cafile='/etc/ssl/cert.pem') if os.path.exists('/etc/ssl/cert.pem') \
    else ssl.create_default_context()

ART = ROOT / 'planner/.runtime/play/art'
NAME = re.compile(r'^[A-Za-z0-9_-]{1,160}\.(jpg|jpeg|png|webp)$')
MAGIC = (b'\xff\xd8\xff', b'\x89PNG', b'RIFF')
TYPES = {'jpg': 'image/jpeg', 'jpeg': 'image/jpeg', 'png': 'image/png', 'webp': 'image/webp'}


def playable_images():
    """{card id: picture URL} for every card the play page can show."""
    sys.path.insert(0, str(ROOT / 'mobile'))
    import build
    return {c['id']: c['image'] for c in build.public_catalog()['cards'] if c.get('image')}


def filename(url):
    if not isinstance(url, str) or not url.startswith('https://'):
        return None
    name = url.rsplit('/', 1)[-1].split('?')[0]
    return name if NAME.match(name) else None


def local(url):
    """'/art/<file>' when that picture is on disk, otherwise the original link."""
    name = filename(url)
    return f'/art/{name}' if name and (ART / name).is_file() else url


def _get(url):
    name = filename(url)
    if not name:
        return 'skip', url, 0
    dest = ART / name
    if dest.is_file() and dest.stat().st_size > 0:
        return 'have', name, dest.stat().st_size
    err = ''
    for attempt in range(3):
        try:
            req = urllib.request.Request(url, headers={'User-Agent': 'lorcana-lab-offline-art/1.0'})
            with urllib.request.urlopen(req, timeout=30, context=SSL) as r:
                data = r.read()
            if not data.startswith(MAGIC):
                raise ValueError('not an image')
            tmp = dest.with_name(name + '.part')
            tmp.write_bytes(data)
            tmp.rename(dest)
            return 'got', name, len(data)
        except Exception as exc:  # network hiccup: retry, then report
            err = f'{type(exc).__name__}: {exc}'[:200]
            time.sleep(1 + attempt)
    return 'fail', url, err


def fetch(workers=16):
    ART.mkdir(parents=True, exist_ok=True)
    urls = sorted(set(playable_images().values()))
    counts = {'got': 0, 'have': 0, 'skip': 0, 'fail': 0}
    size = 0
    failures = []
    t0 = time.time()
    with ThreadPoolExecutor(workers) as ex:
        futures = [ex.submit(_get, u) for u in urls]
        for k, f in enumerate(as_completed(futures), 1):
            status, what, extra = f.result()
            counts[status] += 1
            if status in ('got', 'have'):
                size += extra
            elif status == 'fail':
                failures.append((what, extra))
            if k % 100 == 0 or k == len(urls):
                print(f'{k}/{len(urls)} pictures, {size / 1e6:.0f} MB, {time.time() - t0:.0f}s', flush=True)
    print(f"done: {counts['got']} downloaded, {counts['have']} already here, {counts['skip']} unusable links, "
          f"{counts['fail']} failed; {size / 1e6:.0f} MB in {ART}")
    for url, err in failures[:10]:
        print('  failed:', url, err)
    return counts


if __name__ == '__main__':
    fetch()
