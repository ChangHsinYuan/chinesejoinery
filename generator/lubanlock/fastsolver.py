"""位掩码加速求解器：与 solver.py 同语义，零件体素用 Python int 位掩码表示。

- 整个拼图放进带余量的网格：bit 索引 = ix + sx*(iy + sy*iz)；
- 平移 = 整数位移（<< / >>），碰撞 = 按位与（&），相对其它零件 = occ & ~mask；
- BitSolver 提供 state_info / analyze_assembled / subset_slide_info /
  solve_level / count_escape_orders，输出与集合版 solver 逐项一致
  （tests/test_fastsolver.py 对拍）。
- 网格余量（off_pad）不够时抛出 OutOfRangeError；solve_level 会自动加倍余量重来。
"""
from functools import lru_cache

from .solver import DIRECTIONS, EscapeOrders, LevelResult


class OutOfRangeError(Exception):
    """偏移/滑动超出网格余量，需要用更大的 off_pad 重建 BitSolver。"""


class BitSolver:
    def __init__(self, pieces, off_pad=None):
        self.piece_sets = [
            frozenset(tuple(int(v) for v in c) for c in p) for p in pieces
        ]
        self.n = len(self.piece_sets)
        cells = [c for p in self.piece_sets for c in p]
        if not cells:
            raise ValueError('pieces must be non-empty')
        self.lo = tuple(min(c[a] for c in cells) for a in range(3))
        self.hi = tuple(max(c[a] for c in cells) for a in range(3))
        self.span = tuple(self.hi[a] - self.lo[a] + 1 for a in range(3))
        self.plo = [tuple(min(c[a] for c in p) for a in range(3)) for p in self.piece_sets]
        self.phi = [tuple(max(c[a] for c in p) for a in range(3)) for p in self.piece_sets]
        max_span = max(self.span)
        if off_pad is None:
            off_pad = max_span
        self.off_pad = off_pad
        self.slack = off_pad + max_span
        self.sx = self.span[0] + 2 * self.slack
        self.sy = self.span[1] + 2 * self.slack
        self.sz = self.span[2] + 2 * self.slack
        self.stride = (1, self.sx, self.sx * self.sy)
        self.base = []
        for p in self.piece_sets:
            m = 0
            for x, y, z in p:
                ix = x - self.lo[0] + self.slack
                iy = y - self.lo[1] + self.slack
                iz = z - self.lo[2] + self.slack
                m |= 1 << (ix + self.sx * (iy + self.sy * iz))
            self.base.append(m)

    def _shifted(self, i, off):
        dx, dy, dz = off
        p = self.off_pad
        if abs(dx) > p or abs(dy) > p or abs(dz) > p:
            raise OutOfRangeError(
                f'offset {off} exceeds off_pad={p}; construct BitSolver with larger off_pad'
            )
        delta = dx + self.sx * dy + self.sx * self.sy * dz
        m = self.base[i]
        return m << delta if delta >= 0 else m >> (-delta)

    def _slide(self, mask, others, c_lo, c_hi, lo_s, hi_s, i, direction):
        if others == 0:
            return None
        a = 0 if direction[0] else (1 if direction[1] else 2)
        sign = direction[a]
        o_lo = min(lo_s[j][a] for j in range(self.n) if j != i)
        o_hi = max(hi_s[j][a] for j in range(self.n) if j != i)
        bound = (o_hi - c_lo[a]) if sign > 0 else (c_hi[a] - o_lo)
        if bound <= 0:
            return None
        grid_lo = self.lo[a] - self.slack
        grid_hi = self.hi[a] + self.slack
        if sign > 0:
            if c_hi[a] + bound > grid_hi:
                raise OutOfRangeError(
                    f'slide would leave grid along axis {a}; construct BitSolver with larger off_pad'
                )
            for k in range(1, bound + 1):
                if (mask << (k * self.stride[a])) & others:
                    return k - 1
        else:
            if c_lo[a] - bound < grid_lo:
                raise OutOfRangeError(
                    f'slide would leave grid along axis {a}; construct BitSolver with larger off_pad'
                )
            for k in range(1, bound + 1):
                if (mask >> (k * self.stride[a])) & others:
                    return k - 1
        return None

    def state_info(self, state):
        state = [tuple(int(v) for v in s) for s in state]
        if len(state) != self.n:
            raise ValueError(f'state has {len(state)} offsets for {self.n} pieces')
        masks = [self._shifted(i, state[i]) for i in range(self.n)]
        occ = 0
        for m in masks:
            occ |= m
        lo_s = [[self.plo[i][a] + state[i][a] for a in range(3)] for i in range(self.n)]
        hi_s = [[self.phi[i][a] + state[i][a] for a in range(3)] for i in range(self.n)]
        info = {}
        for i in range(self.n):
            others = occ & ~masks[i]
            moves = {}
            for name, direction in DIRECTIONS.items():
                limit = self._slide(masks[i], others, lo_s[i], hi_s[i], lo_s, hi_s, i, direction)
                if limit is None or limit > 0:
                    moves[name] = limit
            info[i] = moves
        return info

    def analyze_assembled(self):
        return self.state_info([(0, 0, 0)] * self.n)

    def subset_slide_info(self, active):
        active = list(active)
        sub = BitSolver([self.piece_sets[i] for i in active])
        info = sub.analyze_assembled()
        return {orig: info[pos] for pos, orig in enumerate(active)}

    def solve_level(self, max_depth=20, max_states=2_000_000):
        solver = self
        while True:
            try:
                return solver._solve_level_once(max_depth, max_states)
            except OutOfRangeError:
                solver = BitSolver(self.piece_sets, off_pad=solver.off_pad * 2)

    def _solve_level_once(self, max_depth, max_states):
        n = self.n
        init = tuple((0, 0, 0) for _ in range(n))
        frontier = {init: 1}
        dist = {init: 0}
        parent = {}
        depth = 0
        states_explored = 0
        while frontier:
            escape_count = 0
            escape_state = None
            escape_move = None
            infos = {}
            for state, ways in frontier.items():
                info = self.state_info(state)
                infos[state] = info
                states_explored += 1
                for i, moves in info.items():
                    for name, limit in moves.items():
                        if limit is None:
                            escape_count += ways
                            if escape_state is None:
                                escape_state = state
                                escape_move = (i, name)
            if escape_count:
                path = []
                state = escape_state
                while state != init:
                    prev, move = parent[state]
                    path.append(move)
                    state = prev
                path.reverse()
                path.append((escape_move[0], escape_move[1], None))
                return LevelResult(
                    level=depth + 1,
                    optimal_moves=path,
                    n_optimal=escape_count,
                    states_explored=states_explored,
                )
            if depth >= max_depth:
                break
            next_frontier = {}
            for state, ways in frontier.items():
                info = infos[state]
                for i, moves in info.items():
                    for name, limit in moves.items():
                        if limit is None:
                            continue
                        d = DIRECTIONS[name]
                        ox, oy, oz = state[i]
                        for k in range(1, limit + 1):
                            ns = (
                                state[:i]
                                + ((ox + d[0] * k, oy + d[1] * k, oz + d[2] * k),)
                                + state[i + 1:]
                            )
                            nd = dist.get(ns)
                            if nd is None:
                                if len(dist) >= max_states:
                                    raise RuntimeError(
                                        f'state limit {max_states} exceeded at depth {depth + 1}'
                                    )
                                dist[ns] = depth + 1
                                parent[ns] = (state, (i, name, k))
                                next_frontier[ns] = ways
                            elif nd == depth + 1:
                                next_frontier[ns] = next_frontier.get(ns, 0) + ways
            frontier = next_frontier
            depth += 1
        raise RuntimeError(f'no escape found within {max_depth} moves')

    def count_escape_orders(self):
        base = self.base
        plo, phi = self.plo, self.phi

        @lru_cache(maxsize=None)
        def options(remaining):
            occ = 0
            for i in remaining:
                occ |= base[i]
            result = []
            for i in remaining:
                others = occ & ~base[i]
                for name, direction in DIRECTIONS.items():
                    if self._slide(base[i], others, plo[i], phi[i], plo, phi, i, direction) is None:
                        result.append((i, name))
            return tuple(result)

        @lru_cache(maxsize=None)
        def seq_ways(remaining):
            if not remaining:
                return 1
            return sum(seq_ways(remaining - {i}) for i, _ in options(remaining))

        @lru_cache(maxsize=None)
        def piece_ways(remaining):
            if not remaining:
                return 1
            total = 0
            tried = set()
            for i, _ in options(remaining):
                if i in tried:
                    continue
                tried.add(i)
                total += piece_ways(remaining - {i})
            return total

        full = frozenset(range(self.n))
        count = seq_ways(full)
        example = None
        if count:
            remaining = full
            example = []
            while remaining:
                i, name = next(
                    option for option in options(remaining)
                    if seq_ways(remaining - {option[0]}) > 0
                )
                example.append((i, name))
                remaining = remaining - {i}
        return EscapeOrders(count=count, piece_order_count=piece_ways(full), example=example)
