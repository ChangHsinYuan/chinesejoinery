"""可打印性：体素 → 0.15 mm 侵蚀网格 → 打印姿态 → 统计 / STL 读写。纯标准库。

口径与根目录六根锁打印管线一致（generate_luban_lock.py）：
- 每个装配坐标体素是 unit 立方体；每件向所有表面内缩 clearance（默认 0.15 mm），
  相对面之间留 2*clearance 装配间隙；
- 零件长轴转到 X 轴水平放置，在 4 个滚转姿态里挑「底面接触面积最大、悬空面最小」
  的姿态（面积按容差比较，并列取最小滚转 k，免得浮点求和噪声让同形件在不同装配
  位置翻到另一个并列姿态），最低点 z=0，XY 居中；
- 可打印性判定：网格闭合（每条边恰被两个三角共享）+ 法向一致朝外（有向边恰出现
  一次）+ 体积>0 + 悬空（桥接）面积 ≤ 阈值；床面接触面积作为报告项。

printable report 单位：mm / cm2 / cm3。
"""
import struct

# 床面 / 桥接面积的并列容差（mm²）。物理等分的滚转只差浮点求和噪声（~1e-12），
# 真实不同的面积最小也差 0.09 mm²（实测 generated_burr12_seed0 p06d7e6d9 的 576.18 vs 576.27）：
# 1e-6 把噪声并进并列，又不吞真差别。
_POSE_AREA_EPS = 1e-6

QUADS = {
    (1, 0, 0):  ((1, 0, 0), (1, 1, 0), (1, 1, 1), (1, 0, 1)),
    (-1, 0, 0): ((0, 0, 0), (0, 0, 1), (0, 1, 1), (0, 1, 0)),
    (0, 1, 0):  ((0, 1, 0), (0, 1, 1), (1, 1, 1), (1, 1, 0)),
    (0, -1, 0): ((0, 0, 0), (1, 0, 0), (1, 0, 1), (0, 0, 1)),
    (0, 0, 1):  ((0, 0, 1), (1, 0, 1), (1, 1, 1), (0, 1, 1)),
    (0, 0, -1): ((0, 0, 0), (0, 1, 0), (1, 1, 0), (1, 0, 0)),
}


def _axis_cuts(n, u, c):
    """n 个单位格（坐标 0..n）上所有 k*u±c 的排序切点。"""
    pts = []
    for i in range(n + 1):
        for v in (i * u - c, i * u, i * u + c):
            if -1e-9 <= v <= n * u + 1e-9:
                pts.append(min(max(v, 0.0), n * u))
    pts.sort()
    out = []
    for v in pts:
        if not out or v - out[-1] > 1e-7:
            out.append(v)
    return out


def _covered_unit_cells(a, b, u, c, n):
    """[a,b] 区间对应的内缩探测盒 [m-c, m+c]（m 中点）覆盖了哪些单位格。"""
    m = 0.5 * (a + b)
    lo, hi = m - c, m + c
    if lo < -1e-9 or hi > n * u + 1e-9:
        return None
    cells = [k for k in range(n) if k * u < hi - 1e-9 and (k + 1) * u > lo + 1e-9]
    return tuple(cells) if cells else None


def eroded_grid(voxels, u=10.0, c=0.15):
    """压缩网格：{p : [p-c, p+c]^3 ⊆ 零件} 的精确表示，返回 (cuts, filled)。

    cuts = 三个轴上所有 k*u±c 的排序切点（每轴范围 0..max 坐标）；filled = 被保留的压缩格子索引集。
    """
    vox = {tuple(int(v) for v in cell) for cell in voxels}
    if not vox:
        raise ValueError('eroded_grid: empty voxels')
    if any(min(v) < 0 for v in vox):
        # 切点轴从 0 起算，负坐标不在定义域内：静默少画格子比报错难查得多
        raise ValueError('eroded_grid: 体素坐标必须非负，先把整件平移到最小角再传')
    n = [max(v[a] for v in vox) + 1 for a in range(3)]
    cuts = [_axis_cuts(n[a], u, c) for a in range(3)]
    cov = [[_covered_unit_cells(ax[i], ax[i + 1], u, c, n[a])
            for i in range(len(ax) - 1)]
           for a, ax in enumerate(cuts)]
    filled = set()
    for ix, sx in enumerate(cov[0]):
        if sx is None:
            continue
        for iy, sy in enumerate(cov[1]):
            if sy is None:
                continue
            for iz, sz in enumerate(cov[2]):
                if sz is None:
                    continue
                if all((i, j, k) in vox for i in sx for j in sy for k in sz):
                    filled.add((ix, iy, iz))
    return cuts, filled


def grid_to_tris(cuts, filled):
    """压缩网格的出表面三角化（每格外露面两个三角，外法向）。"""
    xs, ys, zs = cuts
    tris = []
    for (ix, iy, iz) in filled:
        for d, corners in QUADS.items():
            if (ix + d[0], iy + d[1], iz + d[2]) in filled:
                continue
            q = [(xs[ix + cx], ys[iy + cy], zs[iz + cz]) for cx, cy, cz in corners]
            tris.append((q[0], q[1], q[2]))
            tris.append((q[0], q[2], q[3]))
    return tris


def _cross(a, b):
    return (a[1] * b[2] - a[2] * b[1], a[2] * b[0] - a[0] * b[2], a[0] * b[1] - a[1] * b[0])


def _sub(a, b):
    return (a[0] - b[0], a[1] - b[1], a[2] - b[2])


def mesh_stats(tris):
    """网格统计：三角数、闭合（每条无向边恰 2 次）、定向一致（有向边各 1 次）、体积。"""
    und = {}
    direct = {}
    vol = 0.0
    for a, b, c in tris:
        ka = (round(a[0], 5), round(a[1], 5), round(a[2], 5))
        kb = (round(b[0], 5), round(b[1], 5), round(b[2], 5))
        kc = (round(c[0], 5), round(c[1], 5), round(c[2], 5))
        for e in ((ka, kb), (kb, kc), (kc, ka)):
            key = (e[0], e[1]) if e[0] <= e[1] else (e[1], e[0])
            und[key] = und.get(key, 0) + 1
            direct[e] = direct.get(e, 0) + 1
        vol += (a[0] * (b[1] * c[2] - b[2] * c[1])
                - a[1] * (b[0] * c[2] - b[2] * c[0])
                + a[2] * (b[0] * c[1] - b[1] * c[0])) / 6.0
    closed = bool(und) and all(v == 2 for v in und.values())
    oriented = bool(direct) and all(v == 1 for v in direct.values())
    return {'tris': len(tris), 'closed': closed, 'oriented': oriented, 'volume': vol}


def _bbox(tris):
    xs = [p[0] for t in tris for p in t]
    ys = [p[1] for t in tris for p in t]
    zs = [p[2] for t in tris for p in t]
    return min(xs), max(xs), min(ys), max(ys), min(zs), max(zs)


def _rot_align_x(tris, long_axis):
    if long_axis == 'y':      # (x,y,z) -> (y,-x,z)
        return [[(p[1], -p[0], p[2]) for p in t] for t in tris]
    if long_axis == 'z':      # (x,y,z) -> (z,y,-x)
        return [[(p[2], p[1], -p[0]) for p in t] for t in tris]
    return tris


def _roll_x(tris, times):
    for _ in range(times % 4):  # +90° about X: (x,y,z) -> (x,-z,y)
        tris = [[(p[0], -p[2], p[1]) for p in t] for t in tris]
    return tris


def bed_bridge(tris):
    """(床面接触面积, 悬空向下面积)，要求零件最低点已在 z=0。"""
    zmin = min(p[2] for t in tris for p in t)
    bed = bridge = 0.0
    for a, b, c in tris:
        n = _cross(_sub(b, a), _sub(c, a))
        if n[2] < -1e-9:
            area = 0.5 * (n[0] ** 2 + n[1] ** 2 + n[2] ** 2) ** 0.5
            if all(abs(p[2] - zmin) < 1e-6 for p in (a, b, c)):
                bed += area
            else:
                bridge += area
    return bed, bridge


def print_pose(tris):
    """平放：长轴沿 X，4 个滚转里挑床面最大/悬空最小，z_min=0，XY 居中。

    面积按 `_POSE_AREA_EPS` 容差比较，并列（物理等分）时取最小的 k：同一件挪个
    装配位置、格子列表换个顺序都会改浮点求和顺序，精确比大小会让并列姿态随噪声
    翻档（同形件在不同位置打印姿态不一致）。返回 (tris, info)；
    info = {long_axis, roll_deg, bed_cm2, bridge_cm2}。
    """
    x0, x1, y0, y1, z0, z1 = _bbox(tris)
    ext = {'x': x1 - x0, 'y': y1 - y0, 'z': z1 - z0}
    long_axis = max(ext, key=ext.get)
    tris = _rot_align_x(tris, long_axis)
    scored = []
    for k in range(4):
        bed, bridge = bed_bridge(_roll_x(tris, k))
        scored.append((k, bed, bridge))
    best_bed = max(s[1] for s in scored)
    cands = [s for s in scored if best_bed - s[1] <= _POSE_AREA_EPS]
    best_bridge = min(s[2] for s in cands)
    cands = [s for s in cands if s[2] - best_bridge <= _POSE_AREA_EPS]
    best, bed, bridge = min(cands)
    tris = _roll_x(tris, best)
    x0, x1, y0, y1, z0, z1 = _bbox(tris)
    tx, ty, tz = -(x0 + x1) / 2.0, -(y0 + y1) / 2.0, -z0
    tris = [[(p[0] + tx, p[1] + ty, p[2] + tz) for p in t] for t in tris]
    return tris, {
        'long_axis': long_axis,
        'roll_deg': best * 90,
        'bed_cm2': round(bed / 100.0, 3),
        'bridge_cm2': round(bridge / 100.0, 3),
    }


def piece_report(voxels, unit=10.0, clearance=0.15):
    """单件装配坐标体素 → 可打印性报告（含姿态网格用于导出 STL）。"""
    vox = [tuple(int(v) for v in c) for c in voxels]
    if any(min(c) < 0 for c in vox):
        # eroded_grid 的切点轴从 0 起算，负坐标画不出来，才归零再平移回去；
        # 非负件保持原样，三角顺序与坐标不动（入库 STL 逐字节稳定）
        lo = tuple(min(c[a] for c in vox) for a in range(3))
        vox = [(c[0] - lo[0], c[1] - lo[1], c[2] - lo[2]) for c in vox]
    cuts, filled = eroded_grid(vox, unit, clearance)
    tris = grid_to_tris(cuts, filled)
    st = mesh_stats(tris)
    pose_tris, info = print_pose(tris)
    x0, x1, y0, y1, z0, z1 = _bbox(pose_tris)
    return {
        'voxels': len(voxels),
        'size_mm': [round(x1 - x0, 2), round(y1 - y0, 2), round(z1 - z0, 2)],
        'tris': st['tris'],
        'closed': st['closed'],
        'oriented': st['oriented'],
        'volume_cm3': round(st['volume'] / 1000.0, 2),
        'bed_contact_cm2': info['bed_cm2'],
        'bridge_cm2': info['bridge_cm2'],
        'long_axis': info['long_axis'],
        'roll_deg': info['roll_deg'],
        'pose_tris': pose_tris,
    }


def printability_ok(report, *, max_bridge_cm2=0.0, min_bed_cm2=0.0):
    """可打印性过滤：闭合+定向+正体积+无（超阈）桥接+床面接触足够。"""
    if not (report['closed'] and report['oriented'] and report['volume_cm3'] > 0):
        return False
    if report['bridge_cm2'] > max_bridge_cm2 + 1e-9:
        return False
    if report['bed_contact_cm2'] < min_bed_cm2 - 1e-9:
        return False
    return True


def write_binary_stl(path, tris, header=b'luban lock'):
    header = (header + b' ' * 80)[:80]
    with open(path, 'wb') as f:
        f.write(header)
        f.write(struct.pack('<I', len(tris)))
        for a, b, c in tris:
            n = _cross(_sub(b, a), _sub(c, a))
            ln = (n[0] ** 2 + n[1] ** 2 + n[2] ** 2) ** 0.5 or 1.0
            f.write(struct.pack('<12fH', n[0] / ln, n[1] / ln, n[2] / ln,
                                *a, *b, *c, 0))


def read_binary_stl(path):
    """读二进制 STL，返回 [((ax,ay,az),(bx,by,bz),(cx,cy,cz)), ...]。"""
    with open(path, 'rb') as f:
        data = f.read()
    if len(data) < 84:
        raise ValueError('STL too short')
    n = struct.unpack('<I', data[80:84])[0]
    if len(data) != 84 + 50 * n:
        raise ValueError('not a binary STL (size mismatch)')
    out = []
    for i in range(n):
        vals = struct.unpack_from('<12f', data, 84 + 50 * i)
        out.append((tuple(vals[3:6]), tuple(vals[6:9]), tuple(vals[9:12])))
    return out
