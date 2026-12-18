"""路线 2：正面硬试 —— 随机 8 杆骨架 + 计划引导补全，分类会拼出什么锁/什么形状。

用法：python -u scripts/free_8rod.py [n_skel] [seed] [noprobe]
"""
import os
import sys
import json
import time
import random
from collections import Counter

ROOT = os.path.dirname(os.path.dirname(os.path.abspath(__file__)))
OUT = os.path.join(ROOT, 'out')
sys.path.insert(0, ROOT)

import lubanlock.generator as G  # noqa: E402
from lubanlock.generator import RodSkeleton  # noqa: E402
from lubanlock.fastsolver import BitSolver  # noqa: E402
from lubanlock.pieces import is_connected  # noqa: E402

BOXES = [
    (5, 5, 5), (6, 6, 6), (7, 7, 7),
    (5, 6, 6), (6, 6, 7), (5, 6, 7), (6, 7, 7),
]
SPLITS = [
    (2, 3, 3), (3, 2, 3), (3, 3, 2),
    (2, 2, 4), (4, 2, 2), (2, 4, 2),
    (1, 3, 4), (4, 3, 1), (3, 1, 4),
    (1, 4, 3), (3, 4, 1), (4, 1, 3),
]


def random_skeleton(rng, boxes=BOXES, splits=SPLITS, max_tries=200):
    for _ in range(max_tries):
        dims = rng.choice(boxes)
        split = rng.choice(splits)
        slots = []
        ok = True
        for axis, cnt in enumerate(split):
            other = [a for a in range(3) if a != axis]
            allpos = [(a, b) for a in range(dims[other[0]] - 1)
                      for b in range(dims[other[1]] - 1)]
            rng.shuffle(allpos)
            chosen = []
            for p in allpos:
                if all(abs(p[0] - q[0]) >= 2 or abs(p[1] - q[1]) >= 2 for q in chosen):
                    chosen.append(p)
                    if len(chosen) == cnt:
                        break
            if len(chosen) < cnt:
                ok = False
                break
            for a, b in chosen:
                slots.append((axis, a, b))
        if not ok:
            continue
        sk = RodSkeleton(dims, slots)
        n = sk.n
        adj = [set() for _ in range(n)]
        for i in range(n):
            for j in range(i + 1, n):
                if sk.slot_sets[i] & sk.slot_sets[j]:
                    adj[i].add(j)
                    adj[j].add(i)
        seen = {0}
        stack = [0]
        while stack:
            u = stack.pop()
            for v in adj[u]:
                if v not in seen:
                    seen.add(v)
                    stack.append(v)
        if len(seen) < n:
            continue
        return sk, split
    return None, None


def classify(pieces, max_depth=5, max_states=4000):
    pcs = [sorted(p) for p in pieces]
    bs = BitSolver(pcs)
    info = bs.analyze_assembled()
    n = len(pcs)
    movable = [i for i in range(n) if info[i]]
    axes = {i: sorted({d[1] for d in info[i]}) for i in movable}
    escapes = sorted((i, d) for i in movable for d, lim in info[i].items() if lim is None)
    multi_axis = any(len(a) > 1 for a in axes.values())
    if not movable:
        cat = 'deadlock'
    elif len(movable) == 1 and not multi_axis and len(axes[movable[0]]) == 1 and escapes:
        cat = 'keyed'
    elif not escapes and not multi_axis:
        cat = 'locked_single_axis'
    elif escapes and not multi_axis:
        cat = 'loose_single_axis'
    elif not escapes:
        cat = 'locked_multi_axis'
    else:
        cat = 'loose_multi_axis'
    level = None
    err = None
    if movable:
        try:
            res = bs.solve_level(max_depth=max_depth, max_states=max_states)
            level = res.level
        except RuntimeError as exc:
            err = 'limit' if 'state limit' in str(exc) else 'unsolvable'
    return {'cat': cat, 'level': level, 'err': err, 'n_movable': len(movable),
            'escapes': escapes, 'multi_axis': multi_axis,
            'sizes': sorted(len(p) for p in pcs)}


def explore_skeleton(sk, rng, completions_per_plan=40, plans_per_mode=2):
    results = []
    dims = sk.dims
    for pre in (0, 1):
        for _ in range(plans_per_mode):
            sp = G.sample_plan(rng, sk, pre_moves=pre, max_slide=2)
            if sp is None:
                continue
            domain, moves = sp
            n_done = 0
            for pieces in G._completions(domain, sk.region, rng, sk.n,
                                         max_cap=completions_per_plan * 4):
                n_done += 1
                if n_done > completions_per_plan * 4:
                    break
                if not all(p and is_connected(p) for p in pieces):
                    continue
                if not G._plan_conflict_free(pieces, moves, dims):
                    continue
                cl = classify(pieces)
                cl['pre'] = pre
                results.append(cl)
                if len([r for r in results if r['pre'] == pre]) >= completions_per_plan:
                    break
    return results


def union_stats(sk):
    hist = Counter(len(v) for v in sk.cover.values())
    return {'union': len(sk.region), 'contested': sk.n_contested,
            'hist': {int(k): int(v) for k, v in hist.items()}}


def probe_skeleton(sk, rng, t_probe=0.5, n_key=4, n_prop=1, stats=None):
    """在随机骨架上拿短预算局部搜索试 keyed / proper 卡死。"""
    sys.path.insert(0, os.path.dirname(os.path.abspath(__file__)))
    from ls_terms import Search, escape_pairs, slide_pairs, _check, DIR_NAMES
    from ls_8rod import make_clauses_filtered
    stats = stats if stats is not None else Counter()
    hits = []
    kterms = []
    for k in range(sk.n):
        for dn in DIR_NAMES:
            ep = escape_pairs(sk, k, dn)
            if ep is not None:
                kterms.append((k, dn, ep))
    rng.shuffle(kterms)
    for k, dn, ep in kterms[:n_key]:
        clauses = make_clauses_filtered(sk, 'keyed', key=k, escape_dir=dn)
        if any(len(w) == 0 for _, w in clauses):
            continue
        stats['key_tried'] += 1
        s = Search(sk, clauses, [(k, ep)], rng)
        owner, best, dt = s.run(steps=8000, restarts=2, time_limit=t_probe)
        if owner is None:
            if best is not None and best[0] == 0 and best[1] <= 1 and best[2] <= 1:
                stats['key_near'] += 1
            continue
        stats['key_solved'] += 1
        res = _check(sk, owner, 'keyed')
        if res is None:
            stats['key_disc'] += 1
            continue
        ok, m, pcs = res
        hits.append({'mode': 'keyed', 'key': k, 'dir': dn, 'eval': ok,
                     'level': m.get('level'),
                     'sizes': sorted(len(p) for p in pcs), 'pieces': pcs})
    pterms = []
    for i in range(sk.n):
        for dn in DIR_NAMES:
            sp = slide_pairs(sk, i, dn)
            if sp is not None:
                pterms.append((i, dn, sp))
    rng.shuffle(pterms)
    if pterms:
        clauses_p = make_clauses_filtered(sk, 'proper')
        if not any(len(w) == 0 for _, w in clauses_p):
            for i, dn, sp in pterms[:n_prop]:
                stats['prop_tried'] += 1
                s = Search(sk, clauses_p, [(i, sp)], rng)
                owner, best, dt = s.run(steps=8000, restarts=2, time_limit=t_probe)
                if owner is None:
                    if best is not None and best[0] == 0 and best[1] <= 1 and best[2] <= 1:
                        stats['prop_near'] += 1
                    continue
                stats['prop_solved'] += 1
                res = _check(sk, owner, 'proper')
                if res is None:
                    stats['prop_disc'] += 1
                    continue
                ok, m, pcs = res
                hits.append({'mode': 'proper', 'slide': [i, dn], 'eval': ok,
                             'level': m.get('level'),
                             'sizes': sorted(len(p) for p in pcs), 'pieces': pcs})
    return hits


if __name__ == '__main__':
    n_skel = int(sys.argv[1]) if len(sys.argv) > 1 else 20
    seed = int(sys.argv[2]) if len(sys.argv) > 2 else 0
    use_probe = not (len(sys.argv) > 3 and sys.argv[3] == 'noprobe')
    rng = random.Random(seed)
    hist = Counter()
    probe_hist = Counter()
    pstats = Counter()
    strong = []
    shapes = []
    t0 = time.time()
    n_ok = 0
    for it in range(n_skel):
        sk, split = random_skeleton(rng)
        if sk is None:
            continue
        n_ok += 1
        res = explore_skeleton(sk, rng)
        for r in res:
            hist[r['cat']] += 1
            hist[f'level={r["level"]}'] += 1
        found = []
        pieces_list = []
        for r in res:
            if r['cat'] in ('keyed', 'locked_single_axis') and r['level'] is not None:
                fd = {k: v for k, v in r.items() if k != 'pieces'}
                fd['source'] = 'plan'
                found.append(fd)
                pieces_list.append(r['pieces'])
        if use_probe:
            hits = probe_skeleton(sk, rng, stats=pstats)
            for h in hits:
                probe_hist[f'{h["mode"]}_hit'] += 1
                probe_hist[f'{h["mode"]}_eval={h["eval"]}'] += 1
                if h['eval']:
                    fd = {'cat': h['mode'], 'level': h['level'],
                          'sizes': h['sizes'], 'source': 'probe'}
                    if h['mode'] == 'keyed':
                        fd['key'] = h['key']
                        fd['dir'] = h['dir']
                    else:
                        fd['slide'] = h['slide']
                    found.append(fd)
                    pieces_list.append(h['pieces'])
        st = union_stats(sk)
        vol = sk.dims[0] * sk.dims[1] * sk.dims[2]
        shp = {'it': it, 'dims': sk.dims, 'split': split,
               'union': st['union'], 'fill': round(st['union'] / vol, 3),
               'contested': st['contested'],
               'cats': {k: v for k, v in Counter(r['cat'] for r in res).items()}}
        shapes.append(shp)
        if found:
            strong.append({'it': it, 'dims': sk.dims, 'split': split,
                           'slots': sk.slots, 'stats': st,
                           'found': found, 'pieces': pieces_list})
        if (it + 1) % 5 == 0:
            evals = sum(v for k, v in hist.items() if not k.startswith('level='))
            print(f'[{it+1}/{n_skel}] skel_ok={n_ok} evals={evals} '
                  f'strong={len(strong)} t={time.time()-t0:.1f}s '
                  f'cats={dict((k, v) for k, v in hist.items() if not k.startswith("level="))} '
                  f'probe={dict(probe_hist)} pstats={dict(pstats)}', flush=True)
    evals = sum(v for k, v in hist.items() if not k.startswith('level='))
    print('=== done', n_skel, 'skeletons, evals', evals,
          'strong', len(strong), f'{time.time()-t0:.1f}s', flush=True)
    print('cat hist:', dict((k, v) for k, v in hist.items() if not k.startswith('level=')), flush=True)
    print('level hist:', dict((k, v) for k, v in hist.items() if k.startswith('level=')), flush=True)
    print('probe hist:', dict(probe_hist), flush=True)
    print('probe stats:', dict(pstats), flush=True)
    if shapes:
        dims_c = Counter(s['dims'] for s in shapes)
        split_c = Counter(s['split'] for s in shapes)
        fills = [s['fill'] for s in shapes]
        print('dims:', dict(dims_c), flush=True)
        print('split:', dict(split_c), flush=True)
        print(f'fill: min={min(fills):.3f} max={max(fills):.3f} '
              f'mean={sum(fills)/len(fills):.3f}', flush=True)
        by_dims = {}
        for d in dims_c:
            cc = Counter()
            for s in shapes:
                if s['dims'] == d:
                    cc.update(s['cats'])
            by_dims[str(d)] = dict(cc)
        print('cat x shape dims:', by_dims, flush=True)
    out_path = os.path.join(OUT, 'free_results.json')
    os.makedirs(OUT, exist_ok=True)
    with open(out_path, 'w', encoding='utf-8') as f:
        json.dump({'seed': seed, 'n_skel': n_skel,
                   'hist': dict(hist), 'probe_hist': dict(probe_hist),
                   'pstats': dict(pstats),
                   'shapes': shapes, 'strong': strong}, f, ensure_ascii=False)
    print('saved out/free_results.json strong=', len(strong), flush=True)
