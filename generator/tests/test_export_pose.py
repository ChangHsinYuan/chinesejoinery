"""导出侧的位形渲染：`_assembly_steps` 的朝向记账与转动步插值。

五条主线：
1. 入库 11 把锁的步骤结构不变（无转动步、每件 r_from == r_to），动画来源仍是 solver / plan；
2. `_turn_matrix` 在 ±90° 端点必须与 `pieces.QUARTER_TURNS` 同解，且沿轴分量不动；
3. 转动步倒放的几何闭合要在三层都对上：格集合一层（引擎 `turn_cells` + `drel`）、顶点一层
   （侵蚀网格做刚体转动）、渲染器组合一层（归零网格 + from+origin 摆位 + 绕 pivot 转）；
4. `eroded_grid` 只在非负坐标上有定义，所以渲染路径「需要时才归零」——已经非负的件原样
   走（保持入库 STL / 整锁 STL 逐字节稳定）；负坐标件归零后加回 origin，几何量与摆
   在自己的位置上逐顶点相同；
5. 真含转动步的拼图能渲染出 GIF，且转动过程中的帧互不相同（插值不是瞬移）；
6. 转动通道不静默通过——序列里有转动步时 `report.json` 必须带上告警字段，没有转动步时一个
   键都不许多（否则入库产物会变）；
7. schema v0.2 的 `assembled[i].rotation` 换存法（body 旋转、装配朝向取逆）对下游透明：
   STL / report.json / 整锁 STL / GIF 全部逐字节不变；
8. 打印姿态的滚转选择与迭代顺序无关：床面 / 桥接面积按容差（1e-6 mm²）比较，物理等分的
   滚转取最小 k——实心 2×2×3 杆换来装配位置、打乱格子顺序后 `roll_deg` 都是 0，参考件
   824 的 0°/90° 并列稳定落在 0。
"""
import copy
import hashlib
import json
import math
import sys
import tempfile
import unittest
from pathlib import Path

ROOT = Path(__file__).resolve().parents[2]
sys.path.insert(0, str(ROOT / 'generator'))
sys.path.insert(0, str(Path(__file__).resolve().parent))

from lubanlock.disasm import Board, Rules, _orientations, solve  # noqa: E402
from lubanlock.exporter import (  # noqa: E402
    _anchor_at_origin,
    _assembly_steps,
    _rotated,
    _turn_matrix,
    count_turn_steps,
    export_assembled_stl,
    export_gif,
    export_stl,
)
from lubanlock.pieces import QUARTER_TURNS, turn_cells  # noqa: E402
from lubanlock.printability import eroded_grid, grid_to_tris, piece_report  # noqa: E402
from lubanlock.puzzle import _move_dict, build_puzzle, load_puzzle  # noqa: E402
from test_disasm import TURN_CAGE, TURN_ROD, TURN_SCENE  # noqa: E402

try:
    import numpy  # noqa: F401
    from PIL import Image
    HAS_RENDER = True
except ImportError:  # pragma: cover
    HAS_RENDER = False

EXAMPLES = sorted((ROOT / 'generator' / 'examples').glob('*/puzzle.json'))
UNIT = 10.0
CLEARANCE = 0.15
ROT = Rules(groups=False, merge=False, goal='separate', rotate=True, turn_play=0.2)


def turn_move():
    """TURN_SCENE 在 play=0.2 下的第一步转动（拆解方向）。"""
    _board, sep = solve([TURN_ROD, TURN_CAGE], ROT, max_depth=8)
    for mv in sep.flat_path():
        if mv.turn:
            return mv.turn[0], sep
    raise AssertionError('TURN_SCENE has no turn step')


def turn_puzzle():
    """把 TURN_SCENE 伪装成一份 puzzle：拆解序列走 solution.general.steps。"""
    _board, sep = solve([TURN_ROD, TURN_CAGE], ROT, max_depth=8)
    ids = ['rod', 'cage']
    steps = [_move_dict(mv, ids) for mv in sep.flat_path()]
    return {
        'id': 'turn-scene', 'name': 'turn scene',
        'pieces': [{'id': 'rod', 'cells': [list(c) for c in TURN_ROD]},
                   {'id': 'cage', 'cells': [list(c) for c in TURN_CAGE]}],
        'box': {'dims': [3, 3, 5]},
        'assembled': [{'piece': pid, 'rotation': 'identity', 'translation': [0, 0, 0]}
                      for pid in ids],
        'solution': {'general': {'complete': True, 'status': 'ok', 'steps': steps}},
    }


def mesh_of(cells, unit=UNIT, clearance=CLEARANCE):
    cuts, filled = eroded_grid(cells, unit, clearance)
    return [tuple(tuple(float(v) for v in p) for p in t) for t in grid_to_tris(cuts, filled)]


def renderer_closure(piece_cells, st, unit=UNIT):
    """照 `export_gif.placed_tris` 的组合方式复算一个转动步，返回 (结束帧三角, 目标位形三角)。

    渲染器是「归零建网格 + (偏移 + origin) 摆位 + 绕 pivot 纯转」；`pivot2` 写在未平移的
    base 帧（`disasm._turns_for` 的约定），所以转轴要加上转动发生那一刻的偏移 `to`。
    """
    anchored, origin = _anchor_at_origin(piece_cells, unit)
    table = _orientations(anchored, True)
    tn = st['turn']
    pivot = [tn['pivot2'][a] * unit / 2 + st['to'][0][a] for a in range(3)]
    start = shifted_mesh(mesh_of(table[st['r_from'][0]]),
                         tuple(st['from'][0][a] + origin[a] for a in range(3)))
    return (_rotated(start, _turn_matrix(tn['axis'], tn['sense'] * math.pi / 2), pivot),
            shifted_mesh(mesh_of(table[st['r_to'][0]]),
                         tuple(st['to'][0][a] + origin[a] for a in range(3))))


def shifted_mesh(tris, off):
    return [tuple(tuple(p[a] + off[a] for a in range(3)) for p in t) for t in tris]


def vertices(tris):
    return sorted({tuple(round(v, 6) for v in p) for t in tris for p in t})


class TestErodedGridDomain(unittest.TestCase):
    def test_negative_cells_are_refused(self):
        """切点轴从 0 起算，负坐标会静默少画格子（同一根杆 36 三角 vs 60 三角）。"""
        rod = [(0, 0, 0), (0, 1, 0), (0, 2, 0)]
        self.assertEqual(len(grid_to_tris(*eroded_grid(rod, UNIT, CLEARANCE))), 60)
        with self.assertRaises(ValueError):
            eroded_grid([(0, -1, 1), (0, 0, 1), (0, 1, 1)], UNIT, CLEARANCE)

    def test_report_of_negative_piece_matches_translated_copy(self):
        """负坐标件现在也能出报告：整份报告（含姿态字段）必须与正坐标的同一形状一致。

        2026-12 的 #51 把 `print_pose` 的精确浮点比较改成容差比较 + 并列取最小 k 后，
        bed / bridge / roll / long_axis 也进了这张清单。
        """
        rod = [(0, 0, 0), (0, 1, 0), (0, 2, 0), (1, 1, 0)]
        moved = [(x - 3, y + 2, z - 4) for x, y, z in rod]
        keys = ('voxels', 'size_mm', 'tris', 'closed', 'oriented', 'volume_cm3',
                'bed_contact_cm2', 'bridge_cm2', 'long_axis', 'roll_deg')
        a, b = piece_report(rod, UNIT, CLEARANCE), piece_report(moved, UNIT, CLEARANCE)
        self.assertEqual({k: a[k] for k in keys}, {k: b[k] for k in keys})

    def test_anchor_leaves_nonnegative_pieces_alone(self):
        """已经非负的件必须原样返回——否则三角形顺序 / 坐标变，入库 STL 就不能逐字节稳定。"""
        cells = [(2, 3, 4), (3, 3, 5), (4, 3, 6)]
        anchored, origin = _anchor_at_origin(cells, UNIT)
        self.assertEqual([tuple(c) for c in cells], list(anchored))
        self.assertEqual(origin, (0.0, 0.0, 0.0))

    def test_anchor_round_trip(self):
        """负坐标件走「归零建网格 + 加回 origin」，必须等于同一个形状摆在它自己的位置上。

        这条查的是 eroded_grid 的平移等变性：形状摆在最小角 (2,3,4) 与摆在 0 角，加回
        origin 之后逐顶点相同（入库 102 件里 99 件最小角非零，全部对上）。
        """
        pos = [(2, 3, 4), (3, 3, 5), (4, 3, 6)]
        t = (-1, -4, -3)
        neg = [tuple(c[a] + t[a] for a in range(3)) for c in pos]
        anchored, origin = _anchor_at_origin(neg, UNIT)
        self.assertEqual(min(c[a] for c in anchored for a in range(3)), 0)
        self.assertEqual(vertices(shifted_mesh(mesh_of(anchored), origin)),
                         vertices(shifted_mesh(mesh_of(pos),
                                               tuple(v * UNIT for v in t))))


class TestPrintPoseTieBreaking(unittest.TestCase):
    """#51：滚转面积按容差比较、并列取最小 k——姿态不随装配位置或格子顺序翻档。"""

    BAR = [(x, y, z) for x in range(2) for y in range(2) for z in range(3)]

    def test_solid_bar_pose_is_invariant(self):
        """实心 2×2×3 杆四个滚转物理等分；旧实现精确比浮点，同一根杆平移三次得 270/90/180。"""
        base = piece_report(self.BAR, UNIT, CLEARANCE)
        self.assertEqual(base['long_axis'], 'z')
        self.assertEqual(base['roll_deg'], 0)
        variants = [
            [(x + 1, y + 2, z + 3) for x, y, z in self.BAR],
            [(x + 4, y, z + 7) for x, y, z in self.BAR],
            list(reversed(self.BAR)),
            [(x + 2, y + 1, z + 1) for x, y, z in reversed(self.BAR)],
        ]
        for cells in variants:
            rep = piece_report(cells, UNIT, CLEARANCE)
            for key in ('long_axis', 'roll_deg', 'bed_contact_cm2', 'bridge_cm2',
                        'size_mm', 'tris', 'volume_cm3'):
                self.assertEqual(rep[key], base[key], key)
            self.assertEqual(vertices(rep['pose_tris']), vertices(base['pose_tris']))

    def test_reference_tied_pieces_pick_smallest_k(self):
        ref_path = ROOT / 'reference_voxels.json'
        if not ref_path.is_file():
            self.skipTest('root reference voxels not present')
        ref = json.loads(ref_path.read_text(encoding='utf-8'))
        # 824: k=0 与 k=1 床面 9.731 cm²、桥接 0 物理等分 → 取最小 k=0（根报告挑到 90）
        self.assertEqual(piece_report(ref['824'], UNIT, CLEARANCE)['roll_deg'], 0)
        # 975: 并列最大在 k=2 与 k=3 → 取最小 k=2 = 180°
        self.assertEqual(piece_report(ref['975'], UNIT, CLEARANCE)['roll_deg'], 180)


class TestTurnMatrix(unittest.TestCase):
    def test_matches_quarter_turn_tables(self):
        for axis in range(3):
            for sense in (1, -1):
                m = _turn_matrix(axis, sense * math.pi / 2)
                q = QUARTER_TURNS[axis][sense]
                for r in range(3):
                    for c in range(3):
                        self.assertAlmostEqual(m[r][c], q[r][c], places=12,
                                               msg=f'axis {axis} sense {sense} [{r}][{c}]')

    def test_axis_row_is_identity(self):
        for axis in range(3):
            m = _turn_matrix(axis, 0.7)
            self.assertEqual(m[axis], [1.0 if c == axis else 0.0 for c in range(3)])
            for r in range(3):
                if r != axis:
                    self.assertAlmostEqual(m[r][axis], 0.0, places=12)


class TestShippedStepsUnchanged(unittest.TestCase):
    def test_step_structure_has_no_turns(self):
        for path in EXAMPLES:
            puzzle = load_puzzle(str(path))
            anim = _assembly_steps(puzzle, unit=UNIT)
            with self.subTest(example=path.parent.name):
                self.assertIn(anim['source'], ('solver', 'plan'))
                self.assertEqual(len(anim['initial']), len(anim['initial_r']))
                for st in anim['steps']:
                    self.assertIn(st['kind'], ('place', 'slide'))
                    self.assertEqual(st['r_from'], st['r_to'])
                    self.assertEqual(set(st['r_from']), {0})
                    self.assertNotIn('turn', st)


class TestTurnReversal(unittest.TestCase):
    @classmethod
    def setUpClass(cls):
        cls.turn, cls.sep = turn_move()
        cls.puzzle = turn_puzzle()
        cls.anim = _assembly_steps(cls.puzzle, travel=95.0, unit=UNIT)
        cls.norm = Board.from_pieces([TURN_ROD, TURN_CAGE], twist=True, off_pad=6).norm

    def test_source_and_step_kinds(self):
        self.assertEqual(self.anim['source'], 'general')
        kinds = [st['kind'] for st in self.anim['steps']]
        self.assertIn('turn', kinds)
        self.assertEqual(kinds.count('turn'), 1)

    def test_turn_step_bookkeeping(self):
        i, r_from, r_to, axis, sense, piv, drel = self.turn
        st = next(s for s in self.anim['steps'] if s['kind'] == 'turn')
        self.assertEqual(st['group'], [i])
        self.assertEqual(st['direction'], 'turn')
        # 倒放：起点是转完的朝向，终点是转之前的朝向，sense 取反
        self.assertEqual(st['r_from'], [r_to])
        self.assertEqual(st['r_to'], [r_from])
        self.assertEqual(st['from'], [tuple(v * UNIT for v in drel)])
        self.assertEqual(st['to'], [(0.0, 0.0, 0.0)])
        self.assertEqual(st['turn'], {'axis': axis, 'sense': -sense, 'pivot2': list(piv)})

    def test_cell_closure_back_and_forth(self):
        i, r_from, r_to, axis, sense, piv, drel = self.turn
        pre = [tuple(c) for c in self.norm[i][r_from]]
        post = [tuple(c[a] + drel[a] for a in range(3)) for c in self.norm[i][r_to]]
        self.assertEqual(sorted(turn_cells(pre, QUARTER_TURNS[axis][sense], tuple(piv))),
                         sorted(post), '正向：turn_cells 与 drel 记账不一致')
        self.assertEqual(sorted(turn_cells(post, QUARTER_TURNS[axis][-sense], tuple(piv))),
                         sorted(pre), '逆向：绕同一条轴转回来应复原')

    def test_vertex_closure(self):
        i, r_from, r_to, axis, sense, piv, drel = self.turn
        start = shifted_mesh(mesh_of(self.norm[i][r_to]),
                             tuple(v * UNIT for v in drel))
        end = shifted_mesh(mesh_of(self.norm[i][r_from]), (0.0, 0.0, 0.0))
        moved = _rotated(start, _turn_matrix(axis, -sense * math.pi / 2),
                         [p * UNIT / 2 for p in piv])
        self.assertEqual(len(moved), len(start), '刚体转动不该改三角数')
        self.assertEqual(vertices(moved), vertices(end))

    def test_renderer_frame_closure(self):
        """照 export_gif 的真实组合方式复算一遍（归零网格 + from+origin 摆位 + 绕 pivot 纯转）。

        引擎的 norm 帧与渲染器的 anchor 帧差一个最小角 lo；TURN_CAGE 带负坐标所以 lo 非零，
        正好把「加回 origin 时漏掉 pivot 同帧」这类错误压出来。
        """
        st = next(s for s in self.anim['steps'] if s['kind'] == 'turn')
        i = st['group'][0]
        moved, end = renderer_closure(TURN_SCENE[i], st)
        self.assertEqual(st['to'], [(0.0, 0.0, 0.0)], '这份样例里转动是第一动，偏移应为 0')
        self.assertEqual(len(moved), len(end), '刚体转动不该改三角数')
        self.assertEqual(vertices(moved), vertices(end), '转动结束那一帧动画会跳')

    def test_pivot_follows_prior_slide(self):
        """转动之前件先沿**垂直于转轴**的方向滑开一格，转轴必须跟着那段偏移走。

        `pivot2` 是未平移 base 帧上的量（`disasm._turns_for` 明写「运行时按 state 的偏移
        shift」），漏加就会让动画在转动结束那一帧整体偏掉。这份 JSON 是人为拼的（先 +z 滑
        1 格再转），物理上未必走得通——测的是渲染器对 steps 的记账，不是可解性。
        沿转轴方向滑不算：转轴沿自身平移不改变旋转结果，那种构造测不出这条。
        """
        raw = turn_puzzle()
        steps = raw['solution']['general']['steps']
        at = next(k for k, mv in enumerate(steps) if mv.get('turn'))
        raw['solution']['general']['steps'] = (
            steps[:at] + [{'pieces': ['rod'], 'direction': '+z', 'steps': 1}] + steps[at:])
        anim = _assembly_steps(raw, travel=95.0, unit=UNIT)
        st = next(s for s in anim['steps'] if s['kind'] == 'turn')
        axis = st['turn']['axis']
        perp = [st['to'][0][a] for a in range(3) if a != axis]
        self.assertTrue(any(perp), f'构造失败：偏移 {st["to"][0]} 全在转轴方向上，测不出这条')
        moved, end = renderer_closure(TURN_ROD, st)
        self.assertEqual(vertices(moved), vertices(end), '转轴没跟着先前的滑移走')


@unittest.skipUnless(HAS_RENDER, 'numpy / Pillow required to render a GIF')
class TestTurnGif(unittest.TestCase):
    move_frames = 6
    hold_frames = 2

    def _shot_hashes(self, path):
        out = []
        with Image.open(path) as gif:
            for pos in range(gif.n_frames):
                gif.seek(pos)
                out.append(hashlib.md5(gif.convert('RGB').tobytes()).hexdigest())
        return out

    def test_turn_frames_interpolate(self):
        """插值帧数必须随 move_frames 增长——瞬移的话多少帧都只有一张转动画面。

        PIL 存 GIF 时 `optimize=True` 会合掉相邻同图，所以不能按下标定位某一步，
        只能比「不同画面的条数」。
        """
        puzzle = turn_puzzle()
        with tempfile.TemporaryDirectory() as tmp:
            info = export_gif(puzzle, str(Path(tmp) / 'turn.gif'), unit=UNIT,
                              clearance=CLEARANCE, width=420, height=380,
                              move_frames=self.move_frames, hold_frames=self.hold_frames)
            self.assertEqual(info['source'], 'general')
            self.assertEqual(info['n_turns'], 1)
            self.assertGreater(info['n_frames'], 0)
            few = export_gif(puzzle, str(Path(tmp) / 'turn2.gif'), unit=UNIT,
                             clearance=CLEARANCE, width=420, height=380,
                             move_frames=1, hold_frames=2)
            many = self._shot_hashes(Path(tmp) / 'turn.gif')
            few_h = self._shot_hashes(Path(tmp) / 'turn2.gif')
            self.assertGreater(len(set(many)), len(set(few_h)),
                               f'转动插值没生效：{len(set(many))} 张画面 ≤ 单帧的 '
                               f'{len(set(few_h))} 张')
            self.assertGreaterEqual(len(set(many)) - len(set(few_h)), self.move_frames - 2)


    def test_scene_translation_renders_identically(self):
        """整场景平移 t 格后画面必须一模一样。

        渲染器改成「按最小角建网格 + 加回 origin」，这条同时验两件事：负坐标件也能画，
        以及 pivot2 与网格走的是同一个平移（漏掉任一处，转动帧就会整体偏掉）。
        """
        t = (2, 3, 1)
        base = turn_puzzle()
        moved = copy.deepcopy(base)
        for p in moved['pieces']:
            p['cells'] = [[c[a] + t[a] for a in range(3)] for c in p['cells']]
        for mv in moved['solution']['general']['steps']:
            for tn in mv.get('turn', ()):
                tn['pivot2'] = [tn['pivot2'][a] + 2 * t[a] for a in range(3)]
        self.assertTrue(any(mv.get('turn') for mv in moved['solution']['general']['steps']))
        with tempfile.TemporaryDirectory() as tmp:
            args = dict(unit=UNIT, clearance=CLEARANCE, width=420, height=380,
                        move_frames=self.move_frames, hold_frames=self.hold_frames)
            export_gif(base, str(Path(tmp) / 'a.gif'), **args)
            export_gif(moved, str(Path(tmp) / 'b.gif'), **args)
            self.assertEqual((Path(tmp) / 'a.gif').read_bytes(),
                             (Path(tmp) / 'b.gif').read_bytes(),
                             '平移不该改变画面')


    def test_shipped_gif_reproduces_byte_for_byte(self):
        src = ROOT / 'generator' / 'examples' / 'generated_burr6_multi_seed0' / 'assembly.gif'
        with tempfile.TemporaryDirectory() as tmp:
            out = Path(tmp) / 'assembly.gif'
            puzzle = load_puzzle(str(src.parent / 'puzzle.json'))
            export_gif(puzzle, str(out), unit=UNIT, clearance=CLEARANCE)
            self.assertEqual(out.read_bytes(), src.read_bytes(),
                             '非转动拼图的 GIF 必须与 v1.0 逐字节一致')


class TestRotatedStorageExport(unittest.TestCase):
    """v0.2 换存法透明性：同一份装配，body 朝向换掉后下游必须逐字节不变。"""

    ROTS = [1, 5, 9, 13, 18, 23]

    @classmethod
    def setUpClass(cls):
        order = ['256', '928', '824', '975', '1024', 'key']
        with open(ROOT / 'reference_voxels.json', encoding='utf-8') as f:
            vox = json.load(f)
        source = [(name, vox[name]) for name in order]
        cls.base = build_puzzle(source, id='rot-export', name='rot-export')
        cls.rotated = build_puzzle(source, id='rot-export', name='rot-export',
                                   body_rotations=cls.ROTS)

    def test_same_solution_labels_and_storage_changed(self):
        self.assertEqual(self.rotated['solution'], self.base['solution'])
        self.assertEqual(self.rotated['labels'], self.base['labels'])
        for a, b in zip(self.base['assembled'], self.rotated['assembled']):
            self.assertEqual(a['rotation'], 'identity')
            self.assertNotEqual(b['rotation'], 'identity')

    def test_stl_and_report_byte_identical(self):
        with tempfile.TemporaryDirectory() as tmp:
            a, b = Path(tmp) / 'a', Path(tmp) / 'b'
            ra = export_stl(self.base, str(a), unit=UNIT, clearance=CLEARANCE)
            rb = export_stl(self.rotated, str(b), unit=UNIT, clearance=CLEARANCE)
            self.assertEqual(ra['report'], rb['report'])
            names_a = sorted(p.name for p in a.iterdir())
            names_b = sorted(p.name for p in b.iterdir())
            self.assertEqual(names_a, names_b)
            self.assertIn('report.json', names_a)
            for name in names_a:
                self.assertEqual((a / name).read_bytes(), (b / name).read_bytes(), name)

    def test_assembled_stl_byte_identical(self):
        with tempfile.TemporaryDirectory() as tmp:
            a, b = Path(tmp) / 'a.stl', Path(tmp) / 'b.stl'
            export_assembled_stl(self.base, str(a), unit=UNIT, clearance=CLEARANCE)
            export_assembled_stl(self.rotated, str(b), unit=UNIT, clearance=CLEARANCE)
            self.assertEqual(a.read_bytes(), b.read_bytes())

    @unittest.skipUnless(HAS_RENDER, 'numpy / Pillow required to render a GIF')
    def test_gif_byte_identical(self):
        with tempfile.TemporaryDirectory() as tmp:
            a, b = Path(tmp) / 'a.gif', Path(tmp) / 'b.gif'
            args = dict(unit=UNIT, clearance=CLEARANCE, width=420, height=380)
            export_gif(self.base, str(a), **args)
            export_gif(self.rotated, str(b), **args)
            self.assertEqual(a.read_bytes(), b.read_bytes())


class TestTurnPrintabilityWarning(unittest.TestCase):
    """转动通道的可打印性告警：有转动步必须在 report 里说话，没有就不能凭空多键。"""

    def test_shipped_puzzles_have_no_turn_steps(self):
        for src in EXAMPLES:
            with self.subTest(example=src.parent.name):
                self.assertEqual(count_turn_steps(load_puzzle(str(src))), 0)

    def test_report_unchanged_without_turns(self):
        puzzle = load_puzzle(str(ROOT / 'generator' / 'examples'
                                 / 'generated_burr6_multi_seed0' / 'puzzle.json'))
        with tempfile.TemporaryDirectory() as tmp:
            res = export_stl(puzzle, tmp)
            self.assertEqual(set(res['report']),
                             {'id', 'name', 'unit_mm', 'clearance_mm', 'pieces'})

    def test_turn_steps_are_counted_and_warned(self):
        puzzle = turn_puzzle()
        n = count_turn_steps(puzzle)
        self.assertGreaterEqual(n, 1)
        with tempfile.TemporaryDirectory() as tmp:
            res = export_stl(puzzle, tmp)
            rep = res['report']
            self.assertEqual(rep['assembly_turn_steps'], n)
            self.assertIn(str(n), rep['assembly_warning'])
            self.assertIn('转动', rep['assembly_warning'])

    def test_plan_moves_take_priority_over_general(self):
        puzzle = turn_puzzle()
        n_turns = count_turn_steps(puzzle)
        puzzle['provenance'] = {'plan_moves': [{'pieces': ['rod'], 'direction': '+z',
                                                'steps': 'escape'}]}
        self.assertEqual(count_turn_steps(puzzle), 0, 'plan_moves 存在时不该去读 general')
        puzzle['provenance']['plan_moves'].append({'pieces': ['rod'], 'direction': 'turn',
                                                   'turn': [{}]})
        self.assertEqual(count_turn_steps(puzzle), 1)
        del puzzle['provenance']
        self.assertEqual(count_turn_steps(puzzle), n_turns)


if __name__ == '__main__':
    unittest.main()
