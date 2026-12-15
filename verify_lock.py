"""Verify the assembly order / interlocking property of the reference voxel puzzle."""
import json

with open('reference_voxels.json') as f:
    VOX = {k: set(map(tuple, v)) for k, v in json.load(f).items()}

DIRS = {
    '+x': (1,0,0), '-x': (-1,0,0),
    '+y': (0,1,0), '-y': (0,-1,0),
    '+z': (0,0,1), '-z': (0,0,-1),
}

def add(a, b, k=1):
    return (a[0]+b[0]*k, a[1]+b[1]*k, a[2]+b[2]*k)

def can_slide_out(cells, occupied, d):
    """True if piece (cells) can move along direction d away from occupied forever."""
    for c in cells:
        for k in range(1, 12):
            if add(c, d, k) in occupied:
                return False
    return True

def approach_dirs(cells, occupied):
    """Directions d such that the piece can arrive at its final spot moving along d
    (i.e. it came from -d side; sliding it out along -d is free w.r.t. occupied)."""
    return [name for name, d in DIRS.items() if can_slide_out(cells, occupied, tuple(-x for x in d))]

order = ['256', '928', '824', '975', '1024', 'key']
placed = set()
print("=== Assembly simulation (site order: 256 -> 928 -> 824 -> 975 -> 1024 -> key) ===")
for name in order:
    cells = VOX[name]
    ok_final = not (cells & placed)
    dirs = approach_dirs(cells, placed)
    print(f"place {name:5s}: final-spot-free={ok_final}, collision-free approach dirs={dirs}")
    placed |= cells
print("total occupied:", len(placed), "of 216 cells")

# lock check: which pieces can move at all in the fully assembled state
print("\n=== Lock check (all 6 placed) ===")
for name in order:
    others = set().union(*[VOX[n] for n in order if n != name])
    movable = [dname for dname, d in DIRS.items() if can_slide_out(VOX[name], others, d)]
    print(f"  {name:5s} movable dirs: {movable}")

# greedy disassembly
print("\n=== Disassembly simulation ===")
remaining = list(order)
removed = []
board = set().union(*[VOX[n] for n in order])
while remaining:
    found = None
    for name in remaining:
        others = board - VOX[name]
        movable = [dname for dname, d in DIRS.items() if can_slide_out(VOX[name], others, d)]
        if movable:
            found = (name, movable)
            break
    if not found:
        print("STUCK with:", remaining)
        break
    name, movable = found
    print(f"remove {name:5s} via {movable}")
    removed.append(name)
    remaining.remove(name)
    board -= VOX[name]
print("removal order:", removed)
print("expected site reverse order: ['key', '1024', '975', '824', '928', '256']")
