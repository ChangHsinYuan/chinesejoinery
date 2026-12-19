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


_VOXEL_RE = re.compile(r'<voxel\s+([^>]*?)>([^<]*)</voxel>', re.S)
_ATTR_RE = re.compile(r'(\w+)="([^"]*)"')
_PROBLEM_RE = re.compile(r'<problem\b([^>]*)>(.*?)</problem>', re.S)
_SHAPE_USE_RE = re.compile(r'<shape\b([^>]*)/>')
_RESULT_RE = re.compile(r'<result\s+id="(\d+)"\s*/>')


def _voxel_cells(dims, text, what):
    """BurrTools 的体素串 → 实心格坐标（voxel.cpp:784 的扫描）。

    编号 x + sx*(y + sy*z)；'#' 实心、'_' 空、'+' 可变（hidden void，我们建模不了），
    数字是给上一格叠颜色号，不占格位。
    """
    sx, sy, sz = dims
    out = []
    idx = 0
    for ch in text:
        if ch == '#':
            out.append((idx % sx, (idx // sx) % sy, idx // (sx * sy)))
            idx += 1
        elif ch in '_+':
            idx += 1
            if ch == '+':
                raise NotImplementedError(f'{what} 含可变格 "+"，本读取器不支持')
        elif ch.isdigit():
            continue
        elif ch.isspace():
            continue
        else:
            raise NotImplementedError(f'{what} 体素串里有无法识别的字符 {ch!r}')
    if idx != sx * sy * sz:
        raise ValueError(f'{what}: 体素串给了 {idx} 格，包围盒要 {sx * sy * sz} 格')
    return out


def read_xmpuzzle(path):
    """读 .xmpuzzle 的第一个 problem → (pieces, region)。

    BurrTools 保存时把每件写在**拼装位置**上、并且都套在 result 的同一个包围盒里，
    所以拼好的坐标直接可用；是否严丝合缝铺满 region 由调用方自己校验。
    只吃立方网格 + '#'/'_' 体素串 + `<shape id count/>` 用料：遇到可变格 '+'、
    `min/max` 取件范围、多个 problem 都直接抛 NotImplementedError，不猜。
    """
    raw = Path(path).read_bytes()
    if raw[:2] == b'\x1f\x8b':
        raw = gzip.decompress(raw)
    text = raw.decode('utf-8', 'replace')
    tag = re.search(r'<gridType\b[^>]*>', text)
    if tag:
        kv = dict(_ATTR_RE.findall(tag.group(0)))
        if int(kv.get('type', '0')) != 0:
            raise NotImplementedError('only cube grids are supported')
    shapes = []
    for attrs, body in _VOXEL_RE.findall(text):
        kv = dict(_ATTR_RE.findall(attrs))
        if int(kv.get('type', '0')) != 0:
            raise NotImplementedError('only cube-grid voxel shapes are supported')
        dims = (int(kv['x']), int(kv['y']), int(kv['z']))
        shapes.append(_voxel_cells(dims, body, kv.get('name', f'shape {len(shapes)}')))
    probs = _PROBLEM_RE.findall(text)
    if len(probs) != 1:
        raise NotImplementedError(f'期望 1 个 problem，实际 {len(probs)} 个')
    pieces, region = [], None
    for attrs, body in probs:
        for use in _SHAPE_USE_RE.findall(body):
            kv = dict(_ATTR_RE.findall(use))
            if 'min' in kv or 'max' in kv:
                raise NotImplementedError('用料写法 min/max 暂不支持')
            cnt = int(kv.get('count', '1'))
            pieces.extend(shapes[int(kv['id'])] for _ in range(cnt))
        m = _RESULT_RE.search(body)
        if m:
            region = shapes[int(m.group(1))]
    if not pieces or region is None:
        raise ValueError('problem 里没有 <shape> 用料或没有 <result>')
    return pieces, region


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
