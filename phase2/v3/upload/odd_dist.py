#!/usr/bin/env python3
"""Threshold of the live "compass reading unlike training" guard (PROCESS-LOG entry 99).

    python odd_dist.py      -> out/odd_dist.json   (about 1 min)

The 28-Nov trial was seen before this was final: scaled units were changed to uT because 18:02 was not flagged, so the
trial is no evidence for the guard (entry 102). Rule: for every iPhone19,2 session, the place model of the OTHER iPhone19,2
sessions (TRAIN_EXCLUDE kept); for every 2 s xyz window of every held-out stop, the distance (uT, raw xyz) to the nearest
training window on the stop's true floor. odd_dist = the 99th percentile of all these
distances: a live reading further away than 99% of real held-out stop windows is called "not sure".
"""
import json

import numpy as np

import walksense as ws

DEVICE = 'iPhone19,2'


def main():
    sessions = [s for s in ws.SESSIONS if any(r['device'] == DEVICE and r['type'] == 'stop' for r in ws.manifest(s))]
    d, per = [], {}
    for s in sessions:
        others = [o for o in sessions if o != s]
        m = ws.PlaceModel(ws.training_stops(device=DEVICE, sessions=others, exclude=ws.TRAIN_EXCLUDE))
        ds = [m.nearest(ws.stop_features(st['rec'], 'xyz'), st['floor'])
              for st in ws.training_stops(device=DEVICE, sessions=(s,)) if st['floor'] in m.models]
        ds = np.concatenate(ds)
        per[s] = {'n_windows': len(ds), 'p50': round(float(np.median(ds)), 3), 'p99': round(float(np.percentile(ds, 99)), 3)}
        d.append(ds)
    d = np.concatenate(d)
    out = {'what': __doc__.strip().splitlines()[0], 'device': DEVICE, 'sessions': sessions, 'n_windows': len(d),
           'p50': round(float(np.median(d)), 3), 'p95': round(float(np.percentile(d, 95)), 3),
           'odd_dist': round(float(np.percentile(d, 99)), 3), 'per_session': per}
    (ws.OUT / 'odd_dist.json').write_text(json.dumps(out, indent=1))
    print(json.dumps(out, indent=1))


if __name__ == '__main__':
    main()
