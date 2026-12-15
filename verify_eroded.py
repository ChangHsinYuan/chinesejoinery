"""Check the eroded (clearance) piece set: disjoint, min gap == 2*clearance, shares same grid."""
import math
from generate_luban_lock import VOXELS, ORDER, eroded_grid

U, C = 10.0, 0.15
grids = {name: eroded_grid(v, U, C) for name, v in VOXELS.items()}
cuts0 = grids['256'][0]
for name, (cuts, filled) in grids.items():
    assert cuts == cuts0, name
print("all pieces share the same compressed grid:", [len(a) for a in cuts0])

owner = {}
for name, (cuts, filled) in grids.items():
    print(f"{name:5s}: eroded cells = {len(filled)}")
    for cell in filled:
        assert cell not in owner, (name, owner[cell], cell)
        owner[cell] = name
print("eroded pieces are disjoint: OK, total cells:", len(owner))

# min euclidean distance between boxes of different pieces
boxes = {name: [] for name in grids}
for (ix, iy, iz), name in owner.items():
    xs, ys, zs = cuts0
    boxes[name].append((xs[ix], xs[ix+1], ys[iy], ys[iy+1], zs[iz], zs[iz+1]))

def box_dist(a, b):
    dx = max(0.0, max(a[0]-b[1], b[0]-a[1]))
    dy = max(0.0, max(a[2]-b[3], b[2]-a[3]))
    dz = max(0.0, max(a[4]-b[5], b[4]-a[5]))
    return math.sqrt(dx*dx + dy*dy + dz*dz)

mind = 1e9
names = [n for _, n in ORDER]
for i in range(len(names)):
    for j in range(i+1, len(names)):
        for a in boxes[names[i]]:
            for b in boxes[names[j]]:
                d = box_dist(a, b)
                if d < mind:
                    mind = d
print(f"min gap between any two pieces: {mind:.4f} mm  (expected {2*C})")
assert abs(mind - 2*C) < 1e-6

# outer envelope after erosion
allb = [b for bl in boxes.values() for b in bl]
print("envelope: x[%.2f,%.2f] y[%.2f,%.2f] z[%.2f,%.2f]" % (
    min(b[0] for b in allb), max(b[1] for b in allb),
    min(b[2] for b in allb), max(b[3] for b in allb),
    min(b[4] for b in allb), max(b[5] for b in allb)))
print("OK")
