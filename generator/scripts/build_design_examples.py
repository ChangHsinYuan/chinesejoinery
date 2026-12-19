"""生成三个「新模式」设计示例的 puzzle.json（固定几何 + 求解器自检）。

- designs/designed_rotate_cage/  旋转锁：先抽 pin，rod 在笼内绕 x 轴转 90° 才能滑出；
- designs/designed_shape_jigsaw/ 非杆形 keyed 锁：3×3×3 实心盒里 3 块不规则拼块；
- designs/designed_proper_level2/ proper level-2 锁：装配态无人可直接脱出，先滑 1 格再抽。

用法（在 generator/ 下）：
    python scripts/build_design_examples.py
导出与预览：
    python -m lubanlock export designs/<dir>/puzzle.json --outdir designs/<dir> \
        --all --clearance <C> --unit 10
    python scripts/render_preview.py designs/<dir>

几何写死、不随机；每次重跑都会重新解一遍并把结论写进 solution / labels。
"""
import os
import sys
import time

ROOT = os.path.dirname(os.path.dirname(os.path.abspath(__file__)))
sys.path.insert(0, ROOT)

from lubanlock import (  # noqa: E402
    GENERATOR_VERSION,
    build_puzzle,
    evaluate_pieces,
    piece_report,
    validate_puzzle,
    write_puzzle,
)
from lubanlock.disasm import Rules, disassemble_pieces  # noqa: E402

# ------------------------------------------------------------------ designs

ROTATE_CAGE = [
    (-1, 0, 1), (-1, 0, 0), (-1, 0, -1), (0, 0, -1), (1, 0, -1),
    (1, 0, 0), (1, 0, 1), (0, -1, -1), (0, -1, 0), (0, 1, 3),
    (0, 0, 3), (0, 1, 2), (1, 0, 2), (1, 0, 3),
    (-1, 1, 0), (1, 1, 0), (0, 1, -1),
]

KEYED_KEY = [
    (0, 0, 0), (0, 0, 1), (0, 0, 2), (0, 1, 0), (1, 0, 1),
    (1, 0, 2), (2, 0, 0), (2, 0, 1), (2, 0, 2), (2, 1, 0), (2, 1, 1),
]
KEYED_HOOK = [
    (0, 1, 1), (0, 1, 2), (0, 2, 0), (0, 2, 1), (1, 2, 0),
    (1, 2, 1), (2, 1, 2), (2, 2, 0), (2, 2, 1), (2, 2, 2),
]
KEYED_CORE = [
    (0, 2, 2), (1, 0, 0), (1, 1, 0), (1, 1, 1), (1, 1, 2), (1, 2, 2),
]

PROPER_BOLT = [
    (0, 0, 2), (0, 1, 2), (0, 2, 1), (0, 2, 2), (1, 0, 2),
    (1, 2, 0), (1, 2, 1), (2, 0, 2), (2, 2, 0),
]
PROPER_LATCH = [(1, 0, 1), (1, 1, 1), (1, 1, 2)]
PROPER_BASE = [
    (0, 0, 0), (0, 1, 0), (0, 1, 1), (0, 2, 0), (1, 0, 0),
    (1, 1, 0), (2, 0, 1), (2, 1, 0), (2, 1, 1), (2, 1, 2), (2, 2, 2),
]

DESIGNS = [
    {
        'dir': 'designed_rotate_cage',
        'id': 'design-rotate-cage',
        'name': 'rotation cage lock (3 pieces)',
        'mode': 'rotate',
        'min_level': 1,
        'unit': 10.0,
        'clearance': 0.5,
        'turn_play': 0.1,
        'pieces': [
            ('rod', [(0, 0, 0), (0, 0, 1), (0, 0, 2)]),
            ('cage', ROTATE_CAGE),
            ('pin', [(0, 1, 0), (0, 1, 1)]),
        ],
        'note': ('杆被 2 格插销 pin 钉在笼里：先沿 +y 抽出 pin，rod 再在笼内绕 x 轴'
                 '（轴过 y=0.5、z=1.5，即格棱）逆时针转 90°，让出 +y 通道后抽出。'
                 '纯平移（strict / group）都拆不开。转动判据用 play=0.1'
                 '（10 mm 格 ⇒ 相邻格间隙 1 mm，对应每面侵蚀 0.5 mm）；play≤0.07 时'
                 '杆端在转动中会蹭到笼格 (0,0,-1)/(0,0,3)，引擎判不过。'),
    },
    {
        'dir': 'designed_shape_jigsaw',
        'id': 'design-shape-jigsaw',
        'name': 'arbitrary-shape jigsaw cube (3 pieces)',
        'mode': 'keyed',
        'min_level': 1,
        'unit': 10.0,
        'clearance': 0.15,
        'pieces': [
            ('key', KEYED_KEY),
            ('hook', KEYED_HOOK),
            ('core', KEYED_CORE),
        ],
        'note': ('3×3×3 实心盒 27 格被切成 3 块任意形状（11 / 10 / 6 格，非 2×2 杆）：'
                 '只有 key 能沿 -y 直接抽出，随后 hook 沿 -z 抽出，core 留在盒里。'),
    },
    {
        'dir': 'designed_proper_level2',
        'id': 'design-proper-level2',
        'name': 'proper level-2 lock (3 pieces)',
        'mode': 'proper',
        'min_level': 2,
        'unit': 10.0,
        'clearance': 0.15,
        'pieces': [
            ('bolt', PROPER_BOLT),
            ('latch', PROPER_LATCH),
            ('base', PROPER_BASE),
        ],
        'note': ('3×3×3 盒内 23 格分属 3 块（9 / 3 / 11 格，4 格空位）：装配态没有任何一块'
                 '能直接抽出（proper），bolt 可沿 +z 滑 1 格、base 可沿 -z 滑 1 格；'
                 '最短要滑 1 格后 bolt 才能沿 -x 抽出（level=2），随后 3 格 L 形 latch 沿 +y 脱出。'
                 '3 格小件低于生成器的 min_piece_cells=4 门槛，是设计示例不是生成产物。'),
    },
]


def build_one(spec):
    t0 = time.time()
    pieces = [(pid, sorted(tuple(int(v) for v in c) for c in cells))
              for pid, cells in spec['pieces']]
    unit, clearance = spec['unit'], spec['clearance']
    reports = [piece_report(cells, unit, clearance) for _, cells in pieces]
    max_bridge = max(r['bridge_cm2'] for r in reports)
    prov = {
        'kind': 'designed',
        'generator': 'lubanlock',
        'generator_version': GENERATOR_VERSION,
        'mode': spec['mode'],
        'min_level': spec['min_level'],
        'design_note': spec['note'],
        'printability': {
            pid: {k: v for k, v in rep.items() if k != 'pose_tris'}
            for (pid, _), rep in zip(pieces, reports)
        },
        'print': {
            'unit_mm': unit,
            'clearance_mm': clearance,
            'max_bridge_cm2': max_bridge,
        },
    }
    if spec['mode'] == 'rotate':
        general_rules = Rules(groups=True, merge=True, rotate=True,
                              turn_play=spec['turn_play'], goal='separate')
        prov['design_rules'] = {
            'rotate': True, 'turn_play': spec['turn_play'], 'goal': 'separate',
            'gap_mm': round(spec['turn_play'] * unit, 4),
            'note': 'print.clearance_mm = turn_play * unit / 2（每面向内侵蚀）',
        }
    else:
        general_rules = Rules()
    puzzle = build_puzzle(pieces, id=spec['id'], name=spec['name'],
                          provenance=prov, general_rules=general_rules)
    errors = validate_puzzle(puzzle)
    if errors:
        raise RuntimeError(f'{spec["id"]}: validate failed: {errors}')

    cells_only = [list(cells) for _, cells in pieces]
    eval_mode = 'proper' if spec['mode'] == 'proper' else 'keyed'
    ok, metrics = evaluate_pieces(cells_only, mode=eval_mode,
                                  min_level=spec['min_level'], require_unique=True)
    if not ok:
        raise RuntimeError(f'{spec["id"]}: evaluate_pieces failed: {metrics}')
    if metrics.get('n_assemblies') != 1:
        raise RuntimeError(f'{spec["id"]}: assembly not unique: {metrics}')
    gen = puzzle['solution']['general']
    if gen.get('status') != 'ok':
        raise RuntimeError(f'{spec["id"]}: general disassembly not complete: {gen}')
    if spec['mode'] == 'rotate':
        turns = [st for st in gen['steps'] if st.get('direction') == 'turn']
        if len(turns) != 1 or turns[0]['turn'][0]['piece'] != 'rod':
            raise RuntimeError(f'{spec["id"]}: expected one rod turn: {gen["steps"]}')
        if disassemble_pieces(cells_only, Rules.strict()) is not None:
            raise RuntimeError(f'{spec["id"]}: strict translation unexpectedly solves it')
        if disassemble_pieces(cells_only, Rules()) is not None:
            raise RuntimeError(f'{spec["id"]}: group translation unexpectedly solves it')
    elif disassemble_pieces(cells_only, Rules.strict()) is None:
        raise RuntimeError(f'{spec["id"]}: strict disassembly incomplete')

    out_dir = os.path.join(ROOT, 'designs', spec['dir'])
    os.makedirs(out_dir, exist_ok=True)
    path = os.path.join(out_dir, 'puzzle.json')
    write_puzzle(puzzle, path)
    sol = puzzle['solution']
    print(f'{spec["id"]} -> {path}')
    print(f'  pieces: {[(pid, len(cells)) for pid, cells in pieces]}')
    print(f'  level={sol["level"]} n_optimal={sol["n_optimal"]} '
          f'optimal_moves={sol["optimal_moves"]}')
    print(f'  escape_orders={sol["escape_orders"]["count"]} '
          f'general={gen["status"]} moves={gen.get("moves_text")} '
          f'steps={[(s["pieces"], s["direction"], s["steps"]) for s in gen["steps"]]}')
    print(f'  print: unit={unit} clearance={clearance} max_bridge={max_bridge} '
          f'bridges={[r["bridge_cm2"] for r in reports]}')
    print(f'  elapsed {time.time() - t0:.2f}s')
    return puzzle


def main():
    for spec in DESIGNS:
        build_one(spec)


if __name__ == '__main__':
    main()
