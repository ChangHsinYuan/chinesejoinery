#!/usr/bin/env python3
"""Print-ready STL generator for the 6-piece Luban lock (Chinese cross).

Piece set and assembly order follow chinesejoinery.com/zh/luban-lock/six-piece/
(J. von Känel numbering, voxel model CC BY 4.0):
    step1 256 -> step2 928 -> step3 824 -> step4 975 -> step5 1024 -> step6 key(1)

Every piece is eroded inward by `clearance` mm on all faces, so mating faces
end up 2*clearance apart after printing. Pure standard library.

Usage:
    python generate_luban_lock.py [--unit 10.0] [--clearance 0.15] [--outdir stl]
"""
import argparse
import json
import os
import struct
from collections import Counter

# Voxel model on the 6x6x6 unit grid, in assembled coordinates, extracted from
# the reference STLs (chinesejoinery.com, CC BY 4.0).
VOXELS = {
    '256': [[2, 1, 0], [2, 1, 1], [2, 1, 2], [2, 1, 3], [2, 1, 4], [2, 1, 5],
            [2, 2, 0], [2, 2, 5], [3, 1, 0], [3, 1, 1], [3, 1, 2], [3, 1, 3],
            [3, 1, 4], [3, 1, 5], [3, 2, 0], [3, 2, 5]],
    '928': [[0, 2, 1], [0, 2, 2], [0, 3, 1], [0, 3, 2], [1, 2, 1], [1, 3, 1],
            [2, 2, 1], [2, 2, 2], [3, 2, 1], [3, 2, 2], [4, 2, 1], [4, 3, 1],
            [5, 2, 1], [5, 2, 2], [5, 3, 1], [5, 3, 2]],
    '824': [[3, 0, 2], [3, 0, 3], [3, 3, 2], [3, 4, 2], [3, 4, 3], [3, 5, 2],
            [3, 5, 3], [4, 0, 2], [4, 0, 3], [4, 1, 2], [4, 1, 3], [4, 2, 2],
            [4, 3, 2], [4, 4, 2], [4, 4, 3], [4, 5, 2], [4, 5, 3]],
    '975': [[2, 3, 0], [2, 3, 1], [2, 3, 2], [2, 3, 5], [2, 4, 0], [2, 4, 1],
            [2, 4, 2], [2, 4, 3], [2, 4, 4], [2, 4, 5], [3, 3, 0], [3, 3, 1],
            [3, 3, 5], [3, 4, 0], [3, 4, 1], [3, 4, 4], [3, 4, 5]],
    '1024': [[1, 0, 2], [1, 0, 3], [1, 1, 2], [1, 1, 3], [1, 2, 2], [1, 3, 2],
             [1, 4, 2], [1, 4, 3], [1, 5, 2], [1, 5, 3], [2, 0, 2], [2, 0, 3],
             [2, 5, 2], [2, 5, 3]],
    'key': [[0, 2, 3], [0, 2, 4], [0, 3, 3], [0, 3, 4], [1, 2, 3], [1, 2, 4],
            [1, 3, 3], [1, 3, 4], [2, 2, 3], [2, 2, 4], [2, 3, 3], [2, 3, 4],
            [3, 2, 3], [3, 2, 4], [3, 3, 3], [3, 3, 4], [4, 2, 3], [4, 2, 4],
            [4, 3, 3], [4, 3, 4], [5, 2, 3], [5, 2, 4], [5, 3, 3], [5, 3, 4]],
}
ORDER = [('step1', '256'), ('step2', '928'), ('step3', '824'),
         ('step4', '975'), ('step5', '1024'), ('step6', 'key')]

# Outward-oriented quad (unit-cube corner offsets) for each face direction.
QUADS = {
    (1, 0, 0):  ((1, 0, 0), (1, 1, 0), (1, 1, 1), (1, 0, 1)),
    (-1, 0, 0): ((0, 0, 0), (0, 0, 1), (0, 1, 1), (0, 1, 0)),
    (0, 1, 0):  ((0, 1, 0), (0, 1, 1), (1, 1, 1), (1, 1, 0)),
    (0, -1, 0): ((0, 0, 0), (1, 0, 0), (1, 0, 1), (0, 0, 1)),
    (0, 0, 1):  ((0, 0, 1), (1, 0, 1), (1, 1, 1), (0, 1, 1)),
    (0, 0, -1): ((0, 0, 0), (0, 1, 0), (1, 1, 0), (1, 0, 0)),
}


def _axis_cuts(u, c):
    pts = []
    for i in range(7):
        for v in (i * u - c, i * u, i * u + c):
            if -1e-9 <= v <= 6 * u + 1e-9:
                pts.append(min(max(v, 0.0), 6 * u))
    pts.sort()
    out = []
    for v in pts:
        if not out or v - out[-1] > 1e-7:
            out.append(v)
    return out


def _covered_unit_cells(a, b, u, c):
    """Unit cells overlapped by the probe box [m-c, m+c]^3, m = midpoint(a,b).
    Returns None when the probe leaves the 6u domain."""
    m = 0.5 * (a + b)
    lo, hi = m - c, m + c
    if lo < -1e-9 or hi > 6 * u + 1e-9:
        return None
    cells = [k for k in range(6) if k * u < hi - 1e-9 and (k + 1) * u > lo + 1e-9]
    return tuple(cells) if cells else None


def eroded_grid(voxels, u, c):
    """Compressed grid for {p : [p-c, p+c]^3 subset of piece}. Returns (cuts, filled)."""
    cuts = [_axis_cuts(u, c) for _ in range(3)]
    cov = [[_covered_unit_cells(ax[i], ax[i + 1], u, c) for i in range(len(ax) - 1)]
           for ax in cuts]
    vox = set(map(tuple, voxels))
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
    xs, ys, zs = cuts
    tris = []
    for (ix, iy, iz) in filled:
        idx = (ix, iy, iz)
        for d, corners in QUADS.items():
            nb = (ix + d[0], iy + d[1], iz + d[2])
            if nb in filled:
                continue
            q = []
            for cx, cy, cz in corners:
                q.append((xs[ix + cx], ys[iy + cy], zs[iz + cz]))
            tris.append((q[0], q[1], q[2]))
            tris.append((q[0], q[2], q[3]))
    return tris


def _cross(a, b):
    return (a[1] * b[2] - a[2] * b[1], a[2] * b[0] - a[0] * b[2], a[0] * b[1] - a[1] * b[0])


def _sub(a, b):
    return (a[0] - b[0], a[1] - b[1], a[2] - b[2])


def _round_key(p):
    return (round(p[0], 5), round(p[1], 5), round(p[2], 5))


def mesh_stats(tris):
    und, direct = Counter(), Counter()
    vol = 0.0
    for a, b, c in tris:
        ka, kb, kc = _round_key(a), _round_key(b), _round_key(c)
        for e in ((ka, kb), (kb, kc), (kc, ka)):
            und[tuple(sorted(e))] += 1
            direct[e] += 1
        vol += (a[0] * (b[1] * c[2] - b[2] * c[1])
                - a[1] * (b[0] * c[2] - b[2] * c[0])
                + a[2] * (b[0] * c[1] - b[1] * c[0])) / 6.0
    closed = bool(und) and all(v == 2 for v in und.values())
    oriented = all(v == 1 for v in direct.values())
    return {'tris': len(tris), 'closed': closed, 'oriented': oriented, 'volume': vol}


def _rot_align_x(tris, long_axis):
    if long_axis == 'y':      # (x,y,z) -> (y,-x,z), proper rotation
        return [[(p[1], -p[0], p[2]) for p in t] for t in tris]
    if long_axis == 'z':      # (x,y,z) -> (z,y,-x), proper rotation
        return [[(p[2], p[1], -p[0]) for p in t] for t in tris]
    return tris


def _roll_x(tris, times):
    for _ in range(times % 4):  # +90 deg about X: (x,y,z) -> (x,-z,y)
        tris = [[(p[0], -p[2], p[1]) for p in t] for t in tris]
    return tris


def _bed_bridge(tris):
    """(bed contact area, unsupported downward area) for a piece sitting at z_min=0."""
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


def _bbox(tris):
    xs = [p[0] for t in tris for p in t]
    ys = [p[1] for t in tris for p in t]
    zs = [p[2] for t in tris for p in t]
    return min(xs), max(xs), min(ys), max(ys), min(zs), max(zs)


def print_pose(tris):
    """Lay the piece flat: long axis along X, stable orientation, z_min = 0, XY centered."""
    x0, x1, y0, y1, z0, z1 = _bbox(tris)
    ext = {'x': x1 - x0, 'y': y1 - y0, 'z': z1 - z0}
    long_axis = max(ext, key=ext.get)
    tris = _rot_align_x(tris, long_axis)
    scored = []
    for k in range(4):
        bed, bridge = _bed_bridge(_roll_x(tris, k))
        scored.append((bed, -bridge, k))
    bed, neg_bridge, best = max(scored)
    tris = _roll_x(tris, best)
    x0, x1, y0, y1, z0, z1 = _bbox(tris)
    tx, ty, tz = -(x0 + x1) / 2.0, -(y0 + y1) / 2.0, -z0
    tris = [[(p[0] + tx, p[1] + ty, p[2] + tz) for p in t] for t in tris]
    return tris, long_axis, best * 90, bed, -neg_bridge


def write_binary_stl(path, tris, header=b'luban lock 6-piece'):
    header = (header + b' ' * 80)[:80]
    with open(path, 'wb') as f:
        f.write(header)
        f.write(struct.pack('<I', len(tris)))
        for a, b, c in tris:
            n = _cross(_sub(b, a), _sub(c, a))
            ln = (n[0] ** 2 + n[1] ** 2 + n[2] ** 2) ** 0.5 or 1.0
            n = (n[0] / ln, n[1] / ln, n[2] / ln)
            f.write(struct.pack('<12fH', *n, *a, *b, *c, 0))


def main():
    ap = argparse.ArgumentParser()
    ap.add_argument('--unit', type=float, default=10.0, help='mm per grid unit (stick = 2u x 2u x 6u)')
    ap.add_argument('--clearance', type=float, default=0.15, help='mm eroded from every face (gap = 2x)')
    ap.add_argument('--outdir', default='stl')
    args = ap.parse_args()
    u, c, outdir = args.unit, args.clearance, args.outdir
    os.makedirs(outdir, exist_ok=True)

    report = []
    assembled_preview = []
    for step, name in ORDER:
        cuts, filled = eroded_grid(VOXELS[name], u, c)
        tris = grid_to_tris(cuts, filled)
        st = mesh_stats(tris)
        assert st['closed'] and st['oriented'] and st['volume'] > 0, (name, st)
        # sanity: every vertex coordinate lies on the compressed grid (k*u, k*u +/- c)
        allowed = set()
        for i in range(7):
            for v in (i * u - c, i * u, i * u + c):
                allowed.add(round(v, 4))
        for t in tris:
            for p in t:
                for v in p:
                    assert round(v, 4) in allowed, (name, v)

        assembled_preview.extend(tris)
        pose, long_axis, roll, contact, bridge = print_pose(tris)
        pst = mesh_stats(pose)
        assert abs(pst['volume'] - st['volume']) < 1e-6
        fname = f'luban_lock_{step}_{"key1" if name == "key" else name}.stl'
        write_binary_stl(os.path.join(outdir, fname), pose)
        x0, x1, y0, y1, z0, z1 = _bbox(pose)
        report.append({
            'step': step, 'piece': name, 'file': fname,
            'voxels': len(VOXELS[name]),
            'size_mm': [round(x1 - x0, 2), round(y1 - y0, 2), round(z1 - z0, 2)],
            'tris': pst['tris'], 'closed': pst['closed'], 'oriented': pst['oriented'],
            'volume_cm3': round(pst['volume'] / 1000.0, 2),
            'bed_contact_cm2': round(contact / 100.0, 2),
            'bridge_cm2': round(bridge / 100.0, 2),
            'long_axis': long_axis, 'roll_deg': roll,
        })

    prev_dir = os.path.join(os.path.dirname(outdir) or '.', 'preview')
    os.makedirs(prev_dir, exist_ok=True)
    write_binary_stl(os.path.join(prev_dir, 'assembled_reference.stl'), assembled_preview,
                     header=b'assembled preview only')

    print(f'unit = {u} mm (stick {2*u:g} x {2*u:g} x {6*u:g} mm), clearance = {c} mm/side '
          f'(gap {2*c:g} mm), assembled envelope {6*u:g} mm cube')
    print(f'{"step":6s} {"piece":5s} {"file":34s} {"size(mm)":>18s} {"tris":>5s} {"vol(cm3)":>8s} {"bed(cm2)":>8s} {"bridge":>7s} {"roll":>5s}')
    for r in report:
        print(f'{r["step"]:6s} {r["piece"]:5s} {r["file"]:34s} '
              f'{str(r["size_mm"]):>18s} {r["tris"]:5d} {r["volume_cm3"]:8.2f} '
              f'{r["bed_contact_cm2"]:8.2f} {r["bridge_cm2"]:7.2f} {r["roll_deg"]:5d}')
    with open(os.path.join(outdir, 'report.json'), 'w') as f:
        json.dump({'unit_mm': u, 'clearance_mm': c, 'pieces': report}, f, indent=2)
    print('total print volume: %.1f cm3' % sum(r['volume_cm3'] for r in report))
    print('STL written to', os.path.abspath(outdir))


if __name__ == '__main__':
    main()
