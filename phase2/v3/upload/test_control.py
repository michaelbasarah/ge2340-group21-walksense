"""Play / Pause from the page (PROCESS-LOG entry 105): the real server.py handler and live.run against a fake phyphox.
Run: python -m unittest test_control.py   (a few seconds; stub model, no training)"""
import json
import tempfile
import threading
import time
import unittest
import urllib.error
import urllib.request
from http.server import BaseHTTPRequestHandler, ThreadingHTTPServer
from pathlib import Path
from urllib.parse import parse_qsl, urlparse

import numpy as np

import live
import server
from test_live_ride import Stub

NAMES = {'acc': ('a_t', 'a_x', 'a_y', 'a_z'), 'gyr': ('g_t', 'g_x', 'g_y', 'g_z'), 'mag': ('m_t', 'm_x', 'm_y', 'm_z'), 'baro': ('p_t', 'p')}
SETS = {'acc': 'Accelerometer', 'gyr': 'Gyroscope', 'mag': 'Magnetometer', 'baro': 'Barometer'}
RATE = 50


class Fake(BaseHTTPRequestHandler):
    """phyphox's /config, /get and /control; like the app, its clock stands still while paused. mag x = the place."""
    on, refuse, cmds, rows, at, mag_x, baro = False, False, [], [], 0.0, 10.0, 1000.0
    lock = threading.Lock()

    @classmethod
    def tick(cls):
        now = time.time()
        while cls.on and cls.at + 1 / RATE <= now:
            cls.rows.append((len(cls.rows) / RATE, cls.mag_x, cls.baro)); cls.at += 1 / RATE
        if not cls.on:
            cls.at = now

    def do_GET(self):
        u = urlparse(self.path); q = dict(parse_qsl(u.query)); body = {}
        with Fake.lock:
            Fake.tick()
            if u.path == '/config':
                body = {'export': [{'set': SETS[s], 'sources': [{'label': 'x', 'buffer': b} for b in NAMES[s]]} for s in NAMES]}
            elif u.path == '/control':
                Fake.cmds.append(q.get('cmd')); ok = not (q['cmd'] == 'start' and Fake.refuse)
                if ok:
                    Fake.on = q['cmd'] == 'start'
                body = {'result': ok}
            elif u.path == '/get':
                a, out = np.array(Fake.rows).reshape(-1, 3), {}
                z = 0 * a[:, 0]
                cols = {'acc': (a[:, 0], z, z, z + 9.8), 'gyr': (a[:, 0], z, z, z), 'mag': (a[:, 0], a[:, 1], z, z), 'baro': (a[:, 0], a[:, 2])}
                for name, v in q.items():
                    s = next(k for k, n in NAMES.items() if name in n)
                    keep = a[:, 0] > float(v.split('|')[0]) if v != 'full' else slice(None)
                    out[name] = {'buffer': cols[s][NAMES[s].index(name)][keep].tolist()}
                body = {'buffer': out, 'status': {'session': 's', 'measuring': Fake.on}}
        d = json.dumps(body).encode()
        self.send_response(200); self.send_header('Content-Length', str(len(d))); self.end_headers(); self.wfile.write(d)

    def log_message(self, *a):
        pass


def serve(handler):
    s = ThreadingHTTPServer(('127.0.0.1', 0), handler)
    threading.Thread(target=s.serve_forever, daemon=True).start()
    return s, f'http://127.0.0.1:{s.server_address[1]}'


class ControlTest(unittest.TestCase):
    def setUp(self):
        Fake.on, Fake.refuse, Fake.cmds, Fake.rows, Fake.mag_x, Fake.baro = False, False, [], [], 10.0, 1000.0
        self.old, self.log, self.poll = dict(server.LIVE), server.Handler.log_message, live.POLL_S
        server.Handler.log_message = lambda *a: None
        live.POLL_S = 0.1
        self.phone, purl = serve(Fake)
        self.app, self.url = serve(server.Handler)
        self.tr, self.status, self.stop = live.LiveTracker({'*': Stub(), 'iPhone19,2': Stub()}, 'iPhone19,2', 5, graph={}), {}, threading.Event()
        self.wins = []

        def guess(win, floor):
            self.tr.odd = False
            self.wins.append(win['mag'][:, 1].copy())
            return [('canteen', 1.0)]
        self.tr._guess = guess
        server.LIVE.update(tracker=self.tr, status=self.status, phone=live.Phyphox(purl, timeout=0.5), fix=None)
        self.tmp = tempfile.TemporaryDirectory()
        self.th = threading.Thread(target=live.run, args=(server.LIVE['phone'], self.tr, self.status, self.stop, Path(self.tmp.name)))
        self.th.start()

    def tearDown(self):
        self.stop.set(); self.th.join(); self.tmp.cleanup()
        for s in (self.phone, self.app):
            s.shutdown(); s.server_close()
        server.LIVE.clear(); server.LIVE.update(self.old)
        server.Handler.log_message, live.POLL_S = self.log, self.poll

    def post(self, q, **headers):
        try:
            with urllib.request.urlopen(urllib.request.Request(f'{self.url}/api/control{q}', method='POST', headers=headers)) as r:
                return r.status, json.loads(r.read())
        except urllib.error.HTTPError as e:
            return e.code, json.loads(e.read())

    def until(self, cond, s=6.0):
        end = time.time() + s
        while time.time() < end and not cond():
            time.sleep(0.05)
        self.assertTrue(cond(), self.status)

    def play_then_pause(self):
        self.post('?cmd=start'); self.until(lambda: len(self.wins) > 5)
        self.post('?cmd=stop'); self.until(lambda: self.status['measuring'] is False)
        return len(self.wins)

    def test_play_and_pause(self):
        self.until(lambda: self.status.get('connected'))
        self.assertFalse(self.status['measuring'])
        self.assertEqual(self.post('?cmd=start')[0], 200)
        self.until(lambda: self.status['measuring'] and self.status['state']['mode'] == 'stop')
        self.assertEqual(self.post('?cmd=stop')[0], 200)
        self.until(lambda: not self.status['measuring'])
        self.until(lambda: list(Path(self.tmp.name).glob('*.zip')))          # the pause saved the recording
        self.assertEqual(Fake.cmds, ['start', 'stop'])                       # and nothing was cleared on the phone

    def test_resume_at_another_place(self):
        self.play_then_pause()
        time.sleep(0.5)
        n, Fake.mag_x, Fake.baro = len(self.wins), 50.0, 1000.2              # walked to another place while paused
        self.post('?cmd=start'); self.until(lambda: len(self.wins) > n + 8)
        self.assertTrue(all((w == 50.0).all() for w in self.wins[n:] if len(w)))   # nothing from before the pause
        self.assertIsNone(self.tr.state['riding'])                           # 0.2 hPa of weather in the pause is not a ride
        self.assertEqual(self.tr.state['floor'], 5)

    def test_floor_changed_during_the_pause(self):
        self.play_then_pause()
        Fake.baro = 1000.55
        self.post('?cmd=start'); self.until(lambda: self.tr.state['floor'] == 4)

    def test_errors(self):
        self.until(lambda: self.status.get('connected'))
        for q in ('', '?cmd=clear', '?cmd=set', '?cmd=start%26cmd%3Dclear'):
            self.assertEqual(self.post(q)[0], 400, q)
        self.assertEqual(self.post('?cmd=start', Origin='http://evil.example')[0], 403)     # another website must not start it
        self.assertEqual(self.post('?cmd=stop', Origin=self.url)[0], 200)
        self.assertEqual(Fake.cmds, ['stop'])
        Fake.refuse = True
        code, body = self.post('?cmd=start')
        self.assertEqual(code, 502); self.assertIn('refused', body['error'])
        server.LIVE['phone'].base = 'http://127.0.0.1:9'                     # phyphox in the background: its server is gone
        code, body = self.post('?cmd=start')
        self.assertEqual(code, 502); self.assertIn('front', body['error'])
        server.LIVE['phone'] = None
        self.assertEqual(self.post('?cmd=start')[0], 400)


if __name__ == '__main__':
    unittest.main()
