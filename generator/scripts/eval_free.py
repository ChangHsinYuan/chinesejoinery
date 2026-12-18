"""路线 2 汇总：随机 8 杆骨架分布 + 命中锁的复评（唯一性/可打印性）。"""
import os
import sys
import json
from collections import Counter
from statistics import mean

HERE = os.path.dirname(os.path.abspath(__file__))
ROOT = os.path.dirname(HERE)
OUT = os.path.join(ROOT, 'out')
sys.path.insert(0, ROOT)

import lubanlock.generator as G  # noqa: E402
from lubanlock.printability import piece_report, printability_ok  # noqa: E402
from lubanlock.solver import solve_level, DIRECTIONS  # noqa: E402


def disasm_full(pieces, max_depth=20, max_states=200_000):
    n = len(pieces)
    offsets = [[0, 0, 0] for _ in range(n)]
    present = list(range(n))
    moves = 0
    while present:
        cur = [
            sorted((c[0] + offsets[i][0], c[1] + offsets[i][1], c[2] + offsets[i][2])
                   for c in pieces[i])
            for i in present
        ]
        try:
            res = solve_level(cur, max_depth=max_depth, max_states=max_states)
        except RuntimeError as exc:
            return False, moves, len(present), str(exc)
        for i, dname, k in res.optimal_moves:
            oi = present[i]
            d = DIRECTIONS[dname]
            moves += 1
            if k is None:
                present.pop(i)
            else:
                for a in range(3):
                    offsets[oi][a] += d[a] * k
    return True, moves, 0, ''


def bbox(pieces):
    cells = [c for p in pieces for c in p]
    lo = [min(c[a] for c in cells) for a in range(3)]
    hi = [max(c[a] for c in cells) + 1 for a in range(3)]
    return tuple(hi[a] - lo[a] for a in range(3))


def main():
    path = os.path.join(OUT, 'free_results.json')
    d = json.load(open(path, encoding='utf-8'))
    shapes = d.get('shapes', [])
    strong = d.get('strong', [])
    print('n_skel', d.get('n_skel'), 'skel_ok', len(shapes),
          'strong_skel', len(strong), flush=True)
    print('hist', d.get('hist'), flush=True)
    print('probe_hist', d.get('probe_hist'), 'pstats', d.get('pstats'), flush=True)
    if shapes:
        print('dims', dict(Counter(tuple(s['dims']) for s in shapes)), flush=True)
        print('split', dict(Counter(tuple(s['split']) for s in shapes)), flush=True)
        fills = [s['fill'] for s in shapes]
        print(f'fill min={min(fills):.3f} max={max(fills):.3f} '
              f'mean={mean(fills):.3f}', flush=True)
        cons = [s['contested'] for s in shapes]
        print(f'contested min={min(cons)} max={max(cons)} '
              f'mean={mean(cons):.1f}', flush=True)
    rows = []
    for ent in strong:
        for fi, f in enumerate(ent['found']):
            pieces = [[tuple(c) for c in p] for p in ent['pieces'][fi]]
            mode = f['cat']
            ok, m = G.evaluate_pieces(pieces, mode=mode, min_level=1,
                                      require_unique=True, max_states=200_000,
                                      max_depth=10)
            reps = [piece_report(p) for p in pieces]
            sizes = sorted(len(p) for p in pieces)
            dis_ok, dis_moves, dis_rem, dis_err = disasm_full(pieces)
            rows.append({
                'dims': tuple(ent['dims']), 'split': tuple(ent['split']),
                'union': ent['stats']['union'],
                'fill': round(ent['stats']['union'] /
                              (ent['dims'][0] * ent['dims'][1] * ent['dims'][2]), 3),
                'source': f.get('source'), 'mode': mode,
                'level': m.get('level'), 'ok': ok, 'reject': m.get('reject'),
                'n_asm': m.get('n_assemblies'),
                'disasm_ok': dis_ok, 'disasm_moves': dis_moves,
                'disasm_remain': dis_rem, 'disasm_err': dis_err,
                'sizes': sizes,
                'min_size': min(sizes), 'max_size': max(sizes),
                'bbox': bbox(pieces),
                'max_bridge_cm2': max(r['bridge_cm2'] for r in reps),
                'min_bed_cm2': min(r['bed_contact_cm2'] for r in reps),
                'mesh_ok': all(r['closed'] and r['oriented'] for r in reps),
            })
    n = len(rows)
    print(f'\nhits={n} ok={sum(r["ok"] for r in rows)} '
          f'unique={sum(r["ok"] and r["n_asm"] == 1 for r in rows)} '
          f'disasm_ok={sum(r["ok"] and r["disasm_ok"] for r in rows)} '
          f'mesh_ok={sum(r["mesh_ok"] for r in rows)}', flush=True)
    print('\n== unique + fully disassemblable ==', flush=True)
    for r in sorted([x for x in rows if x['ok'] and x['n_asm'] == 1 and x['disasm_ok']],
                    key=lambda x: (-x['min_size'], -x['union'])):
        print(f'dims={r["dims"]} split={r["split"]} union={r["union"]} '
              f'fill={r["fill"]} sizes={r["sizes"]} moves={r["disasm_moves"]} '
              f'bridge={r["max_bridge_cm2"]} bed={r["min_bed_cm2"]}', flush=True)
    if rows:
        print('hit dims', dict(Counter(r['bbox'] for r in rows)), flush=True)
        print('hit union', dict(Counter(r['union'] for r in rows)), flush=True)
        print('hit split', dict(Counter(r['split'] for r in rows)), flush=True)
        f2 = [r['fill'] for r in rows]
        print(f'hit fill min={min(f2):.3f} max={max(f2):.3f} '
              f'mean={mean(f2):.3f}', flush=True)
        print('hit min_size', dict(Counter(r['min_size'] for r in rows)), flush=True)
        print('hit bridge', dict(Counter(round(r['max_bridge_cm2'], 2)
                                         for r in rows)), flush=True)
    out = os.path.join(OUT, 'free_eval.json')
    with open(out, 'w', encoding='utf-8') as fh:
        json.dump(rows, fh, ensure_ascii=False)
    print('saved', out, len(rows), flush=True)


if __name__ == '__main__':
    main()
