"""2×2×L 柱形零件：旋转规范化、连通性、von Känel 编号、零件库枚举，
外加 90° 转动几何（turn_cells / turn_swept_cells，给 disasm 的 case 3 用）。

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
import math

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


# ---------------------------------------------------------------- quarter turns

_E3 = ((1, 0, 0), (0, 1, 0), (0, 0, 1))


def _quarter_turn_mats():
    """每个轴两个 90° 矩阵：QUARTER_TURNS[axis][sense]。sense=+1 是 e_b→e_c 的右手正转。

    只收 90°：180° 与「转而不换面内轴」的恒等都不在其中，与 BurrTools 一致
    （movementanalysator.cpp:1465 只枚举 quarter turn）。
    """
    out = {}
    for a in range(3):
        b, c = (a + 1) % 3, (a + 2) % 3
        ea, ec = _E3[a], _E3[c]
        neg_ec = tuple(-v for v in ec)
        pair = {}
        for m in ROTATIONS24:
            if tuple(m[row][a] for row in range(3)) != ea:
                continue
            cb = tuple(m[row][b] for row in range(3))
            if cb == ec:
                pair[+1] = m
            elif cb == neg_ec:
                pair[-1] = m
        if len(pair) != 2:
            raise RuntimeError(f'quarter turns about axis {a} incomplete: {sorted(pair)}')
        out[a] = pair
    return out


QUARTER_TURNS = _quarter_turn_mats()


def pivot_ok(pivot2, axis):
    """轴线上一点的合法奇偶：面内两个二倍坐标同奇偶（偶=过格角，奇=过格心）。

    棱中点（一奇一偶）将格点集映不到格点集上，BurrTools 直接 skip
    （movementanalysator.cpp:1481-1483）。注意本模块的二倍坐标以「格角为偶数、
    格心为奇数」为准（格 (i,j) 占 [i,i+1]×[j,j+1]，心在 2i+1），与 BurrTools 的
    「格心=(2x,2y)」约定奇偶相反。
    """
    b, c = (axis + 1) % 3, (axis + 2) % 3
    return ((pivot2[b] ^ pivot2[c]) & 1) == 0


def turn_cells(cells, mat, pivot2):
    """把体素集合绕平行于坐标轴的直线转 90°。pivot2 是二倍整数坐标，沿轴分量任意。"""
    out = []
    for cell in cells:
        q = (2 * cell[0] + 1, 2 * cell[1] + 1, 2 * cell[2] + 1)
        d = tuple(q[a] - pivot2[a] for a in range(3))
        p = tuple(pivot2[a] + sum(mat[a][k] * d[k] for k in range(3)) for a in range(3))
        if any(v % 2 == 0 for v in p):
            raise ValueError('pivot parity does not map the lattice onto itself')
        out.append(tuple((p[a] - 1) // 2 for a in range(3)))
    return out


# 扫掠判据用「区间认证」，与 BurrTools 同法（rotationgeometry.cpp:330 certifySegment）：
# 两方格的分离间距是转角 θ 的 Lipschitz 函数，所以中点量到间距 cl 就证明
# (θ − cl/L, θ + cl/L) 整段安全，剩下的两头再二分；证不出分离就按「挡」处理
# （对应它的 PATH_UNDECIDED）。这比极坐标包络紧得多，且判「通」是可靠的。
_SWEPT_CACHE = {}
_HALF_PI = math.pi / 2.0
_MIN_STEP = 1e-7          # BurrTools 的 MIN_DISPLACEMENT


def _arc_distance(pu, pv, mu, mv, positive):
    """点 (pu,pv) 到「(mu,mv) 绕原点转 90° 所描的弧」的距离。

    直译 quarterArcDistance（rotationgeometry.cpp:691）：扫过不到 180°，所以
    「在两条射线内侧」等价于「在扇形内」，此时距离 = |‖p‖ − r|，否则取近端点。
    """
    eu = -mv if positive else mv
    ev = mu if positive else -mu
    r = math.hypot(mu, mv)
    rp2 = pu * pu + pv * pv
    if r == 0:
        return math.sqrt(rp2)
    turn = 1.0 if positive else -1.0
    if rp2 > 0 and turn * (mu * pv - mv * pu) >= 0 and turn * (pu * ev - pv * eu) >= 0:
        return abs(math.sqrt(rp2) - r)
    return math.sqrt(min((pu - mu) ** 2 + (pv - mv) ** 2,
                         (pu - eu) ** 2 + (pv - ev) ** 2))


def _clearance_at(theta, cu, cv, su, sv, half):
    """动方格（初始心 (cu,cv)）转到 theta 时与静方格（心 (su,sv)）的分离间距下界。

    取四条边法向支持区间间隙的最大值：>0 = 一定分离，≤0 = 接触或重叠。只看边法向
    是真实距离的下界（角对角时偏小），所以据此判「分离」是可靠的。
    """
    ct, st = math.cos(theta), math.sin(theta)
    dx = ct * cu - st * cv - su
    dy = st * cu + ct * cv - sv
    best = -2e30
    for nx, ny in ((ct, st), (-st, ct), (1.0, 0.0), (0.0, 1.0)):
        ha = half * (abs(nx * ct + ny * st) + abs(st * nx - ct * ny))
        gap = abs(nx * dx + ny * dy) - ha - half * (abs(nx) + abs(ny))
        if gap > best:
            best = gap
    return best


def _arc_clears(cu, cv, su, sv, sense, half):
    """动方格绕原点转 90° 全程是否与静方格分离；True = 证明通畅。"""
    rho = math.hypot(cu, cv)
    lip = 2.0 * rho + math.hypot(su, sv) + 2.0 * half
    todo = [(0.0, 1.0)]
    while todo:
        a, b = todo.pop()
        m = 0.5 * (a + b)
        cl = _clearance_at(sense * _HALF_PI * m, cu, cv, su, sv, half)
        if cl <= 0.0:
            return False
        w = cl / lip
        lo, hi = m - w, m + w
        if lo <= a and hi >= b:
            continue
        if (b - a) * lip < _MIN_STEP:
            return False
        if hi < b:
            todo.append((hi, b))
        if lo > a:
            todo.append((a, lo))
    return True


def _swept_rel(di2, dj2, sense, play):
    """单格绕原点转 ±90° 会碰到的格集合（相对轴心的二倍偏移），逐格区间认证。

    结果只依赖「该格相对轴心的位置 + 转向 + play」，与件在空间中的绝对位置无关，
    所以按这个键缓存；一件多格的扫掠集 = 各格结果平移后的并。
    """
    key = (di2, dj2, int(sense), round(play, 6))
    hit = _SWEPT_CACHE.get(key)
    if hit is not None:
        return hit
    half = (1.0 - play) / 2.0
    cu, cv = (di2 + 1) / 2.0, (dj2 + 1) / 2.0
    # 两方格心距超过 circumradius 之和就不可能接触（rotationgeometry.cpp:746 的 hitRange）
    reach = math.sqrt(2.0) * (1.0 - play) + 1e-6
    rho = math.hypot(cu, cv)
    lim = 2 * (int(math.ceil(rho * math.sqrt(2.0) + reach)) + 1)
    out = set()
    pu, pv = di2 & 1, dj2 & 1
    for bi2 in range(-lim, lim + 1):
        if (bi2 & 1) != pu:
            continue
        su = (bi2 + 1) / 2.0
        for bj2 in range(-lim, lim + 1):
            if (bj2 & 1) != pv:
                continue
            sv = (bj2 + 1) / 2.0
            if _arc_distance(su, sv, cu, cv, sense > 0) > reach:
                continue
            if not _arc_clears(cu, cv, su, sv, 1 if sense > 0 else -1, half):
                out.add((bi2, bj2))
    out = frozenset(out)
    _SWEPT_CACHE[key] = out
    return out


def turn_swept_cells(cells, axis, sense, pivot2, play=0.0):
    """整件绕轴线转 90° 过程中「可能被进入」的格集合（含起止位形，保守超集）。"""
    b, c = (axis + 1) % 3, (axis + 2) % 3
    if not pivot_ok(pivot2, axis):
        raise ValueError('illegal pivot parity')
    out = set()
    for cell in cells:
        di2 = 2 * cell[b] - pivot2[b]
        dj2 = 2 * cell[c] - pivot2[c]
        for ei2, ej2 in _swept_rel(di2, dj2, sense, play):
            cc = list(cell)
            cc[b] = (pivot2[b] + ei2) // 2
            cc[c] = (pivot2[c] + ej2) // 2
            out.add((cc[0], cc[1], cc[2]))
    return frozenset(out)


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
