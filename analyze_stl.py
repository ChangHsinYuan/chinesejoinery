import struct, sys, os
from collections import defaultdict

def load_stl(path):
    with open(path, 'rb') as f:
        data = f.read()
    # detect ascii vs binary
    if data[:5] == b'solid' and b'facet' in data[:500]:
        tris = []
        cur = []
        for line in data.decode(errors='ignore').splitlines():
            s = line.strip()
            if s.startswith('vertex'):
                cur.append(tuple(float(x) for x in s.split()[1:4]))
            elif s.startswith('endfacet'):
                tris.append(tuple(cur)); cur = []
        return tris
    n = struct.unpack('<I', data[80:84])[0]
    tris = []
    off = 84
    for i in range(n):
        vals = struct.unpack('<12fH', data[off:off+50])
        v = [tuple(vals[3:6]), tuple(vals[6:9]), tuple(vals[9:12])]
        tris.append(tuple(v))
        off += 50
    return tris

def analyze(path):
    tris = load_stl(path)
    xs = [p[0] for t in tris for p in t]
    ys = [p[1] for t in tris for p in t]
    zs = [p[2] for t in tris for p in t]
    vol = 0.0
    for a, b, c in tris:
        vol += (a[0]*(b[1]*c[2]-b[2]*c[1]) - a[1]*(b[0]*c[2]-b[2]*c[0]) + a[2]*(b[0]*c[1]-b[1]*c[0])) / 6.0
    print(f"== {os.path.basename(path)}: {len(tris)} triangles")
    print(f"   bbox x[{min(xs):.3f},{max(xs):.3f}] y[{min(ys):.3f},{max(ys):.3f}] z[{min(zs):.3f},{max(zs):.3f}]")
    print(f"   size {max(xs)-min(xs):.3f} x {max(ys)-min(ys):.3f} x {max(zs)-min(zs):.3f}  volume {vol:.3f}")
    return tris

if __name__ == '__main__':
    d = sys.argv[1] if len(sys.argv) > 1 else 'reference_stl'
    for f in sorted(os.listdir(d)):
        if f.endswith('.stl'):
            analyze(os.path.join(d, f))
