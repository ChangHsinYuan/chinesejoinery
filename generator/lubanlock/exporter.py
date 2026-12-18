"""导出：puzzle dict → STL / Bambu Studio 3mf / 拼装动画 GIF。

- STL：每件 0.15 mm 侵蚀后的打印姿态网格（长轴沿 X、稳定姿态、z_min=0、XY 居中），
  另写 report.json（尺寸/三角数/体积/床面接触/桥接面积）；
- 3mf：Bambu Studio 工程文件（结构对齐根目录 make_project_3mf.py：object_1.model
  存网格、3dmodel.model 组装/摆盘、model_settings.config 零件名与分组、
  project_settings.config 复用切片模板）；
- GIF：按求解器给出的直接脱出序列倒序拼装（多件组步的锁退回拆解计划
  plan_moves 倒放），每件从脱出方向那一侧沿反方向滑入；需要 numpy + Pillow
  （可选依赖，缺失时报清晰错误）。
"""
import json
import os
import uuid
import zipfile

from .printability import (
    eroded_grid,
    grid_to_tris,
    mesh_stats,
    piece_report,
    write_binary_stl,
)
from .puzzle import assembled_cells

DEFAULT_TEMPLATE = os.path.join(
    os.path.dirname(os.path.dirname(os.path.dirname(os.path.abspath(__file__)))),
    'slicer_ref', 'V2_yellow', 'Metadata', 'project_settings.config')

# 16 种零件配色（>16 件才循环）。后 4 色在 HSV 哑光区间（S≤0.50、V≤0.82）里
# 按「与已有集合 Lab 最小两两距离最大」贪心选出，前 12 色沿用旧表不变。
PIECE_PALETTE = [
    (217, 139, 74), (140, 90, 60), (91, 140, 90),
    (74, 123, 166), (192, 80, 77), (232, 193, 112),
    (146, 94, 158), (86, 156, 148), (176, 112, 132),
    (98, 166, 206), (164, 156, 62), (208, 112, 168),
    (105, 209, 105), (209, 162, 138), (174, 209, 138), (105, 105, 209),
]


def _safe_name(text):
    return text.replace('#', '-').replace('/', '-').replace('\\', '-')


def _new_uuid():
    return str(uuid.uuid4())


# --------------------------------------------------------------------- STL

def export_stl(puzzle, outdir, *, unit=10.0, clearance=0.15, prefix='step'):
    """把 puzzle 的每件写成打印姿态二进制 STL + report.json。返回 info dict。"""
    os.makedirs(outdir, exist_ok=True)
    pieces = assembled_cells(puzzle)
    ids = [p['id'] for p in puzzle['pieces']]
    entries = []
    files = []
    for i, (pid, cells) in enumerate(zip(ids, pieces)):
        rep = piece_report(cells, unit, clearance)
        fname = f'{prefix}{i + 1}_{_safe_name(pid)}.stl'
        write_binary_stl(os.path.join(outdir, fname), rep.pop('pose_tris'),
                         header=f'lubanlock {puzzle.get("id", "puzzle")} piece {pid}'.encode())
        rec = {'step': f'{prefix}{i + 1}', 'piece': pid, 'file': fname}
        rec.update(rep)
        entries.append(rec)
        files.append(os.path.join(outdir, fname))
    report = {'id': puzzle.get('id'), 'name': puzzle.get('name'),
              'unit_mm': unit, 'clearance_mm': clearance, 'pieces': entries}
    report_path = os.path.join(outdir, 'report.json')
    with open(report_path, 'w', encoding='utf-8') as f:
        json.dump(report, f, ensure_ascii=False, indent=2)
        f.write('\n')
    return {'dir': outdir, 'files': files, 'report_path': report_path, 'report': report}


def export_assembled_stl(puzzle, path, *, unit=10.0, clearance=0.15):
    """整锁装配态单文件 STL：所有零件按装配坐标拼在一起，整体 XY 居中、底面 z=0。

    每件仍各自 0.15 mm 侵蚀（相邻件之间留 2*clearance 缝），所以网格由多个互不相交的
    闭合壳组成；不转动、保持装配姿态（盒子轴对齐）。
    返回 info dict：{'path', 'n_pieces', 'tris', 'size_mm', 'volume_cm3', 'closed', 'oriented'}。
    """
    pieces = assembled_cells(puzzle)
    tris = []
    for cells in pieces:
        cuts, filled = eroded_grid(cells, unit, clearance)
        tris.extend(grid_to_tris(cuts, filled))
    xs = [p[0] for t in tris for p in t]
    ys = [p[1] for t in tris for p in t]
    zs = [p[2] for t in tris for p in t]
    x0, x1, y0, y1, z0, z1 = min(xs), max(xs), min(ys), max(ys), min(zs), max(zs)
    tx, ty, tz = -(x0 + x1) / 2.0, -(y0 + y1) / 2.0, -z0
    tris = [[(p[0] + tx, p[1] + ty, p[2] + tz) for p in t] for t in tris]
    st = mesh_stats(tris)
    os.makedirs(os.path.dirname(os.path.abspath(path)) or '.', exist_ok=True)
    write_binary_stl(
        path, tris,
        header=f'lubanlock assembled {puzzle.get("id", "puzzle")}'.encode())
    return {
        'path': path,
        'n_pieces': len(pieces),
        'tris': st['tris'],
        'size_mm': [round(x1 - x0, 2), round(y1 - y0, 2), round(z1 - z0, 2)],
        'volume_cm3': round(st['volume'] / 1000.0, 2),
        'closed': st['closed'],
        'oriented': st['oriented'],
    }


# --------------------------------------------------------------------- 3mf

def layout_positions(sizes, cols=3, origin=(105.0, 138.0), gap_x=10.3, gap_y=24.3):
    """把若干 (w, h) 尺寸的零件按行摆到打印板上，返回每件中心 (x, y)。

    origin 是第一件左上角的参考中心：第一件中心 = origin，同排后续件中心 =
    前件中心 + 前件宽/2 + gap_x + 本件宽/2。对 59.7×19.7 mm 的六根锁零件，
    默认参数给出 (105,138),(175,138),(245,138),(105,182),...，与根目录
    make_project_3mf.py 的 POSITIONS 一致。
    """
    if not sizes:
        return []
    positions = [None] * len(sizes)
    cur_y = origin[1]
    for row_start in range(0, len(sizes), cols):
        row = list(range(row_start, min(row_start + cols, len(sizes))))
        prev = None
        for i in row:
            w, h = sizes[i]
            if prev is None:
                cx = origin[0]
            else:
                pw = sizes[prev][0]
                cx = positions[prev][0] + pw / 2.0 + gap_x + w / 2.0
            positions[i] = (round(cx, 3), round(cur_y, 3))
            prev = i
        next_start = row_start + cols
        if next_start < len(sizes):
            row_h = max(sizes[i][1] for i in row)
            next_row = range(next_start, min(next_start + cols, len(sizes)))
            next_h = max(sizes[i][1] for i in next_row)
            cur_y = round(cur_y + row_h / 2.0 + gap_y + next_h / 2.0, 3)
    return positions


def _mesh_resource_xml(mid, tris):
    vid = {}
    pts = []
    idx = []
    for t in tris:
        tri = []
        for p in t:
            key = (round(p[0], 6), round(p[1], 6), round(p[2], 6))
            if key not in vid:
                vid[key] = len(pts)
                pts.append(key)
            tri.append(vid[key])
        idx.append(tri)
    lines = [f'  <object id="{mid}" p:UUID="{_new_uuid()}" type="model">',
             '   <mesh>', '    <vertices>']
    for x, y, z in pts:
        lines.append(f'     <vertex x="{x:.6f}" y="{y:.6f}" z="{z:.6f}"/>')
    lines += ['    </vertices>', '    <triangles>']
    for a, b, c in idx:
        lines.append(f'     <triangle v1="{a}" v2="{b}" v3="{c}"/>')
    lines += ['    </triangles>', '   </mesh>', '  </object>']
    return '\n'.join(lines)


def export_3mf(puzzle, path, *, unit=10.0, clearance=0.15, template_cfg=None,
               positions=None, cols=3, extruder=2, date='2026-12-17'):
    """写 Bambu Studio 工程 3mf。template_cfg=None 时找仓库里的切片模板。

    返回 info dict：{'path', 'n_pieces', 'positions', 'has_settings', 'faces'}。
    """
    pieces = assembled_cells(puzzle)
    ids = [p['id'] for p in puzzle['pieces']]
    base = os.path.splitext(_safe_name(str(puzzle.get('id', 'puzzle'))))[0]
    reps = [piece_report(cells, unit, clearance) for cells in pieces]
    tris_all = [r['pose_tris'] for r in reps]
    if positions is None:
        positions = layout_positions([tuple(r['size_mm'][:2]) for r in reps], cols=cols)

    n = len(tris_all)
    mesh_ids = [2 * i + 1 for i in range(n)]
    obj_ids = [2 * i + 2 for i in range(n)]

    names = [f'{base}_step{i + 1}_{_safe_name(pid)}' for i, pid in enumerate(ids)]

    header = (
        '<?xml version="1.0" encoding="UTF-8"?>\n'
        '<model unit="millimeter" xml:lang="en-US" '
        'xmlns="http://schemas.microsoft.com/3dmanufacturing/core/2015/02" '
        'xmlns:BambuStudio="http://schemas.bambulab.com/package/2021" '
        'xmlns:p="http://schemas.microsoft.com/3dmanufacturing/production/2015/06" '
        'requiredextensions="p">\n')
    obj_model = (
        header
        + ' <metadata name="BambuStudio:3mfVersion">1</metadata>\n'
        + ' <resources>\n'
        + '\n'.join(_mesh_resource_xml(mid, tris) for mid, tris in zip(mesh_ids, tris_all))
        + '\n </resources>\n <build/>\n</model>\n')

    res_objs, build_items = [], []
    for i in range(n):
        oid, mid = obj_ids[i], mesh_ids[i]
        tx, ty = positions[i]
        res_objs.append(
            f'  <object id="{oid}" p:UUID="{_new_uuid()}" type="model">\n'
            f'   <components>\n'
            f'    <component p:path="/3D/Objects/object_1.model" objectid="{mid}" '
            f'p:UUID="{_new_uuid()}" transform="1 0 0 0 1 0 0 0 1 0 0 0"/>\n'
            f'   </components>\n'
            f'  </object>')
        build_items.append(
            f'  <item objectid="{oid}" p:UUID="{_new_uuid()}" '
            f'transform="1 0 0 0 1 0 0 0 1 {tx} {ty} 0" printable="1"/>')
    model_xml = (
        header
        + ' <metadata name="Application">BambuStudio-02.09.02.65</metadata>\n'
        + ' <metadata name="BambuStudio:3mfVersion">1</metadata>\n'
        + f' <metadata name="CreationDate">{date}</metadata>\n'
        + f' <metadata name="ModificationDate">{date}</metadata>\n'
        + ' <resources>\n' + '\n'.join(res_objs) + '\n </resources>\n'
        + ' <build p:UUID="' + _new_uuid() + '">\n' + '\n'.join(build_items)
        + '\n </build>\n</model>\n')
    model_rels = (
        '<?xml version="1.0" encoding="UTF-8"?>\n'
        '<Relationships xmlns="http://schemas.openxmlformats.org/package/2006/relationships">\n'
        ' <Relationship Target="/3D/Objects/object_1.model" Id="rel-1" '
        'Type="http://schemas.microsoft.com/3dmanufacturing/2013/01/3dmodel"/>\n'
        '</Relationships>\n')

    objs, instances = [], []
    for i in range(n):
        oid = obj_ids[i]
        name = names[i]
        fc = len(tris_all[i])
        objs.append(
            f'  <object id="{oid}">\n'
            f'    <metadata key="name" value="{name}"/>\n'
            f'    <metadata key="extruder" value="{extruder}"/>\n'
            f'    <metadata face_count="{fc}"/>\n'
            f'    <part id="1" subtype="normal_part" uuid="{_new_uuid()}">\n'
            f'      <metadata key="name" value="{name}"/>\n'
            f'      <metadata key="matrix" value="1 0 0 0 0 1 0 0 0 0 1 0 0 0 0 1"/>\n'
            f'      <metadata key="source_file" value="{name}.stl"/>\n'
            f'      <metadata key="source_object_id" value="0"/>\n'
            f'      <metadata key="source_volume_id" value="0"/>\n'
            f'      <metadata key="source_offset_x" value="0"/>\n'
            f'      <metadata key="source_offset_y" value="0"/>\n'
            f'      <metadata key="source_offset_z" value="0"/>\n'
            f'      <mesh_stat face_count="{fc}" edges_fixed="0" degenerate_facets="0" '
            f'facets_removed="0" facets_reversed="0" backwards_edges="0"/>\n'
            f'    </part>\n'
            f'  </object>')
        instances.append(
            f'    <model_instance>\n'
            f'      <metadata key="object_id" value="{oid}"/>\n'
            f'      <metadata key="instance_id" value="0"/>\n'
            f'      <metadata key="identify_id" value="{8 + i}"/>\n'
            f'    </model_instance>')
    model_settings = (
        '<?xml version="1.0" encoding="UTF-8"?>\n<config>\n' + '\n'.join(objs) + '\n'
        '  <plate>\n'
        '    <metadata key="plater_id" value="1"/>\n'
        '    <metadata key="plater_name" value=""/>\n'
        '    <metadata key="locked" value="false"/>\n'
        '    <metadata key="filament_map_mode" value="Auto For Flush"/>\n'
        '    <metadata key="filament_maps" value="2"/>\n'
        '    <metadata key="filament_volume_maps" value="0"/>\n'
        + '\n'.join(instances) + '\n'
        '  </plate>\n'
        '  <assemble>\n  </assemble>\n'
        '</config>\n')
    content_types = (
        '<?xml version="1.0" encoding="UTF-8"?>\n'
        '<Types xmlns="http://schemas.openxmlformats.org/package/2006/content-types">\n'
        ' <Default Extension="rels" '
        'ContentType="application/vnd.openxmlformats-package.relationships+xml"/>\n'
        ' <Default Extension="model" '
        'ContentType="application/vnd.ms-package.3dmanufacturing-3dmodel+xml"/>\n'
        ' <Default Extension="png" ContentType="image/png"/>\n'
        ' <Default Extension="gcode" ContentType="text/x.gcode"/>\n'
        '</Types>\n')
    top_rels = (
        '<?xml version="1.0" encoding="UTF-8"?>\n'
        '<Relationships xmlns="http://schemas.openxmlformats.org/package/2006/relationships">\n'
        ' <Relationship Target="/3D/3dmodel.model" Id="rel-1" '
        'Type="http://schemas.microsoft.com/3dmanufacturing/2013/01/3dmodel"/>\n'
        '</Relationships>\n')

    settings_path = template_cfg if template_cfg is not None else DEFAULT_TEMPLATE
    cfg_bytes = None
    if settings_path and os.path.isfile(settings_path):
        with open(settings_path, 'rb') as f:
            cfg_bytes = f.read()

    os.makedirs(os.path.dirname(os.path.abspath(path)) or '.', exist_ok=True)
    with zipfile.ZipFile(path, 'w', zipfile.ZIP_DEFLATED) as z:
        z.writestr('[Content_Types].xml', content_types)
        z.writestr('_rels/.rels', top_rels)
        z.writestr('3D/3dmodel.model', model_xml)
        z.writestr('3D/_rels/3dmodel.model.rels', model_rels)
        z.writestr('3D/Objects/object_1.model', obj_model)
        z.writestr('Metadata/model_settings.config', model_settings)
        if cfg_bytes is not None:
            z.writestr('Metadata/project_settings.config', cfg_bytes)
        z.writestr('Metadata/filament_sequence.json',
                   '{"plate_1":{"nozzle_sequence":[1],"optimal_assignment":[0],"sequence":[1]}}')
    return {'path': path, 'n_pieces': n, 'positions': positions,
            'has_settings': cfg_bytes is not None,
            'faces': [len(t) for t in tris_all]}


# --------------------------------------------------------------------- gif

def _approach_animation_plan(puzzle):
    """由直接脱出序倒序得到单件拼装序：[(piece_index, approach_vec)]。

    脱出方向 d（零件向 d 滑出）→ 拼装时从 d 那一侧远处滑回，起点偏移 = d、
    滑入位移 = -d；路径与脱出路径互逆，不会穿过其它零件。
    """
    from .fastsolver import BitSolver
    from .solver import DIRECTIONS
    pieces = assembled_cells(puzzle)
    orders = BitSolver(pieces).count_escape_orders()
    if not orders.example:
        raise ValueError('no direct-escape order exists; cannot build assembly animation')
    plan = []
    for idx, dname in reversed(orders.example):
        d = DIRECTIONS[dname]
        plan.append((idx, (d[0], d[1], d[2])))
    return plan


def _assembly_steps(puzzle, *, travel=95.0, unit=10.0):
    """拼装动画步骤（拆解的逆过程），支持同向多件组步。

    优先用求解器的单件直接脱出序列；组步才能拆的锁（单件脱出序为 0）退回
    provenance.plan_moves，把拆解计划倒放：组步里的件一起滑入 / 滑回。
    返回 {'source': 'solver'|'plan', 'initial': [(idx, 偏移mm)],
          'steps': [{'group': [idx...], 'direction': 方向名, 'vec': 脱出方向,
                     'from': [每件起始偏移mm], 'to': [每件结束偏移mm],
                     'kind': 'place'|'slide', 'cells': 滑格数(仅 slide)}]}
    """
    from .fastsolver import BitSolver
    from .solver import DIRECTIONS
    pieces = assembled_cells(puzzle)
    ids = [p['id'] for p in puzzle['pieces']]
    n = len(ids)
    orders = BitSolver(pieces).count_escape_orders()
    if orders.example:
        steps = []
        for idx, dname in reversed(orders.example):
            d = DIRECTIONS[dname]
            steps.append({
                'group': [idx], 'direction': dname, 'vec': d,
                'from': [(travel * d[0], travel * d[1], travel * d[2])],
                'to': [(0.0, 0.0, 0.0)], 'kind': 'place',
            })
        return {'source': 'solver', 'initial': [], 'steps': steps}
    plan_moves = (puzzle.get('provenance') or {}).get('plan_moves') or []
    if not plan_moves:
        raise ValueError('no direct-escape order or plan_moves; cannot build assembly animation')
    idx_of = {pid: i for i, pid in enumerate(ids)}
    offsets = [(0, 0, 0)] * n
    escaped = set()
    events = []
    for mv in plan_moves:
        names = list(mv['pieces']) if 'pieces' in mv else [mv['piece']]
        group = [idx_of[pid] for pid in names]
        dname = mv['direction']
        d = DIRECTIONS[dname]
        spec = mv.get('steps')
        if spec == 'escape':
            events.append({'kind': 'escape', 'group': group, 'direction': dname,
                           'vec': d, 'offsets': [offsets[i] for i in group]})
            escaped.update(group)
        else:
            k = int(spec)
            for i in group:
                o = offsets[i]
                offsets[i] = (o[0] + d[0] * k, o[1] + d[1] * k, o[2] + d[2] * k)
            events.append({'kind': 'slide', 'group': group, 'direction': dname,
                           'vec': d, 'cells': k})
    cur = {i: (offsets[i][0] * unit, offsets[i][1] * unit, offsets[i][2] * unit)
           for i in range(n) if i not in escaped}
    initial = [(i, cur[i]) for i in sorted(cur)]
    steps = []
    for ev in reversed(events):
        d = ev['vec']
        if ev['kind'] == 'escape':
            frm, to = [], []
            for pos, i in enumerate(ev['group']):
                o = ev['offsets'][pos]
                base = (o[0] * unit, o[1] * unit, o[2] * unit)
                frm.append((base[0] + d[0] * travel, base[1] + d[1] * travel,
                            base[2] + d[2] * travel))
                to.append(base)
                cur[i] = base
            steps.append({'group': list(ev['group']), 'direction': ev['direction'],
                          'vec': d, 'from': frm, 'to': to, 'kind': 'place'})
        else:
            k = ev['cells']
            frm, to = [], []
            for i in ev['group']:
                start = cur[i]
                end = (start[0] - d[0] * k * unit, start[1] - d[1] * k * unit,
                       start[2] - d[2] * k * unit)
                frm.append(start)
                to.append(end)
                cur[i] = end
            steps.append({'group': list(ev['group']), 'direction': ev['direction'],
                          'vec': d, 'from': frm, 'to': to, 'kind': 'slide',
                          'cells': k})
    return {'source': 'plan', 'initial': initial, 'steps': steps}


def _step_names(step, ids, sep='、'):
    return sep.join(ids[i] for i in step['group'])



def export_gif(puzzle, path, *, unit=10.0, clearance=0.15, width=640, height=520,
               view=(1.0, -1.35, 0.80), travel=95.0, move_frames=9, hold_frames=5,
               frame_ms=80, title=None):
    """渲染拼装动画 GIF。需要 numpy 与 Pillow。返回 info dict。"""
    try:
        import numpy as np
        from PIL import Image, ImageDraw, ImageFont
    except ImportError as exc:  # pragma: no cover - optional dependency
        raise ImportError(
            'export_gif requires numpy and Pillow (pip install numpy pillow)') from exc

    pieces = assembled_cells(puzzle)
    ids = [p['id'] for p in puzzle['pieces']]
    n = len(pieces)
    tris = []
    for cells in pieces:
        cuts, filled = eroded_grid(cells, unit, clearance)
        tris.append(grid_to_tris(cuts, filled))
    anim = _assembly_steps(puzzle, travel=travel, unit=unit)
    steps = anim['steps']
    n_steps = len(steps)

    palette = PIECE_PALETTE
    colors = [palette[i % len(palette)] for i in range(n)]
    bg, ink, sub = (247, 245, 240), (45, 42, 38), (120, 112, 102)

    def _font(size, bold=False):
        for cand in (('C:/Windows/Fonts/msyhbd.ttc' if bold else 'C:/Windows/Fonts/msyh.ttc'),
                     '/usr/share/fonts/opentype/noto/NotoSansCJK-Bold.ttc' if bold
                     else '/usr/share/fonts/opentype/noto/NotoSansCJK-Regular.ttc'):
            if os.path.isfile(cand):
                try:
                    return ImageFont.truetype(cand, size), True
                except OSError:
                    pass
        return ImageFont.load_default(), False

    f_title, cjk = _font(22, True)
    f_cap, _ = _font(21, True)
    f_small, _ = _font(15)
    f_small2, _ = _font(18)

    def basis(v):
        v = np.array(v, float)
        v /= np.linalg.norm(v)
        up_hint = np.array((0.0, 0.0, 1.0))
        right = np.cross(up_hint, v)
        right /= np.linalg.norm(right)
        upc = np.cross(v, right)
        return v, right, upc

    v, right, upc = basis(view)
    all_pts = np.array([p for t in tris for tri in t for p in tri], float)
    sx, sy = all_pts @ right, all_pts @ upc
    m = 0.16 * max(sx.max() - sx.min(), sy.max() - sy.min())
    bounds = (sx.min() - m, sx.max() + m, sy.min() - m, sy.max() + m)

    head, foot = 52, 68
    rw, rh = width, height - head - foot
    light = np.array((0.35, -0.55, 0.78))
    light /= np.linalg.norm(light)

    def render(tris_list):
        ss = 2
        w2, h2 = rw * ss, rh * ss
        img = Image.new('RGB', (w2, h2), bg)
        draw = ImageDraw.Draw(img)
        minx, maxx, miny, maxy = bounds
        pad = 0.07
        scale = min(w2 * (1 - 2 * pad) / (maxx - minx), h2 * (1 - 2 * pad) / (maxy - miny))
        cx = w2 / 2 - scale * (minx + maxx) / 2
        cy = h2 / 2 + scale * (miny + maxy) / 2
        items = []
        for ts, rgb in tris_list:
            for a, b, c in ts:
                a, b, c = np.array(a, float), np.array(b, float), np.array(c, float)
                nrm = np.cross(b - a, c - a)
                ln = np.linalg.norm(nrm)
                if ln < 1e-12:
                    continue
                nrm /= ln
                if float(nrm @ v) <= 1e-6:
                    continue
                inten = 0.45 + 0.55 * max(0.0, float(nrm @ light))
                col = tuple(int(min(255, ch * inten)) for ch in rgb)
                depth = float(((a + b + c) / 3) @ v)
                poly = [(cx + scale * float(p @ right), cy - scale * float(p @ upc))
                        for p in (a, b, c)]
                items.append((depth, poly, col))
        items.sort(key=lambda it: it[0])
        for _, poly, col in items:
            draw.polygon(poly, fill=col)
        return img.resize((rw, rh), Image.LANCZOS)

    def shifted(ts, off):
        return [[(p[0] + off[0], p[1] + off[1], p[2] + off[2]) for p in t] for t in ts]

    def compose(placed, caption, counter, hint=''):
        img = Image.new('RGB', (width, height), bg)
        img.paste(render(placed), (0, head))
        d = ImageDraw.Draw(img)
        d.text((22, 12), title or ('\u62fc\u88c5\u52a8\u753b' if cjk else 'Assembly animation'),
               font=f_title, fill=ink)
        tw = d.textlength(counter, font=f_small2)
        d.text((width - 22 - tw, 15), counter, font=f_small2, fill=sub)
        d.text((22, head + rh + 8), caption, font=f_cap, fill=ink)
        if hint:
            tw = d.textlength(hint, font=f_small)
            d.text((width - 22 - tw, head + rh + 14), hint, font=f_small, fill=sub)
        return img

    frames = []
    placed_ids = []
    cur_off = {}
    for idx, off in anim['initial']:
        placed_ids.append(idx)
        cur_off[idx] = off
    for step_no, step in enumerate(steps, start=1):
        group = step['group']
        if step['kind'] == 'place':
            placed_ids.extend(group)
        if cjk:
            names = '、'.join(ids[i] for i in group)
        else:
            names = ', '.join(ids[i] for i in group)
        if step['kind'] == 'slide':
            cells = step['cells']
            caption = (f'第{step_no}步 · {names} 一起滑回 {cells} 格' if cjk
                       else f'Step {step_no}: slide {names} back {cells} cells')
        elif len(group) == 1:
            caption = (f'第{step_no}步 · 放入 {names}' if cjk
                       else f'Step {step_no}: place {names}')
        else:
            caption = (f'第{step_no}步 · 同时放入 {names}（{len(group)} 件）' if cjk
                       else f'Step {step_no}: place {names} together')
        placed_n = len(placed_ids)
        hint = (f'已就位：{placed_n} / {n}' if cjk else f'placed {placed_n} / {n}')
        counter = f'{placed_n} / {n}'
        for k in range(move_frames):
            t = k / move_frames
            e = t * t * (3 - 2 * t)
            for pos, idx in enumerate(group):
                fr, to = step['from'][pos], step['to'][pos]
                cur_off[idx] = tuple(fr[a] + (to[a] - fr[a]) * e for a in range(3))
            tl = [(shifted(tris[j], cur_off[j]), colors[j]) for j in placed_ids]
            frames.append(compose(tl, caption, counter))
        for pos, idx in enumerate(group):
            cur_off[idx] = step['to'][pos]
        tl = [(shifted(tris[j], cur_off[j]), colors[j]) for j in placed_ids]
        for _ in range(hold_frames if step_no < n_steps else hold_frames + 5):
            frames.append(compose(tl, caption, counter, hint))
    if cjk:
        frames += [compose(tl, '\u62fc\u88c5\u5b8c\u6210\uff01', f'{n} / {n}')] * 10
    else:
        frames += [compose(tl, 'Assembly complete!', f'{n} / {n}')] * 10

    pal = [f.convert('P', palette=Image.ADAPTIVE, colors=256, dither=Image.NONE) for f in frames]
    os.makedirs(os.path.dirname(os.path.abspath(path)) or '.', exist_ok=True)
    pal[0].save(path, save_all=True, append_images=pal[1:], duration=frame_ms, loop=0,
                optimize=True)
    with Image.open(path) as saved:
        gif_frames = saved.n_frames
    order = [ids[idx] for idx, _ in anim['initial']]
    for step in steps:
        if step['kind'] == 'place':
            order.extend(ids[idx] for idx in step['group'])
    return {'path': path, 'n_frames': gif_frames, 'rendered_frames': len(frames),
            'order': order, 'source': anim['source'],
            'size_bytes': os.path.getsize(path)}
