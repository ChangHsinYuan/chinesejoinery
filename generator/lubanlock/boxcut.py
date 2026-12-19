"""盒内切块通用路线（CLI：`gen --shape free --box 3x3x3 --pieces 3`）。

v1.0 的随机生成链只认 2×2 断面的杆；这里把「在盒子里随机切连通块」做成正式路线：
从盒子里随机切出 k 个面连通块（可预先挖掉 holes 个空格）→ 求解器复评 → 唯一装配与
可打印性筛选 → 命中即停。任意形状、proper、level≥2、旋转锁都能从这条路出。

采样器（`sampler`）：
- cut：Kruskal 随机生成树随机切 k−1 条树边 → k 个连通块。keyed（默认 level 1）命中快。
- climb：随机切块后用边界移格爬山，把「直接逃逸方向数 / 多轴件数 / 死锁」打分压到 0。
  proper 或 min_level≥2 时自动用它（随机切块在 3×3×3 里几乎切不出 proper）。
- rotor：旋转锁构造式采样 —— 先放一根 1×1×L 杆 + 一次合法 90° 转动，把扫掠区和转后
  出口通道留空，其余格随机切成 k−1 块；`rotate=True` 时自动用它（均匀随机切块
  在 3×3×3 / 3×3×5 里搜不到旋转锁）。

复评链（`_evaluate_candidate`）：最少格数门槛 → `evaluate_pieces`（模式 / level /
唯一装配）→ 完整拆解计划：
- 非 rotate：`moves='strict'` 走 v1.0 单件口径，`moves='group'` 走 BurrTools 口径；
- rotate：先要求 `Rules()`（纯平移、组移动）拆不开（否则拒 no_rotation_needed），
  再用 `Rules(groups=True, merge=True, rotate=True, turn_play=..., goal='separate')`
  求拆解；有效打印间隙取 `max(clearance, turn_play*unit/2)`（默认 0.1×10/2 = 0.5 mm）。
→ 可打印性网格 / 桥接 / 床面（默认不设桥接上限，只记录实测最大值；传 max_bridge_cm2
  才按阈值拒收，与 nrod 的默认一致）。
"""
import random
import time
from collections import Counter

from .assembler import EnumerationTimeout
from .disasm import Rules, disassemble_pieces
from .fastsolver import BitSolver
from .generator import _build_result, evaluate_pieces
from .nrod import MOVES_MODES, _full_disassembly_plan, _general_disassembly_plan
from .pieces import (QUARTER_TURNS, is_connected, pivot_ok, turn_cells,
                     turn_swept_cells)
from .printability import piece_report

SAMPLERS = ('auto', 'cut', 'rotor', 'climb')
MIN_PIECE_CELLS = 2       # 任意形状默认门槛：拒 1 格碎屑，允许 2–3 格小钥匙（手设计的 pin/rod 就是 2–3 格）
_ROTOR_ROD_MAX = 3        # rotor 的 1×1×L 杆最长 3 格（3×3×3 / 3×3×5 盒里实测的极限）
_CLIMB_STEPS = 400
_CLIMB_TEMP = 0.05
_DISASM_MAX_DEPTH = 20
_DISASM_MAX_STATES = 100_000    # 与 puzzle._general_summary 的预算一致，保证 solution.general 不缺步骤

_DIR_VECS = {'+x': (1, 0, 0), '-x': (-1, 0, 0), '+y': (0, 1, 0),
             '-y': (0, -1, 0), '+z': (0, 0, 1), '-z': (0, 0, -1)}
_NB = ((1, 0, 0), (-1, 0, 0), (0, 1, 0), (0, -1, 0), (0, 0, 1), (0, 0, -1))


def parse_box(spec):
    """把 `'3x3x3'`（也认 `×` / `*` / 三元组）解析成 (dx, dy, dz)，每个维度 ≥ 1。"""
    if isinstance(spec, str):
        text = spec.strip().lower().replace('×', 'x').replace('*', 'x')
        parts = text.split('x')
        if len(parts) != 3:
            raise ValueError(f'bad box {spec!r}: expected like 3x3x3')
        try:
            dims = tuple(int(p) for p in parts)
        except ValueError:
            raise ValueError(f'bad box {spec!r}: expected like 3x3x3') from None
    else:
        if isinstance(spec, (int, float, bool)) or not hasattr(spec, '__iter__'):
            raise ValueError(f'bad box {spec!r}: expected like 3x3x3 or a 3-sequence')
        dims = tuple(spec)
        if len(dims) != 3 or any(isinstance(v, bool) or not isinstance(v, int) for v in dims):
            raise ValueError(f'bad box {spec!r}: expected three integers')
        dims = tuple(int(v) for v in dims)
    if any(d < 1 for d in dims):
        raise ValueError(f'bad box {spec!r}: every dimension must be >= 1')
    return dims


def _box_cells(dims):
    return [(x, y, z) for x in range(dims[0]) for y in range(dims[1])
            for z in range(dims[2])]


def _partition(rng, cells, k):
    """Kruskal 随机生成树随机切 k−1 条树边 → k 个连通块。cells 必须连通，否则 None。"""
    cells = list(cells)
    n = len(cells)
    if k < 1 or n < k:
        return None
    if k == 1:
        return [sorted(cells)]
    idx = {c: i for i, c in enumerate(cells)}
    edges = []
    for i, c in enumerate(cells):
        for dv in ((1, 0, 0), (0, 1, 0), (0, 0, 1)):
            j = idx.get((c[0] + dv[0], c[1] + dv[1], c[2] + dv[2]))
            if j is not None:
                edges.append((i, j))
    rng.shuffle(edges)
    parent = list(range(n))

    def find(a):
        while parent[a] != a:
            parent[a] = parent[parent[a]]
            a = parent[a]
        return a

    tree = []
    for a, b in edges:
        ra, rb = find(a), find(b)
        if ra != rb:
            parent[ra] = rb
            tree.append((a, b))
    if len(tree) != n - 1:
        return None
    cut = set(rng.sample(range(len(tree)), k - 1))
    root = list(range(n))

    def find2(a):
        while root[a] != a:
            root[a] = root[root[a]]
            a = root[a]
        return a

    for ei, (a, b) in enumerate(tree):
        if ei in cut:
            continue
        ra, rb = find2(a), find2(b)
        if ra != rb:
            root[ra] = rb
    groups = {}
    for i, c in enumerate(cells):
        groups.setdefault(find2(i), []).append(c)
    return [sorted(g) for g in groups.values()]


def _sample_cut(rng, dims, k, holes):
    """随机切块：先把盒子里 holes 个格挖空（保连通），再随机切成 k 个连通块。"""
    cells = _box_cells(dims)
    if holes:
        if len(cells) - holes < k:
            return None
        for _ in range(16):
            drop = set(rng.sample(cells, holes))
            keep = [c for c in cells if c not in drop]
            if is_connected(keep):
                cells = keep
                break
        else:
            return None
    if len(cells) < k:
        return None
    return _partition(rng, cells, k)


def _sample_rotor(rng, dims, k, turn_play, holes):
    """旋转锁构造式采样：一根 1×1×L 杆绕轴转 90° 的扫掠区和转后出口通道留空，
    其余格（可再挖 holes 格）随机切成 k−1 块。

    预筛：杆在装配态 6 个方向都必须被别的件挡住（每个方向至少有一格位移落在
    「可分配给别人」的余料区里）—— keyed 模式要求杆完全不能动、可动的是别的小件
    （手设计的旋转锁就是 pin 先脱出，rod 再在笼里转）。返回 pieces 列表或 None。
    """
    if k < 2:
        return None
    cells = _box_cells(dims)
    cellset = set(cells)
    ta = rng.randrange(3)                       # 转轴方向
    plane = [a for a in range(3) if a != ta]
    if rng.random() < 0.5:
        plane.reverse()
    p, q = plane                                # 杆沿 q，p 固定
    max_l = min(_ROTOR_ROD_MAX, dims[q])
    if max_l < 2:
        return None
    length = rng.randint(2, max_l)
    t0 = rng.randrange(dims[ta])
    p0 = rng.randrange(dims[p])
    q0 = rng.randrange(dims[q] - length + 1)
    rod = []
    for i in range(length):
        c = [0, 0, 0]
        c[ta] = t0
        c[p] = p0
        c[q] = q0 + i
        rod.append(tuple(c))
    rodset = set(rod)
    sense = rng.choice((1, -1))
    mid = rod[rng.randrange(length)]            # 轴过杆里某一格的中心
    pivot2 = [0, 0, 0]
    pivot2[ta] = 2 * t0
    pivot2[p] = 2 * mid[p] + 1
    pivot2[q] = 2 * mid[q] + 1
    if not pivot_ok(pivot2, ta):
        return None
    mat = QUARTER_TURNS[ta][sense]
    rotated = set(turn_cells(rod, mat, pivot2))
    if any(c not in cellset for c in rotated) or rotated == rodset:
        return None
    sweep = turn_swept_cells(rod, ta, sense, pivot2, turn_play)
    if not sweep <= cellset:
        return None
    dirs = list(_DIR_VECS)
    rng.shuffle(dirs)
    d = _DIR_VECS[dirs[0]]
    path = set()
    for kk in range(1, max(dims) + 1):
        for c in rotated:
            cc = (c[0] + d[0] * kk, c[1] + d[1] * kk, c[2] + d[2] * kk)
            if cc in cellset:
                path.add(cc)
    forbidden = (sweep | path) - rodset
    for dv in _DIR_VECS.values():
        shifted = [(c[0] + dv[0], c[1] + dv[1], c[2] + dv[2]) for c in rod]
        shifted = [cc for cc in shifted if cc not in rodset]
        if all((cc not in cellset) or (cc in forbidden) for cc in shifted):
            return None
    rest = [c for c in cells if c not in rodset and c not in forbidden]
    if holes:
        if len(rest) - holes < k - 1:
            return None
        drop = set(rng.sample(rest, holes))
        rest = [c for c in rest if c not in drop]
    if len(rest) < k - 1 or not is_connected(rest):
        return None
    others = _partition(rng, rest, k - 1)
    if others is None:
        return None
    return [sorted(rod)] + others


def _climb_score(pieces):
    """爬山评分：直接逃逸方向数×4 + 多轴件数×2 + 死锁(无件可动)×3；0 = proper 且有件可滑。"""
    bs = BitSolver([sorted(p) for p in pieces])
    info = bs.analyze_assembled()
    escapes = sum(1 for m in info.values() for lim in m.values() if lim is None)
    multi = sum(1 for m in info.values() if len({d[1] for d in m}) > 1)
    movable = sum(1 for m in info.values() if m)
    return escapes * 4 + multi * 2 + (3 if movable == 0 else 0)


def _climb(rng, pieces, *, steps, min_cells):
    """从随机切块出发沿块边界移格爬山（两件都保持连通、件不少于 min_cells）。

    返回评分压到 0 的切块；没压到返回 None。
    """
    pieces = [sorted(p) for p in pieces]
    owner = {}
    for i, p in enumerate(pieces):
        for c in p:
            owner[c] = i
    sc = _climb_score(pieces)
    for _ in range(steps):
        if sc == 0:
            break
        cand = []
        for c, a in owner.items():
            for dv in _NB:
                b = owner.get((c[0] + dv[0], c[1] + dv[1], c[2] + dv[2]))
                if b is not None and b != a:
                    cand.append((c, a, b))
        if not cand:
            break
        c, a, b = rng.choice(cand)
        if len(pieces[a]) <= min_cells:
            continue
        na = [x for x in pieces[a] if x != c]
        if not is_connected(na):
            continue
        trial = list(pieces)
        trial[a] = sorted(na)
        trial[b] = sorted(pieces[b] + [c])
        nsc = _climb_score(trial)
        if nsc <= sc or rng.random() < _CLIMB_TEMP:
            pieces = trial
            owner[c] = b
            sc = nsc
    return pieces if sc == 0 else None


def _resolve_sampler(sampler, *, rotate, mode, min_level, k):
    if sampler not in SAMPLERS:
        raise ValueError(f'unknown sampler: {sampler!r}, expected one of {SAMPLERS}')
    if sampler == 'auto':
        if rotate:
            return 'rotor'
        # k=2 时随机切块本来就常出 proper（两件互锁）且快；爬山是给 k>=3 的
        if k >= 3 and (mode == 'proper' or min_level >= 2):
            return 'climb'
        return 'cut'
    if sampler == 'rotor' and not rotate:
        raise ValueError("sampler='rotor' 构造的是旋转锁，必须同时给 rotate=True")
    if sampler == 'climb' and rotate:
        raise ValueError("sampler='climb' 不构造转动，rotate=True 请用 sampler='rotor'")
    if sampler == 'climb' and mode == 'keyed':
        raise ValueError("sampler='climb' 目标是 proper / level>=2（无直接逃逸），keyed 请用 sampler='cut'")
    return sampler


def _plan_from_sep(sep, n):
    """把 Separation 摊成 [(件索引 tuple, 方向, 格数|None)]；没离板的件补一个脱出步。"""
    plan = [(tuple(mv.movers), mv.direction, None if mv.removed else mv.steps)
            for mv in sep.flat_path()]
    gone = {p for group, _d, k in plan if k is None for p in group}
    for p in range(n):
        if p not in gone:
            plan.append(((p,), '+x', None))
    return plan


def _eval_candidate(pcs, *, mode, min_level, require_unique, rotate, turn_play,
                    moves, max_bridge_cm2, min_bed_cm2, unit, clearance,
                    max_depth, max_states, deadline):
    """复评一个候选：求解器 → 唯一装配 → 完整拆解 → 可打印性。

    返回 (result | None, reason, metrics)，result = (pcs, metrics, plan, reports)。
    """
    if time.time() >= deadline:
        return None, 'deadline', {}
    try:
        ok, metrics = evaluate_pieces(
            pcs, mode=mode, min_level=min_level, max_depth=max_depth,
            max_states=max_states, require_unique=require_unique, deadline=deadline)
    except EnumerationTimeout:
        return None, 'deadline', {}
    if not ok:
        return None, str(metrics.get('reject') or 'rejected'), metrics
    if time.time() >= deadline:
        return None, 'deadline', metrics
    if rotate:
        if disassemble_pieces(pcs, Rules()) is not None:
            return None, 'no_rotation_needed', metrics
        rules = Rules(groups=True, merge=True, rotate=True, turn_play=turn_play,
                      goal='separate')
        try:
            sep = disassemble_pieces(pcs, rules, max_depth=_DISASM_MAX_DEPTH,
                                     max_states=_DISASM_MAX_STATES,
                                     deadline=deadline)
        except RuntimeError:
            return None, 'plan_state_limit', metrics
        if sep is None:
            if time.time() >= deadline:
                return None, 'deadline', metrics
            return None, 'not_disassemblable', metrics
        plan = _plan_from_sep(sep, len(pcs))
    else:
        if moves == 'strict':
            plan, err = _full_disassembly_plan(
                pcs, max_depth=_DISASM_MAX_DEPTH, max_states=_DISASM_MAX_STATES,
                deadline=deadline)
        else:
            plan, err = _general_disassembly_plan(
                pcs, moves, max_depth=_DISASM_MAX_DEPTH,
                max_states=_DISASM_MAX_STATES, deadline=deadline)
        if plan is None:
            if err == 'deadline':
                return None, 'deadline', metrics
            if err.startswith('state limit'):
                return None, 'plan_state_limit', metrics
            return None, 'not_disassemblable', metrics
    reports = [piece_report(p, unit, clearance) for p in pcs]
    if not all(r['closed'] and r['oriented'] and r['volume_cm3'] > 0
               for r in reports):
        return None, 'unprintable_mesh', metrics
    if max_bridge_cm2 is not None:
        if max(r['bridge_cm2'] for r in reports) > max_bridge_cm2 + 1e-9:
            return None, 'unprintable', metrics
    if min(r['bed_contact_cm2'] for r in reports) < min_bed_cm2 - 1e-9:
        return None, 'unprintable', metrics
    return (pcs, metrics, plan, reports), None, metrics


class _Stats:
    def __init__(self):
        self.total = {'attempts': 0, 'sampled': 0, 'evaluated': 0}
        self.rejected = Counter()

    def reject(self, reason):
        self.rejected[reason] += 1


def _parse_holes(holes, volume, pieces, auto):
    """把 holes 归一化成 (lo, hi)：None 自动、int 固定、'a-b' 或 (a, b) 区间。

    auto：proper / min_level>=2 的锁在实心 3×3×3 里几乎切不出来（实测 0 命中），
    空出的格是互锁的必要条件，所以自动挖 0..max(1, 体积//4) 个洞（随机取值）；
    其余模式（keyed / rotate）自动取 0（旋转锁的空格由转子扫掠区提供）。
    """
    max_h = volume - pieces
    if holes is None:
        if auto:
            return 0, min(max_h, max(1, volume // 4))
        return 0, 0
    if isinstance(holes, str):
        parts = holes.replace('..', '-').split('-')
        try:
            holes = (int(parts[0]), int(parts[1])) if len(parts) == 2 else int(parts[0])
        except (ValueError, IndexError):
            raise ValueError(f'bad holes spec: {holes!r}') from None
    if isinstance(holes, bool):
        raise ValueError(f'holes must be an integer, pair or None, got {holes!r}')
    if isinstance(holes, int):
        lo = hi = holes
    elif isinstance(holes, (tuple, list)) and len(holes) == 2 and all(
            isinstance(v, int) and not isinstance(v, bool) for v in holes):
        lo, hi = holes
    else:
        raise ValueError(f'holes must be an integer, pair or None, got {holes!r}')
    if lo < 0 or hi < lo or hi > max_h:
        raise ValueError(f'holes must satisfy 0 <= lo <= hi <= {max_h}, got {holes!r}')
    return lo, hi


def generate_boxcut(box, pieces, *, seed=0, time_limit=60.0, mode=None, min_level=1,
                    require_unique=True, moves='strict', rotate=False, turn_play=0.1,
                    holes=None, sampler='auto', min_piece_cells=None, printable=True,
                    unit=10.0, clearance=0.15, max_bridge_cm2=None, min_bed_cm2=0.0,
                    max_depth=8, max_states=200_000, name=None, verbose=False):
    """盒内切块生成：随机把 box 切成 pieces 个连通块并复评，命中即停。

    参数：
    - box：盒子尺寸（`'3x3x3'` 或 (3,3,3)）；
    - pieces：件数 k（>= 2）；
    - mode：keyed / proper / any；None 时 min_level<=1 取 keyed，否则取 proper
      （与 generate_puzzle 一致）；keyed + min_level>1 报错；
    - rotate=True：要求纯平移拆不开、必须靠 90° 转动才能拆（自动用 rotor 采样；
      turn_play 是转动间隙，默认 0.1 = 10 mm 格留 1 mm；有效侵蚀间隙取
      max(clearance, turn_play*unit/2) 并记进 provenance.print.clearance_mm）；
    - moves：非 rotate 时的拆解口径，'strict' = v1.0 单件，'group' = BurrTools 口径；
      rotate 时口径固定为组移动+合并+转动；
    - holes：从盒里预先挖掉的空格数（0 = 实心盒；空格谁都不归）。支持 int、
      'lo-hi' / (lo, hi) 每次尝试随机取区间内的洞数；None（默认）= 自动：
      proper / min_level>=2 取 0..max(1, 体积//4)（实心盒里几乎切不出 proper），
      其余模式取 0；
    - sampler：auto / cut / rotor / climb（auto 的选取见模块 docstring）；
    - min_piece_cells：单件最少格数，None 取默认 2（拒 1 格碎屑，允许 2–3 格小钥匙），
      0 关闭；
    - require_unique=True：要求唯一装配（小盒枚举很快；到 time_limit 没证出来按 deadline 放弃）；
    - printable=False 等价于不设桥接上限（max_bridge_cm2=None, min_bed_cm2=0）；
    - max_bridge_cm2=None 不按桥接拒收，只把实测最大桥接记为 provenance.print.max_bridge_cm2。
    返回 (puzzle, info)；预算内没命中抛 RuntimeError。
    """
    dims = parse_box(box)
    volume = dims[0] * dims[1] * dims[2]
    if isinstance(pieces, bool) or not isinstance(pieces, int):
        raise ValueError(f'pieces must be an integer, got {pieces!r}')
    if pieces < 2:
        raise ValueError('pieces must be >= 2')
    if time_limit <= 0:
        raise ValueError('time_limit must be > 0')
    if moves not in MOVES_MODES:
        raise ValueError(f'moves must be one of {MOVES_MODES}, got {moves!r}')
    if not (isinstance(turn_play, (int, float)) and not isinstance(turn_play, bool)
            and 0.0 <= turn_play < 1.0):
        raise ValueError('turn_play must be in [0, 1)')
    if mode is not None and mode not in ('keyed', 'proper', 'any'):
        raise ValueError(f'unknown mode: {mode!r}')
    if mode is None:
        mode = 'keyed' if min_level <= 1 else 'proper'
    if mode == 'keyed' and min_level > 1:
        raise ValueError('keyed mode can only produce level-1 puzzles')
    if min_piece_cells is not None:
        if isinstance(min_piece_cells, bool) or not isinstance(min_piece_cells, int):
            raise ValueError(f'min_piece_cells must be an integer or None, '
                             f'got {min_piece_cells!r}')
        if min_piece_cells < 0:
            raise ValueError('min_piece_cells must be >= 0')
    cells_floor = MIN_PIECE_CELLS if min_piece_cells is None else min_piece_cells
    if rotate and cells_floor > _ROTOR_ROD_MAX:
        raise ValueError(
            f'rotate=True 的转子杆是 1×1×L（L<={_ROTOR_ROD_MAX}），'
            f'min_piece_cells 必须 <= {_ROTOR_ROD_MAX}')
    sampler_used = _resolve_sampler(sampler, rotate=rotate, mode=mode,
                                    min_level=min_level, k=pieces)
    holes_lo, holes_hi = _parse_holes(
        holes, volume, pieces,
        auto=(not rotate) and (mode == 'proper' or min_level >= 2))
    holes_out = holes_lo if holes_lo == holes_hi else [holes_lo, holes_hi]
    if not printable:
        max_bridge_cm2 = None
        min_bed_cm2 = 0.0
    eff_clearance = (max(clearance, round(turn_play * unit / 2.0, 6))
                     if rotate else clearance)

    t0 = time.time()
    deadline = t0 + time_limit
    rng = random.Random(seed)
    stats = _Stats()
    floor = max(cells_floor, 1)
    result = None
    while time.time() < deadline:
        stats.total['attempts'] += 1
        h = holes_lo if holes_lo == holes_hi else rng.randint(holes_lo, holes_hi)
        if sampler_used == 'rotor':
            parts = _sample_rotor(rng, dims, pieces, turn_play, h)
        else:
            parts = _sample_cut(rng, dims, pieces, h)
        if parts is None:
            stats.reject('sample')
            continue
        stats.total['sampled'] += 1
        pcs = [sorted(p) for p in parts]
        if min(len(p) for p in pcs) < floor:
            stats.reject('tiny_piece')
            continue
        if sampler_used == 'climb':
            climbed = _climb(rng, pcs, steps=_CLIMB_STEPS, min_cells=floor)
            if climbed is None:
                stats.reject('climb_miss')
                continue
            pcs = climbed
        stats.total['evaluated'] += 1
        t1 = time.time()
        result, reason, metrics = _eval_candidate(
            pcs, mode=mode, min_level=min_level, require_unique=bool(require_unique),
            rotate=rotate, turn_play=turn_play, moves=moves,
            max_bridge_cm2=max_bridge_cm2, min_bed_cm2=min_bed_cm2, unit=unit,
            clearance=eff_clearance, max_depth=max_depth, max_states=max_states,
            deadline=deadline)
        if verbose:
            print(f'      候选 #{stats.total["evaluated"]} sizes='
                  f'{sorted(len(p) for p in pcs)} '
                  f'→ {"通过" if result else reason}  {time.time() - t1:.2f}s',
                  flush=True)
        if result is None:
            stats.reject(reason)
            continue
        break
    if result is None:
        raise RuntimeError(
            f'free box generation failed within {time_limit:.1f}s '
            f'(box={dims}, k={pieces}, sampler={sampler_used}, attempts={stats.total["attempts"]}, '
            f'evaluated={stats.total["evaluated"]}, rejected={dict(stats.rejected)})')

    pcs, metrics, plan, reports = result
    bridge_limit = (round(max(r['bridge_cm2'] for r in reports), 3)
                    if max_bridge_cm2 is None else max_bridge_cm2)
    general_rules = (Rules(groups=True, merge=True, rotate=True, turn_play=turn_play,
                           goal='separate') if rotate else None)
    gen_stats = {
        'planner': sampler_used,
        'shape': 'free',
        'sampler': sampler_used,
        'box': list(dims),
        'k': pieces,
        'holes': holes_out,
        'rotate': bool(rotate),
        'turn_play': turn_play if rotate else None,
        'require_unique': bool(require_unique),
        'min_piece_cells': cells_floor,
        'moves': 'rotate' if rotate else moves,
        'sizes': sorted(len(p) for p in pcs),
        'total': dict(stats.total),
        'rejected': dict(stats.rejected),
        'time_s': round(time.time() - t0, 2),
    }
    clean_metrics = {kk: v for kk, v in metrics.items() if kk != 'dof_assembled'}
    puzzle, info = _build_result(
        pcs, None, seed=seed, family='free', mode=mode, min_level=min_level,
        moves=[] if rotate else plan, metrics=clean_metrics, reports=reports,
        unit=unit, clearance=eff_clearance, max_bridge_cm2=bridge_limit,
        name=name or (f'free-form box {dims[0]}x{dims[1]}x{dims[2]} k={pieces} '
                      f'lock (seed {seed})'),
        stats=gen_stats,
        variant=(f'-{dims[0]}x{dims[1]}x{dims[2]}-k{pieces}-{mode}'
                 + ('-rot' if rotate else '')),
        general_rules=general_rules)
    prov = puzzle['provenance']
    prov.pop('piece_von_kanel', None)
    prov['shape'] = 'free'
    prov['route'] = 'boxcut'
    prov['box'] = list(dims)
    prov['k'] = pieces
    prov['holes'] = holes_out
    prov['sampler'] = sampler_used
    prov['rotate'] = bool(rotate)
    if rotate:
        prov['turn_play'] = turn_play
        prov['turn_gap_mm'] = round(turn_play * unit, 6)
        general = puzzle['solution'].get('general') or {}
        if general.get('complete') and general.get('steps'):
            prov['plan_moves'] = general['steps']
    prov['disassembly_moves'] = len(plan)
    info['sampler'] = sampler_used
    info['rotate'] = bool(rotate)
    info['box'] = list(dims)
    info['k'] = pieces
    return puzzle, info
