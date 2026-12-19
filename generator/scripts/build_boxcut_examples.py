"""用盒内切块路线（gen --shape free）生成 6 个示例 puzzle.json 到 designs/boxcut_*/。

每个示例固定 seed + 参数，可复现（除 provenance.generation.time_s 的实测耗时）。
自检：validate_puzzle 无错、唯一装配（生成时已要求）、solution.general 完整；
proper 示例额外交代 level>=min_level 且无直接脱出，旋转示例额外要求至少 1 个转动步。

用法（在 generator/ 下）：
    python scripts/build_boxcut_examples.py
导出与预览（需 rc-py312 的 numpy + Pillow，clearance 用各 puzzle 的 provenance.print）：
    PYTHONUTF8=1 D:/miniconda/envs/rc-py312/python.exe -X utf8 -m lubanlock export \
        designs/boxcut_keyed_3x3x3_k3/puzzle.json --outdir designs/boxcut_keyed_3x3x3_k3 \
        --all --clearance 0.15 --unit 10
    PYTHONUTF8=1 D:/miniconda/envs/rc-py312/python.exe -X utf8 scripts/render_preview.py \
        designs/boxcut_keyed_3x3x3_k3
（其余目录同理；boxcut_rotate_3x3x5_k3 的 clearance 是 0.5）
"""
import os
import sys
import time

ROOT = os.path.dirname(os.path.dirname(os.path.abspath(__file__)))
sys.path.insert(0, ROOT)

from lubanlock import generate_boxcut, validate_puzzle, write_puzzle  # noqa: E402
from lubanlock.exporter import count_turn_steps  # noqa: E402

EXAMPLES = [
    {
        'dir': 'boxcut_keyed_3x3x3_k3',
        'box': '3x3x3', 'pieces': 3, 'seed': 0, 'time_limit': 30.0,
        'name': 'free-form box 3x3x3 keyed lock (seed 0)',
        'extra': {},
    },
    {
        'dir': 'boxcut_proper_3x3x3_k2',
        'box': '3x3x3', 'pieces': 2, 'seed': 0, 'time_limit': 30.0,
        'name': 'free-form box 3x3x3 proper level-2 lock, 2 pieces (seed 0)',
        'extra': {'mode': 'proper', 'min_level': 2},
    },
    {
        'dir': 'boxcut_proper_3x3x3_k3',
        'box': '3x3x3', 'pieces': 3, 'seed': 0, 'time_limit': 60.0,
        'name': 'free-form box 3x3x3 proper level-2 lock, 3 pieces (seed 0)',
        'extra': {'mode': 'proper', 'min_level': 2},
    },
    {
        'dir': 'boxcut_proper_l3_3x3x4_k2',
        'box': '3x3x4', 'pieces': 2, 'seed': 0, 'time_limit': 60.0,
        'name': 'free-form box 3x3x4 proper level-3 lock, 2 pieces (seed 0)',
        'extra': {'mode': 'proper', 'min_level': 3},
    },
    {
        'dir': 'boxcut_proper_l3_3x3x3_k3',
        'box': '3x3x3', 'pieces': 3, 'seed': 1, 'time_limit': 120.0,
        'name': 'free-form box 3x3x3 proper level-3 lock, 3 pieces (seed 1)',
        'extra': {'mode': 'proper', 'min_level': 3},
    },
    {
        'dir': 'boxcut_rotate_3x3x5_k3',
        'box': '3x3x5', 'pieces': 3, 'seed': 1, 'time_limit': 30.0,
        'name': 'free-form box 3x3x5 rotation lock (seed 1)',
        'extra': {'rotate': True},
    },
]


def build_one(spec):
    t0 = time.time()
    puzzle, info = generate_boxcut(
        spec['box'], spec['pieces'], seed=spec['seed'],
        time_limit=spec['time_limit'], name=spec['name'], **spec['extra'])
    errors = validate_puzzle(puzzle)
    if errors:
        raise RuntimeError(f'{spec["dir"]}: validate failed: {errors}')
    sol = puzzle['solution']
    gen = sol.get('general') or {}
    if not gen.get('complete'):
        raise RuntimeError(f'{spec["dir"]}: general disassembly incomplete: {gen}')
    if puzzle['provenance']['mode'] == 'proper':
        if sol['escape_orders']['count'] != 0:
            raise RuntimeError(f'{spec["dir"]}: proper lock has direct escapes')
        need_level = spec['extra'].get('min_level', 2)
        if sol['level'] < need_level:
            raise RuntimeError(f'{spec["dir"]}: proper lock level={sol["level"]}')
    if spec['extra'].get('rotate') and count_turn_steps(puzzle) < 1:
        raise RuntimeError(f'{spec["dir"]}: rotate lock has no turn step')
    out_dir = os.path.join(ROOT, 'designs', spec['dir'])
    os.makedirs(out_dir, exist_ok=True)
    path = os.path.join(out_dir, 'puzzle.json')
    write_puzzle(puzzle, path)
    prov = puzzle['provenance']
    print(f'{puzzle["id"]} -> {path}')
    print(f'  pieces: {[(p["id"], len(p["cells"])) for p in puzzle["pieces"]]}')
    print(f'  sampler={prov["sampler"]} mode={prov["mode"]} holes={prov["holes"]} '
          f'sizes={prov["generation"]["sizes"]}')
    print(f'  level={sol["level"]} n_optimal={sol["n_optimal"]} '
          f'escape_orders={sol["escape_orders"]["count"]} '
          f'turns={count_turn_steps(puzzle)} general={gen.get("moves_text")}')
    print(f'  print: unit={prov["print"]["unit_mm"]} '
          f'clearance={prov["print"]["clearance_mm"]} '
          f'max_bridge={prov["print"]["max_bridge_cm2"]}')
    print(f'  elapsed {time.time() - t0:.2f}s')


def main():
    for spec in EXAMPLES:
        build_one(spec)


if __name__ == '__main__':
    main()
