"""带约束定向生成：杆骨架 + 拆解计划约束传播 + 补全枚举 + 精确求解器过滤。

流程（候选筛选管线）：
1. 骨架：6 根 2×2×6 杆件在 6×6×6 盒子里的经典十字排布（按轴分 3 组各 2 根）；
   杆件相交格（受争议格）归哪根杆所有 = 待定的刻槽方案（每个格 2~3 个候选）。
2. 计划：随机生成一个拆解计划——若干「有界滑动」预步 + 逐根「脱出」；每一步
   对所有权变量做弧一致性传播（某格归件 i 所有 ⇒ 它滑动路径上的格不能归
   挡路的件 j 所有），传播途中用「强制格必须在可能格内连通」剪枝。
3. 补全：传播后剩下的自由格枚举（或随机抽样）全部所有权方案，剔除有零件不
   连通的。
4. 过滤：位掩码求解器判定装配态 DOF / level / 逃逸序列；可打印性（0.15 mm
   侵蚀网格闭合+定向+无桥接）；可选唯一装配（精确覆盖装配器，模对称）。
"""
import itertools
import random
from collections import Counter

from .assembler import solve_assemblies
from .fastsolver import BitSolver
from .pieces import is_connected, piece_id, von_kanel_number
from .printability import piece_report, printability_ok
from .puzzle import build_puzzle
from .solver import DIRECTIONS

FAMILY_BURR6 = 'burr6'
FAMILY_BURR9 = 'burr9'
GENERATOR_VERSION = '0.3'

# 经典六杆骨架（与 chinesejoinery 六根锁排布一致）：
# slot = (axis, lo_a, lo_b)；a、b 是除 axis 外按升序的另外两轴，截面 = [lo, lo+1]^2
BURR6_DIMS = (6, 6, 6)
BURR6_SLOTS = (
    (0, 2, 1), (0, 2, 3),   # x 向两根：截面 (y,z) 起点
    (1, 1, 2), (1, 3, 2),   # y 向两根：截面 (x,z) 起点
    (2, 2, 1), (2, 2, 3),   # z 向两根：截面 (x,y) 起点
)

# 九杆骨架（chinesejoinery 九根锁 / cashlo Zhuge Liang Puzzle 3.0 的 3+4+2 错位排布）：
# 2 根 x 向 + 4 根 y 向 + 3 根 z 向，2×2×10 杆，彼此错开 1 格；盒 10×10×10
BURR9_DIMS = (10, 10, 10)
BURR9_SLOTS = (
    (0, 5, 4), (0, 3, 4),                         # x 向 2 根：截面 (y,z) 起点
    (1, 3, 3), (1, 5, 5), (1, 3, 5), (1, 5, 3),   # y 向 4 根：截面 (x,z) 起点
    (2, 4, 4), (2, 2, 4), (2, 6, 4),              # z 向 3 根：截面 (x,y) 起点
)

_ALL_DIRS = ('+x', '-x', '+y', '-y', '+z', '-z')


class RodSkeleton:
    """杆骨架：每根杆沿 axis 贯穿盒子、截面 2×2；region = 杆的并集。"""

    def __init__(self, dims, slots):
        self.dims = tuple(int(v) for v in dims)
        self.slots = tuple(tuple(int(v) for v in s) for s in slots)
        self.slot_sets = [self._slot_cells(s) for s in self.slots]
        cover = {}
        for si, cells in enumerate(self.slot_sets):
            for c in cells:
                cover.setdefault(c, []).append(si)
        self.cover = {c: tuple(v) for c, v in cover.items()}
        self.region = sorted(self.cover)
        self.n_contested = sum(1 for v in self.cover.values() if len(v) > 1)
        self.initial_domain = {c: frozenset(self.cover[c]) for c in self.region}

    def _slot_cells(self, slot):
        axis, la, lb = slot
        if not 0 <= axis < 3:
            raise ValueError(f'bad slot axis: {slot}')
        other = [a for a in range(3) if a != axis]
        if not (0 <= la and la + 1 < self.dims[other[0]]
                and 0 <= lb and lb + 1 < self.dims[other[1]]):
            raise ValueError(f'slot {slot} out of box {self.dims}')
        out = []
        for v in range(self.dims[axis]):
            for u in (la, la + 1):
                for w in (lb, lb + 1):
                    c = [0, 0, 0]
                    c[axis] = v
                    c[other[0]] = u
                    c[other[1]] = w
                    out.append(tuple(c))
        return frozenset(out)

    @property
    def n(self):
        return len(self.slots)


def burr6_skeleton():
    return RodSkeleton(BURR6_DIMS, BURR6_SLOTS)


def burr9_skeleton():
    return RodSkeleton(BURR9_DIMS, BURR9_SLOTS)


_SKELETONS = {FAMILY_BURR6: burr6_skeleton, FAMILY_BURR9: burr9_skeleton}


# ------------------------------------------------------------ propagation

def _collision_pairs(skel, i, j, dir_vec, delta, max_steps):
    """件 i 的格 c 沿 dir_vec 滑 s 步（1≤s≤max_steps，None=不限）会撞到件 j 的格 c2。

    当前偏移 off_i / off_j 下：c + off_i + s·d = c2 + off_j
    ⇔ c2 - delta = c + s·d，其中 delta = off_i - off_j。
    返回 [(c, c2)]。
    """
    a = 0 if dir_vec[0] else (1 if dir_vec[1] else 2)
    sign = dir_vec[a]
    b, e = [x for x in range(3) if x != a]
    table = {}
    for c2 in skel.slot_sets[j]:
        key = (c2[b] - delta[b], c2[e] - delta[e])
        table.setdefault(key, []).append((c2[a] - delta[a], c2))
    pairs = []
    for c in skel.slot_sets[i]:
        ca = c[a]
        for ua, c2 in table.get((c[b], c[e]), ()):
            s = (ua - ca) * sign
            if s < 1 or (max_steps is not None and s > max_steps):
                continue
            pairs.append((c, c2))
    return pairs


def _apply_move_constraints(domain, skel, i, direction, steps, offsets, present):
    """传播「件 i 沿 direction 滑 1..steps 步（None=脱出）不碰撞」的所有蕴含约束。

    返回新 domain；矛盾返回 None。
    """
    dir_vec = DIRECTIONS[direction]
    pairs = []
    for j in present:
        if j == i:
            continue
        delta = tuple(offsets[i][x] - offsets[j][x] for x in range(3))
        for c, c2 in _collision_pairs(skel, i, j, dir_vec, delta, steps):
            pairs.append((c, c2, j))
    if not pairs:
        return domain
    domain = dict(domain)
    changing = True
    while changing:
        changing = False
        for c, c2, j in pairs:
            dc = domain[c]
            if i not in dc:
                continue
            dc2 = domain[c2]
            if j not in dc2:
                continue
            if dc == {i}:
                nd = dc2 - {j}
                if not nd:
                    return None
                domain[c2] = nd
                changing = True
            elif dc2 == {j}:
                nd = dc - {i}
                if not nd:
                    return None
                domain[c] = nd
                changing = True
    return domain


def _connectable_ok(domain, skel):
    """剪枝：每件的强制格必须能经由该件的可能格连通（并查/BFS）。"""
    for i, slot in enumerate(skel.slot_sets):
        possible = {c for c in slot if i in domain[c]}
        forced = [c for c in possible if domain[c] == {i}]
        if not forced:
            continue
        seen = {forced[0]}
        stack = [forced[0]]
        while stack:
            x, y, z = stack.pop()
            for q in ((x + 1, y, z), (x - 1, y, z), (x, y + 1, z),
                      (x, y - 1, z), (x, y, z + 1), (x, y, z - 1)):
                if q in possible and q not in seen:
                    seen.add(q)
                    stack.append(q)
        if any(f not in seen for f in forced):
            return False
    return True


def _add(off, vec, k):
    return (off[0] + vec[0] * k, off[1] + vec[1] * k, off[2] + vec[2] * k)


def sample_plan(rng, skel, pre_moves=0, max_slide=2):
    """随机拆解计划：pre_moves 个有界滑动预步，然后逐根脱出。

    返回 (domain, moves) 或 None（该次随机采样无可行计划）。
    moves = [(piece, direction, steps)]，steps None = 脱出。
    """
    n = skel.n
    domain = skel.initial_domain
    present = set(range(n))
    offsets = [(0, 0, 0)] * n
    moves = []
    for _ in range(pre_moves):
        cand = [(i, dn, k) for i in sorted(present) for dn in _ALL_DIRS
                for k in range(1, max_slide + 1)]
        rng.shuffle(cand)
        for i, dn, k in cand:
            nd = _apply_move_constraints(domain, skel, i, dn, k, offsets, present)
            if nd is None or not _connectable_ok(nd, skel):
                continue
            domain = nd
            offsets[i] = _add(offsets[i], DIRECTIONS[dn], k)
            moves.append((i, dn, k))
            break
        else:
            return None
    while len(present) > 1:
        pieces = sorted(present)
        rng.shuffle(pieces)
        placed = False
        for i in pieces:
            dirs = list(_ALL_DIRS)
            rng.shuffle(dirs)
            for dn in dirs:
                nd = _apply_move_constraints(domain, skel, i, dn, None, offsets, present)
                if nd is None or not _connectable_ok(nd, skel):
                    continue
                domain = nd
                present.discard(i)
                moves.append((i, dn, None))
                placed = True
                break
            if placed:
                break
        if not placed:
            return None
    return domain, moves


def _completions(domain, region, rng, n_slots, max_cap=4096):
    """把 domain 补全成所有权方案：yield list[set of cells]（每件一份）。"""
    free = [c for c in region if len(domain[c]) > 1]
    if not free:
        yield _pieces_from_owner({c: next(iter(domain[c])) for c in region}, n_slots)
        return
    opts = [sorted(domain[c]) for c in free]
    total = 1
    for o in opts:
        total *= len(o)
    base = {c: next(iter(domain[c])) for c in region if len(domain[c]) == 1}
    if total <= max_cap:
        for combo in itertools.product(*opts):
            owner = dict(base)
            owner.update(zip(free, combo))
            yield _pieces_from_owner(owner, n_slots)
    else:
        for _ in range(max_cap):
            owner = dict(base)
            for c, o in zip(free, opts):
                owner[c] = rng.choice(o)
            yield _pieces_from_owner(owner, n_slots)


def _pieces_from_owner(owner, n_slots):
    pieces = [set() for _ in range(n_slots)]
    for c, o in owner.items():
        pieces[o].add(c)
    return pieces


def _plan_conflict_free(pieces, moves, dims):
    """按计划逐步模拟平移，检查每一步路径都无碰撞（steps=None 为脱出）。

    弧一致性传播只强制「确定归属」的格对，剩余自由格之间的冲突靠这一步兜底：
    补全出的零件形状必须真正走通计划，计划才算可解见证。
    """
    n = len(pieces)
    pos = [[0, 0, 0] for _ in range(n)]
    present = set(range(n))
    escape_steps = max(dims) + 1
    for i, dname, steps in moves:
        d = DIRECTIONS[dname]
        limit = steps if steps is not None else escape_steps
        occ = set()
        for j in present:
            if j == i:
                continue
            pj = pos[j]
            for c in pieces[j]:
                occ.add((c[0] + pj[0], c[1] + pj[1], c[2] + pj[2]))
        pi = pos[i]
        for t in range(1, limit + 1):
            for c in pieces[i]:
                cc = (c[0] + pi[0] + d[0] * t, c[1] + pi[1] + d[1] * t,
                      c[2] + pi[2] + d[2] * t)
                if cc in occ:
                    return False
        if steps is None:
            present.discard(i)
        else:
            pos[i] = [pi[a] + d[a] * steps for a in range(3)]
    return True


# --------------------------------------------------------------- evaluation

def _level_info(bs, min_level, max_depth, max_states):
    """返回 (level_or_None, res_or_None, decisive)。decisive=False 表示状态数超限。"""
    try:
        res = bs.solve_level(max_depth=max_depth, max_states=max_states)
        return res.level, res, True
    except RuntimeError as exc:
        if 'no escape found' in str(exc):
            return None, None, True
        return None, None, False


def evaluate_pieces(pieces, *, mode='keyed', min_level=1, max_depth=8,
                    max_states=200_000, require_unique=True):
    """对一组候选零件做求解器侧过滤。返回 (ok, metrics)；metrics 含各级统计。"""
    metrics = {'reject': None}
    if not all(is_connected(p) for p in pieces):
        metrics['reject'] = 'disconnected'
        return False, metrics
    all_cells = [c for p in pieces for c in p]
    if len(all_cells) != len(set(all_cells)):
        metrics['reject'] = 'overlap'
        return False, metrics
    bs = BitSolver([sorted(p) for p in pieces])
    info = bs.analyze_assembled()
    dof = {i: dict(m) for i, m in info.items()}
    movable = [i for i, m in dof.items() if m]
    axes = {i: sorted({d[1] for d in m}) for i, m in dof.items() if m}
    escapes = sorted((i, d) for i, m in dof.items() for d, lim in m.items() if lim is None)
    multi_axis = any(len(ax) > 1 for ax in axes.values())
    metrics['dof_assembled'] = dof
    metrics['n_movable'] = len(movable)
    metrics['escapes_at_assembled'] = escapes
    metrics['multi_axis'] = multi_axis

    if multi_axis:
        metrics['reject'] = 'multi_axis'
        return False, metrics

    if mode == 'keyed':
        if len(movable) != 1 or len(axes[movable[0]]) != 1 or not escapes:
            metrics['reject'] = 'not_keyed'
            return False, metrics
    elif mode == 'proper':
        if escapes:
            metrics['reject'] = 'not_proper'
            return False, metrics
    elif mode != 'any':
        raise ValueError(f'unknown mode: {mode!r}')

    level, res, decisive = _level_info(bs, min_level, max_depth, max_states)
    metrics['level'] = level
    if not decisive:
        metrics['reject'] = 'state_limit'
        return False, metrics
    if level is None:
        metrics['reject'] = 'unsolvable'
        return False, metrics
    if level < min_level:
        metrics['reject'] = 'level_too_low'
        return False, metrics
    if res is not None:
        metrics['n_optimal'] = res.n_optimal
        metrics['optimal_moves'] = [
            (i, d, k) for i, d, k in res.optimal_moves
        ]
    orders = bs.count_escape_orders()
    metrics['escape_orders'] = orders.count
    metrics['escape_piece_orders'] = orders.piece_order_count

    if require_unique:
        region = sorted({c for p in pieces for c in p})
        unique = len(solve_assemblies([sorted(p) for p in pieces], region,
                                      canonical=True, limit=2))
        metrics['n_assemblies'] = unique
        if unique != 1:
            metrics['reject'] = 'not_unique'
            return False, metrics
    return True, metrics


def _unique_piece_ids(bodies):
    """给每件一个稳定且互不重复的 id（von Känel 编号优先）。"""
    ids = []
    seen = Counter()
    for cells in bodies:
        base = piece_id(cells)
        seen[base] += 1
        ids.append(base if seen[base] == 1 else f'{base}#{seen[base]}')
    return ids


def generate_puzzle(*, seed=0, family=FAMILY_BURR6, min_level=1, mode=None,
                    require_unique=True, printable=True, unit=10.0,
                    clearance=0.15, max_bridge_cm2=0.0, min_bed_cm2=0.0,
                    pre_moves=None, max_slide=2, max_attempts=2000,
                    max_completion_combos=4096, max_depth=8,
                    max_states=200_000, name=None):
    """按约束生成一个鲁班锁拼图。

    返回 (puzzle, info)：
    - puzzle：puzzle.json v0.1 dict（build_puzzle 构造，带 provenance）；
    - info：生成统计（尝试计划数、候选数、被拒原因、每件可打印性报告等）。
    搜索预算用完仍无解时抛 RuntimeError。
    """
    if family not in _SKELETONS:
        raise ValueError(f'unknown family: {family!r}')
    skel = _SKELETONS[family]()
    if mode is None:
        mode = 'keyed' if min_level <= 1 else 'proper'
    if mode == 'keyed' and min_level > 1:
        raise ValueError('keyed mode can only produce level-1 puzzles')
    if pre_moves is None:
        pre_moves = 0 if min_level <= 1 else min_level - 1

    rng = random.Random(seed)
    reject_stats = Counter()
    total = {'plans': 0, 'feasible_plans': 0, 'completions': 0, 'evaluated': 0}
    for _plan_try in range(max_attempts):
        total['plans'] += 1
        sampled = sample_plan(rng, skel, pre_moves=pre_moves, max_slide=max_slide)
        if sampled is None:
            reject_stats['plan'] += 1
            continue
        domain, moves = sampled
        total['feasible_plans'] += 1
        for owner_pieces in _completions(domain, skel.region, rng, skel.n,
                                         max_cap=max_completion_combos):
            total['completions'] += 1
            if not all(is_connected(p) for p in owner_pieces):
                reject_stats['disconnected'] += 1
                continue
            pieces = [sorted(p) for p in owner_pieces]
            if not _plan_conflict_free(pieces, moves, skel.dims):
                reject_stats['plan_collision'] += 1
                continue
            total['evaluated'] += 1
            ok, metrics = evaluate_pieces(
                pieces, mode=mode, min_level=min_level, max_depth=max_depth,
                max_states=max_states, require_unique=require_unique)
            if not ok:
                reject_stats[metrics['reject']] += 1
                continue
            reports = None
            if printable:
                reports = [piece_report(p, unit, clearance) for p in pieces]
                if not all(printability_ok(r, max_bridge_cm2=max_bridge_cm2,
                                           min_bed_cm2=min_bed_cm2) for r in reports):
                    reject_stats['unprintable'] += 1
                    continue
            return _build_result(
                pieces, skel, seed=seed, family=family, mode=mode,
                min_level=min_level, moves=moves, metrics=metrics,
                reports=reports, unit=unit, clearance=clearance,
                max_bridge_cm2=max_bridge_cm2, name=name,
                stats={'total': total, 'rejected': dict(reject_stats),
                       'pre_moves': pre_moves})
    raise RuntimeError(
        f'generation failed: no puzzle matched constraints after {max_attempts} plans '
        f'(stats: {dict(reject_stats)})')


def _build_result(pieces, skel, *, seed, family, mode, min_level, moves, metrics,
                  reports, unit, clearance, max_bridge_cm2, name, stats):
    # 零件本体坐标归一化后给 id（用归一化后的形状算 von Känel 编号）
    bodies = []
    for p in pieces:
        xs = [c[0] for c in p]
        ys = [c[1] for c in p]
        zs = [c[2] for c in p]
        lo = (min(xs), min(ys), min(zs))
        bodies.append([(c[0] - lo[0], c[1] - lo[1], c[2] - lo[2]) for c in p])
    ids = _unique_piece_ids(bodies)
    pieces_kv = list(zip(ids, pieces))
    report_of = dict(zip(ids, reports)) if reports is not None else None
    # 按 von Känel 编号（数字串优先）再稳定排序：数字按数值、其它按字典
    def _sort_key(item):
        pid = item[0]
        base = pid.split('#')[0]
        return (0, int(base), pid) if base.isdigit() else (1, 0, pid)
    pieces_kv.sort(key=_sort_key)
    diag = {
        'seed': seed,
        'generator': 'lubanlock',
        'generator_version': GENERATOR_VERSION,
        'family': family,
        'skeleton': family,
        'mode': mode,
        'min_level': min_level,
        'plan_moves': [
            {'piece': ids[i], 'direction': d,
             'steps': k if k is not None else 'escape'}
            for i, d, k in moves
        ],
        'piece_von_kanel': {
            pid: von_kanel_number(cells) for pid, cells in pieces_kv
        },
        'generation': stats,
    }
    sorted_reports = None
    if reports is not None:
        sorted_reports = [report_of[pid] for pid, _ in pieces_kv]
        diag['printability'] = {
            pid: {k: v for k, v in report_of[pid].items() if k != 'pose_tris'}
            for pid, _ in pieces_kv
        }
        diag['print'] = {
            'unit_mm': unit, 'clearance_mm': clearance,
            'max_bridge_cm2': max_bridge_cm2,
        }
    puzzle = build_puzzle(
        pieces_kv,
        id=f'gen-{family}-seed{seed}',
        name=name or f'{family} generated lock (seed {seed})',
        provenance={'kind': 'generated', **diag},
    )
    info = {
        'stats': stats,
        'metrics': metrics,
        'reports': sorted_reports,
        'plan_moves': moves,
        'piece_ids': [pid for pid, _ in pieces_kv],
    }
    return puzzle, info
