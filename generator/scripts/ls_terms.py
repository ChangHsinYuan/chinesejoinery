"""连通感知局部搜索 v2：阻塞子句 + 逃逸/滑动零惩罚项。

- keyed: 非 key 件 6 向 1 步卡死，key 垂直 4 向卡死 + 沿选定方向 escape_pairs 零碰撞。
- proper: 所有件 6 向都不能逃出（k>=1 见证），且选定 (件, 方向) 的 1 步滑动零碰撞。
- 所有模式都带每杆连通惩罚与争议格归属翻转。
用法：python -u scripts/ls_terms.py burr6 | burr9 | L5_<idx> | L6_<idx> [time]
"""
import os
import sys
import json
import random
import time
import io
import contextlib

ROOT = os.path.dirname(os.path.dirname(os.path.abspath(__file__)))
OUT = os.path.join(ROOT, 'out')
sys.path.insert(0, ROOT)
sys.path.insert(0, os.path.dirname(os.path.abspath(__file__)))

import lubanlock.generator as G  # noqa: E402
from ls_8rod import make_clauses_filtered, owner_to_pieces  # noqa: E402

DIRS = {'+x': (1, 0, 0), '-x': (-1, 0, 0), '+y': (0, 1, 0),
        '-y': (0, -1, 0), '+z': (0, 0, 1), '-z': (0, 0, -1)}
DIR_NAMES = tuple(DIRS)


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


def escape_pairs(skel, i, dname):
    """件 i 沿 dname 逃逸的碰撞对；None 表示该方向必然不可行。"""
    d = DIRS[dname]
    axis = 0 if d[0] else (1 if d[1] else 2)
    dim = skel.dims[axis]
    pairs = []
    for c in skel.slot_sets[i]:
        for k in range(1, dim + 1):
            c2 = (c[0] + d[0] * k, c[1] + d[1] * k, c[2] + d[2] * k)
            if not (0 <= c2[axis] < dim):
                break
            owners = skel.cover.get(c2)
            if owners is None:
                continue
            if len(owners) == 1 and owners[0] == i:
                continue
            if i not in owners and len(skel.cover[c]) == 1:
                return None
            pairs.append((c, c2))
    return pairs


def slide_pairs(skel, i, dname):
    """件 i 沿 dname 滑 1 步的碰撞对；None 表示必然不可行。"""
    d = DIRS[dname]
    pairs = []
    for c in skel.slot_sets[i]:
        c2 = (c[0] + d[0], c[1] + d[1], c[2] + d[2])
        owners = skel.cover.get(c2)
        if owners is None:
            continue
        if len(owners) == 1 and owners[0] == i:
            continue
        if i not in owners and len(skel.cover[c]) == 1:
            return None
        pairs.append((c, c2))
    return pairs


class Search:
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
        # 连通位掩码
        self.idx_of = []
        self.adj_mask = []
        for i in range(skel.n):
            ccs = sorted(skel.slot_sets[i])
            idx = {c: k for k, c in enumerate(ccs)}
            masks = []
            for c in ccs:
                m = 0
                for d in ((1, 0, 0), (-1, 0, 0), (0, 1, 0), (0, -1, 0), (0, 0, 1), (0, 0, -1)):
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
            cand = [c for c in self.sk.slot_sets[i]
                    if c in self.contested_set and self.owner[c] == i]
            if not cand:
                cand = [c for c in self.sk.slot_sets[i] if c in self.contested_set]
            if cand:
                pool.append(rng.choice(cand))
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
        for r in range(restarts):
            self.random_init(random.Random(rng.randrange(1 << 30)))
            for st in range(steps):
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


def _check(sk, owner, mode):
    pieces = owner_to_pieces(sk, owner)
    conn = all(G.is_connected(p) and p for p in pieces)
    if not conn:
        return None
    pcs = [sorted(p) for p in pieces]
    if mode == 'keyed':
        ok, m = G.evaluate_pieces(pcs, mode='keyed', min_level=1,
                                  require_unique=False, max_states=5000, max_depth=4)
    else:
        ok, m = G.evaluate_pieces(pcs, mode='proper', min_level=2,
                                  require_unique=False, max_states=30000, max_depth=8)
    return ok, m, pcs


def search_layout(sk, which, tlim=20.0, verbose=True, seed=0):
    found = []
    rng = random.Random(seed)
    logs = []

    def log(s):
        logs.append(s)
        if verbose:
            print(s, flush=True)

    # keyed
    for k in range(sk.n):
        ax = 'xyz'[sk.slots[k][0]]
        for dname in DIR_NAMES:
            if 'xyz'[0 if DIRS[dname][0] else (1 if DIRS[dname][1] else 2)] != ax:
                pass
            ep = escape_pairs(sk, k, dname)
            if ep is None:
                continue
            clauses = make_clauses_filtered(sk, 'keyed', key=k, escape_dir=dname)
            if any(len(w) == 0 for _, w in clauses):
                continue
            s = Search(sk, clauses, [(k, ep)], rng)
            owner, best, dt = s.run(steps=15000, restarts=4, time_limit=tlim / 2)
            line = (f'{which} keyed k={k}({ax}) dir={dname} solved={owner is not None}'
                    f' best={best} t={dt:.1f}s')
            if owner:
                res = _check(sk, owner, 'keyed')
                if res:
                    ok, m, pcs = res
                    line += (f' conn=True eval={ok} rej={m.get("reject")}'
                             f' lvl={m.get("level")} n_mov={m.get("n_movable")}'
                             f' esc={m.get("escapes_at_assembled")}')
                    found.append({'mode': 'keyed', 'key': k, 'dir': dname,
                                  'eval': ok, 'pieces': pcs, 'metrics': {k2: v for k2, v in m.items()
                                                                          if k2 != 'dof_assembled'}})
                else:
                    line += ' conn=False'
            log(line)
            if owner and found and found[-1].get('eval'):
                pass
    # proper
    for i in range(sk.n):
        for dname in DIR_NAMES:
            sp = slide_pairs(sk, i, dname)
            if sp is None:
                continue
            clauses = make_clauses_filtered(sk, 'proper')
            if any(len(w) == 0 for _, w in clauses):
                continue
            s = Search(sk, clauses, [(i, sp)], rng)
            owner, best, dt = s.run(steps=15000, restarts=4, time_limit=tlim / 2)
            line = (f'{which} proper slide=({i},{dname}) solved={owner is not None}'
                    f' best={best} t={dt:.1f}s')
            if owner:
                res = _check(sk, owner, 'proper')
                if res:
                    ok, m, pcs = res
                    line += (f' conn=True eval={ok} rej={m.get("reject")}'
                             f' lvl={m.get("level")} n_mov={m.get("n_movable")}'
                             f' esc={m.get("escapes_at_assembled")}')
                    found.append({'mode': 'proper', 'slide': [i, dname],
                                  'eval': ok, 'pieces': pcs, 'metrics': {k2: v for k2, v in m.items()
                                                                          if k2 != 'dof_assembled'}})
                else:
                    line += ' conn=False'
            log(line)
    return found, logs


if __name__ == '__main__':
    with contextlib.redirect_stdout(io.StringIO()):
        from probe_8rod import build_slots, invariant_x_pairs, stats, triples
        from probe_8rod_gen import clean_rods, rank_layouts
    from lubanlock.generator import RodSkeleton

    which = sys.argv[1] if len(sys.argv) > 1 else 'burr6'
    tlim = float(sys.argv[2]) if len(sys.argv) > 2 else 20.0
    if which == 'burr6':
        sk = G.burr6_skeleton()
    elif which == 'burr9':
        sk = G.burr9_skeleton()
    else:
        L = int(which.split('_')[0][1:])
        idx = int(which.split('_')[1])
        scored = rank_layouts(L, clean_only=True)
        key_, xp, yt, st = scored[idx]
        slots = build_slots(L, xp, yt)
        sk = RodSkeleton((L, L, L), slots)
    found, logs = search_layout(sk, which, tlim=tlim)
    good = [f for f in found if f.get('eval')]
    print(f'== {which}: found={len(found)} valid={len(good)}', flush=True)
    if found:
        os.makedirs(OUT, exist_ok=True)
        path = os.path.join(OUT, f'ls_terms_{which}.json')
        with open(path, 'w', encoding='utf-8') as f:
            json.dump(found, f, ensure_ascii=False)
        print('saved', path, flush=True)
