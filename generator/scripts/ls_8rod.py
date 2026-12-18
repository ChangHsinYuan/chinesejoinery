"""8 杆（及任意骨架）阻塞子句局部搜索：WalkSAT 风格，目标是所有件都被卡住/无逃逸。

用法：先 make_clauses 生成子句，LocalSearch 在争议格上翻归属，最小化未满足子句数。
"""
import os
import sys
import random
import time
import contextlib
import io
from collections import Counter

sys.path.insert(0, os.path.dirname(os.path.dirname(os.path.abspath(__file__))))

import lubanlock.generator as G  # noqa: E402
from lubanlock.fastsolver import BitSolver  # noqa: E402

DIR_NAMES = ('+x', '-x', '+y', '-y', '+z', '-z')
AXIS_DIRS = {'x': ('+x', '-x'), 'y': ('+y', '-y'), 'z': ('+z', '-z')}


def make_clauses_filtered(skel, mode, key=None, escape_dir=None):
    """带有效性过滤的阻塞子句。

    keyed: 非 key 件 6 个方向都要 1 步撞墙（(c, c+d) 见证）；key 只要垂直 4 个方向。
    proper: 所有件 6 个方向都不能整体逃出（(c, c+k·d) 见证，k≥1）。
    返回 list of (piece, [(c, c2), ...])，只保留可满足的见证（c2 有可能归别人）。
    """
    region = set(skel.region)
    cover = skel.cover
    clauses = []

    def _add(i, pairs_in):
        wit = []
        for c, c2 in pairs_in:
            if c2 in region and any(j != i for j in cover[c2]):
                wit.append((c, c2))
        clauses.append((i, wit))

    if mode == 'keyed':
        key_axis = escape_dir[1]
        skip = set(AXIS_DIRS[key_axis])
        from lubanlock.solver import DIRECTIONS
        for i in range(skel.n):
            for d in DIR_NAMES:
                if i == key and d in skip:
                    continue
                vec = DIRECTIONS[d]
                pairs_in = []
                for c in skel.slot_sets[i]:
                    c2 = (c[0] + vec[0], c[1] + vec[1], c[2] + vec[2])
                    pairs_in.append((c, c2))
                _add(i, pairs_in)
    elif mode == 'proper':
        from lubanlock.solver import DIRECTIONS
        for i in range(skel.n):
            for d in DIR_NAMES:
                vec = DIRECTIONS[d]
                a = 0 if vec[0] else (1 if vec[1] else 2)
                pairs_in = []
                for c in skel.slot_sets[i]:
                    for k in range(1, skel.dims[a]):
                        c2 = (c[0] + vec[0] * k, c[1] + vec[1] * k,
                              c[2] + vec[2] * k)
                        if not (0 <= c2[a] < skel.dims[a]):
                            break
                        pairs_in.append((c, c2))
                _add(i, pairs_in)
    else:
        raise ValueError(mode)
    return clauses


class LocalSearch:
    def __init__(self, skel, clauses, rng):
        self.sk = skel
        self.clauses = clauses
        self.rng = rng
        self.piece_of = [p for p, _ in clauses]
        cells = list(skel.region)
        self.cells = cells
        self.claim = {c: list(skel.cover[c]) for c in cells}
        self.contested = [c for c in cells if len(self.claim[c]) > 1]
        # 见证索引
        self.first = {c: [] for c in cells}
        self.second = {c: [] for c in cells}
        for cl, (p, wit) in enumerate(clauses):
            for c, c2 in wit:
                self.first[c].append((cl, c2))
                self.second[c2].append((cl, c))
        self.owner = {}
        self.sat = []

    def random_init(self, rng=None):
        rng = rng or self.rng
        self.owner = {c: (self.claim[c][0] if len(self.claim[c]) == 1
                          else rng.choice(self.claim[c])) for c in self.cells}
        sat = [0] * len(self.clauses)
        for cl, (p, wit) in enumerate(self.clauses):
            n = 0
            for c, c2 in wit:
                if self.owner[c] == p and self.owner[c2] != p:
                    n += 1
            sat[cl] = n
        self.sat = sat
        self.n_unsat = sum(1 for v in sat if v == 0)

    def _set(self, c, new):
        old = self.owner[c]
        if old == new:
            return
        owner = self.owner
        sat = self.sat
        n_unsat = self.n_unsat
        for cl, c2 in self.first[c]:
            p = self.piece_of[cl]
            o2 = owner[c2]
            if o2 != p:
                before = 1 if old == p else 0
                after = 1 if new == p else 0
                if before != after:
                    if sat[cl] == 0 and after:
                        n_unsat -= 1
                    elif sat[cl] == 1 and before and not after:
                        n_unsat += 1
                    sat[cl] += after - before
        for cl, c1 in self.second[c]:
            p = self.piece_of[cl]
            if owner[c1] == p:
                before = 1 if old != p else 0
                after = 1 if new != p else 0
                if before != after:
                    if sat[cl] == 0 and after:
                        n_unsat -= 1
                    elif sat[cl] == 1 and before and not after:
                        n_unsat += 1
                    sat[cl] += after - before
        owner[c] = new
        self.n_unsat = n_unsat

    def step(self, rng):
        """挑一个未满足子句，随机选见证并翻归属。返回 False 表示没有可翻的。"""
        unsat = [cl for cl, s in enumerate(self.sat) if s == 0]
        if not unsat:
            return False
        cl = rng.choice(unsat)
        p, wit = self.clauses[cl]
        if not wit:
            return False
        rng.shuffle(wit)
        for c, c2 in wit:
            # 让 c 归 p；若 c2 已归 p 就改掉它（找别的归属）
            if self.owner[c] == p and self.owner[c2] != p:
                continue  # 这个见证已经满足（说明 sat 计数有 bug）
            ok = True
            other = None
            if self.owner[c2] == p or self.owner[c] == p:
                # 先把 c2 改成非 p（如果 c2 就是 p 或即将冲突）
                cands = [j for j in self.claim[c2] if j != p]
                if not cands:
                    ok = False
                else:
                    other = rng.choice(cands)
            if not ok:
                continue
            if self.owner[c] != p:
                self._set(c, p)
            if self.owner[c2] == p:
                self._set(c2, other)
            return True
        return False

    def run(self, steps=20000, restarts=3, rng=None, time_limit=None):
        rng = rng or self.rng
        t0 = time.time()
        best = None
        for r in range(restarts):
            self.random_init(random.Random(rng.randrange(1 << 30)))
            for st in range(steps):
                if time_limit is not None and time.time() - t0 > time_limit:
                    return None, best, time.time() - t0
                if self.n_unsat == 0:
                    return dict(self.owner), 0, time.time() - t0
                if best is None or self.n_unsat < best:
                    best = self.n_unsat
                if not self.step(rng):
                    break
        return None, best, time.time() - t0


def owner_to_pieces(skel, owner):
    return G._pieces_from_owner(owner, skel.n)


def eval_solution(sker, pieces, dims):
    pcs = [sorted(x) for x in pieces]
    ok, m = G.evaluate_pieces(pcs, mode='any', min_level=1, require_unique=False,
                              max_states=50000, max_depth=8)
    return ok, m, pcs


if __name__ == '__main__':
    with contextlib.redirect_stdout(io.StringIO()):
        from probe_8rod import build_slots, invariant_x_pairs, stats, triples
        from probe_8rod_gen import clean_rods, rank_layouts
    from lubanlock.generator import RodSkeleton

    which = sys.argv[1] if len(sys.argv) > 1 else 'burr6'
    if which == 'burr6':
        sk = G.burr6_skeleton()
    elif which == 'burr9':
        sk = G.burr9_skeleton()
    else:
        L = int(which[1:4])
        idx = int(which.split('_')[1])
        scored = rank_layouts(L, clean_only=True)
        key_, xp, yt, st = scored[idx]
        slots = build_slots(L, xp, yt)
        sk = RodSkeleton((L, L, L), slots)
    rng = random.Random(0)
    # proper
    t0 = time.time()
    clauses = make_clauses_filtered(sk, 'proper')
    ls = LocalSearch(sk, clauses, rng)
    owner, best, dt = ls.run(steps=20000, restarts=4, time_limit=20.0)
    print(f'{which} proper: solved={owner is not None} best_unsat={best} t={dt:.1f}s', flush=True)
    if owner:
        pieces = owner_to_pieces(sk, owner)
        conn = all(G.is_connected(p) and p for p in pieces)
        print('  connected:', conn, 'sizes:', sorted(len(p) for p in pieces), flush=True)
        if conn:
            ok, m, pcs = eval_solution(sk, pieces, sk.dims)
            print('  eval:', ok, 'rej=', m.get('reject'), 'level=', m.get('level'),
                  'n_mov=', m.get('n_movable'), 'esc=', m.get('escapes_at_assembled'), flush=True)
    # keyed for each key
    for k in range(sk.n):
        ax = 'xyz'[sk.slots[k][0]]
        clauses = make_clauses_filtered(sk, 'keyed', key=k, escape_dir='+' + ax)
        ls = LocalSearch(sk, clauses, rng)
        owner, best, dt = ls.run(steps=20000, restarts=4, time_limit=15.0)
        line = f'{which} keyed key={k}({ax}): solved={owner is not None} best={best} t={dt:.1f}s'
        if owner:
            pieces = owner_to_pieces(sk, owner)
            conn = all(G.is_connected(p) and p for p in pieces)
            line += f' conn={conn} sizes={sorted(len(p) for p in pieces)}'
            if conn:
                ok, m, pcs = eval_solution(sk, pieces, sk.dims)
                line += (f' eval={ok} rej={m.get("reject")} level={m.get("level")}'
                         f' n_mov={m.get("n_movable")} esc={m.get("escapes_at_assembled")}')
        print(line, flush=True)
