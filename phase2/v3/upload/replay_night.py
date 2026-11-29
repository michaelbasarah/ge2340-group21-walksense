#!/usr/bin/env python3
"""The 28-Nov iPhone 18 Pro late-night live trial, replayed through the live code (PROCESS-LOG entry 100).

    python replay_night.py      -> out/trial_2026-11-28-night.json   (under a minute)

The 7 phyphox plays of phase2/v3/live-trial-2026-11-28/recordings-night/ (saved 23:14-23:39 HKT) are each
streamed through the current live code the way the app's `Upload a recording` does it (live.stands): one fresh
LiveTracker per play, 0.5 s steps, every stand of >= 1 s named. Model: the app's iPhone19,2 model. This is the
clean re-run after entry 99 fixed the phyphox-restart bug and the VPN cut the afternoon feed (entry 98); the
ground-truth place per stand was not written down this run, so this proves the pipeline runs end to end and
produces floor + place + lit, it does not score accuracy.
"""
import json
from pathlib import Path

import numpy as np

import live
import walksense as ws

HERE = Path(__file__).resolve().parent
REC = HERE.parents[1] / 'v3' / 'live-trial-2026-11-28' / 'recordings-night'
DEVICE = 'iPhone19,2'
START_FLOOR = 5          # the loop starts on floor 5; the barometer sets each stand's floor from its own pressure


def load(b):
    rec = ws.read_zip(b)
    for s in live.SENSORS:                      # a saved play can have a clock jump: sort it and drop repeats
        if s in rec and len(rec[s]):
            a = rec[s][np.argsort(rec[s][:, 0], kind='stable')]
            rec[s] = a[np.r_[True, np.diff(a[:, 0]) > 0]]
    return rec


def main():
    files = sorted(REC.glob('*.zip'))
    if not files:
        raise SystemExit(f'no recordings in {REC}')
    models = ws.build_models()
    out = {'what': __doc__.strip().splitlines()[0], 'device': DEVICE, 'start_floor': START_FLOOR,
           'odd_dist': live.ODD_DIST, 'recordings': {}}
    for p in files:
        rec = load(p.read_bytes())
        stands = live.stands(rec, models, DEVICE, START_FLOOR)
        rows = [{'t': s['t'], 'until': s['until'], 'floor': s['floor'], 'guess': s['top3'][0][0],
                 'p': s['top3'][0][1], 'lit': s['lit'], 'odd': s['odd']} for s in stands]
        out['recordings'][p.name] = {'stands': len(rows), 'lit': sum(bool(r['lit']) for r in rows),
                                     'odd': sum(bool(r['odd']) for r in rows), 'rows': rows}
        print(p.name, f"{len(rows)} stands, {out['recordings'][p.name]['lit']} lit, {out['recordings'][p.name]['odd']} not-sure")
        for r in rows:
            print('   ', r['t'], '->', r['until'], 's  F', r['floor'], r['guess'], r['p'],
                  'LIT' if r['lit'] else ('not-sure' if r['odd'] else ''))
    (ws.OUT / 'trial_2026-11-28-night.json').write_text(json.dumps(out, indent=1))
    print('\nwrote', ws.OUT / 'trial_2026-11-28-night.json')


if __name__ == '__main__':
    main()
