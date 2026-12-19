"""M2：可打印性、约束生成、导出（STL / 3mf / GIF）与 CLI。"""
import contextlib
import io
import json
import sys
import tempfile
import unittest
import xml.etree.ElementTree as ET
import zipfile
from pathlib import Path

ROOT = Path(__file__).resolve().parents[2]
sys.path.insert(0, str(ROOT / 'generator'))

from lubanlock import (
    DIRECTIONS,
    BitSolver,
    assembled_cells,
    count_assemblies,
    evaluate_pieces,
    export_3mf,
    export_assembled_stl,
    export_gif,
    export_stl,
    generate_puzzle,
    grid_to_tris,
    eroded_grid,
    is_connected,
    layout_positions,
    load_puzzle,
    mesh_stats,
    piece_report,
    printability_ok,
    read_binary_stl,
    validate_puzzle,
    write_binary_stl,
)
from lubanlock.cli import main as cli_main
from lubanlock.exporter import _approach_animation_plan

REF_ORDER = ['256', '928', '824', '975', '1024', 'key']
GOLDEN_PATH = ROOT / 'generator' / 'examples' / 'six_piece_lock.json'

# 3x3x2 盒子里连通的二件死锁（均 9 格，7 个方向全被堵，无任何滑动）
DEADLOCK_CONNECTED = [
    [(0, 1, 0), (0, 2, 0), (1, 0, 1), (1, 1, 0), (1, 1, 1), (1, 2, 0),
     (2, 1, 0), (2, 1, 1), (2, 2, 0)],
    [(0, 0, 0), (0, 0, 1), (0, 1, 1), (0, 2, 1), (1, 0, 0), (1, 2, 1),
     (2, 0, 0), (2, 0, 1), (2, 2, 1)],
]
# 5 格件：任何姿态都有 1 格悬空（桥接 0.97 cm²），用于测 bridges 拒绝
BRIDGE_PIECE = [(0, 0, 0), (0, 0, 1), (0, 1, 0), (1, 0, 1), (1, 1, 0)]


def _try_import_render_deps():
    try:
        import numpy  # noqa: F401
        import PIL  # noqa: F401
        return True
    except ImportError:
        return False


HAS_RENDER_DEPS = _try_import_render_deps()


def _quiet(fn, *args, **kwargs):
    buf = io.StringIO()
    with contextlib.redirect_stdout(buf):
        rc = fn(*args, **kwargs)
    return rc, buf.getvalue()


class TestPrintability(unittest.TestCase):
    def test_single_voxel_mesh(self):
        cells = [(0, 0, 0)]
        cuts, filled = eroded_grid(cells, 10.0, 0.15)
        tris = grid_to_tris(cuts, filled)
        st = mesh_stats(tris)
        self.assertTrue(st['closed'])
        self.assertTrue(st['oriented'])
        self.assertAlmostEqual(st['volume'], 9.7 ** 3, places=6)
        rep = piece_report(cells, 10.0, 0.15)
        self.assertEqual(rep['voxels'], 1)
        self.assertEqual(rep['size_mm'], [9.7, 9.7, 9.7])
        self.assertEqual(rep['tris'], len(tris))
        self.assertAlmostEqual(rep['volume_cm3'], 0.91, places=6)
        self.assertTrue(printability_ok(rep))
        self.assertIn('pose_tris', rep)

    def test_matches_root_report(self):
        root_report = ROOT / 'stl' / 'report.json'
        ref_path = ROOT / 'reference_voxels.json'
        if not root_report.is_file() or not ref_path.is_file():
            self.skipTest('root reference report not present')
        report = json.loads(root_report.read_text(encoding='utf-8'))
        ref = json.loads(ref_path.read_text(encoding='utf-8'))
        self.assertEqual([r['piece'] for r in report['pieces']], REF_ORDER)
        for entry in report['pieces']:
            rep = piece_report(ref[entry['piece']], 10.0, 0.15)
            for key in ('voxels', 'size_mm', 'tris', 'closed', 'oriented',
                        'volume_cm3', 'long_axis', 'bridge_cm2'):
                self.assertEqual(rep[key], entry[key], f'{entry["piece"]}.{key}')
            # 根报告 bed 保留 2 位，新版四舍五入到 3 位，差 < 0.01
            self.assertAlmostEqual(rep['bed_contact_cm2'], entry['bed_contact_cm2'], delta=0.01)
            # roll_deg：根脚本那版 print_pose 精确比浮点，824 的 0° 与 90° 床面 9.731 cm²、
            # 桥接 0 物理等分（只差求和噪声），根脚本挑到 90；新版并列取最小 k 得 0。
            # 975 的并列是 180° 与 270°，最小 k 落在 180°，与根报告一致。
            if entry['piece'] == '824':
                self.assertEqual((entry['roll_deg'], rep['roll_deg']), (90, 0))
            else:
                self.assertEqual(rep['roll_deg'], entry['roll_deg'], f'{entry["piece"]}.roll_deg')

    def test_bridge_rejected(self):
        self.assertTrue(is_connected(BRIDGE_PIECE))
        rep = piece_report(BRIDGE_PIECE, 10.0, 0.15)
        self.assertTrue(rep['closed'] and rep['oriented'])
        self.assertGreater(rep['bridge_cm2'], 0.5)
        self.assertFalse(printability_ok(rep, max_bridge_cm2=0.0))
        self.assertTrue(printability_ok(rep, max_bridge_cm2=1.0))
        self.assertFalse(printability_ok(rep, max_bridge_cm2=1.0, min_bed_cm2=100.0))

    def test_stl_roundtrip(self):
        tris = grid_to_tris(*eroded_grid([(0, 0, 0)], 10.0, 0.15))
        with tempfile.TemporaryDirectory() as tmp:
            path = Path(tmp) / 'one.stl'
            write_binary_stl(path, tris, header=b'lubanlock test')
            back = read_binary_stl(path)
            self.assertEqual(len(back), len(tris))
            for t1, t2 in zip(tris, back):
                for p1, p2 in zip(t1, t2):
                    for a, b in zip(p1, p2):
                        self.assertAlmostEqual(a, b, places=5)
            bad = Path(tmp) / 'bad.stl'
            bad.write_bytes(path.read_bytes()[:-7])
            with self.assertRaises(ValueError):
                read_binary_stl(bad)


class TestGenerator(unittest.TestCase):
    @classmethod
    def setUpClass(cls):
        cls.puzzle, cls.info = generate_puzzle(seed=0)

    def test_seed0_puzzle(self):
        p = self.puzzle
        self.assertEqual(validate_puzzle(p), [])
        ids = [x['id'] for x in p['pieces']]
        self.assertEqual(ids, ['1', '103', '188', '1024', '1024#2', '1024#3'])
        self.assertEqual(p['box']['dims'], [6, 6, 6])
        pieces = assembled_cells(p)
        self.assertEqual(len(pieces), 6)
        self.assertEqual(sum(len(c) for c in pieces), 104)
        for cells in pieces:
            self.assertTrue(is_connected(cells))
            span = sorted(max(c[a] for c in cells) - min(c[a] for c in cells) + 1
                          for a in range(3))
            self.assertEqual(span, [2, 2, 6])
        prov = p['provenance']
        self.assertEqual(prov['kind'], 'generated')
        self.assertEqual(prov['seed'], 0)
        self.assertEqual(prov['generator'], 'lubanlock')
        self.assertEqual(prov['family'], 'burr6')
        self.assertEqual(prov['skeleton'], 'burr6')
        self.assertEqual(prov['mode'], 'keyed')
        self.assertEqual(prov['min_level'], 1)
        self.assertTrue(all(mv['piece'] in ids for mv in prov['plan_moves']))

    def test_seed0_solution(self):
        p = self.puzzle
        sol = p['solution']
        self.assertEqual(sol['level'], 1)
        self.assertEqual(sol['n_optimal'], 2)
        self.assertEqual(len(sol['optimal_moves']), 1)
        self.assertIsNone(sol['optimal_moves'][0]['steps'])
        self.assertIn(sol['optimal_moves'][0]['direction'], DIRECTIONS)
        dof = p['labels']['dof_assembled']
        movable = [pid for pid, m in dof.items() if m]
        self.assertEqual(len(movable), 1)
        moves = dof[movable[0]]
        self.assertEqual(len({d[1] for d in moves}), 1)
        self.assertTrue(all(lim is None for lim in moves.values()))
        eo = sol['escape_orders']
        self.assertGreater(eo['count'], 0)
        self.assertGreaterEqual(eo['count'], eo['piece_order_count'])
        self.assertEqual(eo['example'][0]['piece'], movable[0])
        pieces = assembled_cells(p)
        region = sorted({c for cells in pieces for c in cells})
        self.assertEqual(count_assemblies(pieces, region), 1)

    def test_seed0_printable(self):
        reps = self.info['reports']
        self.assertEqual(len(reps), 6)
        self.assertEqual(self.info['piece_ids'], [p['id'] for p in self.puzzle['pieces']])
        self.assertEqual([r['voxels'] for r in reps],
                         [len(p['cells']) for p in self.puzzle['pieces']])
        for rep in reps:
            self.assertTrue(rep['closed'] and rep['oriented'])
            self.assertEqual(rep['bridge_cm2'], 0.0)
            self.assertGreater(rep['bed_contact_cm2'], 5.0)
            self.assertTrue(printability_ok(rep))
        prov_print = self.puzzle['provenance']['printability']
        self.assertEqual(set(prov_print), {x['id'] for x in self.puzzle['pieces']})
        for piece in self.puzzle['pieces']:
            self.assertEqual(prov_print[piece['id']]['voxels'], len(piece['cells']))
        # 实心棒 '1' 侵蚀后恰好是 19.7×19.7×59.7 mm = 23.17 cm³
        self.assertEqual(prov_print['1']['volume_cm3'], 23.17)
        # 三件 1024 同形：体积/三角数一致，且 14 格件小于 14 cm³
        for pid in ('1024#2', '1024#3'):
            self.assertEqual(prov_print[pid]['volume_cm3'], prov_print['1024']['volume_cm3'])
            self.assertEqual(prov_print[pid]['tris'], prov_print['1024']['tris'])
        self.assertLess(prov_print['1024']['volume_cm3'], 14.0)
        self.assertEqual(self.puzzle['provenance']['print']['clearance_mm'], 0.15)

    def test_deterministic(self):
        again, _ = generate_puzzle(seed=0)
        self.assertEqual(json.dumps(again, sort_keys=True),
                         json.dumps(self.puzzle, sort_keys=True))

    def test_seed1_differs(self):
        p1, info1 = generate_puzzle(seed=1)
        self.assertEqual(validate_puzzle(p1), [])
        self.assertNotEqual(json.dumps(p1, sort_keys=True),
                            json.dumps(self.puzzle, sort_keys=True))
        self.assertEqual(p1['solution']['level'], 1)
        self.assertTrue(all(printability_ok(r) for r in info1['reports']))

    def test_failure_when_constraints_unsatisfiable(self):
        with self.assertRaises(RuntimeError):
            generate_puzzle(seed=0, min_level=2, max_attempts=3)

    def test_evaluate_pieces(self):
        ref = json.loads((ROOT / 'reference_voxels.json').read_text(encoding='utf-8'))
        pieces = [sorted(tuple(c) for c in ref[k]) for k in REF_ORDER]
        ok, m = evaluate_pieces(pieces, mode='keyed', min_level=1, require_unique=True)
        self.assertTrue(ok, m)
        self.assertEqual(m['level'], 1)
        self.assertEqual(m['n_optimal'], 2)
        self.assertEqual(m['escape_orders'], 192)
        self.assertEqual(m['escape_piece_orders'], 8)
        self.assertEqual(m['n_assemblies'], 1)

        ok, m = evaluate_pieces(pieces, mode='any', min_level=2, require_unique=False)
        self.assertFalse(ok)
        self.assertEqual(m['reject'], 'level_too_low')

        ok, m = evaluate_pieces(pieces, mode='proper', min_level=2, require_unique=False)
        self.assertFalse(ok)
        self.assertEqual(m['reject'], 'not_proper')

        for mode, expected in (('keyed', 'not_keyed'), ('proper', 'unsolvable'),
                               ('any', 'unsolvable')):
            ok, m = evaluate_pieces(DEADLOCK_CONNECTED, mode=mode,
                                    min_level=2 if mode == 'proper' else 1,
                                    require_unique=False)
            self.assertFalse(ok, mode)
            self.assertEqual(m['reject'], expected, mode)
            self.assertEqual(m['n_movable'], 0)

        corner = [(0, 0, 0), (1, 0, 0), (0, 1, 0), (0, 0, 1)]
        other = [(1, 1, 1), (0, 1, 1), (1, 0, 1), (1, 1, 0)]
        ok, m = evaluate_pieces([corner, other], mode='keyed')
        self.assertFalse(ok)
        self.assertEqual(m['reject'], 'multi_axis')

        ok, m = evaluate_pieces([[(0, 0, 0), (2, 0, 0)], [(0, 1, 0)]], mode='keyed')
        self.assertEqual(m['reject'], 'disconnected')
        ok, m = evaluate_pieces([[(0, 0, 0)], [(0, 0, 0)]], mode='keyed')
        self.assertEqual(m['reject'], 'overlap')


class TestExporter(unittest.TestCase):
    @classmethod
    def setUpClass(cls):
        cls.puzzle = load_puzzle(GOLDEN_PATH)

    def test_layout_positions(self):
        positions = layout_positions([(59.7, 19.7)] * 6, cols=3)
        self.assertEqual(positions, [(105.0, 138.0), (175.0, 138.0), (245.0, 138.0),
                                     (105.0, 182.0), (175.0, 182.0), (245.0, 182.0)])
        sizes = [(69.7, 19.7), (59.7, 19.7), (49.7, 19.7), (39.7, 19.7)]
        pos = layout_positions(sizes, cols=3, gap_x=10.3)
        for i in (1, 2):
            left = pos[i][0] - sizes[i][0] / 2.0
            right = pos[i - 1][0] + sizes[i - 1][0] / 2.0
            self.assertAlmostEqual(left - right, 10.3, places=3)
        self.assertEqual(pos[3][0], pos[0][0])
        self.assertAlmostEqual(pos[3][1] - pos[0][1], 19.7 + 24.3, places=3)

    def test_export_stl(self):
        with tempfile.TemporaryDirectory() as tmp:
            res = export_stl(self.puzzle, tmp)
            self.assertEqual(len(res['files']), 6)
            self.assertTrue(Path(res['report_path']).is_file())
            report = json.loads(Path(res['report_path']).read_text(encoding='utf-8'))
            self.assertEqual(report['id'], self.puzzle['id'])
            self.assertEqual(report['clearance_mm'], 0.15)
            self.assertEqual([r['piece'] for r in report['pieces']], REF_ORDER)
            for rec in report['pieces']:
                self.assertNotIn('pose_tris', rec)
                path = Path(tmp) / rec['file']
                tris = read_binary_stl(path)
                st = mesh_stats(tris)
                self.assertTrue(st['closed'] and st['oriented'])
                self.assertEqual(len(tris), rec['tris'])
                self.assertAlmostEqual(st['volume'] / 1000.0, rec['volume_cm3'], delta=0.01)
                self.assertIn(self.puzzle['id'].encode(), path.read_bytes()[:80])

    def test_export_assembled_stl(self):
        with tempfile.TemporaryDirectory() as tmp:
            path = Path(tmp) / 'assembled.stl'
            info = export_assembled_stl(self.puzzle, path)
            self.assertEqual(info['n_pieces'], 6)
            self.assertTrue(info['closed'] and info['oriented'])
            self.assertEqual(info['size_mm'], [59.7, 59.7, 59.7])
            tris = read_binary_stl(path)
            self.assertEqual(len(tris), info['tris'])
            st = mesh_stats(tris)
            self.assertTrue(st['closed'] and st['oriented'])
            self.assertAlmostEqual(st['volume'] / 1000.0, info['volume_cm3'], delta=0.01)
            pieces = assembled_cells(self.puzzle)
            self.assertEqual(info['tris'],
                             sum(len(grid_to_tris(*eroded_grid(c))) for c in pieces))
            xs = [p[0] for t in tris for p in t]
            ys = [p[1] for t in tris for p in t]
            zs = [p[2] for t in tris for p in t]
            self.assertAlmostEqual(min(zs), 0.0, places=4)
            self.assertAlmostEqual((min(xs) + max(xs)) / 2.0, 0.0, places=4)
            self.assertAlmostEqual((min(ys) + max(ys)) / 2.0, 0.0, places=4)
            self.assertIn(self.puzzle['id'].encode(), path.read_bytes()[:80])

    def test_export_3mf(self):
        with tempfile.TemporaryDirectory() as tmp:
            tmp = Path(tmp)
            fake_cfg = tmp / 'settings.config'
            fake_cfg.write_text('{"fake": true}', encoding='utf-8')
            path = tmp / 'lock.3mf'
            info = export_3mf(self.puzzle, path, template_cfg=str(fake_cfg))
            self.assertTrue(info['has_settings'])
            self.assertEqual(info['n_pieces'], 6)
            self.assertEqual(info['positions'][0], (105.0, 138.0))
            base = self.puzzle['id']
            with zipfile.ZipFile(path) as z:
                names = set(z.namelist())
                self.assertEqual(names, {
                    '[Content_Types].xml', '_rels/.rels', '3D/3dmodel.model',
                    '3D/_rels/3dmodel.model.rels', '3D/Objects/object_1.model',
                    'Metadata/model_settings.config', 'Metadata/project_settings.config',
                    'Metadata/filament_sequence.json'})
                self.assertEqual(z.read('Metadata/project_settings.config'),
                                 fake_cfg.read_bytes())
                for name in names:
                    if name.endswith('.model') or name.endswith('.rels') \
                            or name.endswith('model_settings.config') \
                            or name == '[Content_Types].xml':
                        ET.fromstring(z.read(name))
                self.assertEqual(json.loads(z.read('Metadata/filament_sequence.json')),
                                 {'plate_1': {'nozzle_sequence': [1],
                                              'optimal_assignment': [0], 'sequence': [1]}})
                obj_xml = z.read('3D/Objects/object_1.model').decode()
                self.assertEqual(obj_xml.count('<mesh>'), 6)
                self.assertEqual(obj_xml.count('<object '), 6)
                root = ET.fromstring(obj_xml)
                ns = {'m': 'http://schemas.microsoft.com/3dmanufacturing/core/2015/02'}
                for obj, faces in zip(root.findall('.//m:object', ns), info['faces']):
                    verts = obj.findall('.//m:vertex', ns)
                    tris = obj.findall('.//m:triangle', ns)
                    self.assertEqual(len(tris), faces)
                    for tri in tris:
                        for attr in ('v1', 'v2', 'v3'):
                            self.assertLess(int(tri.get(attr)), len(verts))

                ms = z.read('Metadata/model_settings.config').decode()
                self.assertEqual(ms.count('<object id='), 6)
                self.assertEqual(ms.count('<model_instance>'), 6)
                self.assertEqual(ms.count('<metadata key="extruder" value="2"/>'), 6)
                self.assertIn(f'value="{base}_step1_256"', ms)
                self.assertIn(f'value="{base}_step6_key"', ms)

                model = z.read('3D/3dmodel.model').decode()
                self.assertEqual(model.count('<item '), 6)
                self.assertEqual(model.count('<component '), 6)
                for tx, ty in info['positions']:
                    self.assertIn(f'transform="1 0 0 0 1 0 0 0 1 {tx} {ty} 0"', model)

            no_cfg = tmp / 'lock_nocfg.3mf'
            info2 = export_3mf(self.puzzle, no_cfg, template_cfg='')
            self.assertFalse(info2['has_settings'])
            with zipfile.ZipFile(no_cfg) as z:
                self.assertNotIn('Metadata/project_settings.config', z.namelist())
            missing = tmp / 'lock_missing.3mf'
            info3 = export_3mf(self.puzzle, missing,
                               template_cfg=str(tmp / 'does_not_exist.config'))
            self.assertFalse(info3['has_settings'])
            self.assertTrue(missing.is_file())

    def test_approach_plan(self):
        plan = _approach_animation_plan(self.puzzle)
        ids = [p['id'] for p in self.puzzle['pieces']]
        example = self.puzzle['solution']['escape_orders']['example']
        self.assertEqual(len(plan), 6)
        for (idx, vec), step in zip(plan, reversed(example)):
            self.assertEqual(ids[idx], step['piece'])
            d = DIRECTIONS[step['direction']]
            # 起点在脱出方向 d 那一侧（反向时间沿 -d 滑回），滑入路径 = 脱出路径的逆
            self.assertEqual(vec, d)

    @unittest.skipIf(HAS_RENDER_DEPS, 'numpy/Pillow 已安装，走 test_gif_small')
    def test_gif_requires_deps(self):
        with tempfile.TemporaryDirectory() as tmp:
            with self.assertRaises(ImportError):
                export_gif(self.puzzle, Path(tmp) / 'a.gif')

    @unittest.skipUnless(HAS_RENDER_DEPS, '需要 numpy + Pillow')
    def test_gif_small(self):
        from PIL import Image
        with tempfile.TemporaryDirectory() as tmp:
            path = Path(tmp) / 'a.gif'
            info = export_gif(self.puzzle, path, width=320, height=260,
                              move_frames=3, hold_frames=1)
            self.assertTrue(path.is_file())
            self.assertGreater(info['size_bytes'], 0)
            ids = [p['id'] for p in self.puzzle['pieces']]
            example = self.puzzle['solution']['escape_orders']['example']
            self.assertEqual(info['order'], [s['piece'] for s in reversed(example)])
            self.assertTrue(set(info['order']) == set(ids))
            with Image.open(path) as im:
                self.assertEqual(im.size, (320, 260))
                self.assertEqual(im.n_frames, info['n_frames'])
                self.assertGreater(info['n_frames'], 10)
                im.seek(im.n_frames - 1)
                colors = im.convert('RGB').getcolors(maxcolors=100000)
                self.assertGreater(len(colors), 5)


class TestCLI(unittest.TestCase):
    def test_gen_solve_verify_export(self):
        with tempfile.TemporaryDirectory() as tmp:
            tmp = Path(tmp)
            out = tmp / 'gen0.json'
            rc, s = _quiet(cli_main, ['gen', '--seed', '0', '--out', str(out)])
            self.assertEqual(rc, 0, s)
            self.assertIn('生成完成', s)
            self.assertIn('level=1', s)
            puzzle = json.loads(out.read_text(encoding='utf-8'))
            self.assertEqual(validate_puzzle(puzzle), [])

            rc, s = _quiet(cli_main, ['solve', str(out)])
            self.assertEqual(rc, 0, s)
            self.assertIn('level=1', s)
            self.assertIn('装配态自由度', s)

            rc, s = _quiet(cli_main, ['verify', str(out)])
            self.assertEqual(rc, 0, s)
            self.assertIn('全部通过', s)
            self.assertNotIn('[FAIL]', s)

            exp = tmp / 'export'
            rc, s = _quiet(cli_main, ['export', str(out), '--outdir', str(exp),
                                      '--stl', '--assembled', '--3mf',
                                      '--template', 'none'])
            self.assertEqual(rc, 0, s)
            self.assertTrue((exp / 'report.json').is_file())
            self.assertTrue((exp / 'assembled.stl').is_file())
            self.assertEqual(len(list(exp.glob('*.stl'))), 7)
            self.assertTrue((exp / 'gen-burr6-seed0.3mf').is_file())

    def test_verify_detects_tamper(self):
        puzzle = load_puzzle(GOLDEN_PATH)
        puzzle['solution']['level'] = 99
        with tempfile.TemporaryDirectory() as tmp:
            path = Path(tmp) / 'tampered.json'
            path.write_text(json.dumps(puzzle, ensure_ascii=False), encoding='utf-8')
            rc, s = _quiet(cli_main, ['verify', str(path)])
            self.assertEqual(rc, 1)
            self.assertIn('[FAIL]', s)

    def test_gen_failure_exit_code(self):
        with tempfile.TemporaryDirectory() as tmp:
            out = Path(tmp) / 'none.json'
            rc, s = _quiet(cli_main, ['gen', '--seed', '0', '--level', '2',
                                      '--max-attempts', '3', '--out', str(out)])
            self.assertEqual(rc, 1)
            self.assertIn('生成失败', s)
            self.assertFalse(out.exists())


if __name__ == '__main__':
    unittest.main(verbosity=2)
