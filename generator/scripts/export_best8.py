"""把 8 杆锁候选（路线 1 布局结果 / 路线 2 自由探索结果）打包成 puzzle.json 并导出完整产物。

用法：
  python -u scripts/export_best8.py ls <which> <found_idx> [outdir]
  python -u scripts/export_best8.py free <strong_idx> <found_idx> [outdir]
"""
import os
import sys
import glob
import json

HERE = os.path.dirname(os.path.abspath(__file__))
ROOT = os.path.dirname(HERE)
OUT = os.path.join(ROOT, 'out')
sys.path.insert(0, ROOT)

import lubanlock.generator as G  # noqa: E402
from lubanlock.generator import RodSkeleton  # noqa: E402
from lubanlock.solver import DIRECTIONS, solve_level  # noqa: E402
from lubanlock.printability import piece_report  # noqa: E402
from lubanlock.exporter import export_stl, export_3mf, export_assembled_stl  # noqa: E402


def full_disassembly_plan(pieces, max_depth=20):
    """反复用 solve_level 求「下一个逃逸件」的路径，拼成完整拆解计划。

    返回 [(orig_idx, dname, steps|None), ...]，steps=None 为 escape。
    """
    n = len(pieces)
    offsets = [[0, 0, 0] for _ in range(n)]
    present = list(range(n))
    plan = []
    while present:
        cur = [
            sorted((c[0] + offsets[i][0], c[1] + offsets[i][1], c[2] + offsets[i][2])
                   for c in pieces[i])
            for i in present
        ]
        res = solve_level(cur, max_depth=max_depth)
        for i, dname, k in res.optimal_moves:
            oi = present[i]
            d = DIRECTIONS[dname]
            if k is None:
                plan.append((oi, dname, None))
                present.pop(i)
            else:
                for a in range(3):
                    offsets[oi][a] += d[a] * k
                plan.append((oi, dname, k))
    return plan


def load_source(kind, first, second):
    if kind == 'ls':
        matches = glob.glob(os.path.join(OUT, 'ls_results', f'{first}_*.json'))
        if len(matches) != 1:
            raise SystemExit(f'expected 1 result file for {first}, got {matches}')
        d = json.load(open(matches[0], encoding='utf-8'))
        f = d['found'][second]
        which = first
        L = int(first.split('_')[0][1:])
        dims = (L, L, L)
        slots = [tuple(s) for s in d['slots']]
        meta = {'route': 'structured_2+3+3', 'source_file': os.path.basename(matches[0]),
                'layout_index': d['idx'], 'found_index': second,
                'split': [2, 3, 3]}
        variant = f'-{first}-{second}'
    elif kind == 'free':
        d = json.load(open(os.path.join(OUT, 'free_results.json'), encoding='utf-8'))
        ent = d['strong'][first]
        f = ent['found'][second]
        dims = tuple(ent['dims'])
        slots = [tuple(s) for s in ent['slots']]
        which = f'free{first}'
        union = ent['stats']['union']
        contested = ent['stats']['contested']
        meta = {'route': 'free_random', 'skeleton_it': ent['it'],
                'split': list(ent['split']),
                'strong_index': first, 'found_index': second}
        variant = f'-free{first}-{second}'
    else:
        raise SystemExit('kind must be ls or free')
    if kind == 'free':
        pieces = [[tuple(c) for c in p] for p in ent['pieces'][second]]
    else:
        pieces = [[tuple(c) for c in p] for p in f['pieces']]
    mode = f.get('mode', 'keyed')
    if kind == 'ls':
        union = d['stats']['union']
        contested = d['stats']['contested']
    else:
        meta['split'] = meta.get('split') or list(ent['split'])
    meta.update({'which': which, 'found_index': second, 'union': union,
                 'contested': contested, 'key': f.get('key'), 'dir': f.get('dir'),
                 'sizes': sorted(len(p) for p in pieces)})
    return pieces, dims, slots, mode, meta, variant


def main():
    kind = sys.argv[1] if len(sys.argv) > 1 else 'ls'
    first = sys.argv[2] if len(sys.argv) > 2 else 'L6_4666'
    second = int(sys.argv[3]) if len(sys.argv) > 3 else 4
    outdir = sys.argv[4] if len(sys.argv) > 4 else os.path.join(OUT, 'burr8_best')
    if kind == 'free':
        first = int(first)
    pieces, dims, slots, mode, meta, variant = load_source(kind, first, second)
    skel = RodSkeleton(dims, slots)

    ok, metrics = G.evaluate_pieces(pieces, mode=mode, min_level=1,
                                    require_unique=True, max_states=200_000,
                                    max_depth=10)
    print('evaluate_pieces:', ok, 'reject=', metrics.get('reject'),
          'level=', metrics.get('level'),
          'n_asm=', metrics.get('n_assemblies'),
          'escape_orders=', metrics.get('escape_orders'), flush=True)
    if not ok:
        raise SystemExit('candidate failed evaluation')
    metrics = {k: v for k, v in metrics.items() if k != 'dof_assembled'}
    reports = [piece_report(p) for p in pieces]
    max_bridge = round(max(r['bridge_cm2'] for r in reports), 3)
    print('sizes =', sorted(len(p) for p in pieces),
          'max_bridge_cm2 =', max_bridge,
          'min_bed_cm2 =', min(r['bed_contact_cm2'] for r in reports), flush=True)

    plan = full_disassembly_plan(pieces)
    print('full disassembly plan:', len(plan), 'moves:', flush=True)
    for mv in plan:
        print('  piece', mv[0], mv[1], mv[2], flush=True)

    stats = {
        'planner': 'local_search',
        'completion': 'ls_terms',
        'pre_moves': 0,
        'search': '8-rod blocking clauses + escape/slide zero-term + connectivity',
        'route': meta['route'],
        'which': meta['which'],
        'found_index': meta['found_index'],
        'dims': list(dims),
        'slots': [list(s) for s in slots],
        'union': meta['union'],
        'contested': meta['contested'],
        'sizes': meta['sizes'],
    }
    if 'split' in meta:
        stats['split'] = meta['split']
    if 'layout_index' in meta:
        stats['layout_index'] = meta['layout_index']
    puzzle, info = G._build_result(
        pieces, skel, seed=0, family='burr8', mode=mode, min_level=1,
        moves=plan, metrics=metrics, reports=reports, unit=10.0,
        clearance=0.15, max_bridge_cm2=max_bridge,
        name=f'burr8 8-rod lock ({meta["which"]}#{second})',
        stats=stats, variant=variant)
    prov = puzzle['provenance']
    prov['route'] = meta['route']
    prov['dims'] = list(dims)
    prov['slots'] = [list(s) for s in slots]
    prov['union'] = meta['union']
    prov['contested'] = meta['contested']
    if 'split' in meta:
        prov['split'] = meta['split']
    prov['disassembly_moves'] = len(plan)
    os.makedirs(outdir, exist_ok=True)
    ppath = os.path.join(outdir, 'puzzle.json')
    with open(ppath, 'w', encoding='utf-8') as fh:
        json.dump(puzzle, fh, ensure_ascii=False, indent=2)
        fh.write('\n')
    print('puzzle.json:', ppath, 'id=', puzzle['id'], flush=True)
    print('piece ids:', [p['id'] for p in puzzle['pieces']], flush=True)
    print('solution: level=', puzzle['solution']['level'],
          'escape_orders=', puzzle['solution']['escape_orders']['count'],
          'example=', puzzle['solution']['escape_orders']['example'], flush=True)

    res = export_stl(puzzle, outdir, unit=10.0, clearance=0.15, prefix='step')
    print('STL x', len(res['files']), '->', outdir, flush=True)
    for rec in res['report']['pieces']:
        print(f'  {rec["step"]:<6} {rec["piece"]:<10} '
              f'{rec["size_mm"][0]:.1f}x{rec["size_mm"][1]:.1f}x{rec["size_mm"][2]:.1f} mm '
              f'bed {rec["bed_contact_cm2"]:.2f} bridge {rec["bridge_cm2"]:.2f}', flush=True)
    path3 = os.path.join(outdir, f'{puzzle["id"]}.3mf')
    info3 = export_3mf(puzzle, path3, unit=10.0, clearance=0.15)
    print('3mf:', path3, 'pieces=', info3['n_pieces'],
          'settings=', info3['has_settings'], flush=True)
    apath = os.path.join(outdir, 'assembled.stl')
    ainfo = export_assembled_stl(puzzle, apath, unit=10.0, clearance=0.15)
    print('assembled STL:', apath, 'pieces=', ainfo['n_pieces'],
          'size_mm=', ainfo['size_mm'], 'tris=', ainfo['tris'],
          'closed=', ainfo['closed'], 'oriented=', ainfo['oriented'], flush=True)
    try:
        from lubanlock.exporter import export_gif
        gpath = os.path.join(outdir, 'assembly.gif')
        ginfo = export_gif(puzzle, gpath, unit=10.0, clearance=0.15,
                           title=f'burr8 {meta["which"]}#{second} assembly')
        print('GIF:', gpath, 'frames=', ginfo['n_frames'],
              'source=', ginfo['source'], 'bytes=', ginfo['size_bytes'], flush=True)
    except ImportError as exc:
        print('GIF skipped (needs numpy+Pillow):', exc, flush=True)


if __name__ == '__main__':
    main()
