#!/usr/bin/env python3
"""Live mode: read phyphox's remote access while you walk, and guess the place at every stop.

  python live.py probe http://<phone-ip>     # first: check the laptop can read the phone (port 80 on our iPhones, entry 86)
  python server.py --live http://<phone-ip> --device iPhone19,2  # then: the map page updates live

phyphox REST calls used (from the official web interface's code, phyphox-webinterface/index.html):
  /get?<buf>=<last value of ref>%7C<ref>&<ref>=<last value>   -> only newer samples ("full" = all)
  response {"buffer": {name: {"buffer": [...], ...}}, "status": {"measuring", "session", ...}}
Buffer names are read from /config if the phone offers it (not confirmed in the docs we could
reach), otherwise common names are tried; `probe` shows what was found.

Rules (all checked on the 24-Nov iPhone data, PROCESS-LOG entry 26):
  standing = |acc| std over the last 3 s < 0.4 m/s^2 (stops 95% <= 0.29, walks >= 0.8)
  a stop is named once the last 3 s are still (3 s of stop gives the same top-1 as 10 s; entry 27)
  between stops the pressure is watched on every update, walking or standing: 0.40 hPa off the floor's reference switches
  the floor at once; while pressure moves (a ride) the point is locked (PROCESS-LOG entry 103)
  the floor is updated once per stop from its median pressure (27/27 and 26/26); under floor rule (d) (default,
  PROCESS-LOG 90) a stop without pressure, or one of the first stops after a 15-min gap, also asks the magnetic
  floor vote once it has lasted VOTE_AFTER_S (2 confident votes in a row switch the floor)
  while walking, a dot moves along the recorded corridors from the last named stop (route.py)
  phyphox play -> pause is saved as a phyphox-style ZIP in recordings/ (uploadable on the page)
"""
from __future__ import annotations

import io
import json
import sys
import threading
import time
import urllib.parse
import urllib.error
import urllib.request
import zipfile
from pathlib import Path

import numpy as np

import route
import walksense as ws
from pdr import count_steps

STILL_STD = 0.4        # m/s^2
MOTION_S = 1.0         # window for the still/moving test (entry 96; was 3 s). 1 s still: 98.6% / 99.8% of stop seconds, 0% of walk seconds (entry 61)
NAME_AFTER_S = 1.0     # seconds of stillness before the first place guess = a guess as soon as 1 s is still (entry 96; was 3 s)
LIT_AFTER_S = 3.0      # the red circle may light only after 3 s still (the tested 3 s rule); before that the guess shows unlit
WALK_CONFIRM_S = 1.0   # at a stop, motion must last 1 s before it counts as walking (one shuffle does not end the stop)
BARO_WAIT_S = 8.0      # a stop waits this long for the iPhone's late pressure (entry 28) before the no-pressure path
WALK_FLOOR = True      # pressure watch on every update, walking or standing (Session.watch_pressure, entry 103)
WATCH_S = 3.0          # it looks at the median of the last 3 s of pressure
RIDE_HPA = 0.08        # riding = that median moved more than this against the 3 s before it (Michael's live.rides limit)
LOCK_S = 8.0           # the point stays locked this long: ~3.3 s late pressure + WATCH_S + margin (entry 103)
CONNECTORS = {5: {'esca_down', 'lift_stairs5'}, 4: {'esca_up', 'lift_stairs5'}}   # places where a ride can start, per floor
ESCALATOR = {'up': (4, 'esca_up'), 'down': (5, 'esca_down')}   # where a ride that way starts (entry 106); the lift is kept if you stood there
ODD_DIST = None        # set below from out/odd_dist.json: nearest-training distance above it = 'not sure' (entry 99)
ODD_NOTE = ('compass reading unlike training here: hold the phone in your hand, flat, facing the door, '
            'away from the laptop or metal')
RESTART_S = 1.0        # phone time going back more than this = phyphox started a new play (clock at 0 again)
STALL_S = 2.0          # measuring but no new samples this long: ask for the full buffer (a new play is below the old 'last')
MAX_STOP_S = 60.0      # use at most the last 60 s of a stop (what the model was trained on)
VOTE_AFTER_S = 10.0    # floor rule (d): ask the magnetic floor vote once a stop has lasted 10 s (several 2 s windows)
POLL_S = 0.5
GAP_S = 5.0            # a break in the data (phyphox paused) ends the current stop or walk
KEEP_S = 180.0         # samples kept in memory
RECORDINGS = Path(__file__).resolve().parent / 'recordings'
SENSORS = ('acc', 'gyr', 'mag', 'baro')
CSV = {'acc': ('Accelerometer.csv', '"Time (s)","X (m/s^2)","Y (m/s^2)","Z (m/s^2)"'),
       'gyr': ('Gyroscope.csv', '"Time (s)","X (rad/s)","Y (rad/s)","Z (rad/s)"'),
       'mag': ('Magnetometer.csv', '"Time (s)","X (µT)","Y (µT)","Z (µT)"'),
       'baro': ('Barometer.csv', '"Time (s)","X (hPa)"')}
GUESSES = {'acc': ('acc_time', 'accX', 'accY', 'accZ'), 'gyr': ('gyr_time', 'gyrX', 'gyrY', 'gyrZ'),
           'mag': ('mag_time', 'magX', 'magY', 'magZ'), 'baro': ('baro_time', 'baro')}
KEYWORDS = {'acc': ('accel',), 'gyr': ('gyro',), 'mag': ('magnet',), 'baro': ('baro', 'pressure')}


# ============================================================================ phone
class Phyphox:
    def __init__(self, base, timeout=3.0):
        u = urllib.parse.urlparse(base if '://' in base else 'http://' + base)
        if u.scheme != 'http' or not u.hostname:
            raise ValueError('phyphox address must look like http://192.168.137.23 (add :port only if phyphox shows one)')
        self.base, self.timeout = f'http://{u.netloc}', timeout
        self.bufs, self.last = {}, {}

    def _json(self, path):
        with urllib.request.urlopen(self.base + path, timeout=self.timeout) as r:
            return json.loads(r.read().decode('utf-8', 'replace'))

    def discover(self):
        """sensor -> (time buffer, component buffers...). /config export sets, then inputs, then common names."""
        found = {}
        try:
            cfg = self._json('/config')
        except (urllib.error.HTTPError, ValueError):
            cfg = {}
        except OSError as e:                            # cannot reach the phone at all
            raise ConnectionError(f'cannot reach {self.base} ({getattr(e, "reason", e)}): same network? VPN off? phyphox remote access on?')
        for s in cfg.get('export', []) if isinstance(cfg, dict) else []:      # sets named like the ZIP's CSVs
            name = str(s.get('set', '')).lower()
            bufs = [str(x.get('buffer', '')) for x in s.get('sources', []) if isinstance(x, dict)]
            for sensor, keys in KEYWORDS.items():
                if sensor not in found and any(k in name for k in keys) and len(bufs) >= (2 if sensor == 'baro' else 4):
                    found[sensor] = tuple(bufs[:2] if sensor == 'baro' else bufs[:4])
        for inp in cfg.get('inputs', []) if isinstance(cfg, dict) else []:
            src, outs = str(inp.get('source', '')).lower(), {}
            for o in inp.get('outputs', []):
                if isinstance(o, dict):
                    outs.update({str(k): str(v) for k, v in o.items()})
            for sensor, keys in KEYWORDS.items():
                if sensor not in found and any(k in src for k in keys) and 't' in outs:
                    comps = [outs[c] for c in ('x', 'y', 'z') if c in outs] or [v for k, v in outs.items() if k != 't'][:1]
                    found[sensor] = (outs['t'], *comps)
        for sensor, names in GUESSES.items():                                  # last resort: try common names
            if sensor not in found:
                try:
                    r = self._get({n: 'full' for n in names})
                    if all(n in r['buffer'] for n in names):
                        found[sensor] = names
                except Exception:
                    pass
        self.bufs = found
        return found

    def _get(self, params):
        q = '&'.join(f'{urllib.parse.quote(k)}={v}' for k, v in params.items())
        return self._json('/get?' + q)

    def fetch(self):
        """New samples since the last call: {sensor: array (t, values...)}, status dict."""
        params = {}
        for sensor, (tb, *comps) in self.bufs.items():
            last = self.last.get(sensor)
            params[tb] = 'full' if last is None else repr(last)
            for c in comps:
                params[c] = 'full' if last is None else f'{last!r}%7C{urllib.parse.quote(tb)}'
        r = self._get(params)
        out = {}
        for sensor, (tb, *comps) in self.bufs.items():
            cols = [r['buffer'].get(n, {}).get('buffer', []) for n in (tb, *comps)]
            n = min(len(c) for c in cols)
            if n == 0:
                continue
            a = np.array([[np.nan if v is None else float(v) for v in c[-n:]] for c in cols]).T
            a = a[np.isfinite(a).all(1)]
            last = self.last.get(sensor)
            if last is not None:
                a = a[a[:, 0] > last]
            if len(a):
                out[sensor] = a
                self.last[sensor] = float(a[-1, 0])
        return out, r.get('status', {})

    def restart(self):
        self.last = {}


try:                                                  # written by odd_dist.py (entry 99); missing = guard off
    ODD_DIST = json.loads((ws.OUT / 'odd_dist.json').read_text())['odd_dist']
except (OSError, ValueError, KeyError):
    pass


# ============================================================================ tracker
class LiveTracker:
    def __init__(self, models, device='iPhone17,4', floor=5, graph=None):
        self.models, self.device = models, device
        self.model, self.model_note = ws.pick_model(models, device)
        self.session = ws.Session(floor, rule=ws.floor_rule_for(device))   # (d) for barometer phones (entry 90)
        self.data = {s: np.empty((0, 2 if s == 'baro' else 4)) for s in SENSORS}
        self.graph = route.build() if graph is None else graph
        self.anchor = None            # last named place (floor, place): where the walking dot starts
        self.dot = None
        self.still_since = None       # phone time the current stand started
        self.walk_since = None
        self.stop = None              # current stop: {'start', 'floor_done'}
        self.moving_since = None      # phone time the motion at a stop began (WALK_CONFIRM_S)
        self.point = None             # the last confident place (floor, place), or the arrival guess after a floor change
        self.point_guess = False      # True = arrival guess: nobody has lit a place on the new floor yet
        self.pending = None           # a different place lit while the point sits at a connector: (place, since)
        self.aim = None               # the escalator / lift on this floor that the route on the page uses (entry 106)
        self.toward = None            # the place the walking dot last headed to
        self.passed = None            # the place it passed just before (the dot can run a step too far, entry 111)
        self.before_ride = None       # (point, guess) to go back to if the ride changes no floor
        self.arrival = None           # function(point, new floor) -> place where you arrive, or None (set by server.py)
        self.floor_seq = 0            # counts floor changes: the page refreshes when it moves
        self.at_point = -np.inf       # phone time a stand last agreed with the point
        self.first = None             # first guess of a stand that a floor change cut in two (for scoring)
        self._clear_ride()
        self.keep_stops = 50          # stops kept in state (the page); replay keeps all to score them
        self.state = {'mode': 'waiting', 'steps': 0, 'still_s': 0.0, 'top3': [], 'lit': None,
                      'floor': floor, 'floor_note': '', 'stops': [], 'now': None,
                      'riding': None, 'locked': False, 'point': None, 'floor_seq': 0}
        self.lock = threading.Lock()

    def set_floor(self, floor):
        with self.lock:
            before = self.session.floor
            self.session.set_floor(floor)
            b = self.data['baro']                       # "I'm on 4F / 5F": the pressure now is this floor's reference
            if len(b):
                self.session.recent = [float(np.median(b[b[:, 0] > b[-1, 0] - WATCH_S, 1]))]
            if floor != before:
                self._floor_changed(float(self.data['acc'][-1, 0]) if len(self.data['acc']) else 0.0)
            fresh = self.fresh_from
            self._clear_ride()                          # set by hand: nothing to settle
            self.fresh_from = fresh
            self.state.update(floor=floor, floor_note=f'floor set by hand to {floor}F')
            self._publish(0.0)

    def forget_point(self):
        with self.lock:
            self.point, self.pending = None, None
            self.state['point'] = None

    def _clear_ride(self):
        self.ride = self.ride_done = None    # 'up' / 'down' while pressure moves; ride_done = the way that already switched
        self.before_ride = self.toward = self.passed = None
        self.lock_until = 0.0                # phone time until which the point stays locked after a ride
        self.settle_until = 0.0              # phone time (pressure) until which the new floor's reference follows the ride
        self.fresh_from = -np.inf            # a stand never starts before this (the last floor change)

    def _floor_changed(self, now):
        """The floor just changed: forget the ride's samples (a stand starts now), point = where you arrive (a guess)."""
        old, stops = self.point, self.state['stops']
        if stops and self.still_since is not None and stops[-1]['t'] == round(self.still_since, 1):
            self.first = (stops[-1]['first'], stops[-1]['first_s'])      # this stand goes on, on the new floor: no second entry
            self.state['stops'] = stops[:-1]
        self.still_since = self.walk_since = self.stop = self.moving_since = self.dot = self.anchor = None
        self.pending, self.ride_done, self.ride, self.lock_until = None, self.ride, None, 0.0
        self.before_ride = self.toward = self.passed = self.aim = None
        self.fresh_from, self.settle_until = now, now + LOCK_S
        place = self.arrival(old, self.session.floor) if self.arrival and old else None
        self.point, self.point_guess = ((self.session.floor, place) if place else None), bool(place)
        self.floor_seq += 1
        self.state.update(top3=[], lit=None, dot=None, steps=0, still_s=0.0)

    def _armed(self):
        """The point is a confident place where a ride can start."""
        return bool(WALK_FLOOR and self.point and not self.point_guess and self.point[0] == self.session.floor
                    and self.point[1] in CONNECTORS[self.session.floor])

    def _reach(self, now):
        """A stand begins. The route changes floor here and the walking dot was going there: the point locks to the
        escalator now, seconds before the pressure can show a ride (entry 106). Another place has to last LOCK_S."""
        if self.aim and self.aim in (self.toward, self.passed) and self.aim in CONNECTORS[self.session.floor]:
            self.point, self.point_guess, self.pending, self.at_point = (self.session.floor, self.aim), False, None, now

    def _board(self, way):
        """The pressure shows a ride: the point goes to the escalator that goes this way, unless you stood at the lift."""
        here = ESCALATOR[way]
        if here[0] != self.session.floor or self.before_ride or (self.point and self.point[1] == 'lift_stairs5')                 or 'lift_stairs5' in (self.toward, self.passed, self.aim):
            return
        self.before_ride = (self.point, self.point_guess)
        self.point, self.point_guess = here, False

    def _publish(self, now):
        p = self.point
        leaving = self._armed() and 0 <= now - self.at_point < LOCK_S     # just left an escalator / lift: maybe riding
        self.state.update(riding=self.ride, locked=bool(self.ride or now < self.lock_until or self.pending or leaving), floor_seq=self.floor_seq,
                          point={'floor': p[0], 'place': p[1], 'guess': self.point_guess} if p else None)

    def _propose(self, place, now):
        """A stand lit this place. It becomes the point, except next to a ride: from an escalator or lift a different
        place waits LOCK_S, because a ride shows in the pressure only 5 to 7 s after it starts."""
        new = (self.session.floor, place)
        if self._armed() and new != self.point:
            self.pending = (new, self.pending[1] if self.pending else now)     # one wait, also if the model flips between places
            return
        self.point, self.point_guess, self.pending = new, False, None

    def restarted(self, chunk):
        """True if this chunk's clock went back: phyphox started a new play (entry 99)."""
        return 'acc' in chunk and len(chunk['acc']) and len(self.data['acc'])             and chunk['acc'][0, 0] < self.data['acc'][-1, 0] - RESTART_S

    def reset_data(self):
        """Forget the samples of the previous play; keep the floor, the last place and the stop history."""
        self.data = {s: np.empty((0, 2 if s == 'baro' else 4)) for s in SENSORS}
        self.still_since = self.walk_since = self.stop = self.moving_since = self.dot = self.pending = None
        self.at_point = -np.inf
        self._clear_ride()                              # its times are on the old play's clock

    def add(self, chunk):
        with self.lock:
            if self.restarted(chunk):                   # entry 99: old samples overlapped the new play's clock
                self.reset_data()
            if 'acc' in chunk and len(self.data['acc']) and chunk['acc'][0, 0] - self.data['acc'][-1, 0] > GAP_S:
                self.still_since = self.walk_since = self.stop = None
            for s, a in chunk.items():
                self.data[s] = np.vstack([self.data[s], a])
            now = max((self.data[s][-1, 0] for s in SENSORS if len(self.data[s])), default=None)
            if now is not None:
                for s in SENSORS:
                    self.data[s] = self.data[s][self.data[s][:, 0] >= now - KEEP_S]

    def _window(self, t0, t1):
        return {s: self.data[s][(self.data[s][:, 0] >= t0) & (self.data[s][:, 0] <= t1)] for s in SENSORS}

    def _guess(self, win, floor):
        """Place top-3 of the stand so far: the app's visit answer (mean over 2 s windows) once 2 s exist, before that
        the mean magnetic x/y/z of the stand fed to the same kNN (the 1 s estimate of entry 61)."""
        self.odd = False
        if self.model is None or floor not in self.model.models or len(win['mag']) < 5:
            return []
        if ODD_DIST is not None and self.model.kind == 'xyz':
            self.odd = bool(self.model.nearest(win['mag'][:, 1:4].mean(0), floor)[0] > ODD_DIST)
        if win['mag'][-1, 0] - win['mag'][0, 0] >= ws.WINDOW_S:
            t3 = self.model.top3(win, floor, trim=0.0)
            if t3:
                return t3
        m = self.model.models[floor]
        p = m.predict_proba(win['mag'][:, 1:4].mean(0)[None, :])[0]
        return [(str(m.classes_[i]), round(float(p[i]), 3)) for i in np.argsort(-p)[:3]]

    def _watch_pressure(self, now):
        """Every update, walking or standing: is pressure moving (a ride), and has it moved a floor? Returns the floor
        tracker's note when the floor just changed, '' otherwise."""
        s, b = self.session, self.data['baro']
        if len(b) == 0 or (s.rule == 'd' and self.device in ws.BARO_IGNORED) or now - b[-1, 0] > 2 * LOCK_S:
            self.ride = None                                    # no pressure, or it stopped coming
            return ''
        t_b = float(b[-1, 0])
        new, old = b[b[:, 0] > t_b - WATCH_S, 1], b[(b[:, 0] > t_b - 2 * WATCH_S) & (b[:, 0] <= t_b - WATCH_S), 1]
        if len(new) < 2:
            return ''
        p, way = float(np.median(new)), None
        if len(old) >= 2 and abs(p - float(np.median(old))) > RIDE_HPA:
            way = 'down' if p > float(np.median(old)) else 'up'
        if way and way != self.ride_done:
            self.ride, self.ride_done, self.pending, self.lock_until = way, None, None, now + LOCK_S
            self._board(way)
        else:
            self.ride = None
            if not way:
                self.ride_done = None
        if t_b < self.settle_until and s.recent:                # the ride may still be ending: the reference follows it
            r = float(np.median(s.recent))
            s.recent = [max(r, p) if s.floor == 4 else min(r, p)]
        return s.watch_pressure(p, t_b)

    def update(self):
        with self.lock:
            acc = self.data['acc']
            if len(acc) < 50:
                return dict(self.state)
            now = float(acc[-1, 0])
            recent = acc[acc[:, 0] >= now - MOTION_S]
            moving = bool(np.linalg.norm(recent[:, 1:4], axis=1).std() >= STILL_STD)
            st = self.state
            st['now'] = round(now, 1)
            self.moving_since = (self.moving_since if self.moving_since is not None else now) if moving else None
            note = self._watch_pressure(now) if WALK_FLOOR else ''
            if note:                                            # escalator, stairs or lift: the new floor at once
                self._floor_changed(now)
                st.update(floor=self.session.floor, floor_note=note)
            if self.pending and not self.ride and now >= self.lock_until and now - self.pending[1] >= LOCK_S:
                self.point, self.point_guess, self.pending = self.pending[0], False, None      # no ride came: move on
            locked = bool(self.ride or now < self.lock_until)
            if self.before_ride and not locked:                 # the ride changed no floor: it was not one
                (self.point, self.point_guess), self.before_ride = self.before_ride, None
            self._publish(now)
            if moving and self.stop is not None and self.moving_since is not None and now - self.moving_since < WALK_CONFIRM_S:
                moving = False                                  # one shuffle at a stop: still the same stop
            if moving:
                if self.stop is not None or self.walk_since is None:
                    self.walk_since, self.stop, self.first, self.toward, self.passed = now, None, None, None, None
                    self.dot = route.Dot(self.graph, *self.anchor) if self.anchor and self.anchor[0] == self.session.floor else None
                self.still_since = None
                w = acc[acc[:, 0] >= self.walk_since]
                steps = int(count_steps(w[:, 0], np.linalg.norm(w[:, 1:4], axis=1))[0]) if len(w) > 200 else 0   # < 2 s: too short to count
                dot = None
                if self.dot is not None:
                    h = route.heading(acc[acc[:, 0] > now - route.HEAD_S], self.data['mag'][self.data['mag'][:, 0] > now - route.HEAD_S])
                    pos = self.dot.update(steps, h)
                    self.toward = pos[1] if pos else None
                    self.passed = pos[0] if pos and pos[0] != self.anchor[1] else None     # not the place you set off from
                    xy = self.dot.xy(pos) if pos else None
                    if xy:
                        dot = {'x': round(xy[0], 1), 'y': round(xy[1], 1), 'floor': self.dot.floor, 'from': pos[0], 'to': pos[1]}
                st.update(mode='walking', still_s=0.0, steps=steps, dot=None if st['locked'] else dot)
                return dict(st)
            if self.still_since is None:
                self.still_since = max(now - MOTION_S, self.fresh_from)    # the whole last MOTION_S were already still
                self._reach(now)
                self._publish(now)
            st['still_s'] = round(now - self.still_since, 1)
            if now - self.still_since < NAME_AFTER_S:
                st['mode'] = 'standing'
                return dict(st)
            win = self._window(max(self.still_since, now - MAX_STOP_S), now)
            if self.stop is None:
                self.stop = {'start': self.still_since, 'floor_done': False}
            if not self.stop['floor_done'] and not self.ride:   # floor once per stop, once its pressure has arrived (not mid-ride)
                before = self.session.floor
                p = win['baro'][:, 1] if len(win['baro']) else None
                ignored = self.session.rule == 'd' and self.device in ws.BARO_IGNORED
                waited = now - self.still_since >= BARO_WAIT_S or self.device in ws.NO_BAROMETER
                if p is not None and len(p) and not ignored:
                    note = self.session.pressure_step(float(np.median(p)), float(np.median(p)), now, 0.0, is_stop=True)
                elif ignored or waited:
                    self.session.pressure_step(None, None, now, 0.0, is_stop=True)    # (d): this stop may ask the vote
                    note = ws.BARO_IGNORED[self.device] if ignored else 'no barometer data: floor kept'
                else:
                    note = None
                    st['floor_note'] = 'checking the floor (waiting for pressure)'
                if note is not None:
                    self.stop['floor_done'] = True
                    st.update(floor=self.session.floor, floor_note=note)
                    if self.session.floor != before:
                        self._floor_changed(now)
                        self._publish(now)
                        st['mode'] = 'standing'
                        return dict(st)
            if self.session.vote_pending and now - self.still_since >= VOTE_AFTER_S and len(win['mag']) >= 20:
                v = self.model.vote_floor(win, trim=0.0) if self.model else None      # once per stop
                before = self.session.floor
                note = self.session.apply_vote(*v) if v else ''
                self.session.vote_pending = False
                if note:
                    st.update(floor=self.session.floor, floor_note=note)
                if self.session.floor != before:                # the stand was on this floor all along: keep its samples
                    keep = (self.still_since, self.stop)
                    self._floor_changed(now)
                    self._clear_ride()
                    self.still_since, self.stop = keep
            if locked:                                          # riding, or just after a ride that changed nothing
                st['mode'] = 'stop'
                return dict(st)
            top3 = self._guess(win, self.session.floor)
            if top3:
                lit = top3[0][0] if top3[0][1] >= ws.LIGHT_P and now - self.still_since >= LIT_AFTER_S and not self.odd else None
                if lit:
                    self._propose(lit, now)
                if self.point == (self.session.floor, top3[0][0]):
                    self.at_point, self.pending = now, None
                self._publish(now)
                st.update(mode='stop', top3=top3, lit=lit if self.point == (self.session.floor, lit) else None, dot=None,
                          note=ODD_NOTE if self.odd else '')
                self.anchor = (self.session.floor, top3[0][0])
                rec = {'t': round(self.still_since, 1), 'floor': self.session.floor, 'top3': top3, 'lit': lit, 'odd': self.odd}
                if st['stops'] and st['stops'][-1]['t'] == rec['t']:
                    rec['first'], rec['first_s'] = st['stops'][-1].get('first', top3), st['stops'][-1].get('first_s')
                    st['stops'][-1] = rec
                else:
                    rec['first'], rec['first_s'] = self.first or (top3, round(now - self.still_since, 1))   # the first guess and its still seconds, for scoring
                    self.first = None
                    st['stops'] = (st['stops'] + [rec])[-self.keep_stops:]
            return dict(st)


def stands(rec, models, device, floor):
    """An uploaded recording with walking and standing (entry 99): stream it through LiveTracker like the phone
    would and list every stand of 1 s or more with its place guess."""
    tr = LiveTracker(models, device, floor, graph={})
    tr.keep_stops = 10 ** 6
    end = max(rec[s][-1, 0] for s in SENSORS if s in rec and len(rec[s]))
    t0 = min(rec[s][0, 0] for s in SENSORS if s in rec and len(rec[s]))
    for t in np.arange(t0, end + POLL_S, POLL_S):
        tr.add({s: rec[s][(rec[s][:, 0] > t - POLL_S) & (rec[s][:, 0] <= t)] for s in SENSORS
                if s in rec and ((rec[s][:, 0] > t - POLL_S) & (rec[s][:, 0] <= t)).any()})
        tr.update()
    out = []
    for i, s in enumerate(tr.state['stops']):
        nxt = tr.state['stops'][i + 1]['t'] if i + 1 < len(tr.state['stops']) else end
        out.append({'t': round(s['t'] - t0, 1), 'floor': s['floor'], 'top3': s['top3'], 'lit': s['lit'], 'odd': s.get('odd', False),
                    'until': round(min(nxt, end) - t0, 1)})
    return out


def save_recording(parts, device, started, folder=RECORDINGS):
    """Samples from one phyphox play..pause -> folder/<time>.zip, laid out like a phyphox export."""
    data = {s: np.vstack(v) for s, v in parts.items() if v}
    if 'acc' not in data or len(data['acc']) < 50:
        return None
    folder.mkdir(parents=True, exist_ok=True)
    path = folder / (time.strftime('%Y%m%d-%H%M%S', time.localtime(started)) + '.zip')
    t0 = min(a[0, 0] for a in data.values())
    with zipfile.ZipFile(path, 'w', zipfile.ZIP_DEFLATED) as z:
        for s, a in data.items():
            buf = io.StringIO(); buf.write(CSV[s][1] + '\n'); np.savetxt(buf, a, delimiter=',', fmt='%.9E')
            z.writestr(CSV[s][0], buf.getvalue())
        z.writestr('meta/device.csv', f'"property","value"\n"deviceModel","{device}"\n')
        z.writestr('meta/time.csv', f'"event","experiment time","system time"\n"START",{t0!r},{started!r}\n')
    return {'file': f'recordings/{path.name}', 'seconds': round(float(data['acc'][-1, 0] - data['acc'][0, 0]), 1)}


def run(phone: Phyphox, tracker: LiveTracker, status: dict, stop_event: threading.Event, record_to=RECORDINGS):
    """Poll loop for a background thread. status gets 'connected', 'measuring', 'error', 'buffers',
    'recording' and 'last_recording' (each phyphox play..pause is saved to record_to)."""
    session, rec, started, quiet = None, None, None, 0.0

    def flush():
        nonlocal rec
        if rec is not None:
            saved = save_recording(rec, tracker.device, started, record_to)
            if saved:
                status['last_recording'] = saved
        rec = None

    while not stop_event.is_set():
        try:
            if not phone.bufs:
                status['buffers'] = {k: list(v) for k, v in phone.discover().items()}
                if not {'acc', 'mag'} <= set(phone.bufs):
                    raise RuntimeError('phyphox experiment has no accelerometer/magnetometer buffers we can find')
            chunk, s = phone.fetch()
            if s.get('session') not in (None, session):         # measurement cleared/restarted on the phone
                if session is not None:
                    phone.restart(); flush()
                session = s.get('session')
            elif tracker.restarted(chunk):                      # a full refetch (STALL_S) came back starting earlier
                old_end = float(tracker.data['acc'][-1, 0])
                if chunk['acc'][-1, 0] > old_end:               # same play, the network was only slow: keep the new part
                    chunk = {k: v[v[:, 0] > old_end] for k, v in chunk.items() if (v[:, 0] > old_end).any()}
                else:                                           # entry 99: a new play, clock back at 0 (same session id)
                    flush()
            measuring = bool(s.get('measuring'))
            quiet = quiet + POLL_S if measuring and 'acc' not in chunk else 0.0
            if quiet >= STALL_S:                                # entry 99: a new play's samples sit below the old 'last'
                phone.restart(); quiet = 0.0
            if measuring and rec is None:
                rec, started = {k: [] for k in SENSORS}, time.time()
            if rec is not None:
                for k, a in chunk.items():
                    rec[k].append(a)
            if not measuring:
                flush()
            tracker.add(chunk)
            status.update(connected=True, measuring=measuring, recording=rec is not None, error='', state=tracker.update())
        except Exception as e:
            status.update(connected=False, error=f'{type(e).__name__}: {e}'[:200])
        stop_event.wait(POLL_S)
    flush()                                             # server stopping mid-measurement: keep what we have


def probe(url):
    p = Phyphox(url)
    print('Reading', p.base, '...')
    found = p.discover()
    for s in SENSORS:
        print(f'  {s:5} -> {found.get(s, "NOT FOUND")}')
    chunk, status = p.fetch()
    print('status:', status)
    for s, a in chunk.items():
        print(f'  {s:5}: {len(a)} samples, last t = {a[-1, 0]:.2f} s, last values = {np.round(a[-1, 1:], 3).tolist()}')
    if not {'acc', 'mag'} <= set(found):
        print('Missing buffers: send the output of http://<phone>/config (the same address as above + /config) so the names can be added.')


# ============================================================================ checks on recorded data
def _stream(session):
    """One session's iPhone recordings laid end to end on the real clock (no overlaps), like a live phone."""
    rows = sorted((r for r in ws.manifest(session) if r['phone'] == 'iphone'), key=lambda r: ws.hk_epoch(r['start_hk']))
    t_first, parts, truth, prev_end = ws.hk_epoch(rows[0]['start_hk']), {s: [] for s in SENSORS}, [], -1.0
    for r in rows:
        rec = ws.read_folder(ws.session_dir(session) / 'clean' / r['folder'] / 'iphone', r['device'])
        have = [s for s in SENSORS if s in rec and len(rec[s])]           # 25 night: some takes have no barometer
        start = min(rec[s][0, 0] for s in have)
        t0 = max(ws.hk_epoch(r['start_hk']) - t_first, prev_end + 0.5)     # manifest start times can overlap by a few s
        prev_end = t0 + max(rec[s][-1, 0] for s in have) - start
        for s in have:
            a = rec[s].copy(); a[:, 0] += t0 - start; parts[s].append(a)
        if r['type'] == 'stop':
            truth.append((int(r['floor']), ws.MERGE.get(r['node'], r['node']), t0))
    return {s: np.vstack(parts[s]) for s in SENSORS if parts[s]}, truth, int(rows[0]['floor'])


def replay(session, device, models, rule=None, baro_lag=0.0):
    """Stream a recorded session through LiveTracker in 0.5 s steps and score every recorded stop.
    baro_lag: pressure reaches the tracker this many seconds after acc/mag (the real iPhone does, entry 28)."""
    stream, truth, floor = _stream(session)
    tr = LiveTracker(models, device, floor, graph={})
    tr.keep_stops = 10 ** 6                  # entry 96: with 1 s stands a session can pass 50 stops
    if rule:
        tr.session.rule = rule
    end = max(a[-1, 0] for a in stream.values())
    for t in np.arange(0, end + baro_lag + 1, POLL_S):
        ch = {}
        for s, a in stream.items():
            lag = baro_lag if s == 'baro' else 0.0
            m = (a[:, 0] > t - POLL_S - lag) & (a[:, 0] <= t - lag)
            if m.any():
                ch[s] = a[m]
        tr.add(ch)
        tr.update()
    stops, res = tr.state['stops'], dict(found=0, floor=0, top1=0, first_top1=0, top3=0, lit=0, lit_right=0)
    for f, node, ts in truth:
        d = next((s for s in stops if ts - 5 <= s['t'] <= ts + 50), None)
        if d is None:
            continue
        res['found'] += 1; res['floor'] += d['floor'] == f; res['top1'] += d['top3'][0][0] == node
        res['first_top1'] += bool(d.get('first')) and d['first'][0][0] == node
        res['top3'] += node in [p for p, _ in d['top3']]
        if d['lit']:
            res['lit'] += 1; res['lit_right'] += d['lit'] == node
    res['extra_stops'] = sum(not any(ts - 5 <= s['t'] <= ts + 50 for *_, ts in truth) for s in stops)
    return {'n_stops': len(truth), **res}


def check():
    """Every number behind the live rules -> out/live_checks.json (PROCESS-LOG entry 26)."""
    models, out = ws.build_models(), {}
    motion = {}
    for s in ws.SESSIONS:                         # 10 s windows: |acc| std and steps, stops vs walks
        stds = {'stop': [], 'walk': []}
        for r in ws.manifest(s):
            if r['phone'] != 'iphone':
                continue
            acc = ws.read_folder(ws.session_dir(s) / 'clean' / r['folder'] / 'iphone', r['device'])['acc']
            t, a = acc[:, 0], np.linalg.norm(acc[:, 1:4], axis=1)
            for t0 in np.arange(t[0] + 3, t[-1] - 10, 5):
                w = (t >= t0) & (t < t0 + 10)
                if w.sum() >= 500:
                    stds[r['type']].append(float(a[w].std()))
        motion[s] = {k: {'n_windows': len(v), 'std_p5_p50_p95': np.round(np.percentile(v, [5, 50, 95]), 3).tolist()}
                     for k, v in stds.items() if v}
    out['acc_std_10s_windows'] = motion
    standing = {}
    st = {s: ws.training_stops(sessions=(s,), phone='iphone') for s in ws.SESSIONS}
    pairs = [(tr, te) for tr in ws.SESSIONS for te in ws.SESSIONS if tr != te]     # every ordered pair of sessions
    for tr, te in pairs:
        m = ws.PlaceModel(st[tr])
        for secs in (3, 6, 10, 60):               # place guess from the first N s of each held-out stop
            ok = 0
            for s in st[te]:
                t0 = s['rec']['mag'][0, 0] + ws.TRIM_S
                win = {k: s['rec'][k][(s['rec'][k][:, 0] >= t0) & (s['rec'][k][:, 0] < t0 + secs)] for k in ('mag', 'acc')}
                ok += m.top3(win, s['floor'], trim=0.0)[0][0] == s['place']
            standing[f'{tr}->{te} {secs}s'] = f'{ok}/{len(st[te])}'
    out['top1_by_standing_time'] = standing
    out['walking_dot'] = {f'{tr}->{te}': route.evaluate(tr, te) for tr, te in pairs}
    out['live_replay'] = {f'{s} streamed, model {d}': replay(s, d, models)
                          for s, d in (('sesi1', 'iPhone17,4'), ('sesi2', 'iPhone19,2')) if s in ws.SESSIONS}
    if '25nov' in ws.SESSIONS:                    # the 25-Nov iPhone (iPhone19,2) as a held-out stream
        out['live_replay']['25nov streamed, model iPhone17,4'] = replay('25nov', 'iPhone17,4', models)
        for held, other in (('sesi1', '25nov'), ('25nov', 'sesi1')):       # same handset, other session only
            if held in ws.SESSIONS:
                out['live_replay'][f'{held} streamed, model iPhone19,2 from {other} only'] = replay(
                    held, 'iPhone19,2', {'iPhone19,2': ws.PlaceModel(ws.training_stops(sessions=(other,), device='iPhone19,2'))})
    if '25night' in ws.SESSIONS:                  # Dicta's pressure dropout (entries 74, 90): floor rule per stop, held-out model
        m = {'iPhone19,2': ws.PlaceModel(ws.training_stops(sessions=('sesi1', '25nov'), device='iPhone19,2'))}
        for rule in ws.FLOOR_RULES:
            out['live_replay'][f'25night streamed, model iPhone19,2 from sesi1+25nov, floor rule {rule}'] = replay(
                '25night', 'iPhone19,2', m, rule=rule)
    ws.OUT.mkdir(exist_ok=True)
    ws.out_file('live_checks').write_text(json.dumps(out, indent=1))
    return out


if __name__ == '__main__':
    if len(sys.argv) == 3 and sys.argv[1] == 'probe':
        probe(sys.argv[2])
    elif sys.argv[1:] == ['check']:
        print(json.dumps(check(), indent=1))
    else:
        print(__doc__)
