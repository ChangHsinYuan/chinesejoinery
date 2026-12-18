"""汇总 out/ls_results/*.json：唯一装配、可打印性、体积/尺寸统计。"""
import os
import sys
import json
import glob

HERE = os.path.dirname(os.path.abspath(__file__))
ROOT = os.path.dirname(HERE)
OUT = os.path.join(ROOT, 'out')
sys.path.insert(0, ROOT)

import lubanlock.generator as G  # noqa: E402
from lubanlock.printability import piece_report, printability_ok  # noqa: E402
from lubanlock.solver import solve_level, DIRECTIONS  # noqa: E402


def disasm_full(pieces, max_depth=20, max_states=200_000):
    """从装配态起反复求 level，检查能否把全部零件拆完。

    返回 (ok, n_moves, n_remaining, err)。
    """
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


def eval_file(path):
    d = json.load(open(path, encoding='utf-8'))
    rows = []
    for fi, f in enumerate(d['found']):
        mode = f['mode']
        pieces = [[tuple(c) for c in p] for p in f['pieces']]
        ok, m = G.evaluate_pieces(pieces, mode=mode, min_level=1,
                                  require_unique=True, max_states=200_000,
                                  max_depth=10)
        reps = [piece_report(p) for p in pieces]
        max_bridge = max(r['bridge_cm2'] for r in reps)
        min_bed = min(r['bed_contact_cm2'] for r in reps)
        mesh_ok = all(r['closed'] and r['oriented'] and r['volume_cm3'] > 0
                      for r in reps)
        sizes = sorted(len(p) for p in pieces)
        dis_ok, dis_moves, dis_rem, dis_err = disasm_full(pieces)
        row = {
            'file': os.path.basename(path), 'which': d['which'], 'idx': d['idx'],
            'fi': fi, 'mode': mode, 'key': f.get('key'), 'dir': f.get('dir'),
            'slide': f.get('slide'),
            'ok': ok, 'reject': m.get('reject'), 'level': m.get('level'),
            'disasm_ok': dis_ok, 'disasm_moves': dis_moves,
            'disasm_remain': dis_rem, 'disasm_err': dis_err,
            'n_movable': m.get('n_movable'),
            'escapes': m.get('escapes_at_assembled'),
            'n_assemblies': m.get('n_assemblies'),
            'escape_orders': m.get('escape_orders'),
            'sizes': sizes, 'min_size': min(sizes), 'max_size': max(sizes),
            'total_voxels': sum(sizes),
            'bbox': bbox(pieces),
            'union': d['stats']['union'], 'contested': d['stats']['contested'],
            'mesh_ok': mesh_ok, 'max_bridge_cm2': max_bridge,
            'min_bed_cm2': min_bed,
            'bridge_ok_0': printability_ok(
                {'closed': True, 'oriented': True, 'volume_cm3': 1.0,
                 'bridge_cm2': max_bridge, 'bed_contact_cm2': min_bed},
                max_bridge_cm2=0.0, min_bed_cm2=0.0),
        }
        rows.append(row)
    return rows


def main():
    files = sorted(glob.glob(os.path.join(OUT, 'ls_results', '*.json')))
    rows = []
    for p in files:
        try:
            rows.extend(eval_file(p))
        except Exception as exc:  # noqa: BLE001
            print('ERR', p, exc, flush=True)
    n = len(rows)
    n_ok = sum(1 for r in rows if r['ok'])
    n_unique = sum(1 for r in rows if r['ok'] and r['n_assemblies'] == 1)
    n_dis = sum(1 for r in rows if r['ok'] and r['disasm_ok'])
    n_mesh = sum(1 for r in rows if r['mesh_ok'])
    n_bridge0 = sum(1 for r in rows if r['mesh_ok'] and r['max_bridge_cm2'] <= 1e-9)
    n_bridge2 = sum(1 for r in rows if r['mesh_ok'] and r['max_bridge_cm2'] <= 2.0)
    print(f'files={len(files)} rows={n} ok={n_ok} unique={n_unique} '
          f'disasm_ok={n_dis} mesh_ok={n_mesh} bridge0={n_bridge0} '
          f'bridge<=2={n_bridge2}', flush=True)
    print('by mode:', {m: sum(1 for r in rows if r['mode'] == m and r['ok'])
                       for m in ('keyed', 'proper')}, flush=True)
    print('disasm_ok by mode:',
          {m: sum(1 for r in rows if r['mode'] == m and r['ok'] and r['disasm_ok'])
           for m in ('keyed', 'proper')}, flush=True)
    # 每个布局只列最好的一行：ok+完整拆解+唯一 优先，bridge 小、min_size 大
    best = {}
    for r in rows:
        key = r['which']
        score = (0 if r['ok'] else 1, 0 if r['disasm_ok'] else 1,
                 0 if r['n_assemblies'] == 1 else 1,
                 round(r['max_bridge_cm2'], 3), -r['min_size'],
                 -(sum(r['sizes']) / len(r['sizes'])))
        if key not in best or score < best[key][0]:
            best[key] = (score, r)
    print('\n== best per layout ==', flush=True)
    hdr = ('which', 'mode', 'key/dir', 'lvl', 'n_asm', 'disasm', 'sizes',
           'min', 'vox', 'bridge', 'bed', 'reject')
    print(' | '.join(hdr))
    for which in sorted(best):
        r = best[which][1]
        kd = f'k{r["key"]}{r["dir"]}' if r['mode'] == 'keyed' else str(r['slide'])
        print(f'{which} | {r["mode"]} | {kd} | {r["level"]} | '
              f'{r["n_assemblies"]} | {r["disasm_ok"]}/{r["disasm_moves"]}/{r["disasm_remain"]} | '
              f'{r["sizes"]} | {r["min_size"]} | '
              f'{r["total_voxels"]} | {r["max_bridge_cm2"]} | '
              f'{r["min_bed_cm2"]} | {r["reject"]}', flush=True)
    print('\n== all fully-disassemblable ==', flush=True)
    for r in sorted([x for x in rows if x['ok'] and x['disasm_ok']],
                    key=lambda x: (-x['min_size'], x['max_bridge_cm2'],
                                   -sum(x['sizes']))):
        print(f'{r["which"]}#{r["fi"]} {r["mode"]} k{r["key"]}{r["dir"]} '
              f'unique={r["n_assemblies"] == 1} moves={r["disasm_moves"]} '
              f'sizes={r["sizes"]} min={r["min_size"]} vox={r["total_voxels"]} '
              f'bridge={r["max_bridge_cm2"]} bed={r["min_bed_cm2"]}', flush=True)
    out = os.path.join(OUT, 'ls_eval.json')
    with open(out, 'w', encoding='utf-8') as fh:
        json.dump(rows, fh, ensure_ascii=False)
    print('\nsaved', out, len(rows), flush=True)


if __name__ == '__main__':
    main()
