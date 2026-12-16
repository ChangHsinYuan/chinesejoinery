"""精确覆盖装配器：把若干零件摆进目标区域，枚举/计数装配方案。

口径（与 BurrTools 对齐）：
- 零件可在 24 个真旋转 × 任意平移下放置，只保留完全落在目标区域内的放置；
  区域 = 要被零件恰好填满的体素集合（六根锁就是 6 件并集，104 格）；
- 放置用 Python int 位掩码表示，bit 顺序按区域格子排序（与 BurrTools 体素串同思路）；
- 求解用 Algorithm X 风格回溯（每次挑候选放置最少的未覆盖格子分叉）；
- 去重：模目标区域的全等变换群（含镜像）与同形零件互换；镜像变换后若零件形状
  集合对不上（手性零件没有镜像伙伴），该镜像不算同一方案（BurrTools 同样口径）。
"""
from collections import Counter

from .pieces import (
    ROTATIONS24,
    bbox_span,
    canonical_cells,
    min_corner,
    normalize_cells,
    rotate_cells,
)

_MIRROR_X = ((-1, 0, 0), (0, 1, 0), (0, 0, 1))


def _mat_mul(a, b):
    return tuple(
        tuple(sum(a[i][k] * b[k][j] for k in range(3)) for j in range(3))
        for i in range(3)
    )


# 48 个盒子全等变换：前 24 个求真旋转，后 24 个含镜像（det = -1）
ISOMETRIES48 = ROTATIONS24 + tuple(_mat_mul(_MIRROR_X, m) for m in ROTATIONS24)


def _prepare_region(region_cells):
    cells = [tuple(int(v) for v in c) for c in region_cells]
    if not cells:
        raise ValueError('region must be non-empty')
    lo = min_corner(cells)
    region = frozenset((c[0] - lo[0], c[1] - lo[1], c[2] - lo[2]) for c in cells)
    if len(region) != len(cells):
        raise ValueError('region contains duplicate cells')
    return region


def distinct_orientations(cells):
    """零件在 24 真旋转下的不同朝向（各自归一化到最小角），返回排序元组列表。"""
    base = normalize_cells(cells)
    seen = set()
    out = []
    for m in ROTATIONS24:
        t = tuple(sorted(normalize_cells(rotate_cells(base, m))))
        if t not in seen:
            seen.add(t)
            out.append(t)
    out.sort()
    return out


def placements_for_piece(cells, region_cells):
    """零件放进区域的全部不同放置：[(mask, cells_tuple)]，按 mask 排序。"""
    region = _prepare_region(region_cells)
    ordered = sorted(region)
    bit_of = {c: i for i, c in enumerate(ordered)}
    out = []
    seen = set()
    for orient in distinct_orientations(cells):
        xs = [c[0] for c in orient]
        ys = [c[1] for c in orient]
        zs = [c[2] for c in orient]
        sx = max(xs) + 1
        sy = max(ys) + 1
        sz = max(zs) + 1
        # 只可能在区域的包围盒范围内平移
        max_x = max(c[0] for c in ordered) - sx + 1
        max_y = max(c[1] for c in ordered) - sy + 1
        max_z = max(c[2] for c in ordered) - sz + 1
        for dx in range(max_x + 1):
            for dy in range(max_y + 1):
                for dz in range(max_z + 1):
                    mask = 0
                    placed = []
                    ok = True
                    for x, y, z in orient:
                        q = (x + dx, y + dy, z + dz)
                        b = bit_of.get(q)
                        if b is None:
                            ok = False
                            break
                        mask |= 1 << b
                        placed.append(q)
                    if ok and mask not in seen:
                        seen.add(mask)
                        out.append((mask, tuple(placed)))
    out.sort(key=lambda t: t[0])
    return out


def region_symmetries(region_cells):
    """目标区域的全等自同构：返回 [(mat, offset)]，offset 使 rotate(region)+offset == region。"""
    region = _prepare_region(region_cells)
    syms = []
    for m in ISOMETRIES48:
        rotated = rotate_cells(region, m)
        lo = min_corner(rotated)
        off = (-lo[0], -lo[1], -lo[2])
        shifted = frozenset((x + off[0], y + off[1], z + off[2]) for x, y, z in rotated)
        if shifted == region:
            syms.append((m, off))
    return syms


def _transform_placement(cells, mat, off):
    return tuple(sorted(
        (c[0] + off[0], c[1] + off[1], c[2] + off[2])
        for c in rotate_cells(cells, mat)
    ))


def solve_assemblies(piece_shapes, region_cells, *, canonical=True, limit=None):
    """枚举把 piece_shapes 恰好摆满 region_cells 的装配方案。

    返回 [assembly]，assembly = tuple(每个输入零件的排序格子元组)；
    canonical=True 时模区域全等变换（含镜像，条件同 BurrTools）与同形零件互换去重；
    limit 非 None 时拿到这么多（去重后）方案即提前停止。
    """
    region = _prepare_region(region_cells)
    n_pieces = len(piece_shapes)
    if n_pieces == 0:
        raise ValueError('piece_shapes must be non-empty')
    placed = [placements_for_piece(cells, region) for cells in piece_shapes]
    if any(not pl for pl in placed):
        return []
    total_cells = sum(len(cells) for cells in piece_shapes)
    if total_cells != len(region):
        return []

    n_bits = len(region)
    full_mask = (1 << n_bits) - 1
    cell_cands = [[] for _ in range(n_bits)]
    for pi, pl in enumerate(placed):
        for li, (mask, _) in enumerate(pl):
            m = mask
            while m:
                low = m & -m
                cell_cands[low.bit_length() - 1].append((pi, li))
                m ^= low

    raw = []
    chosen = [None] * n_pieces

    def dfs(covered, used):
        if covered == full_mask:
            raw.append(tuple(placed[pi][chosen[pi]][1] for pi in range(n_pieces)))
            return
        best_cands = None
        rem = full_mask ^ covered
        m = rem
        while m:
            low = m & -m
            b = low.bit_length() - 1
            m ^= low
            avail = []
            for pi, li in cell_cands[b]:
                if used >> pi & 1:
                    continue
                if placed[pi][li][0] & covered:
                    continue
                avail.append((pi, li))
            if not avail:
                return
            if best_cands is None or len(avail) < len(best_cands):
                best_cands = avail
                if len(avail) == 1:
                    break
        for pi, li in best_cands:
            chosen[pi] = li
            dfs(covered | placed[pi][li][0], used | (1 << pi))
            chosen[pi] = None

    dfs(0, 0)

    if not canonical:
        if limit is not None:
            raw = raw[:limit]
        return raw

    canon_cache = {}

    def canon(cells):
        key = tuple(cells)
        v = canon_cache.get(key)
        if v is None:
            v = canonical_cells(key)
            canon_cache[key] = v
        return v

    shape_counter = Counter(
        canon(tuple(sorted((int(c[0]), int(c[1]), int(c[2])) for c in cells)))
        for cells in piece_shapes
    )
    syms = region_symmetries(region)
    transformed_cache = {}

    def transform(cells, si):
        k = (cells, si)
        v = transformed_cache.get(k)
        if v is None:
            mat, off = syms[si]
            v = _transform_placement(cells, mat, off)
            transformed_cache[k] = v
        return v

    reps = {}
    seen_bases = set()
    for assembly in raw:
        base = tuple(sorted(assembly))
        if base in seen_bases:
            continue
        seen_bases.add(base)
        best = base
        for si in range(len(syms)):
            transformed = tuple(sorted(transform(c, si) for c in base))
            if transformed == base:
                continue
            shapes = Counter(canon(c) for c in transformed)
            if shapes != shape_counter:
                continue
            if transformed < best:
                best = transformed
        reps.setdefault(best, base)
        if limit is not None and len(reps) >= limit:
            break
    out = sorted(reps.values())
    return out


def count_assemblies(piece_shapes, region_cells, *, canonical=True):
    return len(solve_assemblies(piece_shapes, region_cells, canonical=canonical))
