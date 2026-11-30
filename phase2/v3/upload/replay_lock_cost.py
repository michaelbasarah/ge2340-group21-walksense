#!/usr/bin/env python3
"""Does the ride lock / pressure watch cost anything on ordinary stops? (PROCESS-LOG entry 103)

    python replay_lock_cost.py [name]      -> out/<name>.json   (default lock_cost_2026-11-30; several minutes)

Each iPhone 18 Pro session streamed through live.replay with pressure 3.3 s late, against the model of the OTHER three
sessions. Same scoring before and after entry 103. The sessions are separate clips laid end to end, so pressure can jump
between two clips as it never does on a real walk: the ride state seen here is partly made by that.
"""
import json
import sys

import live
import walksense as ws

SESSIONS, DEVICE = ('sesi1', '25nov', '25night', '27nov'), 'iPhone19,2'


def main(name='lock_cost_2026-11-30'):
    out = {'what': __doc__.split('\n')[0], 'sessions': {}}
    for held in SESSIONS:
        train = ws.training_stops(sessions=tuple(s for s in SESSIONS if s != held), device=DEVICE, exclude=ws.TRAIN_EXCLUDE)
        out['sessions'][held] = live.replay(held, DEVICE, {DEVICE: ws.PlaceModel(train)}, baro_lag=3.3)
        print(held, out['sessions'][held], flush=True)
    out['total'] = {k: sum(r[k] for r in out['sessions'].values()) for k in next(iter(out['sessions'].values()))}
    print('total', out['total'])
    (ws.OUT / f'{name}.json').write_text(json.dumps(out, indent=1))


if __name__ == '__main__':
    main(*sys.argv[1:2])
