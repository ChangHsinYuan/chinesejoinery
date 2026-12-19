"""命令行入口：python -m lubanlock {gen,solve,verify,export} ...

四个动词：
- gen     按 seed 生成一个鲁班锁 puzzle.json（--family 选库内零件族，--rods N 生成任意杆数，
          --shape free --box 3x3x3 --pieces 3 盒内切块生成任意形状锁）；
- solve   读取 puzzle.json，打印装配态自由度 / level / 最优步 / 逃逸拆解统计；
- verify  校验 puzzle.json（格式、连通、求解器重算对账、可打印性，可选 BurrTools 对拍）；
- export  puzzle.json → STL + report.json / Bambu Studio 3mf / 拼装动画 GIF。
"""
import argparse
import os
import time

from .boxcut import SAMPLERS, generate_boxcut
from .exporter import (
    DEFAULT_TEMPLATE,
    export_3mf,
    export_assembled_stl,
    export_gif,
    export_stl,
    _safe_name,
)
from .fastsolver import BitSolver
from .generator import FAMILY_BURR6, FAMILY_BURR9, FAMILY_BURR10, FAMILY_BURR11, generate_puzzle
from .nrod import KNOWN_RODS, MOVES_MODES, ROUTES, generate_nrod
from .pieces import is_connected
from .printability import piece_report, printability_ok
from .puzzle import assembled_cells, load_puzzle, validate_puzzle, write_puzzle
from .solver import DIRECTIONS


def _fmt_moves(moves):
    if not moves:
        return '卡死'
    parts = []
    for name in DIRECTIONS:
        if name in moves:
            lim = moves[name]
            parts.append(f'{name}:脱出' if lim is None else f'{name}:{lim}格')
    return ' '.join(parts)


def _fmt_step(ids, idx, direction, steps):
    s = '脱出' if steps is None else f'{steps} 格'
    return f'{ids[idx]} {direction} ({s})'


def _print_dof(ids, dof):
    for i, pid in enumerate(ids):
        print(f'  {pid:>10}  {_fmt_moves(dof[i])}')


def _llm_config_from_args(args):
    cfg = {
        'base_url': args.llm_base_url, 'api_key': args.llm_api_key,
        'model': args.llm_model, 'timeout': args.llm_timeout,
        'temperature': args.llm_temperature,
    }
    cfg = {k: v for k, v in cfg.items() if v is not None}
    return cfg or None


def _nrod_unsupported(args):
    """通用 N 杆路线只实现了 keyed / level=1 / 局部搜索补全，其余开关不适用。"""
    checks = (
        (args.level != 1, '--level'),
        (args.mode is not None, '--mode'),
        (args.pre_moves not in (None, 0), '--pre-moves'),
        (args.allow_empty, '--allow-empty'),
        (args.multi, '--multi'),
        (args.completion != 'random', '--completion'),
        (args.planner != 'random', '--planner'),
        (args.max_attempts != 2000, '--max-attempts'),
        (args.max_depth != 8, '--max-depth'),
        (args.max_states != 200_000, '--max-states'),
        (args.search_nodes != 5000, '--search-nodes'),
    )
    return [name for hit, name in checks if hit]


_FREE_ONLY_FLAGS = (
    ('box', '--box'), ('pieces', '--pieces'), ('holes', '--holes'),
    ('rotate', '--rotate'), ('turn_play', '--turn-play'), ('sampler', '--sampler'),
)


def _free_only_present(args):
    out = []
    for attr, flag in _FREE_ONLY_FLAGS:
        val = getattr(args, attr)
        if val is not None and val is not False:
            out.append(flag)
    return out


def _gen_shape(args):
    """选曲线：显式 --shape 优先；没给时带任何 free 专属开关就走 free，
    其次 --rods，最后库内零件族。"""
    if args.shape in ('free', 'rods'):
        return args.shape
    if _free_only_present(args):
        return 'free'
    if args.rods is not None:
        return 'rods'
    return 'family'


def _free_unsupported(args):
    """盒内切块路线不用的库内/计划采样开关。"""
    checks = (
        (args.pre_moves not in (None, 0), '--pre-moves'),
        (args.allow_empty, '--allow-empty'),
        (args.multi, '--multi'),
        (args.max_group != 3, '--max-group'),
        (args.completion != 'random', '--completion'),
        (args.search_nodes != 5000, '--search-nodes'),
        (args.planner != 'random', '--planner'),
        (args.max_attempts != 2000, '--max-attempts'),
        (args.route != 'auto', '--route'),
    )
    return [name for hit, name in checks if hit]


def cmd_gen(args):
    t0 = time.time()
    shape = _gen_shape(args)
    if shape == 'free':
        if args.family is not None or args.rods is not None:
            print('--shape free（含 --box/--pieces/--holes/--rotate/--turn-play/--sampler）'
                  '与 --family/--rods 互斥')
            return 2
        bad = _free_unsupported(args)
        if bad:
            print(f'--shape free 路线不支持这些开关：{" ".join(bad)}'
                  '（盒内切块只做随机切块 + 求解器复评，预算用 --time-limit 控制）')
            return 2
        if args.box is None or args.pieces is None:
            print('--shape free 需要同时给 --box（如 3x3x3）和 --pieces（件数，>=2）')
            return 2
        try:
            puzzle, info = generate_boxcut(
                args.box, args.pieces, seed=args.seed, time_limit=args.time_limit,
                mode=args.mode, min_level=args.level,
                require_unique=False if args.no_unique else True,
                moves=args.moves, rotate=args.rotate,
                turn_play=0.1 if args.turn_play is None else args.turn_play,
                holes=args.holes, sampler=args.sampler or 'auto',
                min_piece_cells=args.min_piece_cells,
                printable=not args.no_printable, unit=args.unit,
                clearance=args.clearance, max_bridge_cm2=args.max_bridge_cm2,
                max_depth=args.max_depth, max_states=args.max_states,
                name=args.name, verbose=args.verbose)
        except (RuntimeError, ValueError) as exc:
            print(f'生成失败：{exc}')
            return 1
    elif shape == 'rods':
        free_flags = _free_only_present(args)
        if free_flags:
            print(f'这些开关只对 --shape free 生效：{" ".join(free_flags)}')
            return 2
        if args.rods is None:
            print('--shape rods 需要同时给 --rods N（6/9/10/11 直接调用对应族，'
                  '其余走通用 N 杆）')
            return 2
        bad = _nrod_unsupported(args)
        if args.min_piece_cells is not None and args.rods in KNOWN_RODS:
            bad = bad + ['--min-piece-cells']
        if args.moves != 'strict' and args.rods in KNOWN_RODS:
            bad = bad + ['--moves']
        if bad:
            print(f'--rods 路线不支持这些开关：{" ".join(bad)}'
                  '（通用 N 杆只做 keyed + level=1，预算用 --time-limit 控制；'
                  '库内杆数的杆本来就是整根 2×2 断面）')
            return 2
        try:
            puzzle, info = generate_nrod(
                args.rods, seed=args.seed, route=args.route,
                time_limit=args.time_limit,
                require_unique=(False if args.no_unique else
                                True if args.unique else None),
                min_piece_cells=args.min_piece_cells, moves=args.moves,
                printable=not args.no_printable, unit=args.unit,
                clearance=args.clearance, max_bridge_cm2=args.max_bridge_cm2,
                name=args.name, verbose=args.verbose)
        except (RuntimeError, ValueError) as exc:
            print(f'生成失败：{exc}')
            return 1
    elif shape == 'family':
        free_flags = _free_only_present(args)
        if free_flags:
            print(f'这些开关只对 --shape free 生效：{" ".join(free_flags)}')
            return 2
        if args.min_piece_cells is not None:
            print('--min-piece-cells 只对 --rods 通用路线生效，'
                  '库内零件族（burr6/9/10/11）的杆本来就是整根 2×2 断面')
            return 2
        if args.moves != 'strict':
            print('--moves 只对 --rods 通用路线生效，库内零件族走 generate_puzzle 自己的计划')
            return 2
        llm_config = _llm_config_from_args(args) if args.planner == 'llm' else None
        try:
            puzzle, info = generate_puzzle(
                seed=args.seed, family=args.family or FAMILY_BURR6,
                min_level=args.level,
                mode=args.mode, require_unique=not args.no_unique,
                printable=not args.no_printable, unit=args.unit,
                clearance=args.clearance, pre_moves=args.pre_moves,
                max_attempts=args.max_attempts, max_depth=args.max_depth,
                max_states=args.max_states, allow_empty=args.allow_empty,
                multi=args.multi, max_group=args.max_group,
                completion=args.completion, search_nodes=args.search_nodes,
                planner=args.planner, llm_config=llm_config, name=args.name)
        except (RuntimeError, ValueError) as exc:
            print(f'生成失败：{exc}')
            return 1
    dt = time.time() - t0
    out = args.out or f'{puzzle["id"]}.json'
    parent = os.path.dirname(os.path.abspath(out))
    os.makedirs(parent, exist_ok=True)
    write_puzzle(puzzle, out)
    errors = validate_puzzle(puzzle)
    ids = [p['id'] for p in puzzle['pieces']]
    prov = puzzle['provenance']
    sol = puzzle['solution']
    is_free = prov.get('shape') == 'free'
    if is_free:
        box = prov.get('box') or []
        rot_note = '，rotate=True' if prov.get('rotate') else ''
        print(f'生成完成：{puzzle["id"]}  （{dt:.2f} s，seed={args.seed}，shape=free，'
              f'box={"x".join(str(v) for v in box)}，k={prov.get("k")}，'
              f'sampler={prov.get("sampler")}{rot_note}，mode={prov["mode"]}，'
              f'min_level={prov.get("min_level", args.level)}）')
    else:
        planner_note = ''
        if prov.get('planner') == 'llm':
            planner_note = f'，planner=llm({prov.get("llm_model")})'
        route_note = f'，route={prov["route"]}' if prov.get('route') else ''
        print(f'生成完成：{puzzle["id"]}  （{dt:.2f} s，seed={args.seed}，'
              f'mode={prov["mode"]}，min_level={prov.get("min_level", args.level)}，'
              f'completion={prov.get("completion", "random")}{planner_note}{route_note}）')
    print(f'  输出：{out}  （schema v{puzzle["schema_version"]}，'
          f'validate {"通过" if not errors else "失败: " + "; ".join(errors)}）')
    print(f'  零件（按拼装顺序，共 {len(ids)} 件）：')
    print_map = prov.get('printability') or {}
    for i, pid in enumerate(ids):
        rep = print_map.get(pid)
        n_cells = len(puzzle['pieces'][i]['cells'])
        if rep:
            sx, sy, sz = rep['size_mm']
            print(f'    {i + 1}. {pid:<10} {n_cells:>2} 格  '
                  f'{sx:.1f}×{sy:.1f}×{sz:.1f} mm  体积 {rep["volume_cm3"]:.2f} cm³  '
                  f'床面 {rep["bed_contact_cm2"]:.2f} cm²  桥接 {rep["bridge_cm2"]:.2f} cm²')
        else:
            print(f'    {i + 1}. {pid:<10} {n_cells:>2} 格')
    dof_named = puzzle['labels']['dof_assembled']
    movable = [(pid, m) for pid, m in dof_named.items() if m]
    print('  装配态自由度：' + ('无零件可动' if not movable else '；'.join(
        f'{pid} 可 {_fmt_moves(m)}' for pid, m in movable)))
    opt = '、'.join(
        f'{mv["piece"]} {mv["direction"]} ({"脱出" if mv["steps"] is None else str(mv["steps"]) + " 格"})'
        for mv in sol['optimal_moves'])
    print(f'  求解：level={sol["level"]}  n_optimal={sol["n_optimal"]}  最优步：{opt}')
    eo = sol['escape_orders']
    print(f'  逃逸拆解：{eo["count"]} 序列 / {eo["piece_order_count"]} 零件顺序')
    general = sol.get('general') or {}
    if general:
        verdict = {'ok': '拆得完', 'stuck': '拆不完', 'budget': '预算内未判定'}.get(
            general.get('status'), general.get('status'))
        extra = ''
        if general.get('status') == 'ok':
            extra = (f'：板上 {general["moves"]} 步 / 含组内 {general["total_moves"]} 步，'
                     f'一步最多同动 {general["max_group"]} 件')
        print(f'  BurrTools 口径（{"组移动+分裂+转动" if prov.get("rotate") else "组移动+分裂"}）：'
              f'{verdict}{extra}')
    if is_free:
        tot = prov['generation']['total']
        print(f'  生成统计：attempts={tot["attempts"]} sampled={tot["sampled"]} '
              f'evaluated={tot["evaluated"]} '
              f'rejected={prov["generation"]["rejected"]}')
    else:
        tot = prov['generation']['total']
        print(f'  生成统计：plans={tot["plans"]} feasible={tot["feasible_plans"]} '
              f'completions={tot["completions"]} evaluated={tot["evaluated"]} '
              f'rejected={prov["generation"]["rejected"]}')
    uniq_eff = prov['generation'].get('require_unique', not args.no_unique)
    if uniq_eff:
        why = ('显式 --unique' if args.unique
               else '≤12 杆默认' if args.rods is not None else '默认')
        uniq_note = f'已要求（{why}，命中即证明唯一）'
    else:
        if args.no_unique:
            uniq_note = '未要求（显式 --no-unique）'
        else:
            uniq_note = '未要求（--rods 13 杆起默认，加 --unique 强制要求）'
    print('  唯一装配：' + uniq_note)
    moves_mode = prov['generation'].get('moves', 'strict')
    if moves_mode == 'rotate':
        tp = prov['generation'].get('turn_play')
        print('  拆解口径：组移动+转动（BurrTools 规则，必须靠 90° 转动才能拆开，'
              f'turn_play={tp}，转动间隙 {prov.get("turn_gap_mm", 0):g} mm，'
              f'打印侵蚀间隙 {prov.get("print", {}).get("clearance_mm", args.clearance)} mm）')
    else:
        print('  拆解口径：' + ('单件（v1.0 规则，每步只动一件）' if moves_mode == 'strict'
                            else '组移动（BurrTools 规则，一步可同时带多件）'
                                 + ('，显式 --moves group' if args.rods is not None else '')))
    cells_floor = prov['generation'].get('min_piece_cells')
    if cells_floor is not None:
        sizes = prov['generation'].get('sizes') or []
        smallest = min(sizes) if sizes else None
        note = ('未设门槛' if cells_floor == 0
                else f'门槛 {cells_floor} 格，--min-piece-cells 0 关闭')
        print(f'  最小零件：{smallest} 格（{note}）')
    bridges = [r['bridge_cm2'] for r in (prov.get('printability') or {}).values()]
    if bridges and max(bridges) > 0:
        print(f'  提示：最大桥接 {max(bridges):.2f} cm²，verify 请加 '
              f'--max-bridge-cm2 {max(bridges):.2f}')
    return 0


def cmd_solve(args):
    puzzle = load_puzzle(args.puzzle)
    ids = [p['id'] for p in puzzle['pieces']]
    pieces = assembled_cells(puzzle)
    bs = BitSolver(pieces)
    t0 = time.time()
    dof = bs.analyze_assembled()
    print(f'拼图：{puzzle.get("id")}  零件：{", ".join(ids)}')
    print('装配态自由度（可动方向: 最大滑格数，脱出=无限）：')
    _print_dof(ids, dof)
    try:
        res = bs.solve_level(max_depth=args.max_depth, max_states=args.max_states)
    except RuntimeError as exc:
        print(f'求解失败：{exc}')
        return 1
    opt = '、'.join(_fmt_step(ids, i, d, k) for i, d, k in res.optimal_moves)
    print(f'level={res.level}  n_optimal={res.n_optimal}  状态数={res.states_explored}  '
          f'最优步：{opt}')
    orders = bs.count_escape_orders()
    print(f'逃逸拆解：{orders.count} 序列 / {orders.piece_order_count} 零件顺序'
          f'  ({time.time() - t0:.2f} s)')
    if orders.example:
        seq = ' → '.join(f'{ids[i]}{d}' for i, d in orders.example)
        print(f'  示例：{seq}')
    return 0


def cmd_verify(args):
    puzzle = load_puzzle(args.puzzle)
    ids = [p['id'] for p in puzzle['pieces']]
    pieces = assembled_cells(puzzle)
    results = []

    def check(name, ok, detail=''):
        results.append((name, bool(ok), detail))
        print(f'  [{"PASS" if ok else "FAIL"}] {name}' + (f'：{detail}' if detail else ''))

    print(f'校验 {args.puzzle}（{puzzle.get("id")}，{len(ids)} 件）')
    errors = validate_puzzle(puzzle)
    check('schema / 几何', not errors, '; '.join(errors) if errors else '无重叠、全在盒内、labels.n_cells 一致')
    bad = [pid for pid, cells in zip(ids, pieces) if not is_connected(cells)]
    check('零件连通', not bad, '全部面连通' if not bad else f'不连通: {bad}')

    bs = BitSolver(pieces)
    dof = bs.analyze_assembled()
    dof_named = {ids[i]: {d: dof[i][d] for d in dof[i]} for i in range(len(ids))}
    check('labels.dof_assembled 对账',
          dof_named == puzzle['labels']['dof_assembled'],
          '与求解器重算一致' if dof_named == puzzle['labels']['dof_assembled']
          else f'重算={dof_named}')

    sol = puzzle['solution']
    try:
        res = bs.solve_level(max_depth=args.max_depth, max_states=args.max_states)
        moves = [{'piece': ids[i], 'direction': d, 'steps': k} for i, d, k in res.optimal_moves]
        check('solution.level / n_optimal / optimal_moves',
              (res.level, res.n_optimal, moves)
              == (sol['level'], sol['n_optimal'], sol['optimal_moves']),
              f'level={res.level} n_optimal={res.n_optimal}')
    except RuntimeError as exc:
        check('solution.level / n_optimal / optimal_moves', False, str(exc))

    orders = bs.count_escape_orders()
    example = [{'piece': ids[i], 'direction': d} for i, d in orders.example] \
        if orders.example else None
    eo = sol['escape_orders']
    check('solution.escape_orders',
          (orders.count, orders.piece_order_count, example)
          == (eo['count'], eo['piece_order_count'], eo['example']),
          f'{orders.count} 序列 / {orders.piece_order_count} 零件顺序')

    reps = [piece_report(cells, args.unit, args.clearance) for cells in pieces]
    geo_ok = all(r['closed'] and r['oriented'] and r['volume_cm3'] > 0 for r in reps)
    print_ok = all(printability_ok(r, max_bridge_cm2=args.max_bridge_cm2,
                                   min_bed_cm2=args.min_bed_cm2) for r in reps)
    check('可打印性网格', geo_ok, '侵蚀后网格闭合、朝向一致、体积 > 0')
    check('可打印性过滤', print_ok,
          f'最大桥接 {max(r["bridge_cm2"] for r in reps):.2f} cm²（阈值 {args.max_bridge_cm2}），'
          f'最小床面 {min(r["bed_contact_cm2"] for r in reps):.2f} cm²（阈值 {args.min_bed_cm2}）')

    if args.oracle:
        import tempfile

        from .burrtools import find_burrtxt, puzzle_to_xmpuzzle, run_burrtxt
        exe = find_burrtxt()
        if exe is None:
            print('  [SKIP] BurrTools 对拍：未找到 burrTxt')
        else:
            with tempfile.TemporaryDirectory() as tmp:
                xm = os.path.join(tmp, 'puzzle.xmpuzzle')
                puzzle_to_xmpuzzle(puzzle, xm)
                bt = run_burrtxt(xm, exe=exe)
            check('BurrTools 对拍', bt.level == sol['level'] and bt.assemblies >= 1,
                  f'assemblies={bt.assemblies} solutions={bt.solutions} level={bt.level}')

    n_fail = sum(1 for _, ok, _ in results if not ok)
    if n_fail:
        print(f'结果：{n_fail} 项失败 / 共 {len(results)} 项')
        return 1
    print(f'结果：全部通过（{len(results)} 项）')
    return 0


def cmd_export(args):
    puzzle = load_puzzle(args.puzzle)
    outdir = args.outdir
    any_flag = args.stl or args.m3mf or args.gif or args.all or args.assembled
    do_stl = args.all or args.stl or not any_flag
    do_3mf = args.all or args.m3mf or not any_flag
    do_gif = args.all or args.gif
    do_assembled = args.all or args.assembled
    base = os.path.splitext(_safe_name(str(puzzle.get('id', 'puzzle'))))[0]
    print(f'导出 {args.puzzle}（{puzzle.get("id")}）→ {outdir}')
    if do_stl:
        res = export_stl(puzzle, outdir, unit=args.unit, clearance=args.clearance,
                         prefix=args.prefix)
        print(f'  STL × {len(res["files"])}：{os.path.basename(res["report_path"])} + '
              + ', '.join(os.path.basename(f) for f in res['files']))
        for rec in res['report']['pieces']:
            print(f'    {rec["step"]:<6} {rec["piece"]:<10} '
                  f'{rec["size_mm"][0]:.1f}×{rec["size_mm"][1]:.1f}×{rec["size_mm"][2]:.1f} mm  '
                  f'桥接 {rec["bridge_cm2"]:.2f} cm²  床面 {rec["bed_contact_cm2"]:.2f} cm²')
        warn = res['report'].get('assembly_warning')
        if warn:
            print(f'    告警：{warn}')
    if do_assembled:
        path = os.path.join(outdir, 'assembled.stl')
        info = export_assembled_stl(puzzle, path, unit=args.unit, clearance=args.clearance)
        sz = info['size_mm']
        print(f'  整锁 STL：{path}（{info["n_pieces"]} 件 · '
              f'{sz[0]:.1f}×{sz[1]:.1f}×{sz[2]:.1f} mm · 三角 {info["tris"]}）')
    if do_3mf:
        template_cfg = args.template
        if template_cfg is None:
            template_cfg = DEFAULT_TEMPLATE
        if template_cfg == 'none':
            template_cfg = ''
        path = os.path.join(outdir, f'{base}.3mf')
        info = export_3mf(puzzle, path, unit=args.unit, clearance=args.clearance,
                          template_cfg=template_cfg, cols=args.cols)
        print(f'  3mf：{path}（{info["n_pieces"]} 件，面数 {sum(info["faces"])}，'
              f'切片模板：{"已复用" if info["has_settings"] else "无（仅几何）"}）')
    if do_gif:
        path = os.path.join(outdir, 'assembly.gif')
        try:
            info = export_gif(puzzle, path, unit=args.unit, clearance=args.clearance,
                              title=args.gif_title)
        except ImportError as exc:
            print(f'  GIF 导出失败：{exc}')
            return 1
        turns = f'，转动步 {info["n_turns"]} 个' if info.get('n_turns') else ''
        print(f'  GIF：{path}（{info["n_frames"]} 帧，拼装顺序 '
              f'{" → ".join(info["order"])}{turns}，{info["size_bytes"] / 1024:.0f} KB）')
    print('导出完成。')
    return 0


def build_parser():
    p = argparse.ArgumentParser(
        prog='python -m lubanlock', description='鲁班锁生成器 CLI（gen / solve / verify / export）')
    sub = p.add_subparsers(dest='command', required=True)

    g = sub.add_parser('gen', help='按约束生成一个鲁班锁 puzzle.json')
    g.add_argument('--seed', type=int, default=0)
    pick = g.add_mutually_exclusive_group()
    pick.add_argument('--family',
                      choices=[FAMILY_BURR6, FAMILY_BURR9, FAMILY_BURR10, FAMILY_BURR11],
                      default=None,
                      help='零件族：burr6 经典六杆（6×6×6）；burr9 九杆、burr10 十杆、burr11 十一杆（10×10×10）')
    pick.add_argument('--rods', type=int, default=None,
                      help='任意杆数：库内杆数（6/9/10/11）直接调用对应族，其余走通用 N 杆路线')
    g.add_argument('--shape', choices=['rods', 'free'], default=None,
                   help='生成路线：rods 杆件锁（默认；--family/--rods）；'
                        'free 盒内切块任意形状（配 --box/--pieces；带任何 free 专属开关也会自动走 free）')
    g.add_argument('--box', default=None,
                   help='--shape free 的盒子尺寸，如 3x3x3（也认 × / *）')
    g.add_argument('--pieces', type=int, default=None,
                   help='--shape free 的件数 k（>=2）')
    g.add_argument('--holes', default=None,
                   help='--shape free 预先挖掉的空格数：int 或 lo-hi 区间（每次尝试随机取）；'
                        '默认自动（proper / level>=2 取 0..体积//4，其余 0）')
    g.add_argument('--rotate', action='store_true',
                   help='--shape free 生成旋转锁（要求纯平移拆不开、必须靠 90° 转动；自动用 rotor 采样）')
    g.add_argument('--turn-play', type=float, default=None,
                   help='--shape free --rotate 的转动间隙（默认 0.1 = 10 mm 格留 1 mm）')
    g.add_argument('--sampler', choices=list(SAMPLERS), default=None,
                   help='--shape free 的切块采样器（默认 auto：keyed→cut，proper k>=3→climb，rotate→rotor）')
    g.add_argument('--route', choices=list(ROUTES), default='auto',
                   help='通用 N 杆路线：structured 定向对称骨架；free 随机骨架；'
                        'auto 先定向后随机（库内杆数忽略）')
    g.add_argument('--time-limit', type=float, default=60.0,
                   help='--rods / --shape free 路线的时间预算（秒），预算内未命中则报错退出')
    g.add_argument('--verbose', action='store_true',
                   help='打印 --rods / --shape free 路线的搜索过程')
    g.add_argument('--out', default=None, help='输出 puzzle.json 路径（默认 <id>.json）')
    g.add_argument('--level', type=int, default=1, help='最小 level（burr6 经典骨架实测为 1）')
    g.add_argument('--mode', choices=['keyed', 'proper', 'any'], default=None)
    uniq = g.add_mutually_exclusive_group()
    uniq.add_argument('--no-unique', action='store_true',
                      help='不要求唯一装配（--rods 时 13 杆起已是默认）')
    uniq.add_argument('--unique', action='store_true',
                      help='强制要求唯一装配（覆盖 --rods 13 杆起的默认关闭）')
    g.add_argument('--min-piece-cells', type=int, default=None,
                   help='单件最少格数门槛，小于它的候选直接拒收（--rods 默认 4 = 一整个 '
                        '2×2 断面；--shape free 默认 2 = 拒 1 格碎屑；0 关闭；库内零件族不适用）')
    g.add_argument('--moves', choices=list(MOVES_MODES), default='strict',
                   help='拆解口径：strict = v1.0 单件口径（每步只动一件、'
                        '要求第一件单独脱出）；group = BurrTools 口径（一步可同时带多件、'
                        '目标是分裂后两半各自递归）。注意与 --multi 不同：--multi 只管'
                        '库内零件族的计划采样，--moves 管 --rods / --shape free 的复评判据；'
                        '--shape free --rotate 固定组移动+转动')
    g.add_argument('--no-printable', action='store_true', help='不做可打印性过滤')
    g.add_argument('--max-bridge-cm2', type=float, default=None,
                   help='单件桥接面积上限（cm²）；不传则六/九/十/十一杆用 0，'
                        '通用 N 杆与 --shape free 只记录实测值')
    g.add_argument('--pre-moves', type=int, default=None)
    g.add_argument('--max-attempts', type=int, default=2000)
    g.add_argument('--max-depth', type=int, default=8)
    g.add_argument('--max-states', type=int, default=200_000)
    g.add_argument('--allow-empty', action='store_true',
                   help='允许争议格谁都不归（非实心锁，可复现 kongming9 式空格）')
    g.add_argument('--multi', action='store_true',
                   help='允许同向多件同时平移的拆解步')
    g.add_argument('--max-group', type=int, default=3,
                   help='--multi 时一步最多同时移动几根（默认 3）')
    g.add_argument('--completion', choices=['random', 'search'], default='random',
                   help='补全方式：random 均匀抽样（旧默认）；search 回溯+连通剪枝')
    g.add_argument('--search-nodes', type=int, default=5000,
                   help='completion=search 时每个计划节点的搜索上限')
    g.add_argument('--planner', choices=['random', 'llm'], default='random',
                   help='拆解计划来源：random 随机采样；llm 由大模型给出（需配 LUBANLOCK_LLM_*）')
    g.add_argument('--llm-base-url', default=None,
                   help='OpenAI 兼容 API 地址（默认环境变量 LUBANLOCK_LLM_BASE_URL）')
    g.add_argument('--llm-api-key', default=None,
                   help='API key（默认环境变量 LUBANLOCK_LLM_API_KEY）')
    g.add_argument('--llm-model', default=None,
                   help='模型名（默认环境变量 LUBANLOCK_LLM_MODEL）')
    g.add_argument('--llm-timeout', type=float, default=None)
    g.add_argument('--llm-temperature', type=float, default=None)
    g.add_argument('--unit', type=float, default=10.0, help='体素边长 mm')
    g.add_argument('--clearance', type=float, default=0.15, help='单面向内侵蚀 mm')
    g.add_argument('--name', default=None)
    g.set_defaults(func=cmd_gen)

    s = sub.add_parser('solve', help='求解 puzzle.json 并打印自由度 / level / 逃逸拆解')
    s.add_argument('puzzle')
    s.add_argument('--max-depth', type=int, default=20)
    s.add_argument('--max-states', type=int, default=2_000_000)
    s.set_defaults(func=cmd_solve)

    v = sub.add_parser('verify', help='校验 puzzle.json 并重算对账（可选 BurrTools 对拍）')
    v.add_argument('puzzle')
    v.add_argument('--unit', type=float, default=10.0)
    v.add_argument('--clearance', type=float, default=0.15)
    v.add_argument('--max-bridge-cm2', type=float, default=0.0)
    v.add_argument('--min-bed-cm2', type=float, default=0.0)
    v.add_argument('--max-depth', type=int, default=20)
    v.add_argument('--max-states', type=int, default=2_000_000)
    v.add_argument('--oracle', action='store_true', help='同时跑 BurrTools 对拍')
    v.set_defaults(func=cmd_verify)

    e = sub.add_parser('export', help='导出 STL / 3mf / GIF')
    e.add_argument('puzzle')
    e.add_argument('--outdir', default='export')
    e.add_argument('--stl', action='store_true', help='二进制 STL + report.json')
    e.add_argument('--assembled', action='store_true',
                   help='整锁装配态单文件 STL（assembled.stl，所有件合成一个网格）')
    e.add_argument('--3mf', dest='m3mf', action='store_true', help='Bambu Studio 3mf 工程')
    e.add_argument('--gif', action='store_true', help='拼装动画 GIF（需 numpy + Pillow）')
    e.add_argument('--all', action='store_true', help='全部导出')
    e.add_argument('--unit', type=float, default=10.0)
    e.add_argument('--clearance', type=float, default=0.15)
    e.add_argument('--prefix', default='step', help='STL 文件名前缀（step1_<id>.stl）')
    e.add_argument('--cols', type=int, default=3, help='3mf 摆盘列数')
    e.add_argument('--template', default=None,
                   help='project_settings.config 模板路径；none 表示只写几何')
    e.add_argument('--gif-title', default=None)
    e.set_defaults(func=cmd_export)
    return p


def main(argv=None):
    args = build_parser().parse_args(argv)
    return args.func(args)
