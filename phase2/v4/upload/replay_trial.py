#!/usr/bin/env python3
"""The 28-Nov iPhone 18 Pro live trial, replayed through the live code (PROCESS-LOG entry 99).

    python replay_trial.py      -> out/trial_2026-11-28.json   (a few minutes)

The 4 recordings of phase2/v3/live-trial-2026-11-28/recordings/ are streamed back to back in 0.5 s steps as the phone
sent them (each phyphox play restarts its clock at 0), once through the live code before entry 99 (commit 1a73f02,
loaded from git) and once through the current code, plus each play alone through the current code. Model: the app's
iPhone19,2 model (all iPhone19,2 stops). Truth from the user, start places only and from memory: 17:39 + 17:46 =
canteen entrance -> Exit 10; 17:55 and 18:02 = the study room (SR9) and Y5302 (which file is which: see the log).
"""
import json
import subprocess
import types
from pathlib import Path

import numpy as np

import live
import walksense as ws

HERE = Path(__file__).resolve().parent
REC = HERE.parents[1] / 'v3' / 'live-trial-2026-11-28' / 'recordings'
OLD = '1a73f02'
BRANCH = 'origin/feat/v3-ui'      # where the recordings are committed (entry 98), if the folder is not checked out


def load(b):
    rec = ws.read_zip(b)
    for s in live.SENSORS:                      # 18:02: the saved file has a clock jump; sort it and drop repeats
        if s in rec and len(rec[s]):
            a = rec[s][np.argsort(rec[s][:, 0], kind='stable')]
            rec[s] = a[np.r_[True, np.diff(a[:, 0]) > 0]]
    return rec


def old_live():
    src = subprocess.run(['git', 'show', f'{OLD}:phase2/v2/upload/live.py'], capture_output=True, text=True,
                         cwd=HERE, check=True).stdout
    mod = types.ModuleType('live_old'); mod.__file__ = live.__file__
    exec(compile(src, 'live_old', 'exec'), mod.__dict__)
    return mod


def stream(mod, recs, models):
    tr = mod.LiveTracker(models, 'iPhone19,2', 5, graph={})
    tr.keep_stops = 10 ** 6
    per = []
    for rec in recs:
        n0 = len(tr.state['stops'])
        end = max(rec[s][-1, 0] for s in mod.SENSORS if s in rec)
        for t in np.arange(0, end + mod.POLL_S, mod.POLL_S):
            tr.add({s: rec[s][(rec[s][:, 0] > t - mod.POLL_S) & (rec[s][:, 0] <= t)] for s in mod.SENSORS
                    if s in rec and ((rec[s][:, 0] > t - mod.POLL_S) & (rec[s][:, 0] <= t)).any()})
            tr.update()
        per.append([{'t': s['t'], 'guess': s['top3'][0][0], 'p': s['top3'][0][1], 'lit': s['lit'], 'odd': s.get('odd')}
                    for s in tr.state['stops'][n0:]])
    return per


def main():
    blobs = {p.name: p.read_bytes() for p in sorted(REC.glob('*.zip'))}
    if not blobs:                               # folder not checked out (or left empty by a branch switch)
        path = 'phase2/v3/live-trial-2026-11-28/recordings'
        names = subprocess.run(['git', 'ls-tree', '--name-only', f'{BRANCH}:{path}'], capture_output=True, text=True,
                               cwd=HERE.parents[2], check=True).stdout.split()
        blobs = {n: subprocess.run(['git', 'show', f'{BRANCH}:{path}/{n}'], capture_output=True, cwd=HERE.parents[2], check=True).stdout
                 for n in names if n.endswith('.zip')}
    if len(blobs) != 4:
        raise SystemExit(f'expected the 4 trial recordings, found {sorted(blobs)}')
    files = [Path(n) for n in blobs]
    recs = [load(b) for b in blobs.values()]
    models = ws.build_models()
    old = stream(old_live(), recs, models)
    new = stream(live, recs, models)
    alone = [stream(live, [r], models)[0] for r in recs]       # each play alone, same chunking as back to back
    out = {'what': __doc__.strip().splitlines()[0], 'odd_dist': live.ODD_DIST, 'old_code': OLD, 'recordings': {}}
    for p, o, n, a in zip(files, old, new, alone):
        out['recordings'][p.name] = {
            'stands_back_to_back_old': len(o), 'stands_back_to_back_new': len(n), 'stands_alone': len(a),
            'new_equals_alone': [(s['guess'], s['lit']) for s in n] == [(s['guess'], s['lit']) for s in a],
            'odd': sum(bool(s['odd']) for s in n), 'lit': sum(bool(s['lit']) for s in n),
            'old': o, 'new': n}
        r = out['recordings'][p.name]
        print(p.name, {k: v for k, v in r.items() if k not in ('old', 'new')})
        print('   new:', [(s['t'], s['guess'], s['p'], 'LIT' if s['lit'] else ('odd' if s['odd'] else '')) for s in n][:14])
    (ws.OUT / 'trial_2026-11-28.json').write_text(json.dumps(out, indent=1))


if __name__ == '__main__':
    main()
