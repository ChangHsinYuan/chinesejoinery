"""带约束定向生成：杆骨架 + 拆解计划约束传播 + 补全枚举 + 精确求解器过滤。

流程（候选筛选管线）：
1. 骨架：2×2×L 杆件在 L×L×L 盒子里的错位十字排布（按轴分组）；杆件相交格
   （受争议格）归哪根杆所有 = 待定的刻槽方案。现有家族：
   burr6（6×6×6，2+2+2）、burr9（10×10×10，2+4+3）、burr10（3+4+3）、
   burr11（4+4+3）；后三个共用同一套错位骨架，只是 x 向平行杆数量不同。
2. 计划：随机生成一个拆解计划——若干「有界滑动」预步 + 逐根（或同向多根
   同时）「脱出」；每一步对所有权变量做弧一致性传播（某格归件 i 所有 ⇒ 它
   滑动路径上的格不能归挡路的件 j 所有），传播途中用「强制格必须在可能格
   内连通」剪枝。计划也可由外部大模型给出（planner='llm'，见 llm_planner）。
3. 补全：传播后剩下的自由格枚举/随机抽样（completion='random'）或带连通
   剪枝的回溯搜索（completion='search'）生成所有权方案，剔除有零件不连通的。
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
FAMILY_BURR10 = 'burr10'
FAMILY_BURR11 = 'burr11'
GENERATOR_VERSION = '0.6'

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

# 10/11 杆骨架：在 burr9 错位骨架上加平行的 x 向杆（避开已有杆的截面又不
# 破坏互锁）：(0,7,4) 得 3+4+3=10 根，(0,1,4) 与 (0,7,4) 都得 4+4+3=11 根。
BURR10_DIMS = (10, 10, 10)
BURR10_SLOTS = BURR9_SLOTS + ((0, 7, 4),)
BURR11_DIMS = (10, 10, 10)
BURR11_SLOTS = BURR9_SLOTS + ((0, 1, 4), (0, 7, 4))

_ALL_DIRS = ('+x', '-x', '+y', '-y', '+z', '-z')
EMPTY_OWNER = -1


class RodSkeleton:
    """杆骨架：每根杆沿 axis 贯穿盒子、截面 2×2；region = 杆的并集。

    allow_empty=True 时争议格多一个「谁都不归」的候选（EMPTY_OWNER），
    可产出有空格的非实心锁（类似 chinesejoinery 九根锁参考的 280/288 格）。
    """

    def __init__(self, dims, slots, allow_empty=False):
        self.dims = tuple(int(v) for v in dims)
        self.slots = tuple(tuple(int(v) for v in s) for s in slots)
        self.allow_empty = bool(allow_empty)
        self.slot_sets = [self._slot_cells(s) for s in self.slots]
        cover = {}
        for si, cells in enumerate(self.slot_sets):
            for c in cells:
                cover.setdefault(c, []).append(si)
        self.cover = {c: tuple(v) for c, v in cover.items()}
        self.region = sorted(self.cover)
        self.n_contested = sum(1 for v in self.cover.values() if len(v) > 1)
        self.initial_domain = {}
        for c in self.region:
            cands = frozenset(self.cover[c])
            if self.allow_empty and len(cands) > 1:
                cands = cands | {EMPTY_OWNER}
            self.initial_domain[c] = cands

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


def burr6_skeleton(allow_empty=False):
    return RodSkeleton(BURR6_DIMS, BURR6_SLOTS, allow_empty=allow_empty)


def burr9_skeleton(allow_empty=False):
    return RodSkeleton(BURR9_DIMS, BURR9_SLOTS, allow_empty=allow_empty)


def burr10_skeleton(allow_empty=False):
    return RodSkeleton(BURR10_DIMS, BURR10_SLOTS, allow_empty=allow_empty)


def burr11_skeleton(allow_empty=False):
    return RodSkeleton(BURR11_DIMS, BURR11_SLOTS, allow_empty=allow_empty)


_SKELETONS = {
    FAMILY_BURR6: burr6_skeleton,
    FAMILY_BURR9: burr9_skeleton,
    FAMILY_BURR10: burr10_skeleton,
    FAMILY_BURR11: burr11_skeleton,
}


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


def _norm_group(moving):
    if isinstance(moving, int):
        return (moving,)
    return tuple(sorted(moving))


def _apply_move_constraints(domain, skel, moving, direction, steps, offsets, present):
    """传播「moving 里的一件或多件同时沿 direction 滑 1..steps 步（None=脱出）不碰撞」的蕴含约束。

    moving 可以是单件索引或索引序列（多件同时同向平移，彼此相对位置不变）。
    只有不在 moving 里的件会挡路。返回新 domain；矛盾返回 None。
    """
    group = tuple(i for i in _norm_group(moving) if i in present)
    if not group:
        return domain
    gset = set(group)
    dir_vec = DIRECTIONS[direction]
    pairs = []
    for i in group:
        for j in present:
            if j in gset:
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
            if all(i not in dc for i in group):
                continue
            dc2 = domain[c2]
            if j not in dc2:
                continue
            for i in group:
                if i not in dc:
                    continue
                if dc == {i}:
                    nd = dc2 - {j}
                    if not nd:
                        return None
                    domain[c2] = nd
                    dc2 = nd
                    changing = True
                elif dc2 == {j}:
                    nd = dc - {i}
                    if not nd:
                        return None
                    domain[c] = nd
                    dc = nd
                    changing = True
    return domain


def _piece_connectable(domain, skel, i):
    """剪枝：件 i 的强制格必须能经由该件的可能格连通。"""
    possible = {c for c in skel.slot_sets[i] if i in domain[c]}
    forced = [c for c in possible if domain[c] == {i}]
    if not forced:
        return True
    seen = {forced[0]}
    stack = [forced[0]]
    while stack:
        x, y, z = stack.pop()
        for q in ((x + 1, y, z), (x - 1, y, z), (x, y + 1, z),
                  (x, y - 1, z), (x, y, z + 1), (x, y, z - 1)):
            if q in possible and q not in seen:
                seen.add(q)
                stack.append(q)
    return all(f in seen for f in forced)


def _connectable_ok(domain, skel):
    return all(_piece_connectable(domain, skel, i) for i in range(skel.n))


def _add(off, vec, k):
    return (off[0] + vec[0] * k, off[1] + vec[1] * k, off[2] + vec[2] * k)


def _pick_group(rng, present, multi, max_group):
    """随机挑一组要同时平移的件（multi=True 时按概率多件一起动，至少留 1 件不动）。"""
    pieces = sorted(present)
    if not multi or len(pieces) < 3:
        return (rng.choice(pieces),)
    if rng.random() < 0.5:
        return (rng.choice(pieces),)
    hi = min(max_group, len(pieces) - 1)
    if hi < 2:
        return (rng.choice(pieces),)
    k = rng.randint(2, hi)
    return tuple(sorted(rng.sample(pieces, k)))


def sample_plan(rng, skel, pre_moves=0, max_slide=2, multi=False, max_group=3):
    """随机拆解计划：pre_moves 个有界滑动预步，然后逐件/逐组脱出。

    multi=True 时允许同方向多件同时平移（有界预步或整组脱出）。
    返回 (domain, moves) 或 None（该次随机采样无可行计划）。
    moves = [(group, direction, steps)]，group 是件索引 tuple，steps None = 脱出。
    """
    n = skel.n
    domain = skel.initial_domain
    present = set(range(n))
    offsets = [(0, 0, 0)] * n
    moves = []
    if not multi:
        for _ in range(pre_moves):
            cand = [(i, dn, k) for i in sorted(present) for dn in _ALL_DIRS
                    for k in range(1, max_slide + 1)]
            rng.shuffle(cand)
            for i, dn, k in cand:
                nd = _apply_move_constraints(domain, skel, (i,), dn, k, offsets, present)
                if nd is None or not _connectable_ok(nd, skel):
                    continue
                domain = nd
                offsets[i] = _add(offsets[i], DIRECTIONS[dn], k)
                moves.append(((i,), dn, k))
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
                    nd = _apply_move_constraints(domain, skel, (i,), dn, None, offsets, present)
                    if nd is None or not _connectable_ok(nd, skel):
                        continue
                    domain = nd
                    present.discard(i)
                    moves.append(((i,), dn, None))
                    placed = True
                    break
                if placed:
                    break
            if not placed:
                return None
        return domain, moves
    for _ in range(pre_moves):
        for _try in range(48):
            group = _pick_group(rng, present, True, max_group)
            dn = rng.choice(_ALL_DIRS)
            k = rng.randint(1, max_slide)
            nd = _apply_move_constraints(domain, skel, group, dn, k, offsets, present)
            if nd is None or not _connectable_ok(nd, skel):
                continue
            domain = nd
            for i in group:
                offsets[i] = _add(offsets[i], DIRECTIONS[dn], k)
            moves.append((group, dn, k))
            break
        else:
            return None
    while len(present) > 1:
        for _try in range(48):
            group = _pick_group(rng, present, True, max_group)
            dn = rng.choice(_ALL_DIRS)
            nd = _apply_move_constraints(domain, skel, group, dn, None, offsets, present)
            if nd is None or not _connectable_ok(nd, skel):
                continue
            domain = nd
            for i in group:
                present.discard(i)
            moves.append((group, dn, None))
            break
        else:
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
        if o == EMPTY_OWNER:
            continue
        pieces[o].add(c)
    return pieces


def _search_completions(domain, skel, rng, max_nodes=5000):
    """回溯补全：MRV 排序自由格 + 每节点逐件连通剪枝，yield 连通的补全。

    与 _completions 的均匀随机抽样相比，在自由格多、连通率低的骨架上快
    几个数量级；按需惰性产出（调用方找到合格零件即可提前停）。
    """
    region = skel.region
    dom = {c: set(domain[c]) for c in region}
    free = [c for c in region if len(dom[c]) > 1]
    if not all(_piece_connectable(dom, skel, i) for i in range(skel.n)):
        return
    if not free:
        pieces = _pieces_from_owner({c: next(iter(dom[c])) for c in region}, skel.n)
        if all(p and is_connected(p) for p in pieces):
            yield pieces
        return
    order = sorted(free, key=lambda c: (len(dom[c]), rng.random()))
    nodes = 0
    budget_exhausted = False

    def bt(pos):
        nonlocal nodes, budget_exhausted
        nodes += 1
        if nodes > max_nodes:
            budget_exhausted = True
            return
        if pos == len(order):
            pieces = _pieces_from_owner(
                {c: next(iter(dom[c])) for c in region}, skel.n)
            if all(p and is_connected(p) for p in pieces):
                yield pieces
            return
        c = order[pos]
        old = dom[c]
        vals = list(old)
        rng.shuffle(vals)
        for v in vals:
            dom[c] = {v}
            if all(_piece_connectable(dom, skel, i) for i in range(skel.n)):
                yield from bt(pos + 1)
            if budget_exhausted:
                break
        dom[c] = old

    yield from bt(0)


def _plan_conflict_free(pieces, moves, dims):
    """按计划逐步模拟平移，检查每一步路径都无碰撞（steps=None 为脱出）。

    一条 move 可以是单件 (i, dir, steps) 或同向多件 (group, dir, steps)；
    同组零件相对位置不变、互不碰撞，只检查与非同组仍在场零件的碰撞。
    弧一致性传播只强制「确定归属」的格对，剩余自由格之间的冲突靠这一步兜底：
    补全出的零件形状必须真正走通计划，计划才算可解见证。
    """
    n = len(pieces)
    pos = [[0, 0, 0] for _ in range(n)]
    present = set(range(n))
    escape_steps = max(dims) + 1
    for mv in moves:
        raw, dname, steps = mv
        group = tuple(i for i in _norm_group(raw) if i in present)
        if not group:
            continue
        gset = set(group)
        d = DIRECTIONS[dname]
        limit = steps if steps is not None else escape_steps
        occ = set()
        for j in present:
            if j in gset:
                continue
            pj = pos[j]
            for c in pieces[j]:
                occ.add((c[0] + pj[0], c[1] + pj[1], c[2] + pj[2]))
        for i in group:
            pi = pos[i]
            for t in range(1, limit + 1):
                for c in pieces[i]:
                    cc = (c[0] + pi[0] + d[0] * t, c[1] + pi[1] + d[1] * t,
                          c[2] + pi[2] + d[2] * t)
                    if cc in occ:
                        return False
        if steps is None:
            for i in group:
                present.discard(i)
        else:
            for i in group:
                pi = pos[i]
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
                    max_states=200_000, require_unique=True, deadline=None):
    """对一组候选零件做求解器侧过滤。返回 (ok, metrics)；metrics 含各级统计。

    deadline 只作用于唯一装配的精确覆盖穷尽：到点抛 assembler.EnumerationTimeout，
    由调用方决定怎么处置（部分枚举结果不足以判「唯一」）。
    """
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
                                      canonical=True, limit=2, deadline=deadline))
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
                    max_states=200_000, allow_empty=False, multi=False,
                    max_group=3, completion='random', search_nodes=5000,
                    planner='random', llm_config=None, name=None):
    """按约束生成一个鲁班锁拼图。

    返回 (puzzle, info)：
    - puzzle：puzzle.json v0.1 dict（build_puzzle 构造，带 provenance）；
    - info：生成统计（尝试计划数、候选数、被拒原因、每件可打印性报告等）。
    allow_empty=True 允许争议格谁都不归（非实心锁）；multi=True 允许同向多件
    同时平移的拆解步；completion='search' 用回溯补全（自由格多时更快）；
    planner='llm' 让 OpenAI 兼容大模型给拆解计划（配置见 llm_planner）。
    搜索预算用完仍无解时抛 RuntimeError。
    """
    if family not in _SKELETONS:
        raise ValueError(f'unknown family: {family!r}')
    if multi and max_group < 2:
        raise ValueError('max_group must be >= 2 when multi=True')
    if completion not in ('random', 'search'):
        raise ValueError(f'unknown completion: {completion!r}')
    if planner not in ('random', 'llm'):
        raise ValueError(f'unknown planner: {planner!r}')
    skel = _SKELETONS[family](allow_empty=allow_empty)
    if mode is None:
        mode = 'keyed' if min_level <= 1 else 'proper'
    if mode == 'keyed' and min_level > 1:
        raise ValueError('keyed mode can only produce level-1 puzzles')
    if pre_moves is None:
        pre_moves = 0 if min_level <= 1 else min_level - 1

    llm = None
    if planner == 'llm':
        from .llm_planner import LLMConfig, PlanError, load_llm_config, plan_with_llm
        if isinstance(llm_config, LLMConfig):
            llm = llm_config
        elif isinstance(llm_config, dict):
            llm = load_llm_config(**llm_config)
        else:
            llm = load_llm_config()
    else:
        PlanError = ValueError

    rng = random.Random(seed)
    reject_stats = Counter()
    total = {'plans': 0, 'feasible_plans': 0, 'completions': 0, 'evaluated': 0}
    base_stats = {
        'pre_moves': pre_moves, 'allow_empty': allow_empty, 'multi': multi,
        'max_group': max_group if multi else None, 'completion': completion,
        'planner': planner,
    }
    if llm is not None:
        base_stats['llm_model'] = llm.model

    def _try_plan(domain, moves):
        if completion == 'search':
            candidates = _search_completions(domain, skel, rng, max_nodes=search_nodes)
        else:
            candidates = _completions(domain, skel.region, rng, skel.n,
                                      max_cap=max_completion_combos)
        for owner_pieces in candidates:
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
            return pieces, metrics, reports
        return None

    feedback = None
    while total['plans'] < max_attempts:
        total['plans'] += 1
        if planner == 'llm':
            try:
                domain, moves, _raw = plan_with_llm(
                    llm, skel, feedback=feedback, multi=multi,
                    max_slide=max_slide, max_group=max_group)
            except PlanError as exc:
                reject_stats['llm_plan'] += 1
                feedback = str(exc)
                continue
            feedback = None
        else:
            sampled = sample_plan(rng, skel, pre_moves=pre_moves, max_slide=max_slide,
                                  multi=multi, max_group=max_group)
            if sampled is None:
                reject_stats['plan'] += 1
                continue
            domain, moves = sampled
        total['feasible_plans'] += 1
        res = _try_plan(domain, moves)
        if res is not None:
            pieces, metrics, reports = res
            variant = ('-multi' if multi else '') + ('-empty' if allow_empty else '')
            return _build_result(
                pieces, skel, seed=seed, family=family, mode=mode,
                min_level=min_level, moves=moves, metrics=metrics,
                reports=reports, unit=unit, clearance=clearance,
                max_bridge_cm2=max_bridge_cm2, name=name, variant=variant,
                stats={'total': total, 'rejected': dict(reject_stats), **base_stats})
        if planner == 'llm':
            feedback = (
                'the plan passed geometric propagation but every connected filling '
                f'was rejected by the solver ({dict(reject_stats)}); '
                'propose a different disassembly plan'
            )
    raise RuntimeError(
        f'generation failed: no puzzle matched constraints after {max_attempts} plans '
        f'(stats: {dict(reject_stats)})')


def plan_move_pieces(mv):
    """从 provenance.plan_moves 的一条记录里取出移动的零件 id 列表。"""
    if 'pieces' in mv:
        return list(mv['pieces'])
    return [mv['piece']]


def _build_result(pieces, skel, *, seed, family, mode, min_level, moves, metrics,
                  reports, unit, clearance, max_bridge_cm2, name, stats,
                  variant='', general_rules=None):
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
    plan_moves = []
    for raw, d, k in moves:
        group = _norm_group(raw)
        entry = {'pieces': [ids[i] for i in group]} if len(group) > 1 else {'piece': ids[group[0]]}
        entry['direction'] = d
        entry['steps'] = k if k is not None else 'escape'
        plan_moves.append(entry)
    diag = {
        'seed': seed,
        'generator': 'lubanlock',
        'generator_version': GENERATOR_VERSION,
        'family': family,
        'skeleton': family,
        'mode': mode,
        'min_level': min_level,
        'planner': stats.get('planner', 'random'),
        'completion': stats.get('completion', 'random'),
        'plan_moves': plan_moves,
        'piece_von_kanel': {
            pid: von_kanel_number(cells) for pid, cells in pieces_kv
        },
        'generation': stats,
    }
    if 'llm_model' in stats:
        diag['llm_model'] = stats['llm_model']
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
        id=f'gen-{family}-seed{seed}{variant}',
        name=name or f'{family} generated lock (seed {seed})',
        provenance={'kind': 'generated', **diag},
        general_rules=general_rules,
    )
    info = {
        'stats': stats,
        'metrics': metrics,
        'reports': sorted_reports,
        'plan_moves': moves,
        'piece_ids': [pid for pid, _ in pieces_kv],
    }
    return puzzle, info
