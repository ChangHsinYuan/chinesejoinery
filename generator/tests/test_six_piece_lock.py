import json
import sys
import unittest
from pathlib import Path

ROOT = Path(__file__).resolve().parents[2]
sys.path.insert(0, str(ROOT / 'generator'))

from lubanlock import (
    DIRECTIONS,
    analyze_assembled,
    check_disjoint,
    count_escape_orders,
    slide_limit,
    solve_level,
    subset_slide_info,
)

ORDER = ['256', '928', '824', '975', '1024', 'key']
IDX = {name: i for i, name in enumerate(ORDER)}
KEY = IDX['key']
ALL = set(range(len(ORDER)))


def load_pieces():
    with open(ROOT / 'reference_voxels.json', encoding='utf-8') as f:
        vox = json.load(f)
    return [vox[name] for name in ORDER]


class TestSixPieceLock(unittest.TestCase):
    @classmethod
    def setUpClass(cls):
        cls.pieces = load_pieces()

    def test_geometry(self):
        pieces = self.pieces
        self.assertTrue(check_disjoint(pieces))
        self.assertFalse(check_disjoint([pieces[0], pieces[0]]))
        cells = [tuple(c) for p in pieces for c in p]
        self.assertEqual(len(cells), 104)
        for axis in range(3):
            values = [c[axis] for c in cells]
            self.assertEqual((min(values), max(values)), (0, 5))

    def test_slide_limit_basics(self):
        cell = {(0, 0, 0)}
        self.assertIsNone(slide_limit(cell, set(), (1, 0, 0)))
        self.assertEqual(slide_limit(cell, {(1, 0, 0)}, (1, 0, 0)), 0)
        self.assertEqual(slide_limit(cell, {(3, 0, 0)}, (1, 0, 0)), 2)
        self.assertIsNone(slide_limit(cell, {(-2, 0, 0)}, (1, 0, 0)))
        self.assertEqual(slide_limit({(0, 0, 0), (0, 0, 2)}, {(0, 0, -1)}, (0, 0, -1)), 0)
        self.assertIsNone(slide_limit(cell, {(0, 0, 1)}, (0, 0, -1)))

    def test_assembled_state_only_key_moves(self):
        info = analyze_assembled(self.pieces)
        for i in range(len(self.pieces)):
            if i == KEY:
                self.assertEqual(info[i], {'+x': None, '-x': None})
            else:
                self.assertEqual(info[i], {}, f'piece {ORDER[i]} should be immovable')

    def test_level_is_one(self):
        res = solve_level(self.pieces)
        self.assertEqual(res.level, 1)
        self.assertEqual(res.n_optimal, 2)
        self.assertEqual(res.states_explored, 1)
        self.assertEqual(len(res.optimal_moves), 1)
        piece_idx, direction, steps = res.optimal_moves[0]
        self.assertEqual(piece_idx, KEY)
        self.assertIn(direction, ('+x', '-x'))
        self.assertIsNone(steps)

    def test_dof_cascade(self):
        cascade = [
            (set(), {
                0: {}, 1: {}, 2: {}, 3: {}, 4: {},
                5: {'+x': None, '-x': None},
            }),
            ({'key'}, {
                0: {'-z': 2}, 1: {}, 2: {}, 3: {},
                4: {'+z': None},
            }),
            ({'key', '1024'}, {
                0: {'-x': None, '-z': 2}, 1: {}, 2: {},
                3: {'+y': None},
            }),
            ({'key', '1024', '256'}, {
                1: {'-y': 1, '-z': None},
                2: {'+y': 1},
                3: {'+y': None},
            }),
            ({'key', '1024', '256', '928'}, {
                2: {'+x': None, '+y': None, '-y': None},
                3: {'-x': None, '+y': None, '-y': None},
            }),
        ]
        for removed, expected in cascade:
            active = [i for i in order_indices() if ORDER[i] not in removed]
            self.assertEqual(subset_slide_info(self.pieces, active), expected, updated_removed(removed))

    def test_escape_orders(self):
        res = count_escape_orders(self.pieces)
        self.assertGreater(res.count, 0)
        self.assertEqual(len(res.example), 6)
        self.assertEqual(res.example[0][0], KEY)
        self.assertEqual(sorted(i for i, _ in res.example), list(range(6)))
        for i, name in res.example:
            self.assertIn(name, DIRECTIONS)
        self.assertGreaterEqual(res.count, res.piece_order_count)


def order_indices():
    return list(range(len(ORDER)))


def updated_removed(removed):
    return f'removed={sorted(removed)}'


if __name__ == '__main__':
    unittest.main(verbosity=2)
