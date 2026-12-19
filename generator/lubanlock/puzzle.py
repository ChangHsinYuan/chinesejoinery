"""puzzle.json v0.2：鲁班锁拼图标准交换格式（同步作为第 2 步数据集条目格式）。

布局约定：
- pieces[i].cells 是零件本体坐标（各自包围盒最小角归一化到原点）；
- assembled[i] 把本体坐标放回拼装坐标：全局格 = rotation · body + translation。
  v0.2 的 rotation 可以是 `'identity'`（缺省）、3×3 整数矩阵（每行每列恰一个 ±1、det=+1）
  或 0..23 的朝向 id（`pieces.ROTATIONS24` 的下标）；
- solution / labels 由求解器自动算出，保证可复现（只依赖全局格，与本体怎么存无关）。
"""
import json

from .disasm import XYZ, OutOfRangeError, Rules, disassemble_pieces
from .pieces import ROTATIONS24, rotate_cells
from .solver import analyze_assembled, count_escape_orders, solve_level

SCHEMA_VERSION = '0.2'

_IDENTITY = ((1, 0, 0), (0, 1, 0), (0, 0, 1))
_ROTATION_SET = frozenset(ROTATIONS24)

# solution.general 的搜索预算。跑不完时记 status='budget'，不谎报「拆不完」。
_GENERAL_MAX_DEPTH = 20
_GENERAL_MAX_STATES = 100_000


def rotation_matrix(rotation):
    """把 `assembled[i].rotation` 归一化成 3×3 矩阵（非法值抛 ValueError）。

    v0.2 合法写法：`'identity'`（或缺省）、3×3 整数矩阵（行主序）、0..23 的朝向 id
    （`pieces.ROTATIONS24` 下标）。矩阵必须是真旋转：每行每列恰一个 ±1、其余 0、det=+1
    （含镜像的 det=−1 不是旋转，拒）。
    """
    if rotation is None or rotation == 'identity':
        return _IDENTITY
    if isinstance(rotation, bool):
        raise ValueError(f'bad rotation {rotation!r}')
    if isinstance(rotation, int):
        if 0 <= rotation < len(ROTATIONS24):
            return ROTATIONS24[rotation]
        raise ValueError(f'orientation id {rotation} outside 0..{len(ROTATIONS24) - 1}')
    if isinstance(rotation, (list, tuple)) and len(rotation) == 3:
        rows = []
        for row in rotation:
            if not (isinstance(row, (list, tuple)) and len(row) == 3
                    and all(isinstance(v, int) and not isinstance(v, bool) for v in row)):
                raise ValueError(f'rotation matrix row malformed: {row!r}')
            rows.append(tuple(row))
        mat = tuple(rows)
        if mat in _ROTATION_SET:
            return mat
        raise ValueError(f'rotation matrix is not a proper 24-rotation: {mat!r}')
    raise ValueError(f'bad rotation {rotation!r}')


def rotation_to_json(mat):
    """3×3 矩阵写回 JSON：恒等写 `'identity'`，其余写三行 list。"""
    mat = tuple(tuple(int(v) for v in row) for row in mat)
    return 'identity' if mat == _IDENTITY else [list(row) for row in mat]


def _move_dict(mv, ids):
    out = {
        'pieces': [ids[p] for p in mv.movers],
        'direction': mv.direction,
        'steps': 'escape' if mv.removed else mv.steps,
    }
    if mv.turn:
        # 转动步要把几何写全，否则倒放动画只知道「换了个朝向」不知道绕哪条线转了多少
        out['turn'] = [{'piece': ids[t[0]], 'r_from': t[1], 'r_to': t[2],
                        'axis': XYZ[t[3]], 'axis_index': t[3], 'sense': t[4],
                        'pivot2': list(t[5]), 'drel': list(t[6])}
                       for t in mv.turn]
    return out


def _tree_dict(node, ids):
    if node is None:
        return None
    return {
        'pieces': [ids[p] for p in node.ids],
        'moves': [_move_dict(mv, ids) for mv in node.path],
        'separated': [ids[p] for p in node.removed],
        'left': _tree_dict(node.left, ids),
        'right': _tree_dict(node.right, ids),
    }


def _general_summary(solver_pieces, ids, rules=None):
    """BurrTools 口径（一步带多件 + 分裂递归）的拆解结论，与单件口径并存记录。"""
    rules = Rules() if rules is None else rules
    meta = {'groups': rules.groups, 'merge': rules.merge, 'rotate': rules.rotate,
            'goal': rules.goal, 'group_fraction': rules.group_fraction}
    if rules.rotate:
        meta['turn_play'] = rules.turn_play
    try:
        sep = disassemble_pieces(solver_pieces, rules, max_depth=_GENERAL_MAX_DEPTH,
                                 max_states=_GENERAL_MAX_STATES)
    except (RuntimeError, OutOfRangeError):
        return {'rules': meta, 'complete': None, 'status': 'budget'}
    if sep is None:
        return {'rules': meta, 'complete': False, 'status': 'stuck'}
    steps = [_move_dict(mv, ids) for mv in sep.flat_path()]
    return {
        'rules': meta,
        'complete': True,
        'status': 'ok',
        'moves': len(steps),
        'total_moves': sep.sum_moves(),
        'moves_text': sep.moves_text(),
        'max_group': max([len(s['pieces']) for s in steps] or [0]),
        'steps': steps,
        'tree': _tree_dict(sep, ids),
    }


def _normalize_cells(cells):
    cells = [tuple(int(v) for v in c) for c in cells]
    mins = tuple(min(c[a] for c in cells) for a in range(3))
    body = sorted((c[0] - mins[0], c[1] - mins[1], c[2] - mins[2]) for c in cells)
    return body, mins


def _body_rotation_specs(body_rotations, piece_ids):
    """把 `body_rotations` 归一化成与 pieces 对齐的 3×3 矩阵列表。

    接受 None（全恒等）、以零件 id 为键的 dict（缺的算恒等）、或与 pieces 等长的序列；
    每个元素是 `rotation_matrix` 认的写法（`'identity'` / 3×3 矩阵 / 0..23 朝向 id）。
    """
    if body_rotations is None:
        return [_IDENTITY] * len(piece_ids)
    if isinstance(body_rotations, dict):
        specs = [body_rotations.get(pid, 'identity') for pid in piece_ids]
    else:
        specs = list(body_rotations)
        if len(specs) != len(piece_ids):
            raise ValueError(f'body_rotations has {len(specs)} entries for {len(piece_ids)} pieces')
    return [rotation_matrix(s) for s in specs]


def build_puzzle(pieces, *, id, name, provenance=None, body_rotations=None,
                 general_rules=None):
    """pieces: [(piece_id, assembled_cells), ...] 按希望保留的顺序传入；返回 puzzle dict。

    body_rotations（可选）：每件本体存成哪个朝向（缺省恒等 = 本体就在装配朝向上）。
    给了非恒等的 C，就把 `pieces[i].cells` 存成 C·body（再归一化），`assembled[i].rotation`
    写 C 的逆矩阵——全局格与求解结果逐字段不变，只是换了存法（v0.2）。
    general_rules（可选）：`solution.general` 用的 `disasm.Rules`，缺省 `Rules()`
    （rotate 关）。要记录带 90° 转动步的拆解序列时传 `Rules(rotate=True, turn_play=...)`。
    """
    all_cells = [tuple(int(v) for v in c) for _, cells in pieces for c in cells]
    gmin = tuple(min(c[a] for c in all_cells) for a in range(3))
    gmax = tuple(max(c[a] for c in all_cells) for a in range(3))
    dims = [gmax[a] - gmin[a] + 1 for a in range(3)]
    body_rots = _body_rotation_specs(body_rotations, [pid for pid, _ in pieces])

    piece_entries = []
    assembled_entries = []
    solver_pieces = []
    for (piece_id, cells), rot in zip(pieces, body_rots):
        shifted = [tuple(c[a] - gmin[a] for a in range(3)) for c in cells]
        body, offset = _normalize_cells(shifted)
        if rot == _IDENTITY:
            placement_rot = 'identity'
            translation = offset
        else:
            body, lo = _normalize_cells(rotate_cells(body, rot))
            inv = tuple(tuple(rot[b][a] for b in range(3)) for a in range(3))  # 正交矩阵的逆 = 转置
            translation = tuple(
                offset[a] + sum(inv[a][b] * lo[b] for b in range(3)) for a in range(3))
            placement_rot = rotation_to_json(inv)
        piece_entries.append({'id': piece_id, 'cells': [list(c) for c in body]})
        assembled_entries.append({
            'piece': piece_id,
            'rotation': placement_rot,
            'translation': list(translation),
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
            'general': _general_summary(solver_pieces, [pid for pid, _ in pieces],
                                        general_rules),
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
    """按 pieces 顺序还原拼装坐标：全局格 = rotation · 本体格 + translation。

    rotation 的写法见 `rotation_matrix`（v0.2：`'identity'` / 3×3 矩阵 / 0..23 朝向 id）。
    返回 list[list[(x,y,z)]]。
    """
    placements = {a['piece']: a for a in puzzle['assembled']}
    result = []
    for p in puzzle['pieces']:
        placement = placements[p['id']]
        try:
            mat = rotation_matrix(placement.get('rotation', 'identity'))
        except ValueError as exc:
            raise ValueError(f"piece {p['id']} rotation invalid: {exc}") from None
        tx, ty, tz = placement['translation']
        body = [tuple(int(v) for v in c) for c in p['cells']]
        result.append([
            (c[0] + tx, c[1] + ty, c[2] + tz)
            for c in rotate_cells(body, mat)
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
        body = []
        if not p.get('cells'):
            errors.append(f"piece {p.get('id')} has no cells")
        for c in p.get('cells', []):
            if not (isinstance(c, list) and len(c) == 3 and all(isinstance(v, int) for v in c)):
                errors.append(f"piece {p.get('id')} has malformed cell {c!r}")
                continue
            if any(c[a] < 0 for a in range(3)):
                errors.append(f"piece {p.get('id')} body cell {c} negative")
            body.append(tuple(c))
        a = placements.get(p.get('id'))
        if a is None:
            continue
        try:
            mat = rotation_matrix(a.get('rotation', 'identity'))
        except ValueError as exc:
            errors.append(f"piece {p.get('id')} rotation invalid: {exc}")
            continue
        t = a.get('translation')
        if not (isinstance(t, list) and len(t) == 3 and all(isinstance(v, int) for v in t)):
            errors.append(f"piece {p.get('id')} translation malformed")
            continue
        for c in rotate_cells(body, mat):
            cell = (c[0] + t[0], c[1] + t[1], c[2] + t[2])
            if any(cell[a] < 0 or cell[a] >= dims[a] for a in range(3)):
                errors.append(f"piece {p.get('id')} cell {cell} outside box {dims}")
            if cell in occ:
                errors.append(f'overlap at {cell}')
            occ.add(cell)

    if len(occ) != puzzle.get('labels', {}).get('n_cells', len(occ)):
        errors.append('labels.n_cells does not match reconstructed cell count')
    return errors
