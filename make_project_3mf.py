#!/usr/bin/env python3
"""Build a Bambu Studio project 3mf for the 6-piece Luban lock.

Reuses the printer/process/filament settings from the user's successful slice
(V2_yellow.gcode.3mf -> Metadata/project_settings.config): Bambu Lab H2D 0.4
nozzle, 0.16mm Standard @BBL H2D, Generic PETG, textured PEI 70C.

Layout follows Bambu Studio's own convention (verified against the template):
all meshes live in 3D/Objects/object_1.model with unique ids (1,3,5,...),
project objects in 3D/3dmodel.model use even ids (2,4,6,...) referencing them.
"""
import os
import uuid
import zipfile

from analyze_stl import load_stl

ROOT = os.path.dirname(os.path.abspath(__file__))
TEMPLATE_CFG = os.path.join(ROOT, 'slicer_ref', 'V2_yellow', 'Metadata', 'project_settings.config')
STL_DIR = os.path.join(ROOT, 'stl')
OUT_DIR = os.path.join(ROOT, 'slicer_out')
OUT_3MF = os.path.join(OUT_DIR, 'luban_lock_project.3mf')

PIECES = [
    'luban_lock_step1_256.stl',
    'luban_lock_step2_928.stl',
    'luban_lock_step3_824.stl',
    'luban_lock_step4_975.stl',
    'luban_lock_step5_1024.stl',
    'luban_lock_step6_key1.stl',
]
# 350 x 320 mm plate, 2 rows x 3 cols, pieces are 59.7(x) x 19.7(y) mm
POSITIONS = [(105.0, 138.0), (175.0, 138.0), (245.0, 138.0),
             (105.0, 182.0), (175.0, 182.0), (245.0, 182.0)]
EXTRUDER = 2       # same extruder assignment as the template's 03_rotor (H2D master extruder)
MESH_IDS = [2 * i + 1 for i in range(6)]      # 1,3,5,7,9,11 inside object_1.model
OBJ_IDS = [2 * i + 2 for i in range(6)]       # 2,4,6,8,10,12 project objects


def new_uuid():
    return str(uuid.uuid4())


def mesh_resource_xml(mid, tris):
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
    lines = [f'  <object id="{mid}" p:UUID="{new_uuid()}" type="model">',
             '   <mesh>', '    <vertices>']
    for x, y, z in pts:
        lines.append(f'     <vertex x="{x:.6f}" y="{y:.6f}" z="{z:.6f}"/>')
    lines += ['    </vertices>', '    <triangles>']
    for a, b, c in idx:
        lines.append(f'     <triangle v1="{a}" v2="{b}" v3="{c}"/>')
    lines += ['    </triangles>', '   </mesh>', '  </object>']
    return '\n'.join(lines)


def main():
    os.makedirs(OUT_DIR, exist_ok=True)
    tris_all = [(fn, load_stl(os.path.join(STL_DIR, fn))) for fn in PIECES]
    print('loaded pieces:', [(fn, len(t)) for fn, t in tris_all])

    # ---- 3D/Objects/object_1.model (all 6 meshes, unique ids) ----
    obj_model = (
        '<?xml version="1.0" encoding="UTF-8"?>\n'
        '<model unit="millimeter" xml:lang="en-US" xmlns="http://schemas.microsoft.com/3dmanufacturing/core/2015/02" '
        'xmlns:BambuStudio="http://schemas.bambulab.com/package/2021" '
        'xmlns:p="http://schemas.microsoft.com/3dmanufacturing/production/2015/06" requiredextensions="p">\n'
        ' <metadata name="BambuStudio:3mfVersion">1</metadata>\n'
        ' <resources>\n'
        + '\n'.join(mesh_resource_xml(mid, tris) for mid, (fn, tris) in zip(MESH_IDS, tris_all))
        + '\n </resources>\n <build/>\n</model>\n')

    # ---- 3D/3dmodel.model ----
    res_objs, build_items = [], []
    for i, (fn, tris) in enumerate(tris_all):
        oid, mid = OBJ_IDS[i], MESH_IDS[i]
        tx, ty = POSITIONS[i]
        res_objs.append(
            f'  <object id="{oid}" p:UUID="{new_uuid()}" type="model">\n'
            f'   <components>\n'
            f'    <component p:path="/3D/Objects/object_1.model" objectid="{mid}" p:UUID="{new_uuid()}" '
            f'transform="1 0 0 0 1 0 0 0 1 0 0 0"/>\n'
            f'   </components>\n'
            f'  </object>')
        build_items.append(
            f'  <item objectid="{oid}" p:UUID="{new_uuid()}" '
            f'transform="1 0 0 0 1 0 0 0 1 {tx} {ty} 0" printable="1"/>')

    model_xml = (
        '<?xml version="1.0" encoding="UTF-8"?>\n'
        '<model unit="millimeter" xml:lang="en-US" xmlns="http://schemas.microsoft.com/3dmanufacturing/core/2015/02" '
        'xmlns:BambuStudio="http://schemas.bambulab.com/package/2021" '
        'xmlns:p="http://schemas.microsoft.com/3dmanufacturing/production/2015/06" requiredextensions="p">\n'
        ' <metadata name="Application">BambuStudio-02.09.02.65</metadata>\n'
        ' <metadata name="BambuStudio:3mfVersion">1</metadata>\n'
        ' <metadata name="CreationDate">2026-12-16</metadata>\n'
        ' <metadata name="ModificationDate">2026-12-16</metadata>\n'
        ' <resources>\n' + '\n'.join(res_objs) + '\n </resources>\n'
        ' <build p:UUID="' + new_uuid() + '">\n' + '\n'.join(build_items) + '\n </build>\n'
        '</model>\n')
    model_rels = (
        '<?xml version="1.0" encoding="UTF-8"?>\n'
        '<Relationships xmlns="http://schemas.openxmlformats.org/package/2006/relationships">\n'
        ' <Relationship Target="/3D/Objects/object_1.model" Id="rel-1" '
        'Type="http://schemas.microsoft.com/3dmanufacturing/2013/01/3dmodel"/>\n'
        '</Relationships>\n')

    # ---- Metadata/model_settings.config ----
    objs, instances = [], []
    for i, (fn, tris) in enumerate(tris_all):
        oid = OBJ_IDS[i]
        name = os.path.splitext(fn)[0]
        fc = len(tris)
        objs.append(
            f'  <object id="{oid}">\n'
            f'    <metadata key="name" value="{name}"/>\n'
            f'    <metadata key="extruder" value="{EXTRUDER}"/>\n'
            f'    <metadata face_count="{fc}"/>\n'
            f'    <part id="1" subtype="normal_part" uuid="{new_uuid()}">\n'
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
            f'      <metadata key="identify_id" value="{8+i}"/>\n'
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
        ' <Default Extension="rels" ContentType="application/vnd.openxmlformats-package.relationships+xml"/>\n'
        ' <Default Extension="model" ContentType="application/vnd.ms-package.3dmanufacturing-3dmodel+xml"/>\n'
        ' <Default Extension="png" ContentType="image/png"/>\n'
        ' <Default Extension="gcode" ContentType="text/x.gcode"/>\n'
        '</Types>\n')
    top_rels = (
        '<?xml version="1.0" encoding="UTF-8"?>\n'
        '<Relationships xmlns="http://schemas.openxmlformats.org/package/2006/relationships">\n'
        ' <Relationship Target="/3D/3dmodel.model" Id="rel-1" '
        'Type="http://schemas.microsoft.com/3dmanufacturing/2013/01/3dmodel"/>\n'
        '</Relationships>\n')

    with open(TEMPLATE_CFG, 'rb') as f:
        cfg_bytes = f.read()

    with zipfile.ZipFile(OUT_3MF, 'w', zipfile.ZIP_DEFLATED) as z:
        z.writestr('[Content_Types].xml', content_types)
        z.writestr('_rels/.rels', top_rels)
        z.writestr('3D/3dmodel.model', model_xml)
        z.writestr('3D/_rels/3dmodel.model.rels', model_rels)
        z.writestr('3D/Objects/object_1.model', obj_model)
        z.writestr('Metadata/model_settings.config', model_settings)
        z.writestr('Metadata/project_settings.config', cfg_bytes)
        z.writestr('Metadata/filament_sequence.json',
                   '{"plate_1":{"nozzle_sequence":[1],"optimal_assignment":[0],"sequence":[1]}}')
    print('wrote', OUT_3MF, os.path.getsize(OUT_3MF), 'bytes')


if __name__ == '__main__':
    main()
