"""Offline readiness and actual local HTTP contracts, without a training job."""
import http.client
import json
from pathlib import Path
import tempfile
import threading
import unittest
from unittest.mock import patch

from planner.native_play import NativeApp
from planner.native_play_server import make_server
from planner.offline_play import service_status, start
from planner.test_native_play import catalog


class OfflinePlayTests(unittest.TestCase):
    def test_local_service_reports_readiness_and_reuses_server_without_clearing_games(self):
        app = NativeApp(catalog=catalog())
        with tempfile.TemporaryDirectory() as directory:
            root = Path(directory)
            (root / 'index.html').write_text('Offline table')
            (root / 'private.json').write_text(json.dumps({'key': app.key}))
            server = make_server(app, 0, root)
            worker = threading.Thread(target=server.serve_forever, daemon=True)
            worker.start()
            try:
                self.assertTrue(service_status(server.server_port, root))
                connection = http.client.HTTPConnection('127.0.0.1', server.server_port, timeout=3)
                headers = {'Authorization': 'Bearer ' + app.key}
                connection.request('GET', '/api/offline', headers=headers)
                response = connection.getresponse()
                ready = json.loads(response.read())
                self.assertFalse(ready['internet_required'])
                self.assertTrue(ready['local_server_required'])
                self.assertEqual(ready['cards'], len(app.catalog.cards))
                self.assertEqual(ready['art_available'] + ready['art_missing'], ready['cards'])
                connection.request('GET', '/', headers=headers)
                response = connection.getresponse(); response.read()
                self.assertIn("connect-src 'self'", response.getheader('Content-Security-Policy'))
                connection.close()
                with patch('planner.offline_play.readiness', return_value={
                        'model': 'pinned', 'cards': 120, 'art_available': 120, 'art_missing': 0}), \
                        patch('planner.offline_play.subprocess.Popen') as launch:
                    start(server.server_port, root, open_browser=False)
                    launch.assert_not_called()
            finally:
                server.shutdown(); server.server_close(); worker.join(2); app.close()

    def test_unknown_port_or_wrong_private_key_is_not_reused(self):
        app = NativeApp(catalog=catalog())
        with tempfile.TemporaryDirectory() as directory:
            root = Path(directory)
            (root / 'private.json').write_text(json.dumps({'key': 'wrong'}))
            server = make_server(app, 0, root)
            worker = threading.Thread(target=server.serve_forever, daemon=True)
            worker.start()
            try:
                self.assertFalse(service_status(server.server_port, root))
            finally:
                server.shutdown(); server.server_close(); worker.join(2); app.close()


if __name__ == '__main__':
    unittest.main()
