#!/usr/bin/env python3
"""Real floor changes on the iPhone 18 Pro replayed through the live code, pressure arriving late (PROCESS-LOG entry 103).

    python replay_rides.py [name]      -> out/<name>.json   (default rides_2026-11-30; a few minutes)

Data (none of it is training data; the model is the app's iPhone19,2 model):
- the 28-Nov night plays with a floor change (entry 100): 231922 (down, up), 232733 (down), 233055 (up, so it starts on 4F)
- Michael's 27-Nov capture with 4 rides, read from the branch origin/fix/live-ip18 with `git show` (nothing checked out)
- the 4 night plays without a floor change: any switch or ride state there is a false one
Every play is streamed in POLL_S steps with pressure BARO_LAG s late. A ride is found in the pressure alone (rides(),
from Michael's live.py, 81a4985). Reported per ride: when the floor switches, and from 5 s before the ride to 10 s after
its end what the page would draw (shown()): seconds without any point, and every change of the drawn place.
No truth about the places exists for these plays, so no place accuracy is given.
"""
import gzip
import json
import subprocess
import sys
from pathlib import Path

import numpy as np

import live
import walksense as ws

HERE = Path(__file__).resolve().parent
NIGHT = HERE.parent / 'live-trial-2026-11-28' / 'recordings-night'
CAPTURE = 'phase2/new/live-walk/evidence/2026-11-27_ip18_rides/full_1830/'
BRANCH, DEVICE = 'origin/fix/live-ip18', 'iPhone19,2'
BARO_LAG = 3.3            # s; newest pressure behind newest acc at the end of the night plays: 3.0 to 3.6 s
RIDES = [('20261128-231922.zip', 5), ('20261128-232733.zip', 5), ('20261128-233055.zip', 4)]
NO_RIDES = ['20261128-231419.zip', '20261128-231758.zip', '20261128-233037.zip', '20261128-233743.zip']


def night(name):
    rec = ws.read_zip((NIGHT / name).read_bytes())
    return {s: rec[s][np.argsort(rec[s][:, 0], kind='stable')] for s in live.SENSORS if s in rec and len(rec[s])}


def capture():
    def show(f):
        return subprocess.run(['git', 'show', f'{BRANCH}:{CAPTURE}{f}'], cwd=HERE.parents[2], capture_output=True, check=True).stdout
    sets, raw, parts, i = {}, gzip.decompress(show('get_responses.bin.gz')), {}, 0
    for s in json.loads(show('config.json'))['export']:
        for sensor, keys in live.KEYWORDS.items():
            if any(k in s['set'].lower() for k in keys):
                sets[sensor] = [x['buffer'] for x in s['sources']]
    while i < len(raw):
        j = raw.index(b'\n', i)
        n = int(raw[i:j].decode().split('\t')[2])
        body = json.loads(raw[j + 1:j + 1 + n])
        i = j + 1 + n + 1
        for sensor, names in sets.items():
            cols = [body['buffer'].get(b, {}).get('buffer', []) for b in names]
            m = min(len(c) for c in cols)
            if m:
                a = np.array([[np.nan if v is None else float(v) for v in c[-m:]] for c in cols]).T
                parts.setdefault(sensor, []).append(a[np.isfinite(a).all(1)])
    return {s: np.vstack(v) for s, v in parts.items()}


def rides(baro, half=3.0, rate=0.08, min_hpa=0.4):
    """Michael's live.rides (81a4985): [(start, end, hPa)], hPa > 0 = down."""
    t, p, out, i = baro[:, 0], baro[:, 1], [], 0

    def med(m):
        return float(np.median(p[m])) if m.any() else np.nan
    mv = np.array([abs(med((t > x) & (t <= x + half)) - med((t >= x - half) & (t < x))) > rate for x in t])
    while i < len(t):
        if not mv[i]:
            i += 1
            continue
        j = i
        while j + 1 < len(t) and mv[j + 1]:
            j += 1
        d = med((t > t[j]) & (t <= t[j] + half)) - med((t >= t[i] - half) & (t < t[i]))
        if abs(d) >= min_hpa:
            out.append((float(t[i]), float(t[j]), round(d, 2)))
        i = j + 1
    return out


def shown(st, last):
    """What the page draws for this state: (floor, place or 'dot'), None = nothing. last = what it drew before."""
    if 'point' in st:                                   # entry 103: the tracker owns the point
        p = st['point']
        if st['mode'] == 'walking' and st.get('dot') and not st.get('locked'):
            return (st['dot']['floor'], 'dot')
        if st['mode'] == 'stop' and st['top3'] and not st.get('locked') and not (p and p['guess'] and not st['lit']):
            return (st['floor'], st['top3'][0][0])
        return (p['floor'], p['place']) if p else None
    if st['mode'] == 'stop':
        return (st['floor'], st['top3'][0][0]) if st['top3'] else None
    if st['mode'] == 'walking':
        return (st['dot']['floor'], 'dot') if st.get('dot') else None
    return last


def stream_through(tr, stream, lag=BARO_LAG):
    """(time, state) every POLL_S, as the poll loop would see it."""
    t0, end = min(a[0, 0] for a in stream.values()), max(a[-1, 0] for a in stream.values())
    for t in np.arange(t0, end + live.POLL_S, live.POLL_S):
        ch = {}
        for s, a in stream.items():
            late = lag if s == 'baro' else 0.0
            i, j = np.searchsorted(a[:, 0], [t - live.POLL_S - late, t - late], side='right')
            if j > i:
                ch[s] = a[i:j]
        tr.add(ch)
        yield float(t), tr.update()


def play(stream, floor, models, arrival=None):
    tr = live.LiveTracker(models, DEVICE, floor)
    if hasattr(tr, 'arrival'):
        tr.arrival = arrival
    rows, last, prev, changes = [], None, floor, []
    for t, st in stream_through(tr, stream):
        last = shown(st, last)
        rows.append((t, last, st.get('riding'), bool(st.get('locked'))))
        if st['floor'] != prev:
            changes.append({'t': round(t, 1), 'from': prev, 'to': st['floor'], 'mode': st['mode'], 'note': st['floor_note']})
            prev = st['floor']
    out = {'start_floor': floor, 'seconds': round(rows[-1][0] - rows[0][0], 1), 'floor_changes': changes, 'rides': [],
           'riding_seconds': round(sum(r[2] is not None for r in rows) * live.POLL_S, 1),
           'locked_seconds': round(sum(r[3] for r in rows) * live.POLL_S, 1)}
    found = rides(stream['baro'])
    for k, (a, z, d) in enumerate(found):
        want, nxt = 4 if d > 0 else 5, found[k + 1][0] if k + 1 < len(found) else np.inf
        c = next((x for x in changes if a - 1 <= x['t'] < nxt), None)      # up to the next ride: later = missed
        w = [r for r in rows if a - 5 <= r[0] <= z + 10]
        pts = [w[0][1]] + [y[1] for x, y in zip(w, w[1:]) if y[1] != x[1]]
        seen = next((r[0] for r in rows if a <= r[0] < z + 20 and r[2]), None)
        out['rides'].append({'start': round(a, 1), 'end': round(z, 1), 'hpa': d, 'way': 'down' if d > 0 else 'up',
                             'switch_after_end_s': round(c['t'] - z, 1) if c else None,
                             'switch_after_start_s': round(c['t'] - a, 1) if c else None,
                             'right_way': bool(c and c['to'] == want),
                             'ride_seen_after_start_s': round(seen - a, 1) if seen else None,
                             'seconds_without_point': round(sum(r[1] is None for r in w) * live.POLL_S, 1),
                             'drawn': [f'{p[0]}F {p[1]}' if p else '(nothing)' for p in pts]})
    return out


def main(name='rides_2026-11-30'):
    models = {DEVICE: ws.PlaceModel(ws.training_stops(device=DEVICE, exclude=ws.TRAIN_EXCLUDE))}
    import search
    arrival = getattr(search, 'arrival', None)           # None before entry 103
    out = {'what': __doc__.split('\n')[0], 'baro_lag_s': BARO_LAG, 'plays': {}}
    for f, floor in RIDES:
        out['plays'][f] = play(night(f), floor, models, arrival)
    out['plays']['michael_27nov_full_1830'] = play(capture(), 5, models, arrival)
    for f in NO_RIDES:
        out['plays'][f] = play(night(f), 5, models, arrival)
    (ws.OUT / f'{name}.json').write_text(json.dumps(out, indent=1))
    for k, v in out['plays'].items():
        print(k, 'changes', [(c['t'], c['to']) for c in v['floor_changes']], 'riding', v['riding_seconds'], 's locked', v['locked_seconds'], 's')
        for r in v['rides']:
            print('   ', r)


if __name__ == '__main__':
    main(*sys.argv[1:2])
