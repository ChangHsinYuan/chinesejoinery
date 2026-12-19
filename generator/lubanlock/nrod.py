"""通用 N 杆鲁班锁生成：库内杆数直接调用现有生成器，其余用 8 杆式两条路线。

- 已知杆数 6/9/10/11（KNOWN_RODS）→ 直接调用 generate_puzzle（已有骨架家族）；
- structured（对应 8 杆路线 1「对称定向搜索」）：L×L×L 盒，(nx, k, k) 杆数分配、
  绕 x 轴 90° 对称的错位骨架；按并集 / 最小交叉度 / 干净杆数解析评分给候选骨架
  排序，在争议格归属上跑阻塞子句局部搜索（keyed：非 key 件 6 向 1 步卡死、key
  沿选定方向零碰撞逃出）；
- free（对应 8 杆路线 2「自由探索」）：随机盒子 + 三方向平衡杆数分配 + 随机
  错位摆放的连通骨架，同样局部搜索。

两路线解出的候选统一走严格复评：单件最少格数门槛 → 求解器（keyed、level≥1、
唯一装配）→ 完整拆解（反复 solve_level 直到全部取出）→ 可打印性网格 → 标准
puzzle.json。
"""
import random
import time
from collections import Counter

from . import generator as G
from .assembler import EnumerationTimeout
from .disasm import Board, OutOfRangeError, Rules, disassemble
from .generator import RodSkeleton, generate_puzzle
from .pieces import is_connected
from .printability import piece_report
from .solver import solve_level

KNOWN_RODS = {6: G.FAMILY_BURR6, 9: G.FAMILY_BURR9, 10: G.FAMILY_BURR10,
              11: G.FAMILY_BURR11}
ROUTES = ('auto', 'structured', 'free')
MOVES_MODES = ('strict', 'group')

_DIR_VECS = {'+x': (1, 0, 0), '-x': (-1, 0, 0), '+y': (0, 1, 0),
             '-y': (0, -1, 0), '+z': (0, 0, 1), '-z': (0, 0, -1)}
_DIR_NAMES = tuple(_DIR_VECS)
_SAME_AXIS = {'+x': ('+x', '-x'), '-x': ('+x', '-x'),
              '+y': ('+y', '-y'), '-y': ('+y', '-y'),
              '+z': ('+z', '-z'), '-z': ('+z', '-z')}

_STRUCTURED_DEFAULTS = {
    'combo_cap': 20000,
    'set_cap': 3000,
    'top_layouts': 8,
    'max_terms': 36,
    'steps': 1500,
    'restarts': 1,
}
_FREE_DEFAULTS = {
    'max_skeletons': 200,
    'terms_per_skel': 8,
    'steps': 1500,
    'restarts': 1,
}
_STRICT_MAX_DEPTH = 10
# 唯一装配的精确覆盖成本随杆数暴涨（实测：12 杆单候选 8–48 秒，13 杆整把 115–141 秒，
# 14 杆 seed 0 在 300 秒内穷不尽），所以 13 杆起默认不要求，由调用方显式 --unique 打开。
_UNIQUE_MAX_RODS = 12
# 局部搜索把争议格抢来抢去，杆能被削到只剩 1 格（实测 13 杆 seed 0、12 杆 seed 1 各有一件
# 就是一个 9.7 mm 立方）。六面确实都被别人挡着、锁得住，但手指捏不住，也不配叫「一根杆」。
# 门槛按格数算，4 = 一整个 2×2 断面；传 0 关闭。
_MIN_PIECE_CELLS = 4
_STRICT_MAX_STATES = 200_000


# ------------------------------------------------------------ structured geometry

def _ov(u, v):
    d = abs(u - v)
    return 2 if d == 0 else (1 if d == 1 else 0)


def _disjoint(s, t):
    return abs(s[0] - t[0]) >= 2 or abs(s[1] - t[1]) >= 2


def _placements(L):
    return [(a, b) for a in range(L - 1) for b in range(L - 1)]


def _rx_slot(L, s):
    return (L - 2 - s[1], s[0])


def _invariant_pairs(L):
    seen = set()
    out = []
    for s in _placements(L):
        t = _rx_slot(L, s)
        if s == t or not _disjoint(s, t):
            continue
        key = tuple(sorted((s, t)))
        if key in seen:
            continue
        seen.add(key)
        out.append(key)
    return out


def _x_layouts(L, nx, rng=None, cap=None):
    """绕 x 轴 90° 对称且彼此不相交的 nx 根 x 向杆截面 (y,z) 布局。"""
    pairs = _invariant_pairs(L)
    fixed = (L - 2) // 2 if L % 2 == 0 else None
    if nx % 2 == 1:
        if fixed is None:
            return []
        initial, need = [(fixed, fixed)], (nx - 1) // 2
    else:
        initial, need = [], nx // 2
    if rng is not None:
        pairs = list(pairs)
        rng.shuffle(pairs)
    out = []

    def rec(start, occupied):
        if len(occupied) - len(initial) == 2 * need:
            out.append(tuple(occupied))
            return True
        if cap is not None and len(out) >= cap:
            return False
        for i in range(start, len(pairs)):
            s, t = pairs[i]
            if all(_disjoint(s, q) and _disjoint(t, q) for q in occupied):
                if rec(i + 1, occupied + [s, t]) is False:
                    return False
        return True

    rec(0, initial)
    return out


def _disjoint_sets(pos, k, rng=None, cap=None):
    seq = list(pos)
    if rng is not None:
        rng.shuffle(seq)
    out = []

    def rec(start, chosen):
        if len(chosen) == k:
            out.append(tuple(chosen))
            return True
        if cap is not None and len(out) >= cap:
            return False
        for i in range(start, len(seq)):
            p = seq[i]
            if all(_disjoint(p, q) for q in chosen):
                if rec(i + 1, chosen + [p]) is False:
                    return False
        return True

    rec(0, [])
    return out


def _axis_cap(L):
    return (L // 2) ** 2


def _structured_splits(n, L):
    """L×L×L 盒上可行的 (nx, k, k) 杆数分配（x 向 nx 根 + y/z 各 k 根）。"""
    cap = _axis_cap(L)
    out = []
    for k in range(1, n // 2 + 1):
        nx = n - 2 * k
        if nx < 1:
            break
        if nx > cap or k > cap:
            continue
        if nx % 2 == 1 and L % 2 == 1:
            continue
        out.append((nx, k, k))
    return out


def _structured_Ls(n):
    for L in range(5, 15):
        if _structured_splits(n, L):
            return [L, L + 1]
    return []


def _score_layout(L, xl, yl):
    """解析评分：x 杆截面 xl=(ya,zb)、y 杆截面 yl=(x0,z0)（z 杆取镜像）。

    返回 ((union, -min_deg, -n_clean), contested)；没有干净杆时返回 None。
    """
    nx, k = len(xl), len(yl)
    zs = [(x0, L - 2 - z0) for x0, z0 in yl]
    xy = [[_ov(xb, z0) for (_, z0) in yl] for (_, xb) in xl]
    xz = [[_ov(ya, Y0) for (_, Y0) in zs] for (ya, _) in xl]
    yz = [[_ov(x0, x0p) for (x0p, _) in zs] for (x0, _) in yl]
    pair_sum = 4 * (sum(map(sum, xy)) + sum(map(sum, xz)) + sum(map(sum, yz)))
    triple_sum = 0
    for xi in range(nx):
        for yi in range(k):
            a = xy[xi][yi]
            if not a:
                continue
            for zi in range(k):
                b = xz[xi][zi]
                if not b:
                    continue
                c = yz[yi][zi]
                if c:
                    triple_sum += a * b * c
    deg = []
    for xi in range(nx):
        deg.append(sum(1 for v in xy[xi] if v) + sum(1 for v in xz[xi] if v))
    for yi in range(k):
        deg.append(sum(1 for xi in range(nx) if xy[xi][yi])
                   + sum(1 for zi in range(k) if yz[yi][zi]))
    for zi in range(k):
        deg.append(sum(1 for xi in range(nx) if xz[xi][zi])
                   + sum(1 for yi in range(k) if yz[yi][zi]))
    clean = 0
    for xi in range(nx):
        if all(v != 2 for v in xy[xi]) and all(v != 2 for v in xz[xi]):
            clean += 1
    if clean == 0:
        return None
    union = (nx + 2 * k) * 4 * L - pair_sum + triple_sum
    contested = pair_sum - 2 * triple_sum
    return (union, -min(deg), -clean), contested


def _slots_from_layout(L, xl, yl):
    slots = [(0, a, b) for a, b in xl]
    for a, b in yl:
        slots.append((1, a, b))
        slots.append((2, a, L - 2 - b))
    return slots


def _structured_layouts(n, L, rng, combo_cap=20000, set_cap=3000, deadline=None):
    """盒 L 上所有带干净杆的对称骨架候选，按评分升序（确定性随机取样封顶）。

    deadline 只用于在候选之间止损，不消耗 rng：被截断的那一批不会被送进搜索，
    所以同一 seed 命中时的结果仍与机器快慢无关。
    """
    pos = _placements(L)
    ranked = []
    for si, split in enumerate(_structured_splits(n, L)):
        if deadline is not None and si and time.time() >= deadline:
            break
        nx, k, _ = split
        xs = _x_layouts(L, nx, rng=rng, cap=set_cap)
        ys = _disjoint_sets(pos, k, rng=rng, cap=set_cap)
        if not xs or not ys:
            continue
        total = len(xs) * len(ys)
        if total > combo_cap:
            picks = rng.sample(range(total), combo_cap)
            combos = ((xs[p // len(ys)], ys[p % len(ys)]) for p in picks)
        else:
            combos = ((xl, yl) for xl in xs for yl in ys)
        for ci, (xl, yl) in enumerate(combos):
            if deadline is not None and not (ci & 1023) and time.time() >= deadline:
                break
            scored = _score_layout(L, xl, yl)
            if scored is None:
                continue
            score, contested = scored
            ranked.append((score, split, xl, yl, contested))
    return ranked


# ------------------------------------------------------------ free geometry

def _placements_for(dims, axis):
    other = [a for a in range(3) if a != axis]
    return [(a, b) for a in range(dims[other[0]] - 1)
            for b in range(dims[other[1]] - 1)]


def _axis_cap_dims(dims, axis):
    other = [a for a in range(3) if a != axis]
    return (dims[other[0]] // 2) * (dims[other[1]] // 2)


def _candidate_splits(n, dims):
    caps = [_axis_cap_dims(dims, a) for a in range(3)]
    lo = max(1, n // 3 - 1)
    hi = (n + 2) // 3 + 1
    out = []
    for nx in range(1, n - 1):
        for ny in range(1, n - nx):
            nz = n - nx - ny
            if nx > caps[0] or ny > caps[1] or nz > caps[2]:
                continue
            if lo <= nx <= hi and lo <= ny <= hi and lo <= nz <= hi:
                out.append((nx, ny, nz))
    return out


def _boxes_for(n):
    Lmin = 5
    while 3 * (Lmin // 2) ** 2 < n:
        Lmin += 1
    d = Lmin
    return [(d, d, d), (d + 1, d + 1, d + 1), (d + 2, d + 2, d + 2),
            (d, d + 1, d + 1), (d + 1, d + 1, d + 2),
            (d, d + 1, d + 2), (d + 1, d + 2, d + 2)]


def _intersection_graph_connected(sk):
    adj = [set() for _ in range(sk.n)]
    for i in range(sk.n):
        for j in range(i + 1, sk.n):
            if sk.slot_sets[i] & sk.slot_sets[j]:
                adj[i].add(j)
                adj[j].add(i)
    seen = {0}
    stack = [0]
    while stack:
        u = stack.pop()
        for v in adj[u]:
            if v not in seen:
                seen.add(v)
                stack.append(v)
    return len(seen) == sk.n


def _random_skeleton(rng, n, boxes, max_tries=200):
    for _ in range(max_tries):
        dims = rng.choice(boxes)
        cand = _candidate_splits(n, dims)
        if not cand:
            continue
        split = rng.choice(cand)
        slots = []
        ok = True
        for axis, cnt in enumerate(split):
            allpos = _placements_for(dims, axis)
            rng.shuffle(allpos)
            chosen = []
            for p in allpos:
                if all(_disjoint(p, q) for q in chosen):
                    chosen.append(p)
                    if len(chosen) == cnt:
                        break
            if len(chosen) < cnt:
                ok = False
                break
            slots.extend((axis, a, b) for a, b in chosen)
        if not ok:
            continue
        sk = RodSkeleton(dims, slots)
        if _intersection_graph_connected(sk):
            return sk, split
    return None, None


# ------------------------------------------------------------ local search

def _comps(mask, adj):
    n = 0
    rem = mask
    while rem:
        seen = rem & -rem
        frontier = seen
        while frontier:
            b = frontier & -frontier
            frontier ^= b
            k = b.bit_length() - 1
            add = adj[k] & mask & ~seen
            seen |= add
            frontier |= add
        rem &= ~seen
        n += 1
    return n


def _escape_pairs(sk, i, dname):
    """件 i 沿 dname 逃逸的碰撞对；None 表示该方向必然不可行。"""
    d = _DIR_VECS[dname]
    axis = 0 if d[0] else (1 if d[1] else 2)
    dim = sk.dims[axis]
    pairs = []
    for c in sorted(sk.slot_sets[i]):
        for k in range(1, dim + 1):
            c2 = (c[0] + d[0] * k, c[1] + d[1] * k, c[2] + d[2] * k)
            if not (0 <= c2[axis] < dim):
                break
            owners = sk.cover.get(c2)
            if owners is None:
                continue
            if len(owners) == 1 and owners[0] == i:
                continue
            if i not in owners and len(sk.cover[c]) == 1:
                return None
            pairs.append((c, c2))
    return pairs


def _blocker_witnesses(sk):
    """wit[i][d] = 件 i 沿 d 走 1 步的阻塞见证 (c, c2)（c2 有可能归别人）。"""
    region = set(sk.region)
    cover = sk.cover
    wit = []
    for i in range(sk.n):
        by_dir = {}
        cells = sorted(sk.slot_sets[i])
        for dname in _DIR_NAMES:
            vec = _DIR_VECS[dname]
            w = []
            for c in cells:
                c2 = (c[0] + vec[0], c[1] + vec[1], c[2] + vec[2])
                if c2 in region and any(j != i for j in cover[c2]):
                    w.append((c, c2))
            by_dir[dname] = w
        wit.append(by_dir)
    return wit


def _keyed_terms(sk):
    """全部可行的 keyed 拆解项：(key, 方向, 逃逸碰撞对, 阻塞子句)。"""
    wit = _blocker_witnesses(sk)
    terms = []
    for key in range(sk.n):
        for dname in _DIR_NAMES:
            ep = _escape_pairs(sk, key, dname)
            if ep is None:
                continue
            skip = _SAME_AXIS[dname]
            clauses = []
            feasible = True
            for i in range(sk.n):
                for d in _DIR_NAMES:
                    if i == key and d in skip:
                        continue
                    w = wit[i][d]
                    if not w:
                        feasible = False
                        break
                    clauses.append((i, w))
                if not feasible:
                    break
            if feasible:
                terms.append((key, dname, ep, clauses))
    return terms


class _Search:
    """争议格归属局部搜索：阻塞子句 + 逃逸零项 + 每杆连通惩罚（WalkSAT 风格）。"""

    def __init__(self, skel, clauses, zeros, rng, w_clause=2, w_zero=1, w_conn=1):
        self.sk = skel
        self.rng = rng
        self.w_clause = w_clause
        self.w_zero = w_zero
        self.w_conn = w_conn
        cells = list(skel.region)
        self.cells = cells
        self.claim = {c: list(skel.cover[c]) for c in cells}
        self.contested = [c for c in cells if len(self.claim[c]) > 1]
        self.contested_set = set(self.contested)
        self.pieces = []
        self.kind = []
        self.cnt = []
        self.pairs = []
        self.first = {c: [] for c in cells}
        self.second = {c: [] for c in cells}
        for kind, items in ((0, clauses), (1, zeros)):
            for p, wit in items:
                t = len(self.pieces)
                self.pieces.append(p)
                self.kind.append(kind)
                self.cnt.append(0)
                self.pairs.append(list(wit))
                for pi, (c, c2) in enumerate(wit):
                    self.first[c].append((t, pi, c2))
                    self.second[c2].append((t, pi, c))
        self.n_terms = len(self.pieces)
        self.zero_terms = [t for t in range(self.n_terms) if self.kind[t] == 1]
        self.blockers = [set() for _ in range(self.n_terms)]
        self.unsat = set()
        self.idx_of = []
        self.adj_mask = []
        for i in range(skel.n):
            ccs = sorted(skel.slot_sets[i])
            idx = {c: k for k, c in enumerate(ccs)}
            masks = []
            for c in ccs:
                m = 0
                for d in ((1, 0, 0), (-1, 0, 0), (0, 1, 0), (0, -1, 0),
                          (0, 0, 1), (0, 0, -1)):
                    k = idx.get((c[0] + d[0], c[1] + d[1], c[2] + d[2]))
                    if k is not None:
                        m |= 1 << k
                masks.append(m)
            self.idx_of.append(idx)
            self.adj_mask.append(masks)
        self.masks = [0] * skel.n
        self.pen = [0] * skel.n
        self.total_pen = 0
        self.term_cost = 0
        self.owner = {}

    def _pen_of(self, i):
        m = self.masks[i]
        if m == 0:
            return 1
        return _comps(m, self.adj_mask[i]) - 1

    def cost(self):
        return self.term_cost + self.w_conn * self.total_pen

    def random_init(self, rng=None):
        rng = rng or self.rng
        self.owner = {c: (self.claim[c][0] if len(self.claim[c]) == 1
                          else rng.choice(self.claim[c])) for c in self.cells}
        self.unsat = set()
        self.term_cost = 0
        for t in range(self.n_terms):
            p = self.pieces[t]
            n = 0
            bl = self.blockers[t]
            bl.clear()
            for pi, (c, c2) in enumerate(self.pairs[t]):
                if self.owner[c] == p and self.owner[c2] != p:
                    n += 1
                    if self.kind[t] == 1:
                        bl.add(pi)
            self.cnt[t] = n
            if self.kind[t] == 0:
                if n == 0:
                    self.term_cost += self.w_clause
                    self.unsat.add(t)
            else:
                self.term_cost += self.w_zero * n
        self.masks = [0] * self.sk.n
        for c in self.cells:
            i = self.owner[c]
            self.masks[i] |= 1 << self.idx_of[i][c]
        self.total_pen = 0
        for i in range(self.sk.n):
            self.pen[i] = self._pen_of(i)
            self.total_pen += self.pen[i]

    def _upd(self, t, pi, before, after):
        c0 = self.cnt[t]
        c1 = c0 + after - before
        self.cnt[t] = c1
        if self.kind[t] == 0:
            if c0 == 0 and c1 > 0:
                self.term_cost -= self.w_clause
                self.unsat.discard(t)
            elif c0 > 0 and c1 == 0:
                self.term_cost += self.w_clause
                self.unsat.add(t)
        else:
            self.term_cost += self.w_zero * (c1 - c0)
            if after and not before:
                self.blockers[t].add(pi)
            elif before and not after:
                self.blockers[t].discard(pi)

    def _set(self, c, new):
        old = self.owner[c]
        if old == new:
            return
        owner = self.owner
        for (t, pi, c2) in self.first[c]:
            p = self.pieces[t]
            if owner[c2] != p:
                b = 1 if old == p else 0
                a = 1 if new == p else 0
                if a != b:
                    self._upd(t, pi, b, a)
        for (t, pi, c1) in self.second[c]:
            p = self.pieces[t]
            if owner[c1] == p:
                b = 1 if old != p else 0
                a = 1 if new != p else 0
                if a != b:
                    self._upd(t, pi, b, a)
        owner[c] = new
        self.masks[old] &= ~(1 << self.idx_of[old][c])
        self.masks[new] |= 1 << self.idx_of[new][c]
        for i in (old, new):
            p = self._pen_of(i)
            self.total_pen += p - self.pen[i]
            self.pen[i] = p

    def _pick_cell(self, rng):
        pool = []
        for t in self.unsat:
            wit = self.pairs[t]
            if not wit:
                continue
            c, c2 = wit[rng.randrange(len(wit))]
            if c in self.contested_set:
                pool.append(c)
            if c2 in self.contested_set:
                pool.append(c2)
        zt = [t for t in self.zero_terms if self.blockers[t]]
        if zt:
            t = rng.choice(zt)
            pi = rng.choice(tuple(self.blockers[t]))
            c, c2 = self.pairs[t][pi]
            if c in self.contested_set:
                pool.append(c)
            if c2 in self.contested_set:
                pool.append(c2)
        bad = [i for i in range(self.sk.n) if self.pen[i] > 0]
        if bad:
            i = rng.choice(bad)
            owned = [c for c in self.sk.slot_sets[i]
                     if c in self.contested_set and self.owner[c] == i]
            covered = [c for c in self.sk.slot_sets[i]
                       if c in self.contested_set and self.owner[c] != i]
            # 断连修复两种走法：把自己边缘的格送出去（裁剪碎片）或把自己
            # 覆盖但归了别人的争议格抢回来（搭桥）——只裁剪时命中率极低
            if covered and (not owned or rng.random() < 0.8):
                pool.append(rng.choice(covered))
            elif owned:
                pool.append(rng.choice(owned))
        if not pool:
            if not self.contested:
                return None
            return rng.choice(self.contested)
        if rng.random() < 0.15:
            return rng.choice(self.contested)
        return rng.choice(pool)

    def run(self, steps=20000, restarts=4, rng=None, time_limit=None, noise=0.12):
        rng = rng or self.rng
        t0 = time.time()
        best = None
        for _ in range(restarts):
            self.random_init(random.Random(rng.randrange(1 << 30)))
            for _ in range(steps):
                if time_limit is not None and time.time() - t0 > time_limit:
                    return None, best, time.time() - t0
                cost = self.cost()
                if cost == 0:
                    return dict(self.owner), 0, time.time() - t0
                key = (len(self.unsat),
                       sum(self.cnt[t] for t in self.zero_terms),
                       self.total_pen)
                if best is None or key < best:
                    best = key
                c = self._pick_cell(rng)
                if c is None:
                    break
                cur = self.owner[c]
                cands = [j for j in self.claim[c] if j != cur]
                if not cands:
                    continue
                rng.shuffle(cands)
                base = cost
                evals = []
                for j in cands:
                    self._set(c, j)
                    evals.append((self.cost(), j))
                    self._set(c, cur)
                mn = min(e for e, _ in evals)
                js = [j for e, j in evals if e == mn]
                if mn < base:
                    self._set(c, rng.choice(js))
                elif mn == base and rng.random() < 0.5:
                    self._set(c, rng.choice(js))
                elif rng.random() < noise:
                    self._set(c, rng.choice(cands))
        return None, best, time.time() - t0


# ------------------------------------------------------------ strict evaluation

def _full_disassembly_plan(pieces, max_depth=20, max_states=200_000, deadline=None):
    """反复用 solve_level 取下一个最优步，直到全部拆完；返回 (plan, err)。

    deadline 到点后返回 (None, 'deadline')：拆解计划要连解 n 次，杆数多时是主要耗时项。
    """
    n = len(pieces)
    offsets = [[0, 0, 0] for _ in range(n)]
    present = list(range(n))
    plan = []
    while present:
        if deadline is not None and time.time() >= deadline:
            return None, 'deadline'
        cur = [
            sorted((c[0] + offsets[i][0], c[1] + offsets[i][1], c[2] + offsets[i][2])
                   for c in pieces[i])
            for i in present
        ]
        try:
            res = solve_level(cur, max_depth=max_depth, max_states=max_states)
        except RuntimeError as exc:
            return None, str(exc)
        for i, dname, k in res.optimal_moves:
            orig = present[i]
            d = _DIR_VECS[dname]
            if k is None:
                plan.append((orig, dname, None))
                present.pop(i)
            else:
                for a in range(3):
                    offsets[orig][a] += d[a] * k
                plan.append((orig, dname, k))
    return plan, ''


def _rules_for(mode):
    if mode == 'strict':
        return Rules.strict()
    if mode == 'group':
        return Rules()
    raise ValueError(f'unknown moves mode {mode!r}, expected one of {MOVES_MODES}')


def _general_disassembly_plan(pieces, mode, max_depth=20, max_states=200_000, deadline=None):
    """BurrTools 口径的拆解计划：一步可带多件，目标是分裂而不是单件脱出。

    与 _full_disassembly_plan 同契约返回 (plan, err)，plan = [(件索引 tuple, 方向, 格数)]，
    格数 None 表示该组整体离板。树上「被抽出组自己的内部拆解」不进动画脚本
    （那些件已经不在板上了），只记进 solution.general.tree。
    """
    board = Board.from_pieces([sorted(p) for p in pieces])
    try:
        sep = disassemble(board, _rules_for(mode), max_depth=max_depth,
                          max_states=max_states, deadline=deadline)
    except (OutOfRangeError, RuntimeError) as exc:
        return None, str(exc)
    if sep is None:
        if deadline is not None and time.time() >= deadline:
            return None, 'deadline'
        return None, 'not_disassemblable'
    plan = [(tuple(mv.movers), mv.direction, None if mv.removed else mv.steps)
            for mv in sep.flat_path()]
    gone = {p for group, _d, k in plan if k is None for p in group}
    for p in range(len(pieces)):
        if p not in gone:
            plan.append(((p,), '+x', None))
    return plan, ''


def _strict_eval(pieces, *, require_unique, max_bridge_cm2, min_bed_cm2=0.0,
                 unit=10.0, clearance=0.15, min_piece_cells=0, moves='strict',
                 deadline=None):
    """严格复评：求解器 + 唯一装配 + 完整拆解 + 可打印性网格。

    返回 (result | None, reject_reason, metrics)，result = (pcs, metrics, plan, reports)。
    deadline 到点一律记 'deadline' 并放弃这个候选：唯一装配的精确覆盖在 DFS 里查表，
    拆解计划每解一步查一次，其余阶段之间查一次，避免一个候选把 --time-limit 拖几十倍。
    min_piece_cells：单件最少格数，先于其他检查判（实测 13 杆 seed 0 有件被削到只剩 1 格，
    一个 9.7 mm 立方——六面都有人挡着所以锁得住，但手指捏不住）；传 0 关闭。
    moves='strict' 用 v1.0 的单件口径出拆解计划；moves='group' 用 disasm 的 BurrTools
    口径（一步带多件 + 分裂递归）。keyed / level≥1 这两关始终按单件口径判，
    所以 group 只会让「拆得完」这一关变松，不会让锁变简单。
    """
    pcs = [sorted(p) for p in pieces]
    if deadline is not None and deadline - time.time() < 1.0:
        return None, 'deadline', {}
    if min_piece_cells:
        n_min = min(len(p) for p in pcs)
        if n_min < min_piece_cells:
            return None, 'tiny_piece', {'min_cells': n_min}
    try:
        ok, metrics = G.evaluate_pieces(
            pcs, mode='keyed', min_level=1, require_unique=require_unique,
            max_states=_STRICT_MAX_STATES, max_depth=_STRICT_MAX_DEPTH,
            deadline=deadline)
    except EnumerationTimeout:
        return None, 'deadline', {}
    if not ok:
        return None, str(metrics.get('reject') or 'rejected'), metrics
    if deadline is not None and deadline - time.time() < 1.0:
        return None, 'deadline', metrics
    if moves == 'strict':
        plan, err = _full_disassembly_plan(pcs, deadline=deadline)
    else:
        plan, err = _general_disassembly_plan(pcs, moves, deadline=deadline)
    if plan is None:
        if err == 'deadline':
            return None, 'deadline', metrics
        if err.startswith('state limit'):
            # 拆解计划 BFS 撞到状态上限：不能断定拆不完，只是这一关预算不够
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
        self.total = {'plans': 0, 'feasible_plans': 0, 'completions': 0,
                      'evaluated': 0}
        self.rejected = Counter()
        self.layouts = 0
        self.skeletons = 0

    def reject(self, reason):
        self.rejected[reason] += 1


def _probe_terms(sk, terms, rng, stats, deadline, *, max_terms, steps, restarts,
                 strict_cfg, verbose=False):
    """逐个约束候选做局部搜索；每轮预算只按步数算，墙上时间仅用于候选之间止损。

    步数预算意味着：只要在同一 seed 下命中，结果与机器快慢无关（可复现）。
    """
    order = list(terms)
    rng.shuffle(order)
    for key_idx, dname, ep, clauses in order[:max_terms]:
        if deadline - time.time() <= 0.01:
            break
        stats.total['plans'] += 1
        search = _Search(sk, clauses, [(key_idx, ep)], rng)
        owner, _best, _dt = search.run(steps=steps, restarts=restarts)
        if owner is None:
            continue
        stats.total['feasible_plans'] += 1
        pieces = G._pieces_from_owner(owner, sk.n)
        if not all(is_connected(p) and p for p in pieces):
            stats.reject('disconnected')
            continue
        stats.total['completions'] += 1
        pcs = [sorted(p) for p in pieces]
        ok, metrics = G.evaluate_pieces(
            pcs, mode='keyed', min_level=1, require_unique=False,
            max_states=5000, max_depth=4)
        if not ok:
            stats.reject('quick_' + str(metrics.get('reject')))
            continue
        stats.total['evaluated'] += 1
        t1 = time.time()
        result, reason, metrics = _strict_eval(pcs, deadline=deadline, **strict_cfg)
        if verbose:
            print(f'      候选 k={key_idx}({dname}) 复评 '
                  f'{"通过" if result else reason}  {time.time() - t1:.1f}s',
                  flush=True)
        if result is None:
            stats.reject(reason)
            if reason == 'deadline':
                break
            continue
        pcs, metrics, plan, reports = result
        return {'key': key_idx, 'dir': dname, 'pieces': pcs, 'metrics': metrics,
                'plan': plan, 'reports': reports}
    return None


def _search_structured(n, rng, stats, deadline, strict_cfg, *, params, verbose=False):
    for L in _structured_Ls(n):
        if time.time() >= deadline:
            break
        layouts = _structured_layouts(
            n, L, rng, combo_cap=params['combo_cap'], set_cap=params['set_cap'],
            deadline=deadline)
        layouts.sort(key=lambda item: item[0])
        if verbose:
            top = layouts[0] if layouts else None
            print(f'  [structured] L={L}: {len(layouts)} clean layouts'
                  + (f'，top union={top[0][0]} split={top[1]}' if top else ''),
                  flush=True)
        for idx, (_score, split, xl, yl, _contested) in \
                enumerate(layouts[:params['top_layouts']]):
            if time.time() >= deadline:
                break
            sk = RodSkeleton((L, L, L), _slots_from_layout(L, xl, yl))
            stats.layouts += 1
            terms = _keyed_terms(sk)
            if verbose:
                print(f'    layout #{idx} split={split} union={len(sk.region)} '
                      f'contested={sk.n_contested} terms={len(terms)}', flush=True)
            if not terms:
                continue
            hit = _probe_terms(
                sk, terms, rng, stats, deadline,
                max_terms=params['max_terms'],
                steps=params['steps'], restarts=params['restarts'],
                strict_cfg=strict_cfg, verbose=verbose)
            if hit is not None:
                hit.update({'skel': sk, 'split': split, 'route': 'structured'})
                return hit
    return None


def _search_free(n, rng, stats, deadline, strict_cfg, *, params, verbose=False):
    boxes = _boxes_for(n)
    for it in range(params['max_skeletons']):
        if time.time() >= deadline:
            break
        sk, split = _random_skeleton(rng, n, boxes)
        if sk is None:
            continue
        stats.skeletons += 1
        terms = _keyed_terms(sk)
        if verbose:
            print(f'    skeleton #{it} dims={sk.dims} split={split} '
                  f'union={len(sk.region)} contested={sk.n_contested} '
                  f'terms={len(terms)}', flush=True)
        if not terms:
            continue
        hit = _probe_terms(
            sk, terms, rng, stats, deadline,
            max_terms=params['terms_per_skel'],
            steps=params['steps'], restarts=params['restarts'],
            strict_cfg=strict_cfg, verbose=verbose)
        if hit is not None:
            hit.update({'skel': sk, 'split': split, 'route': 'free'})
            return hit
    return None


def _finalize(pieces, skel, plan, metrics, reports, *, seed, rods, route_used, split,
              stats, name, unit, clearance, max_bridge_cm2):
    family = f'burr{rods}'
    puzzle, info = G._build_result(
        pieces, skel, seed=seed, family=family, mode='keyed', min_level=1,
        moves=plan, metrics=metrics, reports=reports, unit=unit,
        clearance=clearance, max_bridge_cm2=max_bridge_cm2,
        name=name or f'{rods}-rod generated lock ({route_used}, seed {seed})',
        stats=stats, variant='')
    prov = puzzle['provenance']
    prov['route'] = route_used
    prov['dims'] = list(skel.dims)
    prov['slots'] = [list(s) for s in skel.slots]
    prov['split'] = list(split)
    prov['union'] = len(skel.region)
    prov['contested'] = skel.n_contested
    prov['disassembly_moves'] = len(plan)
    info['route'] = route_used
    return puzzle, info


def generate_nrod(rods, *, seed=0, route='auto', time_limit=60.0,
                  require_unique=None, min_piece_cells=None, moves='strict',
                  printable=True,
                  unit=10.0, clearance=0.15, max_bridge_cm2=None,
                  min_bed_cm2=0.0, name=None, verbose=False):
    """生成 N 杆鲁班锁 puzzle.json。

    已知杆数（6/9/10/11）直接调用 generate_puzzle；其余杆数按 route 走
    structured（对称定向搜索）/ free（自由探索）/ auto（先 structured 后 free）。
    max_bridge_cm2=None 时不按桥接拒收，最终把实际最大桥接记为阈值。
    require_unique=None 时按杆数自动：≤12 杆要求唯一装配，≥13 杆不要求
    （实际生效值写进 provenance.generation.require_unique）。
    min_piece_cells=None 时取默认门槛 _MIN_PIECE_CELLS（4 格 = 一整个 2×2 断面），
    小于门槛的候选在复评开头就以 tiny_piece 拒收；传 0 关闭。
    moves='strict'（默认）按 v1.0 的单件口径要求完整拆解；moves='group' 按 BurrTools
    口径（一步可同时带多件、目标是分裂）要求，能收下单件口径判死的锁。
    返回 (puzzle, info)；预算用完仍无解时抛 RuntimeError。
    """
    if isinstance(rods, bool) or not isinstance(rods, int):
        raise ValueError(f'rods must be an integer, got {rods!r}')
    if moves not in MOVES_MODES:
        raise ValueError(f'moves must be one of {MOVES_MODES}, got {moves!r}')
    if min_piece_cells is not None:
        if isinstance(min_piece_cells, bool) or not isinstance(min_piece_cells, int):
            raise ValueError(f'min_piece_cells must be an integer or None, '
                             f'got {min_piece_cells!r}')
        if min_piece_cells < 0:
            raise ValueError('min_piece_cells must be >= 0')
    if require_unique is None:
        require_unique = rods <= _UNIQUE_MAX_RODS
    if route not in ROUTES:
        raise ValueError(f'unknown route: {route!r}')
    if rods in KNOWN_RODS:
        if route != 'auto':
            raise ValueError(
                f'{rods} rods is a built-in family (direct dispatch); '
                'route only applies to other rod counts')
        if min_piece_cells is not None:
            raise ValueError(
                f'{rods} rods is a built-in family (direct dispatch); '
                'min_piece_cells only applies to other rod counts')
        if moves != 'strict':
            raise ValueError(
                f'{rods} rods is a built-in family (direct dispatch); '
                'moves only applies to other rod counts')
        return generate_puzzle(
            seed=seed, family=KNOWN_RODS[rods], require_unique=require_unique,
            printable=printable, unit=unit, clearance=clearance,
            max_bridge_cm2=0.0 if max_bridge_cm2 is None else max_bridge_cm2,
            min_bed_cm2=min_bed_cm2, name=name)
    if rods < 4:
        raise ValueError('rods must be >= 4')
    if time_limit <= 0:
        raise ValueError('time_limit must be > 0')
    if not printable:
        max_bridge_cm2 = None

    t0 = time.time()
    deadline = t0 + time_limit
    rng = random.Random(seed)
    stats = _Stats()
    cells_floor = _MIN_PIECE_CELLS if min_piece_cells is None else min_piece_cells
    strict_cfg = {'require_unique': bool(require_unique),
                  'max_bridge_cm2': max_bridge_cm2,
                  'min_bed_cm2': min_bed_cm2, 'unit': unit,
                  'clearance': clearance, 'min_piece_cells': cells_floor,
                  'moves': moves}
    hit = None
    if route == 'structured':
        hit = _search_structured(rods, rng, stats, deadline, strict_cfg,
                                 params=_STRUCTURED_DEFAULTS, verbose=verbose)
    elif route == 'free':
        hit = _search_free(rods, rng, stats, deadline, strict_cfg,
                           params=_FREE_DEFAULTS, verbose=verbose)
    else:
        mid = t0 + time_limit * 0.6
        hit = _search_structured(rods, rng, stats, min(deadline, mid), strict_cfg,
                                 params=_STRUCTURED_DEFAULTS, verbose=verbose)
        if hit is None and time.time() < deadline:
            hit = _search_free(rods, rng, stats, deadline, strict_cfg,
                               params=_FREE_DEFAULTS, verbose=verbose)
    if hit is None:
        raise RuntimeError(
            f'{rods}-rod generation failed within {time_limit:.1f}s '
            f'(route={route}, layouts={stats.layouts}, skeletons={stats.skeletons}, '
            f'searched={stats.total["plans"]}, rejected={dict(stats.rejected)})')

    sk = hit['skel']
    reports = hit['reports']
    bridge_limit = (round(max(r['bridge_cm2'] for r in reports), 3)
                    if max_bridge_cm2 is None else max_bridge_cm2)
    gen_stats = {
        'planner': 'local_search',
        'completion': 'local_search',
        'pre_moves': 0,
        'require_unique': bool(require_unique),
        'min_piece_cells': cells_floor,
        'moves': moves,
        'route': hit['route'],
        'dims': list(sk.dims),
        'slots': [list(s) for s in sk.slots],
        'split': list(hit['split']),
        'union': len(sk.region),
        'contested': sk.n_contested,
        'sizes': sorted(len(p) for p in hit['pieces']),
        'total': dict(stats.total),
        'rejected': dict(stats.rejected),
        'layouts': stats.layouts,
        'skeletons': stats.skeletons,
        'time_s': round(time.time() - t0, 2),
    }
    clean_metrics = {k: v for k, v in hit['metrics'].items()
                     if k != 'dof_assembled'}
    return _finalize(
        hit['pieces'], sk, hit['plan'], clean_metrics, reports, seed=seed,
        rods=rods, route_used=hit['route'], split=hit['split'],
        stats=gen_stats, name=name, unit=unit, clearance=clearance,
        max_bridge_cm2=bridge_limit)
