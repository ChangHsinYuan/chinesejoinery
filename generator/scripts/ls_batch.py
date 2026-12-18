"""批量跑布局的 keyed/proper 局部搜索。

用法：python -u scripts/ls_batch.py L5 0,1,2,3 [tlim] [tag]
"""
import os
import sys
import json
import time
import io
import contextlib

ROOT = os.path.dirname(os.path.dirname(os.path.abspath(__file__)))
OUT = os.path.join(ROOT, 'out')
sys.path.insert(0, ROOT)
sys.path.insert(0, os.path.dirname(os.path.abspath(__file__)))

with contextlib.redirect_stdout(io.StringIO()):
    from probe_8rod import build_slots, stats
    from probe_8rod_gen import rank_layouts

from lubanlock.generator import RodSkeleton
from ls_terms import search_layout

if __name__ == '__main__':
    which = sys.argv[1]
    idxs = [int(x) for x in sys.argv[2].split(',')]
    tlim = float(sys.argv[3]) if len(sys.argv) > 3 else 3.0
    tag = sys.argv[4] if len(sys.argv) > 4 else ''
    L = int(which)
    scored = rank_layouts(L, clean_only=True)
    os.makedirs(os.path.join(OUT, 'ls_results'), exist_ok=True)
    for idx in idxs:
        key_, xp, yt, st = scored[idx]
        slots = build_slots(L, xp, yt)
        sk = RodSkeleton((L, L, L), slots)
        tagw = f'L{L}_{idx}'
        t0 = time.time()
        found, logs = search_layout(sk, tagw, tlim=tlim, verbose=True)
        good = [f for f in found if f.get('eval')]
        print(f'== {tagw} union={st["union"]} idx={idx}: found={len(found)} valid={len(good)}'
              f' dt={time.time()-t0:.1f}s', flush=True)
        if good:
            path = os.path.join(OUT, 'ls_results', f'{tagw}{tag}.json')
            with open(path, 'w', encoding='utf-8') as f:
                json.dump({'which': tagw, 'idx': idx, 'slots': slots,
                           'xp': xp, 'yt': yt, 'stats': {k2: v for k2, v in st.items()},
                           'found': good}, f, ensure_ascii=False)
            print('  saved', path, flush=True)
