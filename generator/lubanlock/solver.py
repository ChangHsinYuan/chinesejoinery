"""体素互锁拼图（鲁班锁）的精确滑动/拆装求解器。

模型：拼图 = 若干零件，每个零件是装配位置下的一组整数体素坐标 (x, y, z)。
状态 = 每个零件一个整数平移偏移；一步宏移动 = 某零件沿单轴平移任意格数，
途中每个整数位置都不得与其它零件重叠。若某方向永远不碰撞（偏移无界），
称该方向可"逃逸"（零件完全抽出）。
"""
from dataclasses import dataclass
from functools import lru_cache

DIRECTIONS = {
    '+x': (1, 0, 0),
    '-x': (-1, 0, 0),
    '+y': (0, 1, 0),
    '-y': (0, -1, 0),
    '+z': (0, 0, 1),
    '-z': (0, 0, -1),
}


def slide_limit(cells, others, direction):
    """沿 direction 滑动时最多能连续走多少格；None 表示畅通无阻（可完全抽出）。"""
    if not others:
        return None
    axis = 0 if direction[0] else (1 if direction[1] else 2)
    sign = direction[axis]
    c_min = min(c[axis] for c in cells)
    c_max = max(c[axis] for c in cells)
    o_min = min(c[axis] for c in others)
    o_max = max(c[axis] for c in others)
    bound = o_max - c_min if sign > 0 else c_max - o_min
    if bound <= 0:
        return None
    dx, dy, dz = direction
    for k in range(1, bound + 1):
        sx, sy, sz = dx * k, dy * k, dz * k
        for x, y, z in cells:
            if (x + sx, y + sy, z + sz) in others:
                return k - 1
    return None


def _state_info(piece_sets, state):
    occupied = set()
    shifted = []
    for cells, (dx, dy, dz) in zip(piece_sets, state):
        moved = {(x + dx, y + dy, z + dz) for x, y, z in cells}
        shifted.append(moved)
        occupied |= moved
    info = {}
    for i, moved in enumerate(shifted):
        others = occupied - moved
        moves = {}
        for name, direction in DIRECTIONS.items():
            limit = slide_limit(moved, others, direction)
            if limit is None or limit > 0:
                moves[name] = limit
        info[i] = moves
    return info


def state_analysis(pieces, state):
    """给定状态（每零件一个平移偏移），返回 {零件编号: {方向: 可走格数或 None(逃逸)}}。"""
    piece_sets = [frozenset(tuple(c) for c in p) for p in pieces]
    state = [tuple(s) for s in state]
    if len(state) != len(piece_sets):
        raise ValueError(f'state has {len(state)} offsets for {len(piece_sets)} pieces')
    return _state_info(piece_sets, state)


def analyze_assembled(pieces):
    """装配完成状态（所有偏移为零）下每个零件的可动方向表。"""
    n = len(pieces)
    return state_analysis(pieces, [(0, 0, 0)] * n)


def subset_slide_info(pieces, active):
    """只看 active 子集零件（其余视为已拿走，原地不动）时的可动方向表。"""
    active = list(active)
    piece_sets = [frozenset(tuple(c) for c in pieces[i]) for i in active]
    info = _state_info(piece_sets, [(0, 0, 0)] * len(active))
    return {orig: info[pos] for pos, orig in enumerate(active)}


def check_disjoint(pieces):
    """所有零件的体素是否两两不重叠。"""
    seen = set()
    for piece in pieces:
        for c in piece:
            c = tuple(c)
            if c in seen:
                return False
            seen.add(c)
    return True


@dataclass
class LevelResult:
    level: int
    optimal_moves: list
    n_optimal: int
    states_explored: int


def solve_level(pieces, max_depth=20, max_states=2_000_000):
    """BFS 求 level：让第一个零件逃逸所需的最少宏移动步数（含最后逃逸那一步）。"""
    piece_sets = [frozenset(tuple(c) for c in p) for p in pieces]
    n = len(piece_sets)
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
            info = _state_info(piece_sets, state)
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


@dataclass
class EscapeOrders:
    count: int
    piece_order_count: int
    example: list | None


def count_escape_orders(pieces):
    """统计"只用逃逸步"的拆装顺序（每步都直接抽出某个零件）。"""
    piece_sets = [frozenset(tuple(c) for c in p) for p in pieces]

    @lru_cache(maxsize=None)
    def options(remaining):
        occupied = set()
        for i in remaining:
            occupied |= piece_sets[i]
        result = []
        for i in remaining:
            others = occupied - piece_sets[i]
            for name, direction in DIRECTIONS.items():
                if slide_limit(piece_sets[i], others, direction) is None:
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

    full = frozenset(range(len(piece_sets)))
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
