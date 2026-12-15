"""Extract voxel occupancy (6x6x6 unit grid) from the reference STLs and validate assembly."""
import os, sys, json
from analyze_stl import load_stl

def point_in_mesh(tris, p):
    # ray along +x, count crossings using Möller-Trumbore
    ox, oy, oz = p
    dx, dy, dz = 1.0, 0.0, 0.0
    hits = 0
    eps = 1e-9
    for a, b, c in tris:
        e1 = (b[0]-a[0], b[1]-a[1], b[2]-a[2])
        e2 = (c[0]-a[0], c[1]-a[1], c[2]-a[2])
        # h = d x e2
        hx = dy*e2[2]-dz*e2[1]
        hy = dz*e2[0]-dx*e2[2]
        hz = dx*e2[1]-dy*e2[0]
        det = e1[0]*hx + e1[1]*hy + e1[2]*hz
        if abs(det) < eps:
            continue
        inv = 1.0/det
        sx, sy, sz = ox-a[0], oy-a[1], oz-a[2]
        u = (sx*hx + sy*hy + sz*hz) * inv
        if u < -1e-7 or u > 1+1e-7:
            continue
        qx = sy*e1[2]-sz*e1[1]
        qy = sz*e1[0]-sx*e1[2]
        qz = sx*e1[1]-sy*e1[0]
        v = (dx*qx + dy*qy + dz*qz) * inv
        if v < -1e-7 or u+v > 1+1e-7:
            continue
        t = (e2[0]*qx + e2[1]*qy + e2[2]*qz) * inv
        if t > 1e-7:
            hits += 1
    return hits % 2 == 1

def extract(path):
    tris = load_stl(path)
    vox = []
    for x in range(6):
        for y in range(6):
            for z in range(6):
                # tiny offsets avoid rays hitting shared quad diagonals/vertices
                if point_in_mesh(tris, (x+0.5+0.001, y+0.5+0.0123, z+0.5+0.0071)):
                    vox.append((x, y, z))
    return vox

if __name__ == '__main__':
    d = 'reference_stl'
    names = {
        'luban-lock-piece-256.stl': '256', 'luban-lock-piece-928.stl': '928',
        'luban-lock-piece-824.stl': '824', 'luban-lock-piece-975.stl': '975',
        'luban-lock-piece-1024.stl': '1024', 'luban-lock-key.stl': 'key',
    }
    all_vox = {}
    for f, name in names.items():
        vox = extract(os.path.join(d, f))
        all_vox[name] = vox
        xs = [v[0] for v in vox]; ys = [v[1] for v in vox]; zs = [v[2] for v in vox]
        print(f"{name}: {len(vox)} voxels, bbox x[{min(xs)},{max(xs)+1}] y[{min(ys)},{max(ys)+1}] z[{min(zs)},{max(zs)+1}]")
    # overlap / union check
    owner = {}
    overlap = 0
    for name, vox in all_vox.items():
        for v in vox:
            if v in owner:
                overlap += 1
                print("OVERLAP at", v, owner[v], name)
            owner[v] = name
    print("total occupied:", len(owner), "overlaps:", overlap)
    # slices per z to eyeball shape
    for z in range(6):
        print(f"--- z={z} layer (x right, y down) ---")
        for y in range(6):
            row = ''
            for x in range(6):
                o = owner.get((x, y, z))
                row += {'256':'6','928':'8','824':'4','975':'9','1024':'0','key':'K', None:'.'}[o]
            print(row)
    with open('reference_voxels.json', 'w') as fp:
        json.dump({k: v for k, v in all_vox.items()}, fp)
    print("saved reference_voxels.json")
