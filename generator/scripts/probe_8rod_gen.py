"""8 杆 2+3+3 骨架排名（rank_layouts）与 clean_rods 检查；顺带可拿生成管线直接试 top-k 布局。"""
import io
import contextlib
import os
import sys
import time

sys.path.insert(0, os.path.dirname(os.path.dirname(os.path.abspath(__file__))))
sys.path.insert(0, os.path.dirname(os.path.abspath(__file__)))

import lubanlock.generator as G  # noqa: E402
from lubanlock.generator import RodSkeleton, generate_puzzle  # noqa: E402

with contextlib.redirect_stdout(io.StringIO()):
    from probe_8rod import (  # noqa: E402
        build_slots, invariant_x_pairs, stats, triples,
    )


def clean_rods(dims, slots):
    """key 候选：与所有交叉的垂直杆都只交 4 格（单层）——逃逸时对方杆只会被挖浅槽还能连通。"""
    sk = RodSkeleton(dims, slots)
    clean = []
    for i in range(sk.n):
        ok = True
        for j in range(sk.n):
            if j == i:
                continue
            inter = sk.slot_sets[i] & sk.slot_sets[j]
            if inter and len(inter) != 4:
                ok = False
                break
        if ok:
            clean.append(i)
    return clean


def try_layout(dims, slots, seed=0, max_attempts=10, search_nodes=800,
               max_states=5000, max_depth=4):
    G._SKELETONS['probe8'] = (
        lambda allow_empty=False: RodSkeleton(dims, slots, allow_empty=allow_empty))
    t0 = time.time()
    try:
        puzzle, info = generate_puzzle(
            seed=seed, family='probe8', require_unique=False, printable=False,
            completion='search', max_attempts=max_attempts,
            search_nodes=search_nodes, max_states=max_states,
            max_depth=max_depth)
    except RuntimeError as exc:
        return None, time.time() - t0, str(exc)
    finally:
        G._SKELETONS.pop('probe8', None)
    return info, time.time() - t0, None


def rank_layouts(L, clean_only=True):
    xs = invariant_x_pairs(L)
    ys = triples(L)
    scored = []
    for xp in xs:
        for yt in ys:
            slots = build_slots(L, xp, yt)
            if clean_only and not clean_rods((L, L, L), slots):
                continue
            sk = RodSkeleton((L, L, L), slots)
            st = stats(sk)
            scored.append(((st['union'], -st['min_deg']), xp, yt, st))
    scored.sort(key=lambda t: t[0])
    return scored


if __name__ == '__main__':
    which = sys.argv[1] if len(sys.argv) > 1 else 'L5'
    topk = int(sys.argv[2]) if len(sys.argv) > 2 else 6
    L = int(which[1:])
    scored = rank_layouts(L, clean_only=True)
    print(f'{which}: clean symmetric layouts={len(scored)}', flush=True)
    ok_count = 0
    tested = 0
    for idx, (key, xp, yt, st) in enumerate(scored[:topk]):
        slots = build_slots(L, xp, yt)
        info, dt, err = try_layout((L, L, L), slots)
        tested += 1
        if info:
            ok_count += 1
            m = info['metrics']
            print(f'[{which} #{idx}] union={st["union"]} deg={st["min_deg"]} OK '
                  f'{dt:.2f}s level={m.get("level")} key_esc={m.get("escapes_at_assembled")} '
                  f'ids={info["piece_ids"]} plan={len(info["plan_moves"])}', flush=True)
        else:
            print(f'[{which} #{idx}] union={st["union"]} deg={st["min_deg"]} fail '
                  f'{dt:.2f}s {err[:130]}', flush=True)
    print(f'{which}: ok {ok_count}/{tested}', flush=True)
