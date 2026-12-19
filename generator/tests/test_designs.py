"""三套「新模式」设计示例的回归测试（generator/designs/，固定几何由
scripts/build_design_examples.py 生成，不经过随机生成链）。

1. 旋转锁 design-rotate-cage：通用拆解恰含 1 个转动步（rod），纯平移（strict 与
   默认组移动）都拆不开；转动放行用独立几何参考 ref_geometry.turn_is_clear 复核
   play 阈值（0.08 起放行、0.1 设计值通过、0.07 被笼格挡住），动画来源走 general；
2. 任意形状 keyed 锁 design-shape-jigsaw：3 件都不是 2×2 直杆，唯一装配 level=1，
   严格口径能拆完；
3. proper level-2 锁 design-proper-level2：装配态无人可直接脱出（dof 无 None）且
   有人可滑，level=2，唯一装配；
4. 三份 puzzle.json 全部通过 validate_puzzle。
"""
import sys
import unittest
from pathlib import Path

ROOT = Path(__file__).resolve().parents[2]
sys.path.insert(0, str(ROOT / 'generator'))
sys.path.insert(0, str(Path(__file__).resolve().parent))

from lubanlock import evaluate_pieces  # noqa: E402
from lubanlock.disasm import Rules, disassemble_pieces  # noqa: E402
from lubanlock.exporter import _assembly_steps, count_turn_steps  # noqa: E402
from lubanlock.puzzle import (  # noqa: E402
    assembled_cells,
    load_puzzle,
    validate_puzzle,
)
from ref_geometry import turn_is_clear  # noqa: E402

DESIGNS = ROOT / 'generator' / 'designs'
ROTATE = 'designed_rotate_cage'
JIGSAW = 'designed_shape_jigsaw'
PROPER = 'designed_proper_level2'


def _design(name):
    return load_puzzle(str(DESIGNS / name / 'puzzle.json'))


def _is_rod(cells):
    spans = sorted(max(c[a] for c in cells) - min(c[a] for c in cells) + 1
                   for a in range(3))
    return spans[0] == 2 and spans[1] == 2


class TestDesignFiles(unittest.TestCase):
    def test_all_validate(self):
        for name in (ROTATE, JIGSAW, PROPER):
            with self.subTest(design=name):
                self.assertEqual(validate_puzzle(_design(name)), [])


class TestRotateDesign(unittest.TestCase):
    @classmethod
    def setUpClass(cls):
        cls.puzzle = _design(ROTATE)
        cls.cells = assembled_cells(cls.puzzle)
        cls.by_id = {p['id']: cells for p, cells in zip(cls.puzzle['pieces'], cls.cells)}
        cls.gen = cls.puzzle['solution']['general']

    def test_rules_recorded(self):
        self.assertEqual(self.gen['rules'], {
            'groups': True, 'merge': True, 'rotate': True, 'goal': 'separate',
            'group_fraction': 0.5, 'turn_play': 0.1,
        })
        self.assertEqual(self.puzzle['provenance']['print']['clearance_mm'], 0.5)

    def test_general_has_exactly_one_rod_turn(self):
        self.assertEqual(self.gen['status'], 'ok')
        self.assertEqual([s['direction'] for s in self.gen['steps']],
                         ['+y', 'turn', '+y'])
        turn = self.gen['steps'][1]['turn']
        self.assertEqual(len(turn), 1)
        self.assertEqual(turn[0]['piece'], 'rod')
        self.assertEqual(turn[0]['axis'], 'x')

    def test_translation_only_cannot_solve(self):
        self.assertIsNone(disassemble_pieces(self.cells, Rules.strict()))
        self.assertIsNone(disassemble_pieces(self.cells, Rules()))

    def test_independent_geometry_matches_play_threshold(self):
        t = self.gen['steps'][1]['turn'][0]
        args = (t['axis_index'], t['sense'], t['pivot2'])
        rod, cage = self.by_id['rod'], self.by_id['cage']
        self.assertTrue(turn_is_clear(rod, cage, *args, 0.1))
        self.assertTrue(turn_is_clear(rod, cage, *args, 0.08))
        self.assertFalse(turn_is_clear(rod, cage, *args, 0.07))

    def test_animation_uses_general_and_has_one_turn(self):
        anim = _assembly_steps(self.puzzle, unit=10.0)
        self.assertEqual(anim['source'], 'general')
        kinds = [st['kind'] for st in anim['steps']]
        self.assertEqual(kinds, ['place', 'turn', 'place'])
        self.assertEqual(count_turn_steps(self.puzzle), 1)


class TestShapeDesign(unittest.TestCase):
    @classmethod
    def setUpClass(cls):
        cls.puzzle = _design(JIGSAW)
        cls.cells = assembled_cells(cls.puzzle)

    def test_pieces_are_not_2x2_rods(self):
        self.assertEqual(len(self.cells), 3)
        for cells in self.cells:
            self.assertFalse(_is_rod(cells), cells)

    def test_unique_level1_and_strict_disassembly(self):
        ok, metrics = evaluate_pieces(self.cells, mode='keyed', min_level=1,
                                      require_unique=True)
        self.assertTrue(ok, metrics)
        self.assertEqual(metrics['n_assemblies'], 1)
        self.assertEqual(metrics['level'], 1)
        sep = disassemble_pieces(self.cells, Rules.strict())
        self.assertIsNotNone(sep)
        self.assertEqual(len(sep.flat_path()), 2)

    def test_general_disassembly(self):
        gen = self.puzzle['solution']['general']
        self.assertEqual(gen['status'], 'ok')
        self.assertEqual(gen['moves_text'], '1.1.0.0.0')


class TestProperLevel2Design(unittest.TestCase):
    @classmethod
    def setUpClass(cls):
        cls.puzzle = _design(PROPER)
        cls.cells = assembled_cells(cls.puzzle)

    def test_proper_no_escape_but_some_movable(self):
        dof = self.puzzle['labels']['dof_assembled']
        self.assertTrue(all(lim is not None for m in dof.values() for lim in m.values()))
        self.assertTrue(any(m for m in dof.values()))
        self.assertEqual(dof['bolt'], {'+z': 1})
        self.assertEqual(dof['base'], {'-z': 1})
        self.assertEqual(dof['latch'], {})

    def test_level2_unique(self):
        self.assertEqual(self.puzzle['solution']['level'], 2)
        ok, metrics = evaluate_pieces(self.cells, mode='proper', min_level=2,
                                      require_unique=True)
        self.assertTrue(ok, metrics)
        self.assertEqual(metrics['n_assemblies'], 1)
        self.assertEqual(metrics['level'], 2)
        opt = self.puzzle['solution']['optimal_moves']
        self.assertEqual(opt[0], {'piece': 'bolt', 'direction': '+z', 'steps': 1})
        self.assertIsNone(opt[-1]['steps'])

    def test_general_disassembly(self):
        gen = self.puzzle['solution']['general']
        self.assertEqual(gen['status'], 'ok')
        self.assertEqual(gen['moves_text'], '2.1.0.0.0')
