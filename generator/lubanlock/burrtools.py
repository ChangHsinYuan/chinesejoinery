"""BurrTools 外部对拍接口（外部 oracle，不是核心依赖）。

- 导出 .xmpuzzle（gzip XML；体素串编号 x + sx*(y + sy*z)，'#' 实心、'_' 空）；
- 调用 burrTxt.exe（-d -q 取计数，-d -p 取 level）并解析输出；
- BurrTools 为 GPL-3.0，只通过独立进程调用，不链接进核心代码。

BurrTools 计数口径：只数能拆解（-d）的拼法，且解按镜像/旋转/同形零件互换去重。
"""
import gzip
import os
import re
import shutil
import subprocess
from dataclasses import dataclass, field
from pathlib import Path

PACKAGE_DIR = Path(__file__).resolve().parents[1]
DEFAULT_BURRTOOLS_DIR = PACKAGE_DIR / '.tools' / 'burrtools'
DEFAULT_EXE_NAME = 'burrTxt.exe' if os.name == 'nt' else 'burrTxt'

_ASSEMBLY_RE = re.compile(
    r'(\d+)\s+assemblies and\s+(\d+)\s+solutions found with\s+(\d+)\s+iterations'
)
_LEVEL_RE = re.compile(r'^level:\s*(-?\d+)', re.MULTILINE)


def voxel_string(cells, dims):
    """按 BurrTools 的体素编号 x + sx*(y + sy*z) 生成 '#/_' 串。"""
    sx, sy, sz = dims
    grid = ['_'] * (sx * sy * sz)
    for x, y, z in cells:
        grid[x + sx * (y + sy * z)] = '#'
    return ''.join(grid)


def _shape_xml(cells):
    cells = [tuple(int(v) for v in c) for c in cells]
    lo = [min(c[a] for c in cells) for a in range(3)]
    hi = [max(c[a] for c in cells) for a in range(3)]
    dims = [hi[a] - lo[a] + 1 for a in range(3)]
    rel = [(c[0] - lo[0], c[1] - lo[1], c[2] - lo[2]) for c in cells]
    return (
        f'<voxel x="{dims[0]}" y="{dims[1]}" z="{dims[2]}" type="0">'
        f'{voxel_string(rel, dims)}</voxel>'
    )


def write_xmpuzzle(piece_cells, result_cells, path):
    """导出 .xmpuzzle。

    piece_cells: 每根零件的体素列表（坐标任意，函数内自动归一化到最小角）；
    result_cells: 目标外形的体素列表（通常是拼装状态的并集）。
    """
    n = len(piece_cells)
    lines = [
        '<?xml version="1.0"?>',
        '<puzzle version="2">',
        '  <gridType type="0"/>',
        '  <colors/>',
        '  <shapes>',
    ]
    for cells in piece_cells:
        lines.append('    ' + _shape_xml(cells))
    lines.append('    ' + _shape_xml(result_cells))
    lines += [
        '  </shapes>',
        '  <problems>',
        '    <problem state="0">',
        '      <shapes>',
    ]
    for i in range(n):
        lines.append(f'        <shape id="{i}" count="1"/>')
    lines += [
        '      </shapes>',
        f'      <result id="{n}"/>',
        '      <bitmap/>',
        '    </problem>',
        '  </problems>',
        '</puzzle>',
    ]
    data = ('\n'.join(lines) + '\n').encode('utf-8')
    path = Path(path)
    path.parent.mkdir(parents=True, exist_ok=True)
    with open(path, 'wb') as f:
        with gzip.GzipFile(fileobj=f, mode='wb', mtime=0) as gz:
            gz.write(data)


def puzzle_to_xmpuzzle(puzzle, path):
    """从 puzzle.json dict 导出：零件用本体坐标，结果外形用拼装并集。"""
    from .puzzle import assembled_cells

    pieces = [p['cells'] for p in puzzle['pieces']]
    union = [cell for cells in assembled_cells(puzzle) for cell in cells]
    write_xmpuzzle(pieces, union, path)


def find_burrtxt(explicit=None):
    """按 explicit → 环境变量 BURRTOOLS_EXE → .tools/burrtools → PATH 的顺序找 burrTxt。"""
    candidates = []
    if explicit:
        candidates.append(explicit)
    env = os.environ.get('BURRTOOLS_EXE')
    if env:
        candidates.append(env)
    candidates.append(DEFAULT_BURRTOOLS_DIR / DEFAULT_EXE_NAME)
    for name in ('burrTxt', 'burrTxt.exe'):
        found = shutil.which(name)
        if found:
            candidates.append(found)
    for c in candidates:
        if c and Path(c).exists():
            return str(c)
    return None


@dataclass
class BurrToolsResult:
    assemblies: int
    solutions: int
    iterations: int
    levels: list = field(default_factory=list)

    @property
    def level(self):
        return min(self.levels) if self.levels else None


def run_burrtxt(xmpuzzle, exe=None, timeout=300):
    """跑 burrTxt -d -q / -d -p 并解析出 assemblies / solutions / level。"""
    exe = find_burrtxt(exe)
    if exe is None:
        raise FileNotFoundError(
            'burrTxt not found: pass exe=, set BURRTOOLS_EXE, '
            f'or place it at {DEFAULT_BURRTOOLS_DIR}'
        )

    def _run(*args):
        proc = subprocess.run(
            [exe, *args, str(xmpuzzle)],
            capture_output=True, text=True, timeout=timeout,
        )
        return proc.stdout + proc.stderr

    out_q = _run('-d', '-q')
    m = _ASSEMBLY_RE.search(out_q)
    if not m:
        raise RuntimeError(f'cannot parse burrTxt -q output:\n{out_q}')
    assemblies, solutions, iterations = (int(g) for g in m.groups())

    out_p = _run('-d', '-p')
    levels = [int(v) for v in _LEVEL_RE.findall(out_p)]
    return BurrToolsResult(assemblies, solutions, iterations, levels)
