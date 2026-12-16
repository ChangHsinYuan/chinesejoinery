"""2×2×L 柱形零件：旋转规范化、连通性、von Känel 编号、零件库枚举。

坐标约定：
- 零件用体素集合表示，局部坐标任意；canonical_cells 先各自归一化到最小角 (0,0,0)；
- 只允许 24 种真旋转（手性镜像算另一个零件）；
- von Känel 编号（六根锁经典 2×2×6 家族，Rob's Puzzle Page 的位定义）：
    编号 = 1 + Σ 2^b（被挖掉格位 b 的权重），可挖格位共 12 个：
      1,2,4,8        顶-前 z=1..4     16,32,64,128   顶-后 z=1..4
      256,512        底-前 z=2,3       1024,2048      底-后 z=2,3
  局部框 (x,y,z)：x=0 顶 / 1 底，y=0 前 / 1 后，z=0..5 长轴，右手系；
  「取最小号」规则 = 在 8 个保棒真旋转里取最小有效编号。
  该约定已用 chinesejoinery 六根锁的 6 个带标号零件实测校准（含镜像对 824/975）。
"""
import hashlib
import itertools

FULL_BAR_6 = frozenset(
    (x, y, z) for x in range(2) for y in range(2) for z in range(6)
)

_VON_KANEL_WEIGHTS = [
    ((0, 0, 1), 1), ((0, 0, 2), 2), ((0, 0, 3), 4), ((0, 0, 4), 8),
    ((0, 1, 1), 16), ((0, 1, 2), 32), ((0, 1, 3), 64), ((0, 1, 4), 128),
    ((1, 0, 2), 256), ((1, 0, 3), 512),
    ((1, 1, 2), 1024), ((1, 1, 3), 2048),
]
VON_KANEL_BITS = tuple(_VON_KANEL_WEIGHTS)
VON_KANEL_CELL_WEIGHT = {cell: w for cell, w in VON_KANEL_BITS}
VON_KANEL_MAX = 1 << len(VON_KANEL_BITS)  # 4096


# ---------------------------------------------------------------- rotations

def _det3(m):
    return (
        m[0][0] * (m[1][1] * m[2][2] - m[1][2] * m[2][1])
        - m[0][1] * (m[1][0] * m[2][2] - m[1][2] * m[2][0])
        + m[0][2] * (m[1][0] * m[2][1] - m[1][1] * m[2][0])
    )


def _build_rotations24():
    mats = []
    for perm in itertools.permutations(range(3)):
        for signs in itertools.product((1, -1), repeat=3):
            m = [[0, 0, 0], [0, 0, 0], [0, 0, 0]]
            for row, col in enumerate(perm):
                m[row][col] = signs[row]
            if _det3(m) == 1:
                mats.append(tuple(tuple(r) for r in m))
    return tuple(mats)


ROTATIONS24 = _build_rotations24()


def rotate_cells(cells, mat):
    return [
        (
            mat[0][0] * x + mat[0][1] * y + mat[0][2] * z,
            mat[1][0] * x + mat[1][1] * y + mat[1][2] * z,
            mat[2][0] * x + mat[2][1] * y + mat[2][2] * z,
        )
        for x, y, z in cells
    ]


def normalize_cells(cells):
    """平移到最小角为原点，返回 frozenset。"""
    cells = [tuple(int(v) for v in c) for c in cells]
    mins = [min(c[a] for c in cells) for a in range(3)]
    return frozenset((c[0] - mins[0], c[1] - mins[1], c[2] - mins[2]) for c in cells)


def canonical_cells(cells):
    """24 真旋转 + 归一化后取字典序最小（镜像不算等价）。返回排序元组。"""
    norm = normalize_cells(cells)
    best = None
    for m in ROTATIONS24:
        t = tuple(sorted(normalize_cells(rotate_cells(norm, m))))
        if best is None or t < best:
            best = t
    return best


def is_connected(cells):
    """面连通判定。"""
    cells = set(cells)
    if not cells:
        return False
    seen = {next(iter(cells))}
    stack = list(seen)
    while stack:
        x, y, z = stack.pop()
        for q in ((x + 1, y, z), (x - 1, y, z), (x, y + 1, z),
                  (x, y - 1, z), (x, y, z + 1), (x, y, z - 1)):
            if q in cells and q not in seen:
                seen.add(q)
                stack.append(q)
    return len(seen) == len(cells)


def min_corner(cells):
    cells = [tuple(c) for c in cells]
    return tuple(min(c[a] for c in cells) for a in range(3))


def bbox_span(cells):
    cells = [tuple(c) for c in cells]
    return tuple(max(c[a] for c in cells) - min_corner(cells)[a] + 1 for a in range(3))


def rod_length(cells):
    """若是 2×2×L 柱形件（两端面满 2×2），返回 (L, 长轴)；否则 None。"""
    cells = [tuple(c) for c in cells]
    span = bbox_span(cells)
    if sorted(span)[:2] != [2, 2]:
        return None
    length = max(span)
    axis = span.index(length)
    lo = min_corner(cells)
    norm = {(c[0] - lo[0], c[1] - lo[1], c[2] - lo[2]) for c in cells}
    others = [a for a in range(3) if a != axis]
    for end in (0, length - 1):
        for u in range(2):
            for v in range(2):
                cell = [0, 0, 0]
                cell[others[0]] = u
                cell[others[1]] = v
                cell[axis] = end
                if tuple(cell) not in norm:
                    return None
    return length, axis


# ------------------------------------------------------------ von Känel ID

def _rod6_local(cells):
    """归一化到标准局部框：长轴 -> z(0..5)，另外两轴 -> x,y。不是 2×2×6（两端实心）则 None。"""
    cells = [tuple(int(v) for v in c) for c in cells]
    span = bbox_span(cells)
    if sorted(span) != [2, 2, 6]:
        return None
    info = rod_length(cells)
    if info is None or info[0] != 6:
        return None
    axis = info[1]
    lo = min_corner(cells)
    # 右手系嵌入：长轴 -> z，其余两轴取循环顺序，保证变换 det=+1（不翻手性）
    a1 = (axis + 1) % 3
    a2 = (axis + 2) % 3
    local = frozenset(
        (c[a1] - lo[a1], c[a2] - lo[a2], c[axis] - lo[axis])
        for c in cells
    )
    return local


def _bar_symmetries():
    return tuple(
        m for m in ROTATIONS24
        if normalize_cells(rotate_cells(FULL_BAR_6, m)) == FULL_BAR_6
    )


BAR_SYMMETRIES = _bar_symmetries()  # 8 个保持 2×2×6 棒体的真旋转


def _encode_removed(removed):
    n = 1
    for cell in removed:
        w = VON_KANEL_CELL_WEIGHT.get(cell)
        if w is None:
            return None
        n += w
    return n


def von_kanel_number(cells):
    """2×2×6 棒件的 von Känel 编号（8 个保棒旋转里取最小有效号）；不可编号返回 None。"""
    local = _rod6_local(cells)
    if local is None:
        return None
    best = None
    for m in BAR_SYMMETRIES:
        t = frozenset(normalize_cells(rotate_cells(local, m)))
        n = _encode_removed(FULL_BAR_6 - t)
        if n is not None and (best is None or n < best):
            best = n
    return best


def von_kanel_piece(number):
    """由编号还原零件（标准局部框，z 为长轴）。number ∈ [1, 4096)。"""
    if not (isinstance(number, int) and 1 <= number < VON_KANEL_MAX):
        raise ValueError(f'von Känel number out of range: {number!r}')
    mask = number - 1
    removed = {cell for cell, w in VON_KANEL_BITS if mask & w}
    return sorted(FULL_BAR_6 - removed)


# --------------------------------------------------------------- piece ids

def piece_id(cells):
    """稳定零件 ID：2×2×6 可用 von Känel 编号时用数字串，否则 p+哈希。"""
    vid = von_kanel_number(cells)
    if vid is not None:
        return str(vid)
    canon = canonical_cells(cells)
    digest = hashlib.sha1(repr(canon).encode('ascii')).hexdigest()[:8]
    return 'p' + digest


# --------------------------------------------------------------- libraries

def enumerate_von_kanel_pieces(connected_only=True):
    """枚举 2×2×6 von Känel 家族（12 个可挖格位 → 4096 种子集）。

    返回 [(von_kanel_id, cells)]，按 ID 升序；同物理件（真旋转等价）只留一个代表
    （代表 = 最小号对应的标准件）。默认只保留面连通件。
    """
    seen = {}
    for number in range(1, VON_KANEL_MAX):
        cells = von_kanel_piece(number)
        if connected_only and not is_connected(cells):
            continue
        canon = canonical_cells(cells)
        if canon in seen:
            continue
        vid = von_kanel_number(cells)
        seen[canon] = vid
    items = []
    for canon, vid in seen.items():
        items.append((vid, von_kanel_piece(vid)))
    items.sort(key=lambda t: t[0])
    return items


def enumerate_rod_pieces(length, connected_only=True):
    """通用 2×2×L 家族：两端层实心，中间 2×2×(L-2) 格任意挖，真旋转去重。

    L<=6 时可枚举；返回 [(piece_id, cells)] 按 id 排序（cells 为 canonical 形状）。
    """
    n_mid = 4 * (length - 2)
    if n_mid <= 0 or n_mid > 16:
        raise ValueError(f'unsupported rod length for enumeration: {length}')
    full = frozenset((x, y, z) for x in range(2) for y in range(2) for z in range(length))
    mid = [(x, y, z) for x in range(2) for y in range(2) for z in range(1, length - 1)]
    seen = set()
    out = []
    for mask in range(1 << len(mid)):
        present = full - {mid[i] for i in range(len(mid)) if mask >> i & 1}
        if connected_only and not is_connected(present):
            continue
        canon = canonical_cells(present)
        if canon in seen:
            continue
        seen.add(canon)
        out.append((piece_id(canon), list(canon)))
    out.sort(key=lambda t: t[0])
    return out
