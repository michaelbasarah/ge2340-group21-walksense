#!/usr/bin/env python3
"""WalkSense upload server: open it on the phone, send a phyphox ZIP, get floor + steps + place.

  python server.py            # then open the printed http://<laptop-ip>:8000 on the phone
  python server.py --live http://<phone-ip> --device iPhone19,2 [--port 8000]   # live from phyphox (port 80, entry 86)
Phone and laptop must be on the same network (the phone's hotspot works best).
Anyone on that network can upload: use it on your own hotspot only.
"""
from __future__ import annotations

import argparse
import json
import re
import socket
import sys
import threading
import time
from http.server import BaseHTTPRequestHandler, ThreadingHTTPServer
from pathlib import Path
from urllib.parse import parse_qs, urlparse

import live
import search
import walksense as ws

HERE = Path(__file__).resolve().parent
UPLOADS = HERE / 'uploads'
STANDS_AFTER_S = 70.0   # an upload longer than one 60 s stop also lists its stands (entry 99)
MAX_UPLOAD = 40_000_000          # a 60 s iPhone stop is ~1 MB, a 4-phone S24 stop ~4 MB
LOCK = threading.Lock()
LABELS = {}
LIVE = {'tracker': None, 'status': {}, 'fix': None, 'phone': None}   # set by --live; fix = last place the live model lit (entry 93)
STATE = {'session': ws.Session(5), 'models': None}
NAME_OK = re.compile(r'^[a-z0-9_]{0,40}$')
STATIC = {'/map/floor5.png': 'image/png', '/map/floor4.png': 'image/png', '/map/places.json': 'application/json',
          '/map/floorplan.json': 'application/json', '/map/floorplan.js': 'text/javascript; charset=utf-8'}   # only these files


def places():
    return {f: sorted(set().union(*(m.places.get(f, []) for m in STATE['models'].values()))) for f in (5, 4)}


class Handler(BaseHTTPRequestHandler):
    def _send(self, code, body, ctype='application/json'):
        data = body if isinstance(body, bytes) else json.dumps(body).encode()
        self.send_response(code)
        self.send_header('Content-Type', ctype)
        self.send_header('Content-Length', str(len(data)))
        self.send_header('Cache-Control', 'no-store')
        self.send_header('X-Content-Type-Options', 'nosniff')
        self.end_headers()
        self.wfile.write(data)

    def _state(self):
        s = STATE['session']
        return {'floor': s.floor, 'tally': dict(s.tally), 'places': places(), 'labels': LABELS, 'history': s.history[-20:],
                'eval': _eval_summary(), 'fix': fix_info(tracked_place())}

    def do_GET(self):
        path = urlparse(self.path).path
        if path == '/':
            return self._send(200, (HERE / 'index.html').read_bytes(), 'text/html; charset=utf-8')
        if path in STATIC:
            return self._send(200, (HERE / path.lstrip('/')).read_bytes(), STATIC[path])
        if path == '/api/live':
            t = LIVE['tracker']
            if t is None:
                return self._send(200, {'enabled': False})
            with LOCK:
                fix = tracked_place()
            return self._send(200, {'enabled': True, 'device': t.device, 'model_note': t.model_note, **LIVE['status'],
                                    'fix': fix_info(fix)})
        if path == '/api/state':
            with LOCK:
                return self._send(200, self._state())
        if path == '/api/search/places':
            return self._send(200, search.place_options())
        if path in ('/api/search', '/api/route', '/api/nearest'):
            q = {k: v[0] for k, v in parse_qs(urlparse(self.path).query).items()}
            with LOCK:
                here = tracked_place()
            try:
                if path == '/api/route':           # GET /api/route?from=&to=&mode=   (graph ids; from empty = where I am)
                    return self._send(200, search.plan_route(q.get('from') or None, q.get('to', ''), q.get('mode'), here))
                if path == '/api/nearest':         # GET /api/nearest?type=toilet&from=&mode=&gender=
                    return self._send(200, search.nearest(q.get('type', 'toilet'), q.get('from') or None, q.get('mode'),
                                                          q.get('gender'), here))
                return self._send(200, search.search(q.get('q', ''), q.get('from') or None, here,       # may call Gemini: outside LOCK
                                                     q.get('mode'), q.get('gender'), q.get('qfrom') != '0'))
            except KeyError as e:
                return self._send(400, {'error': str(e.args[0]) if e.args else 'bad request'})
        self._send(404, {'error': 'not found'})

    def do_POST(self):
        u = urlparse(self.path)
        q = {k: v[0] for k, v in parse_qs(u.query).items()}
        if u.path == '/api/reset':
            floor = q.get('floor', '5')
            if floor not in ('4', '5'):
                return self._send(400, {'error': 'floor must be 4 or 5'})
            with LOCK:
                STATE['session'] = ws.Session(int(floor))
                LIVE['fix'] = None
                if LIVE['tracker'] is not None:
                    LIVE['tracker'].forget_point()
                return self._send(200, self._state())
        if u.path == '/api/floor':
            if q.get('floor') not in ('4', '5'):
                return self._send(400, {'error': 'floor must be 4 or 5'})
            with LOCK:
                STATE['session'].set_floor(int(q['floor']))
                if LIVE['tracker'] is not None:
                    LIVE['tracker'].set_floor(int(q['floor']))
                return self._send(200, self._state())
        if u.path == '/api/control':                        # Play / Pause in phyphox (entry 105)
            origin, phone = self.headers.get('Origin'), LIVE['phone']
            if origin and urlparse(origin).netloc != self.headers.get('Host'):
                return self._send(403, {'error': 'only this page may start or stop the phone'})
            if phone is None or q.get('cmd') not in ('start', 'stop'):
                return self._send(400, {'error': 'cmd must be start or stop, in live mode'})
            try:
                phone.control(q['cmd'])
            except RuntimeError as e:
                return self._send(502, {'error': f'{e}. Look at the phone.'})
            except (OSError, ValueError):
                return self._send(502, {'error': 'Cannot reach phyphox. Keep it open in front on the phone, remote access on.'})
            return self._send(200, {'ok': True})
        if u.path != '/api/upload':
            return self._send(404, {'error': 'not found'})
        kind, truth = q.get('kind', 'auto'), q.get('truth', '')
        if kind not in ('auto', 'stop', 'walk') or not NAME_OK.match(truth):
            return self._send(400, {'error': 'bad kind or place name'})
        try:
            n = int(self.headers.get('Content-Length', '0'))
        except ValueError:
            n = -1
        if not 0 < n <= MAX_UPLOAD:
            return self._send(413, {'error': f'upload must be a ZIP under {MAX_UPLOAD // 1_000_000} MB'})
        data = self.rfile.read(n)
        try:
            rec = ws.read_zip(data)
        except ValueError as e:
            return self._send(400, {'error': str(e)})
        except Exception:                                   # malformed CSV inside a valid ZIP
            return self._send(400, {'error': 'could not read the sensor files in this ZIP'})
        UPLOADS.mkdir(exist_ok=True)
        dev = re.sub(r'[^A-Za-z0-9,]', '', rec.get('device', ''))[:20] or 'unknown'
        (UPLOADS / f"{time.strftime('%Y%m%d-%H%M%S')}_{dev}.zip").write_bytes(data)   # keep every upload
        with LOCK:
            floor0 = STATE['session'].floor
            res = ws.analyse(rec, STATE['session'], STATE['models'], kind, truth)
            if res['kind'] == 'walk' or res['duration_s'] > STANDS_AFTER_S:     # entry 99: stands inside a longer recording
                res['stands'] = live.stands(rec, STATE['models'], rec.get('device', ''), floor0)
            with open(UPLOADS / 'log.jsonl', 'a', encoding='utf-8') as f:
                f.write(json.dumps({'time': time.strftime('%Y-%m-%d %H:%M:%S'), **res}) + '\n')
            return self._send(200, {'result': res, **self._state()})

    def log_message(self, fmt, *args):
        sys.stderr.write(f'{self.address_string()} {fmt % args}\n')


def tracked_place():
    """(floor, map key) of "Current location": the place the live model lights now; while walking, the last place it
    lit (entry 93: a route from Current location should not vanish at the first step); else the last uploaded stop."""
    t = LIVE['tracker']
    if t is not None:
        with t.lock:
            st = dict(t.state)
        p = st.get('point')                          # entry 103: the last confident place (locked while riding) or the arrival guess
        if p or st.get('floor_seq'):                 # after a floor change only the point counts: never a place on the old floor
            LIVE['fix'] = (p['floor'], p['place']) if p else None
            return LIVE['fix']
        if st.get('mode') == 'stop' and st.get('lit'):
            LIVE['fix'] = (st['floor'], st['lit'])
            return LIVE['fix']
        if LIVE['fix'] is not None:
            return LIVE['fix']
    for r in reversed(STATE['session'].history):
        if r.get('kind') == 'stop':
            return (r['floor'], r['lit']) if r.get('lit') else None
    return None


def fix_info(fix):
    """(floor, map key) -> {id, name, floor} for the page's "Current location" label, or None."""
    pid = search.MAP_TO_GRAPH.get(tuple(fix)) if fix else None
    return search.place_ref(pid) if pid else None


def _eval_summary():
    f = ws.out_file('eval')
    if not f.exists():
        return None
    e = json.loads(f.read_text())
    return {k: {'top1': v['top1'], 'top3': v['top3'], 'devices': v['devices']} for k, v in e['place'].items() if k.endswith(' xyz')}


def lan_ips():
    ips = set()
    try:
        for info in socket.getaddrinfo(socket.gethostname(), None, socket.AF_INET):
            ips.add(info[4][0])
    except OSError:
        pass
    return sorted(i for i in ips if not i.startswith('127.'))


def main(argv):
    ap = argparse.ArgumentParser(description='WalkSense upload / live server')
    ap.add_argument('--port', type=int, default=8000)
    ap.add_argument('--live', metavar='PHONE_URL', help='phyphox remote access address, e.g. http://192.168.137.23 (port 80 on our iPhones, entry 86)')
    ap.add_argument('--device', default='iPhone17,4', help='phone model for live mode (default iPhone17,4 = iPhone 16 Plus, '
                    "Tian's; the demo phone, Dicta's iPhone 18, is iPhone19,2: pass --device iPhone19,2)")
    ap.add_argument('--floor', type=int, choices=(4, 5), default=5, help='floor you start on')
    a = ap.parse_args(argv)
    port = a.port
    print(f'Training the place models on the recorded sessions ({", ".join(ws.SESSIONS)}) ...')
    STATE['models'] = ws.build_models()
    LABELS.update(ws.place_labels())
    STATE['session'] = ws.Session(a.floor)
    if a.live:
        phone = LIVE['phone'] = live.Phyphox(a.live)
        LIVE['tracker'] = live.LiveTracker(STATE['models'], a.device, a.floor)
        LIVE['tracker'].arrival = search.arrival
        threading.Thread(target=live.run, args=(phone, LIVE['tracker'], LIVE['status'], threading.Event()), daemon=True).start()
        print(f'Live: reading {phone.base} as {a.device}; {LIVE["tracker"].model_note}. Each phyphox play..pause is saved to {live.RECORDINGS}')
    g = search.gemini_status()
    print(f"Search: Gemini {g['model']} (key from .env)" if g['configured'] else
          'Search: no GEMINI_API_KEY in .env, so search answers offline (keyword, then fuzzy). See README.')
    srv = ThreadingHTTPServer(('0.0.0.0', port), Handler)
    print('Open one of these on the phone (same network):')
    for ip in lan_ips():
        print(f'  http://{ip}:{port}')
    print(f'  (this laptop: http://127.0.0.1:{port})   Ctrl+C to stop')
    if running_in_wsl():
        print('  WSL: the address above is WSL\'s internal one, a phone cannot open it. On the laptop use '
              f'http://127.0.0.1:{port}. For the phone, forward the port in Windows (admin PowerShell, README "Run it": '
              f'netsh interface portproxy ... listenport={port} ... connectaddress=<WSL IP>, plus a firewall rule) and open '
              f'http://<laptop hotspot address, usually 192.168.137.1>:{port}; or turn on WSL mirrored networking.')
    srv.serve_forever()


def running_in_wsl():
    try:
        return 'microsoft' in Path('/proc/version').read_text().lower()
    except OSError:
        return False


if __name__ == '__main__':
    main(sys.argv[1:])
