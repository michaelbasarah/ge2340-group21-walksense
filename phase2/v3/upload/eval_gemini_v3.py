#!/usr/bin/env python3
"""The app's search (prompt v3-near, entry 103) on the 128 team queries and the 20 near queries.

    python eval_gemini_v3.py --offline    # no Gemini: keyword -> fuzzy + the near words -> out/search_v3_offline.json
    python eval_gemini_v3.py              # real Gemini calls (key in .env) -> out/search_v3_gemini.json

Gemini: at most --max-calls (default 150) calls, 4.5 s apart (free tier). Usable replies are kept in
out/search_v3_gemini_cache.json, so a run stopped by a quota continues where it was. The 128 queries are scored by
request-matching/evaluate.py is_ok on the app's whole answer from the Canteen, dev and test apart. q031 and q039 (test)
were read as known failures of prompt v1 before this prompt was written, so test is not fully blind.
near_queries.csv (written before any v3-near reply existed): the reading of the query (kind, landmark) is scored, which is
all Gemini has to do; the place is then picked by route in code (test_search.py). expected NONE = not a near query.
"""
import argparse
import csv
import json
import sys
import time
from pathlib import Path

import search as S

sys.path.insert(0, str(S.REQ))
import evaluate as E  # noqa: E402

HERE = Path(__file__).resolve().parent
CACHE = HERE / 'out' / 'search_v3_gemini_cache.json'
START = 'canteen'


def near_rows():
    with open(HERE / 'near_queries.csv', encoding='utf-8', newline='') as f:
        return list(csv.DictReader(f))


def main():
    ap = argparse.ArgumentParser()
    ap.add_argument('--offline', action='store_true')
    ap.add_argument('--max-calls', type=int, default=150)
    ap.add_argument('--sleep-s', type=float, default=4.5)
    a = ap.parse_args()
    queries, near = E.load_queries(), near_rows()
    if a.offline:
        S._state['disabled'] = 'offline evaluation (Gemini not called)'
    else:
        if not S.gemini_status()['configured']:
            return print('No GEMINI_API_KEY in .env: nothing called, nothing written.')
        saved = json.loads(CACHE.read_text(encoding='utf-8')) if CACHE.exists() else {}
        for q, v in saved.get(S.ASK_VERSION, {}).items():
            S._cache[(S.ASK_VERSION, q)] = (v[0], v[1], v[2], tuple(v[3]) if v[3] else None)
        calls = 0
        for text in [q['query'] for q in queries] + [n['query'] for n in near]:
            if (S.ASK_VERSION, ' '.join(text.lower().split())) in S._cache:
                continue
            if calls >= a.max_calls:
                return print(f'Stopped at {calls} calls (--max-calls). Run again to continue. Nothing scored.')
            if calls:
                time.sleep(a.sleep_s)
            calls += 1
            err = S.ask_gemini(text)[4]
            CACHE.write_text(json.dumps({S.ASK_VERSION: {k[1]: v for k, v in S._cache.items() if k[0] == S.ASK_VERSION}},
                                        ensure_ascii=False, indent=1), encoding='utf-8')
            if err and not err.startswith('Gemini reply not usable'):
                return print(f'Stopped after {calls} calls: {err}. Run again to continue. Nothing scored.')
        S._state.update(paused_until=time.time() + 3600, last_error='not cached: scored offline')    # scoring makes no calls
    by_id, rows = {d['place_id']: d for d in S.PLACES}, []
    for q in queries:
        r = S.search(q['query'], from_id=START)
        rows.append({'id': q['id'], 'split': q['split'], 'query': q['query'], 'expected': q['expected'], 'got': r['place_id'],
                     'method': r['method'], 'ok': E.is_ok(r['place_id'], q['expected'], by_id)})
    nrows = []
    for n in near:
        got = S.search(n['query'], from_id=START).get('near')
        g = (got['kind'], got['landmark']['id']) if got else ('NONE', 'NONE')
        nrows.append({**n, 'got_kind': g[0], 'got_near': g[1], 'ok': g[0] == n['kind'] and g[1] in n['near'].split('|')})
    score = lambda rs: f"{sum(r['ok'] for r in rs)}/{len(rs)}"          # noqa: E731
    out = {'what': __doc__.split('\n')[0], 'prompt': S.ASK_VERSION, 'mode': 'offline' if a.offline else S.gemini_status()['model'], 'start': START,
           'all': score(rows), 'dev': score([r for r in rows if r['split'] == 'dev']), 'test': score([r for r in rows if r['split'] == 'test']),
           'answered_by': {m: sum(r['method'] == m for r in rows) for m in sorted({r['method'] for r in rows})},
           'near': score(nrows), 'wrong': [r for r in rows if not r['ok']], 'near_rows': nrows}
    (HERE / 'out' / f"search_v3_{'offline' if a.offline else 'gemini'}.json").write_text(json.dumps(out, ensure_ascii=False, indent=1), encoding='utf-8')
    print({k: out[k] for k in ('mode', 'all', 'dev', 'test', 'answered_by', 'near')})
    print('near wrong:', [(r['query'], r['got_kind'], r['got_near']) for r in nrows if not r['ok']])


if __name__ == '__main__':
    sys.stdout.reconfigure(encoding='utf-8')
    main()
