"""puzzle.json v0.1：鲁班锁拼图标准交换格式（同步作为第 2 步数据集条目格式）。

布局约定：
- pieces[i].cells 是零件本体坐标（各自包围盒最小角归一化到原点）；
- assembled[i] 把本体坐标放回拼装坐标：assembled = translation + body（v0.1 仅支持 identity 旋转）；
- solution / labels 由求解器自动算出，保证可复现。
"""
import json

from .solver import analyze_assembled, count_escape_orders, solve_level

SCHEMA_VERSION = '0.1'


def _normalize_cells(cells):
    cells = [tuple(int(v) for v in c) for c in cells]
    mins = tuple(min(c[a] for c in cells) for a in range(3))
    body = sorted((c[0] - mins[0], c[1] - mins[1], c[2] - mins[2]) for c in cells)
    return body, mins


def build_puzzle(pieces, *, id, name, provenance=None):
    """pieces: [(piece_id, assembled_cells), ...] 按希望保留的顺序传入；返回 puzzle dict。"""
    all_cells = [tuple(int(v) for v in c) for _, cells in pieces for c in cells]
    gmin = tuple(min(c[a] for c in all_cells) for a in range(3))
    gmax = tuple(max(c[a] for c in all_cells) for a in range(3))
    dims = [gmax[a] - gmin[a] + 1 for a in range(3)]

    piece_entries = []
    assembled_entries = []
    solver_pieces = []
    for piece_id, cells in pieces:
        shifted = [tuple(c[a] - gmin[a] for a in range(3)) for c in cells]
        body, offset = _normalize_cells(shifted)
        piece_entries.append({'id': piece_id, 'cells': [list(c) for c in body]})
        assembled_entries.append({
            'piece': piece_id,
            'rotation': 'identity',
            'translation': list(offset),
        })
        solver_pieces.append(shifted)

    dof = analyze_assembled(solver_pieces)
    dof_named = {pieces[i][0]: dict(dof[i]) for i in range(len(pieces))}

    try:
        level_res = solve_level(solver_pieces)
        level = level_res.level
        n_optimal = level_res.n_optimal
        optimal_moves = [
            {'piece': pieces[i][0], 'direction': d, 'steps': k}
            for i, d, k in level_res.optimal_moves
        ]
    except RuntimeError:
        level = None
        n_optimal = 0
        optimal_moves = []

    orders = count_escape_orders(solver_pieces)
    example = (
        [{'piece': pieces[i][0], 'direction': d} for i, d in orders.example]
        if orders.example else None
    )

    n_cells = len(all_cells)
    volume = dims[0] * dims[1] * dims[2]
    return {
        'schema_version': SCHEMA_VERSION,
        'id': id,
        'name': name,
        'provenance': provenance if provenance is not None else {'kind': 'unknown'},
        'box': {'dims': dims},
        'pieces': piece_entries,
        'assembled': assembled_entries,
        'solution': {
            'level': level,
            'n_optimal': n_optimal,
            'optimal_moves': optimal_moves,
            'escape_orders': {
                'count': orders.count,
                'piece_order_count': orders.piece_order_count,
                'example': example,
            },
        },
        'labels': {
            'n_cells': n_cells,
            'density': round(n_cells / volume, 6),
            'dof_assembled': dof_named,
        },
    }


def write_puzzle(puzzle, path):
    with open(path, 'w', encoding='utf-8') as f:
        json.dump(puzzle, f, ensure_ascii=False, indent=2)
        f.write('\n')


def load_puzzle(path):
    with open(path, encoding='utf-8') as f:
        return json.load(f)


def assembled_cells(puzzle):
    """按 pieces 顺序还原拼装坐标（v0.1 仅 identity 旋转）。返回 list[list[(x,y,z)]]。"""
    placements = {a['piece']: a for a in puzzle['assembled']}
    result = []
    for p in puzzle['pieces']:
        placement = placements[p['id']]
        if placement.get('rotation', 'identity') != 'identity':
            raise ValueError(f"unsupported rotation for piece {p['id']}: {placement['rotation']}")
        tx, ty, tz = placement['translation']
        result.append([
            (int(c[0]) + tx, int(c[1]) + ty, int(c[2]) + tz)
            for c in p['cells']
        ])
    return result


def validate_puzzle(puzzle):
    """返回错误列表；空列表 = 通过。"""
    errors = []
    if puzzle.get('schema_version') != SCHEMA_VERSION:
        errors.append(f"schema_version must be {SCHEMA_VERSION!r}")

    dims = puzzle.get('box', {}).get('dims')
    if not (isinstance(dims, list) and len(dims) == 3
            and all(isinstance(v, int) and v > 0 for v in dims)):
        errors.append('box.dims must be three positive ints')
        return errors

    piece_ids = [p.get('id') for p in puzzle.get('pieces', [])]
    if len(piece_ids) != len(set(piece_ids)):
        errors.append('piece ids must be unique')
    if not piece_ids:
        errors.append('pieces must be non-empty')

    placements = {a.get('piece'): a for a in puzzle.get('assembled', [])}
    if set(placements) != set(piece_ids):
        errors.append('assembled must reference every piece exactly once')

    occ = set()
    for p in puzzle.get('pieces', []):
        if not p.get('cells'):
            errors.append(f"piece {p.get('id')} has no cells")
        for c in p.get('cells', []):
            if not (isinstance(c, list) and len(c) == 3 and all(isinstance(v, int) for v in c)):
                errors.append(f"piece {p.get('id')} has malformed cell {c!r}")
                continue
            if any(c[a] < 0 for a in range(3)):
                errors.append(f"piece {p.get('id')} body cell {c} negative")
        a = placements.get(p.get('id'))
        if a is None:
            continue
        if a.get('rotation', 'identity') != 'identity':
            errors.append(f"piece {p.get('id')} rotation must be 'identity' in v0.1")
            continue
        t = a.get('translation')
        if not (isinstance(t, list) and len(t) == 3 and all(isinstance(v, int) for v in t)):
            errors.append(f"piece {p.get('id')} translation malformed")
            continue
        for c in p.get('cells', []):
            if not (isinstance(c, list) and len(c) == 3 and all(isinstance(v, int) for v in c)):
                continue
            cell = (c[0] + t[0], c[1] + t[1], c[2] + t[2])
            if any(cell[a] < 0 or cell[a] >= dims[a] for a in range(3)):
                errors.append(f"piece {p.get('id')} cell {cell} outside box {dims}")
            if cell in occ:
                errors.append(f'overlap at {cell}')
            occ.add(cell)

    if len(occ) != puzzle.get('labels', {}).get('n_cells', len(occ)):
        errors.append('labels.n_cells does not match reconstructed cell count')
    return errors
