"""通用拆解引擎（v2 内核）：按 BurrTools 的拆解模型重建，覆盖组移动与分离递归。

与 solver.py / fastsolver.py 的分工：那两个是 v1.0 的「只许单件平移」严格口径，
数值已被 122 个测试和 12 个示例钉住，本模块**不替换它们**，只补上它们表达不了的：

- 一步同时带动多件（BurrTools `movementanalysator.cpp:790/806` 的 case 1/2）；
- 两个互不依赖的同向同距移动并成一步（`:849` 的 case 99）；
- 目标是「分裂」而不是「第一件单独脱出」，分裂后对两半各自递归（`disassembler_0.cpp:31`）；
- 绕轴换朝向（`:881` 的 case 3）—— 只许 90° 整转、轴须平行坐标轴、轴心过格心或格角，
  且判合法性看**整段扫掠体**而不是终点（BurrTools 自己也是：`rotationgeometry.cpp:330`）。
  与 BurrTools 一致地**默认关闭**（GUI 默认 Off、CLI 要 `-R`、Python 默认 ROTATION_OFF）。

坐标约定：状态里每件记 `(r, dx, dy, dz)`，`shapes[p][0]` 必须等于该件装配态的格坐标，
所以初始状态恒为 `(0, 0, 0, 0)`。v1.0 的 state 只有平移三元组，就是这里 r 恒 0 的特例。
"""
from dataclasses import dataclass
import time

from .pieces import (QUARTER_TURNS, ROTATIONS24, normalize_cells, pivot_ok,
                     rotate_cells, turn_cells, turn_swept_cells)

DIR_NAMES = ('+x', '-x', '+y', '-y', '+z', '-z')
DIR_VECS = {
    '+x': (1, 0, 0),
    '-x': (-1, 0, 0),
    '+y': (0, 1, 0),
    '-y': (0, -1, 0),
    '+z': (0, 0, 1),
    '-z': (0, 0, -1),
}
AXIS_OF = {n: (0 if d[0] else (1 if d[1] else 2)) for n, d in DIR_VECS.items()}
XYZ = 'xyz'


@dataclass(frozen=True)
class Rules:
    """口径开关。`Rules.strict()` 等价于 v1.0 求解器的语义。"""

    groups: bool = True           # 一步可带动多件
    merge: bool = True            # 一步可合并两个互不依赖的移动
    rotate: bool = False          # 一步可换朝向（90° 整转，只对单件生效）
    group_fraction: float = 0.5   # 组大小上限占现存件数比例，BurrTools 用 1/2
    goal: str = 'separate'        # 'separate' 任何件或组移出即分裂；'escape' 必须单件脱出
    turn_play: float = 0.0        # 转动合法性里的方格收缩量（1=格边长）；打印件实测约 0.03

    @staticmethod
    def strict():
        return Rules(groups=False, merge=False, rotate=False, goal='escape')

    def __post_init__(self):
        if self.goal not in ('separate', 'escape'):
            raise ValueError(f'unknown goal {self.goal!r}')
        if not 0.0 <= self.turn_play < 1.0:
            raise ValueError(f'turn_play {self.turn_play} 必须在 [0, 1) 内')


@dataclass(frozen=True)
class Move:
    """一步宏移动。slides 是「件号 → 本步位移」，removed 是本步离板的件。

    同一移动里所有件的位移必须相同——BurrTools 的 merger 也是这个约束。
    turn 是 case 3：一件绕平行坐标轴的直线转 90°，`drel` 是它平移分量的变化，
    `pivot2` 是轴线上一点的二倍坐标（偶数过格角、奇数过格心，见 pieces.pivot_ok）。
    """

    slides: tuple = ()      # ((piece, (dx, dy, dz)), ...) 件号升序
    removed: tuple = ()     # 离板件号，升序
    direction: str = ''
    steps: int = 0          # 抽出步记 0
    turn: tuple = ()        # ((piece, r_from, r_to, axis, sense, pivot2, drel), ...)

    @property
    def movers(self):
        if self.slides:
            return tuple(p for p, _ in self.slides)
        if self.turn:
            return tuple(t[0] for t in self.turn)
        return self.removed

    def label(self):
        who = '、'.join(str(p) for p in self.movers)
        if self.turn:
            _, r_from, r_to, axis, sense, pivot2, _drel = self.turn[0]
            b, c = (axis + 1) % 3, (axis + 2) % 3
            ang = '顺' if sense < 0 else '逆'
            return (f'{who} 绕 {XYZ[axis]} {ang}90°（{r_from}→{r_to}，'
                    f'轴过 {XYZ[b]}={pivot2[b] / 2:g} {XYZ[c]}={pivot2[c] / 2:g}）')
        return f'{who} 抽出（{self.direction}）' if self.removed else f'{who} {self.direction} {self.steps}'


class OutOfRangeError(Exception):
    """偏移超出棋盘余量，需要用更大的 off_pad 重建 Board。"""


def _orientations(piece, twist):
    """件 p 的各朝向，全部用**装配坐标**书写：第 0 个就是装配态本身。

    twist=True 时补上其余互不相同的 24 真旋转，都摆到装配态的最小角上，于是
    `(r, dx, dy, dz)` 里的 r 只在 r=0、偏移 0 时对应装配位形。90° 整转必然落回
    这张表里（旋转群对 90° 封闭），所以 `Board._turns_for` 的查表不会 miss。
    """
    cells = [tuple(int(v) for v in c) for c in piece]
    if not twist:
        return [cells]
    origin = tuple(min(c[a] for c in cells) for a in range(3))
    seen = {normalize_cells(cells)}
    out = [cells]
    for m in ROTATIONS24:
        s = normalize_cells(rotate_cells(cells, m))
        if s in seen:
            continue
        seen.add(s)
        out.append([(origin[0] + c[0], origin[1] + c[1], origin[2] + c[2])
                    for c in sorted(s)])
    return out


class Board:
    """位掩码棋盘。

    shapes[p] = 该件允许的朝向体素集列表（装配坐标下），第 0 个必须是装配态本身。
    """

    def __init__(self, shapes, off_pad=None):
        self.n = len(shapes)
        if self.n == 0:
            raise ValueError('shapes must be non-empty')
        self.norm = tuple(
            tuple(frozenset((int(c[0]), int(c[1]), int(c[2])) for c in cells) for cells in per)
            for per in shapes
        )
        for p, per in enumerate(self.norm):
            if not per:
                raise ValueError(f'piece {p} has no orientation')
        all_cells = [c for per in self.norm for s in per for c in s]
        self.lo = tuple(min(c[a] for c in all_cells) for a in range(3))
        self.hi = tuple(max(c[a] for c in all_cells) for a in range(3))
        self.span = tuple(self.hi[a] - self.lo[a] + 1 for a in range(3))
        max_span = max(self.span)
        self.off_pad = max_span if off_pad is None else int(off_pad)
        self.slack = self.off_pad + max_span
        self.sx = self.span[0] + 2 * self.slack
        self.sy = self.span[1] + 2 * self.slack
        self.sz = self.span[2] + 2 * self.slack
        self.stride = (1, self.sx, self.sx * self.sy)
        self.bits = self.sx * self.sy * self.sz
        self.base = []
        self.box_lo = []
        self.box_hi = []
        for per in self.norm:
            bases, los, his = [], [], []
            for cells in per:
                bases.append(self._pack(cells))
                los.append(tuple(min(c[a] for c in cells) for a in range(3)))
                his.append(tuple(max(c[a] for c in cells) for a in range(3)))
            self.base.append(tuple(bases))
            self.box_lo.append(tuple(los))
            self.box_hi.append(tuple(his))
        self.orient_of = tuple(
            {normalize_cells(cells): r for r, cells in enumerate(per)} for per in self.norm)
        self.twist = any(len(per) > 1 for per in self.norm)
        self._turn_cache = {}
        self.init_state = tuple((0, 0, 0, 0) for _ in range(self.n))

    @classmethod
    def from_pieces(cls, pieces, off_pad=None, twist=False):
        """每件只有一个朝向（装配态）时的便捷构造；twist=True 预先放入 24 朝向。"""
        return cls([_orientations(p, twist) for p in pieces], off_pad=off_pad)

    # ------------------------------------------------------------ 掩码

    def _pack(self, cells):
        """装配坐标下的格集合 → 位掩码；越出网格抛 OutOfRangeError。"""
        m = 0
        for x, y, z in cells:
            ix = x - self.lo[0] + self.slack
            iy = y - self.lo[1] + self.slack
            iz = z - self.lo[2] + self.slack
            if ix < 0 or iy < 0 or iz < 0 or ix >= self.sx or iy >= self.sy or iz >= self.sz:
                raise OutOfRangeError('cells leave the grid')
            m |= 1 << (ix + self.sx * (iy + self.sy * iz))
        return m

    def shift(self, mask, vec):
        delta = vec[0] + self.sx * vec[1] + self.sx * self.sy * vec[2]
        if delta >= 0:
            out = mask << delta
            if out >> self.bits:
                raise OutOfRangeError(f'shift {vec} leaves the grid')
        else:
            dropped = mask & ((1 << (-delta)) - 1)
            if dropped:
                raise OutOfRangeError(f'shift {vec} leaves the grid')
            out = mask >> (-delta)
        return out

    def mask_of(self, state, p):
        r, dx, dy, dz = state[p]
        if r is None:
            return 0
        return self.shift(self.base[p][r], (dx, dy, dz))

    def alive(self, state):
        return tuple(p for p in range(self.n) if state[p][0] is not None)

    def cells_at(self, state, p):
        """件 p 在该状态下的实际格坐标，用于给子问题重建 Board。"""
        r, dx, dy, dz = state[p]
        if r is None:
            raise ValueError(f'piece {p} is off the board in this state')
        return frozenset((c[0] + dx, c[1] + dy, c[2] + dz) for c in self.norm[p][r])

    def rewind(self, start, path):
        """走完 path 除了最后一步。"""
        st = start
        for mv in path[:-1]:
            st = self.apply(st, mv)
        return st

    # ------------------------------------------------------------ 90° 转动（case 3）

    def _turns_for(self, p, r, play):
        """件 p 在朝向 r 下几何上可行的 90° 转动，**不看别的件占位**（那是 moves() 的事）。

        返回 `((rp, axis, sense, pivot2, drel, end_mask, swept_mask), ...)`。`pivot2`、
        `end_mask`、`swept_mask` 都写在 base 帧（未平移），运行时按 state 的偏移 shift。
        只依赖 (件, 朝向, play)，与棋盘占用无关，所以懒生成 + 缓存。
        """
        key = (p, r, round(play, 6))
        hit = self._turn_cache.get(key)
        if hit is not None:
            return hit
        cells = self.norm[p][r]
        lo = tuple(min(c[a] for c in cells) for a in range(3))
        hi = tuple(max(c[a] for c in cells) for a in range(3))
        out = []
        for axis in range(3):
            b, c = (axis + 1) % 3, (axis + 2) % 3
            # 轴心取值范围 = 该件面内 footprint 的一圈格角/格心，与 BurrTools
            # movementanalysator.cpp:1450-1453 的 min-1..max+1 等价（本模块格心为奇数）
            for pb in range(2 * lo[b], 2 * hi[b] + 3):
                for pc in range(2 * lo[c], 2 * hi[c] + 3):
                    piv = [0, 0, 0]
                    piv[b], piv[c] = pb, pc
                    # 一奇一偶的棱中点轴把格点集映不到格点集上，BurrTools 直接 skip
                    if not pivot_ok(piv, axis):
                        continue
                    for sense in (1, -1):
                        cand = self._try_turn(p, r, axis, sense, piv, play)
                        if cand is not None:
                            out.append(cand)
        hit = tuple(out)
        self._turn_cache[key] = hit
        return hit

    def _try_turn(self, p, r, axis, sense, piv, play):
        cells = self.norm[p][r]
        rot = turn_cells(cells, QUARTER_TURNS[axis][sense], piv)
        rp = self.orient_of[p].get(normalize_cells(rot))
        if rp is None:
            return None
        mn = tuple(min(q[a] for q in rot) for a in range(3))
        drel = tuple(mn[a] - self.box_lo[p][rp][a] for a in range(3))
        if rp == r and drel == (0, 0, 0):
            return None
        end_mask = self._pack(rot)
        swept_mask = self._pack(turn_swept_cells(cells, axis, sense, piv, play))
        return (rp, axis, sense, tuple(piv), drel, end_mask, swept_mask)

    # ------------------------------------------------------------ 单方向可达距离

    def slide_limit(self, mover_mask, others_mask, direction, mover_lo, mover_hi,
                    other_lo, other_hi):
        """mover 沿 direction 最多连走几格；None = 无界（整组能抽出）。

        与 solver.slide_limit 同语义，只是 mover 可以是一组件的并集，
        other_lo/hi 是**组外**件沿该轴的包围盒极值。
        """
        if others_mask == 0:
            return None
        axis = 0 if direction[0] else (1 if direction[1] else 2)
        sign = direction[axis]
        bound = (other_hi - mover_lo) if sign > 0 else (mover_hi - other_lo)
        if bound <= 0:
            return None
        grid_lo = self.lo[axis] - self.slack
        grid_hi = self.hi[axis] + self.slack
        if sign > 0 and mover_hi + bound > grid_hi:
            raise OutOfRangeError(f'slide leaves grid along axis {axis}')
        if sign < 0 and mover_lo - bound < grid_lo:
            raise OutOfRangeError(f'slide leaves grid along axis {axis}')
        step = self.stride[axis]
        cur = mover_mask
        for k in range(1, bound + 1):
            cur = cur << step if sign > 0 else cur >> step
            if cur & others_mask:
                return k - 1
        return None

    # ------------------------------------------------------------ 后继

    def moves(self, state, rules):
        """该状态下的全部合法平移步（已去重），返回 list[Move]。"""
        alive = self.alive(state)
        if len(alive) < 2:
            return []
        masks = {p: self.mask_of(state, p) for p in alive}
        occ = 0
        for m in masks.values():
            occ |= m
        lo_of, hi_of = {}, {}
        for p in alive:
            r, dx, dy, dz = state[p]
            off = (dx, dy, dz)
            lo_of[p] = tuple(self.box_lo[p][r][a] + off[a] for a in range(3))
            hi_of[p] = tuple(self.box_hi[p][r][a] + off[a] for a in range(3))

        def union_mask(group):
            m = 0
            for p in group:
                m |= masks[p]
            return m

        def others_mask(group):
            m = occ
            for p in group:
                m &= ~masks[p]
            return m

        def extent(group, axis):
            return (min(lo_of[p][axis] for p in group),
                    max(hi_of[p][axis] for p in group))

        def blockers(group, dname, t):
            d = DIR_VECS[dname]
            vec = (d[0] * t, d[1] * t, d[2] * t)
            hit = self.shift(union_mask(group), vec) & others_mask(group)
            return tuple(p for p in alive if p not in group and masks[p] & hit)

        cap = max(1, int(len(alive) * rules.group_fraction)) if rules.groups else 1
        out, seen = [], set()

        def emit(group, dname, k):
            if rules.goal == 'escape' and k is None and len(group) != 1:
                return
            d = DIR_VECS[dname]
            if k is None:
                mv = Move(removed=tuple(sorted(group)), direction=dname)
            else:
                mv = Move(
                    slides=tuple((p, (d[0] * k, d[1] * k, d[2] * k)) for p in sorted(group)),
                    direction=dname, steps=k)
            key = (mv.slides, mv.removed, mv.direction)
            if key not in seen:
                seen.add(key)
                out.append(mv)

        for i in alive:
            for dname in DIR_NAMES:
                d = DIR_VECS[dname]
                axis = AXIS_OF[dname]
                # 先按「只动 i」扫一遍，这是 v1.0 的口径
                om = others_mask((i,))
                m_lo, m_hi = extent((i,), axis)
                o_lo = min(lo_of[p][axis] for p in alive if p != i)
                o_hi = max(hi_of[p][axis] for p in alive if p != i)
                lim = self.slide_limit(masks[i], om, d, m_lo, m_hi, o_lo, o_hi)
                if lim is None:
                    emit((i,), dname, None)
                    continue
                for k in range(1, lim + 1):
                    emit((i,), dname, k)
                if not rules.groups or cap <= 1:
                    continue
                # 再试带动别人的组：k 从 lim+1 起，每次把撞上的件并进组
                group = (i,)
                k = lim + 1
                while len(group) < cap:
                    blocked = blockers(group, dname, k)
                    if not blocked:
                        break
                    nxt = tuple(sorted(set(group) | set(blocked)))
                    if len(nxt) > cap:
                        break
                    group = nxt
                    gm = union_mask(group)
                    om = others_mask(group)
                    m_lo, m_hi = extent(group, axis)
                    rest = [p for p in alive if p not in group]
                    if not rest:
                        break
                    o_lo = min(lo_of[p][axis] for p in rest)
                    o_hi = max(hi_of[p][axis] for p in rest)
                    lim = self.slide_limit(gm, om, d, m_lo, m_hi, o_lo, o_hi)
                    if lim is None:
                        emit(group, dname, None)
                        break
                    if lim >= k:
                        for kk in range(k, lim + 1):
                            emit(group, dname, kk)
                        k = lim + 1
                    else:
                        k = lim + 1
        if rules.rotate:
            for i in alive:
                r_i, dx, dy, dz = state[i]
                off = (dx, dy, dz)
                om = others_mask((i,))
                taken = set()
                for rp, axis, sense, piv, drel, end_mask, sw_mask in \
                        self._turns_for(i, r_i, rules.turn_play):
                    # 落点相同的多条弧线在搜索里等价（都是一步），留第一条即可
                    if (rp, drel) in taken:
                        continue
                    # 合法性判整段扫掠体，不是只看终点（rotationgeometry.cpp:330）
                    if self.shift(end_mask, off) & om:
                        continue
                    if self.shift(sw_mask, off) & om:
                        continue
                    taken.add((rp, drel))
                    out.append(Move(turn=((i, r_i, rp, axis, sense,
                                           (piv[0] + 2 * dx, piv[1] + 2 * dy,
                                            piv[2] + 2 * dz), drel),),
                                    direction='turn'))
        if rules.merge:
            _merge_into(out, self, rules, masks, occ, lo_of, hi_of, alive)
        return out

    def apply(self, state, mv):
        out = list(state)
        for p, vec in mv.slides:
            r, ox, oy, oz = state[p]
            out[p] = (r, ox + vec[0], oy + vec[1], oz + vec[2])
        for t in mv.turn:
            p, _rf, rt, _axis, _sense, _piv, drel = t
            _r, ox, oy, oz = state[p]
            out[p] = (rt, ox + drel[0], oy + drel[1], oz + drel[2])
        for p in mv.removed:
            out[p] = (None, 0, 0, 0)
        return tuple(out)

    def successors(self, state, rules):
        return [(mv, self.apply(state, mv)) for mv in self.moves(state, rules)]


def _merge_into(out, board, rules, masks, occ, lo_of, hi_of, alive):
    """case 99：同方向、同格数、彼此都不要求对方跟着动的两个单件移动并成一步。

    合并只并成对，不受 `groups` 的组容量限制——它描述的是「一只手带两件」，
    而不是 case 1/2 的「一件撞上一件被迫带着走」。
    """
    singles = {}
    for mv in out:
        if mv.removed or mv.turn or len(mv.movers) != 1:
            continue
        singles.setdefault((mv.direction, mv.steps), []).append(mv.movers[0])
    known = {(tuple(sorted(mv.movers)), mv.direction, mv.steps) for mv in out}
    for (dname, k), ps in singles.items():
        if len(ps) < 2:
            continue
        d = DIR_VECS[dname]
        axis = AXIS_OF[dname]
        for a in range(len(ps)):
            for b in range(a + 1, len(ps)):
                group = tuple(sorted({ps[a], ps[b]}))
                if (group, dname, k) in known:
                    continue
                gm = 0
                om = occ
                for p in group:
                    gm |= masks[p]
                    om &= ~masks[p]
                rest = [p for p in alive if p not in group]
                if not rest:
                    continue
                m_lo = min(lo_of[p][axis] for p in group)
                m_hi = max(hi_of[p][axis] for p in group)
                o_lo = min(lo_of[p][axis] for p in rest)
                o_hi = max(hi_of[p][axis] for p in rest)
                lim = board.slide_limit(gm, om, d, m_lo, m_hi, o_lo, o_hi)
                if lim is None or lim >= k:
                    out.append(Move(
                        slides=tuple((p, (d[0] * k, d[1] * k, d[2] * k)) for p in group),
                        direction=dname, steps=k))
                    known.add((group, dname, k))


@dataclass
class Separation:
    """拆解树节点。ids/path/removed 里的件号都是**原拼图**的件号。"""

    ids: tuple
    path: tuple = ()       # 从本节点起点到第一次分裂的 Move 序列
    removed: tuple = ()    # 分裂时被移出的那组
    left: object = None    # 留下的那半
    right: object = None   # 被移出那组的后续拆法

    def moves_to_split(self):
        return len(self.path)

    def sum_moves(self):
        total = len(self.path)
        for child in (self.left, self.right):
            if child is not None:
                total += child.sum_moves()
        return total

    def moves_text(self):
        if not self.path:
            return '0'
        parts = [str(len(self.path))]
        for child in (self.left, self.right):
            parts.append(child.moves_text() if child is not None else '0')
        return '.'.join(parts)

    def flat_path(self):
        """摊平成一条能走通到底的移动序列（只跟板上那一支，不含抽出组的内部拆解）。"""
        seq = list(self.path)
        if self.left is not None:
            seq.extend(self.left.flat_path())
        return seq

    def all_steps(self):
        """整棵树的移动：板上链条 + 每一支被抽出组自己的后续拆分。"""
        seq = list(self.path)
        for child in (self.left, self.right):
            if child is not None:
                seq.extend(child.all_steps())
        return seq


def _map_path(path, ids):
    """把棋盘件号的移动翻译成原始件号（子棋盘重新编号，树要对外用同一套件号）。"""
    return tuple(
        Move(slides=tuple((ids[p], v) for p, v in mv.slides),
             removed=tuple(ids[p] for p in mv.removed),
             direction=mv.direction, steps=mv.steps,
             turn=tuple((ids[t[0]],) + t[1:] for t in mv.turn))
        for mv in path
    )


def first_separation(board, rules, state=None, max_depth=20, max_states=200_000, deadline=None):
    """BFS 到第一次分裂。返回 (path|None, stats)。"""
    start = board.init_state if state is None else state
    frontier = {start: 1}
    dist = {start: 0}
    parent = {}
    depth = 0
    explored = 0
    while frontier:
        hits = []
        infos = {}
        for st, ways in frontier.items():
            if deadline is not None and time.time() >= deadline:
                return None, {'explored': explored, 'aborted': 'deadline'}
            nxt_states = [(mv, board.apply(st, mv)) for mv in board.moves(st, rules)]
            infos[st] = nxt_states
            explored += 1
            for mv, ns in nxt_states:
                if mv.removed:
                    hits.append((st, mv, ways))
        if hits:
            st, mv, _w = hits[0]
            path = [mv]
            while st != start:
                prev, pmv = parent[st]
                path.append(pmv)
                st = prev
            path.reverse()
            return tuple(path), {'explored': explored,
                                 'n_optimal': sum(w for _s, _m, w in hits)}
        if depth >= max_depth:
            return None, {'explored': explored, 'aborted': f'depth>{max_depth}'}
        nxt = {}
        for st, ways in frontier.items():
            for mv, ns in infos[st]:
                if mv.removed:
                    continue
                nd = dist.get(ns)
                if nd is None:
                    if len(dist) >= max_states:
                        raise RuntimeError(
                            f'state limit {max_states} exceeded at depth {depth + 1}')
                    dist[ns] = depth + 1
                    parent[ns] = (st, mv)
                    nxt[ns] = ways
                elif nd == depth + 1:
                    nxt[ns] = nxt.get(ns, 0) + ways
        frontier = nxt
        depth += 1
    return None, {'explored': explored, 'aborted': 'exhausted'}


def disassemble(board, rules, state=None, ids=None, max_depth=20, max_states=200_000,
                deadline=None):
    """拆解树。任一子问题拆不动就整体返回 None（与 BurrTools 同口径：不回溯换分法）。

    ids 按**棋盘件号**对齐：ids[p] 是棋盘件 p 对应的原始件号，长度恒为 board.n。
    这样即使已经有件被移出，removed_ids 也不会串位。
    """
    start = board.init_state if state is None else state
    alive = board.alive(start)
    if ids is None:
        ids = tuple(range(board.n))
    names = tuple(ids[p] for p in alive)
    if len(alive) <= 1:
        return Separation(ids=names)
    path, _stats = first_separation(
        board, rules, start, max_depth=max_depth, max_states=max_states, deadline=deadline)
    if path is None:
        return None
    cur = start
    for mv in path:
        cur = board.apply(cur, mv)
    last = path[-1]
    # 抽出前的那一刻：被移出的组相对排布与抽出后只差一个整体平移，子问题只看相对几何
    pre = board.rewind(start, path)
    removed_ids = tuple(ids[p] for p in last.removed)
    left = disassemble(board, rules, cur, ids, max_depth, max_states, deadline)
    if left is None:
        return None
    if len(last.removed) <= 1:
        right = Separation(ids=removed_ids)
    else:
        sub = Board.from_pieces([board.cells_at(pre, p) for p in last.removed],
                                off_pad=board.off_pad, twist=board.twist)
        right = disassemble(sub, rules, None, removed_ids, max_depth, max_states, deadline)
        if right is None:
            return None
    return Separation(ids=names, path=_map_path(path, ids), removed=removed_ids,
                      left=left, right=right)


def _shapes_for(pieces, rules):
    """rotate 口径要预先铺好 24 朝向表，否则 case 3 的落点查不到；关闭时只放装配态。"""
    if rules.rotate:
        return [_orientations(p, True) for p in pieces]
    return [[sorted(p)] for p in pieces]


def disassemble_pieces(pieces, rules=None, max_depth=20, max_states=200_000, deadline=None):
    """直接吃「每件的装配态格坐标」，自动加倍 off_pad，返回 Separation 或 None。"""
    rules = Rules() if rules is None else rules
    shapes = _shapes_for(pieces, rules)
    pad = None
    while True:
        board = Board(shapes, off_pad=pad)
        try:
            return disassemble(board, rules, max_depth=max_depth,
                               max_states=max_states, deadline=deadline)
        except OutOfRangeError:
            pad = board.off_pad * 2


def solve(pieces, rules=None, **kw):
    """便捷入口：pieces = [装配态格坐标, ...]，自动处理 off_pad 不足时加倍重建。"""
    rules = Rules() if rules is None else rules
    off_pad = kw.pop('off_pad', None)
    shapes = _shapes_for(pieces, rules)
    board = Board(shapes, off_pad=off_pad)
    while True:
        try:
            return board, disassemble(board, rules, **kw)
        except OutOfRangeError:
            board = Board(shapes, off_pad=board.off_pad * 2)
