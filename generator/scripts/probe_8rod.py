"""8 杆 2+3+3 对称骨架工具：枚举 / 构建 / 统计（被 ls_batch / ls_terms / probe_8rod_gen 引用）。"""
import os
import sys
from collections import Counter

sys.path.insert(0, os.path.dirname(os.path.dirname(os.path.abspath(__file__))))
from lubanlock.generator import (  # noqa: E402
    RodSkeleton, burr6_skeleton, burr9_skeleton, burr10_skeleton, burr11_skeleton,
)

for name, fn in (('burr6', burr6_skeleton), ('burr9', burr9_skeleton),
                 ('burr10', burr10_skeleton), ('burr11', burr11_skeleton)):
    sk = fn()
    full = sum(len(s) for s in sk.slot_sets)
    hist = Counter(len(v) for v in sk.cover.values())
    print(f'{name}: n={sk.n} full_sum={full} union={len(sk.region)} '
          f'excess={full - len(sk.region)} contested={sk.n_contested} hist={dict(hist)}')


def placements(L):
    return [(a, b) for a in range(L - 2 + 1) for b in range(L - 2 + 1)]


def disjoint(s1, s2):
    return abs(s1[0] - s2[0]) >= 2 or abs(s1[1] - s2[1]) >= 2


def triples(L):
    ps = placements(L)
    out = []
    for i in range(len(ps)):
        for j in range(i + 1, len(ps)):
            if not disjoint(ps[i], ps[j]):
                continue
            for k in range(j + 1, len(ps)):
                if disjoint(ps[i], ps[k]) and disjoint(ps[j], ps[k]):
                    out.append((ps[i], ps[j], ps[k]))
    return out


def rx_slot_x(L, s):
    # 绕 x 轴 90° 旋转：(x,y,z) -> (x, L-1-z, y)，x 杆截面 (y0,z0) -> (L-2-z0, y0)
    return (L - 2 - s[1], s[0])


def invariant_x_pairs(L):
    seen = set()
    out = []
    for s in placements(L):
        t = rx_slot_x(L, s)
        if s == t or not disjoint(s, t):
            continue
        key = tuple(sorted((s, t)))
        if key in seen:
            continue
        seen.add(key)
        out.append(key)
    return out


def build_slots(L, xpair, ytrip):
    slots = []
    for a, b in xpair:
        slots.append((0, a, b))
    for x0, z0 in ytrip:
        slots.append((1, x0, z0))
        slots.append((2, x0, L - 2 - z0))
    return tuple(slots)


def stats(sk):
    hist = Counter(len(v) for v in sk.cover.values())
    deg = [0] * sk.n
    for c, owners in sk.cover.items():
        if len(owners) > 1:
            for i in owners:
                deg[i] += 1
    cross_pairs = 0
    for c, owners in sk.cover.items():
        pass
    # 按格累计会重复，改为按对统计
    pair_cells = Counter()
    for c, owners in sk.cover.items():
        if len(owners) > 1:
            for a, b in __import__('itertools').combinations(sorted(owners), 2):
                pair_cells[(a, b)] += 1
    deg = [0] * sk.n
    for (a, b) in pair_cells:
        deg[a] += 1
        deg[b] += 1
    return {
        'union': len(sk.region),
        'contested': sk.n_contested,
        'hist': dict(hist),
        'cross_pairs': len(pair_cells),
        'min_deg': min(deg),
        'deg': deg,
    }


for L in (4, 5, 6):
    xs = invariant_x_pairs(L)
    ys = triples(L)
    print(f'L={L}: invariant x-pairs={len(xs)}  disjoint y-triples={len(ys)} '
          f'layouts={len(xs) * len(ys)}')
    if not xs or not ys:
        continue
    unions = []
    best = None
    for xp in xs:
        for yt in ys:
            sk = RodSkeleton((L, L, L), build_slots(L, xp, yt))
            st = stats(sk)
            unions.append(st['union'])
            key = (st['union'], -st['min_deg'])
            if best is None or key < best[0]:
                best = (key, xp, yt, st)
    print(f'  union min={min(unions)} max={max(unions)} '
          f'mean={sum(unions)/len(unions):.1f}')
    key, xp, yt, st = best
    print(f'  best: x={xp} y={yt} -> {st}')
