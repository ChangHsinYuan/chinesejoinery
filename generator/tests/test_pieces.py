import json
import sys
import unittest
from pathlib import Path

ROOT = Path(__file__).resolve().parents[2]
sys.path.insert(0, str(ROOT / 'generator'))
sys.path.insert(0, str(Path(__file__).resolve().parent))

from lubanlock import (
    BAR_SYMMETRIES,
    FULL_BAR_6,
    ROTATIONS24,
    bbox_span,
    canonical_cells,
    enumerate_rod_pieces,
    enumerate_von_kanel_pieces,
    is_connected,
    normalize_cells,
    piece_id,
    rod_length,
    rotate_cells,
    von_kanel_number,
    von_kanel_piece,
)
from lubanlock.pieces import (
    QUARTER_TURNS,
    _arc_clears,
    _clearance_at,
    pivot_ok,
    turn_cells,
    turn_swept_cells,
)
from ref_geometry import squares_clear_over_arc, swept_cells_bruteforce

MIRROR_X = ((-1, 0, 0), (0, 1, 0), (0, 0, 1))


class TestQuarterTurnGeometry(unittest.TestCase):
    """case 3 的几何底座：90° 整转矩阵、轴心奇偶、扫掠格集合。"""

    def test_quarter_turns_are_true_rotations_and_order_four(self):
        self.assertEqual(set(QUARTER_TURNS), {0, 1, 2})
        shape = [(0, 0, 0), (1, 0, 0), (1, 1, 0), (1, 1, 2)]
        for axis in range(3):
            self.assertEqual(set(QUARTER_TURNS[axis]), {1, -1})
            for sense in (1, -1):
                m = QUARTER_TURNS[axis][sense]
                self.assertIn(m, ROTATIONS24)
                cells = shape
                for _ in range(4):
                    cells = turn_cells(cells, m, (0, 0, 0))
                self.assertEqual(normalize_cells(cells), normalize_cells(shape))
                # 逆转是正逆转回
                back = turn_cells(turn_cells(shape, m, (0, 0, 0)),
                                  QUARTER_TURNS[axis][-sense], (0, 0, 0))
                self.assertEqual(normalize_cells(back), normalize_cells(shape))

    def test_axis_column_is_fixed(self):
        cells = [(2, 3, 4), (2, 3, 5)]
        turned = turn_cells(cells, QUARTER_TURNS[0][1], (0, 7, 9))
        self.assertEqual(sorted(c[0] for c in turned), [2, 2])

    def test_pivot_parity(self):
        self.assertTrue(pivot_ok((0, 0, 0), 0))        # 过格角
        self.assertTrue(pivot_ok((0, 1, 1), 0))        # 过格心
        self.assertFalse(pivot_ok((0, 0, 1), 0))       # 棱中点：一奇一偶
        self.assertFalse(pivot_ok((0, 2, 1), 0))
        with self.assertRaises(ValueError):
            turn_cells([(0, 0, 0)], QUARTER_TURNS[0][1], (0, 0, 1))

    def test_swept_footprint_closed_forms(self):
        """单格绕自身格心 / 绕格角转 90° 的扫掠格数——物理含义：打印件在 play≈0.03
        下原地转不动（要占 5 格），间隙 0.2 才只占自己那一格。"""
        cell = [(0, 0, 0)]
        own = (0, 1, 1)
        self.assertEqual(len(turn_swept_cells(cell, 0, 1, own, 0.0)), 9)
        self.assertEqual(len(turn_swept_cells(cell, 0, 1, own, 0.03)), 5)
        self.assertEqual(len(turn_swept_cells(cell, 0, 1, own, 0.2)), 1)
        corner = (0, 0, 0)
        self.assertEqual(len(turn_swept_cells(cell, 0, 1, corner, 0.0)), 12)
        self.assertEqual(sorted(turn_swept_cells(cell, 0, 1, corner, 0.03)),
                         [(0, -1, 0), (0, -1, 1), (0, 0, 0), (0, 0, 1)])
        self.assertEqual(sorted(turn_swept_cells(cell, 0, 1, corner, 0.4143)),
                         [(0, -1, 0), (0, 0, 0)])

    def test_swept_contains_body_and_end_pose(self):
        cells = [(0, 0, 0), (0, 0, 1), (1, 0, 1)]
        for piv in ((0, 1, 1), (0, 0, 0), (0, 3, 3)):
            for sense in (1, -1):
                for play in (0.0, 0.03, 0.3):
                    sw = turn_swept_cells(cells, 0, sense, piv, play)
                    self.assertTrue(set(cells) <= set(sw))
                    self.assertTrue(set(turn_cells(cells, QUARTER_TURNS[0][sense], piv)) <= set(sw))

    def test_swept_shrinks_as_play_grows(self):
        cell = [(0, 0, 0)]
        for piv in ((0, 1, 1), (0, 0, 0), (0, 3, 1)):
            sizes = [len(turn_swept_cells(cell, 0, 1, piv, p))
                     for p in (0.0, 0.03, 0.1, 0.2, 0.3, 0.4143, 0.5, 0.7, 0.9)]
            self.assertEqual(sizes, sorted(sizes, reverse=True), piv)
            self.assertLessEqual(sizes[-1], 2)

    def test_swept_is_superset_of_sampled_geometry(self):
        """独立算法（多边形裁剪 + 角度采样）侵入的每一格都必须在扫掠集里；漏一格，
        引擎就会放行一步真实会撞的转动。这条曾经真漏过：负转向的弧终点算错。
        """
        shapes = {
            'single': [(0, 0, 0)],
            'domino': [(0, 0, 0), (0, 0, 1)],
            'L': [(0, 0, 0), (0, 0, 1), (0, 1, 1)],
        }
        for name, cells in shapes.items():
            for axis in range(3):
                b, c = (axis + 1) % 3, (axis + 2) % 3
                for pb, pc in ((0, 0), (1, 1), (3, 3)):
                    piv = [0, 0, 0]
                    piv[b], piv[c] = pb, pc
                    self.assertTrue(pivot_ok(piv, axis))
                    for sense in (1, -1):
                        for play in (0.03, 0.2):
                            claimed = turn_swept_cells(cells, axis, sense, tuple(piv), play)
                            real = swept_cells_bruteforce(cells, axis, sense, tuple(piv), play,
                                                           steps=120)
                            self.assertTrue(real <= set(claimed),
                                            f'{name} axis={axis} piv={piv} sense={sense} '
                                            f'play={play} 漏格 {sorted(real - set(claimed))}')

    def test_clearance_sign_matches_the_shrink_convention(self):
        """间距 = 间隙 − 两方格内缩量：重合为 −2·half，相邻为 +play（BurrTools
        rotationgeometry.cpp:204 的 half = (1−play)/2）。"""
        for play in (0.03, 0.2, 0.5):
            half = 0.5 * (1.0 - play)
            self.assertAlmostEqual(_clearance_at(0.0, 0.5, 0.5, 0.5, 0.5, half), -2 * half)
            self.assertAlmostEqual(_clearance_at(0.0, 0.5, 0.5, 1.5, 0.5, half), play)

    def test_swept_is_tight_on_canonical_pivots(self):
        """两个规范轴心（格心 / 格角）下扫掠集与独立采样逐格相等——不白白多挡格。"""
        for piv, plays in (((0, 1, 1), (0.03, 0.2, 0.5)),
                           ((0, 0, 0), (0.03, 0.2, 0.4143))):
            for play in plays:
                for sense in (1, -1):
                    claimed = turn_swept_cells([(0, 0, 0)], 0, sense, piv, play)
                    real = swept_cells_bruteforce([(0, 0, 0)], 0, sense, piv, play, steps=360)
                    self.assertEqual(set(claimed), real, f'piv={piv} play={play} sense={sense}')

    def test_arc_clears_is_sound(self):
        """`_arc_clears` 判「通」的每一对格，独立采样也必须判全程不相交。

        判「挡」允许偏保守（区间证不出分离就算撞，对应 BurrTools 的 PATH_UNDECIDED），
        判「通」不允许出错——出错就是引擎放行了一步真实会撞的转动。
        """
        for play in (0.03, 0.2):
            half = 0.5 * (1.0 - play)
            for di2, dj2 in ((-1, -1), (1, -1), (-1, 3), (3, 3)):
                mu, mv = (di2 + 1) / 2.0, (dj2 + 1) / 2.0
                for sense in (1, -1):
                    for si2 in range(-5, 6):
                        for sj2 in range(-5, 6):
                            if (si2 & 1) != (di2 & 1) or (sj2 & 1) != (dj2 & 1):
                                continue
                            su, sv = (si2 + 1) / 2.0, (sj2 + 1) / 2.0
                            if not _arc_clears(mu, mv, su, sv, sense, half):
                                continue
                            self.assertTrue(
                                squares_clear_over_arc(mu, mv, su, sv, sense, play),
                                f'play={play} 动格({di2},{dj2}) 静格({si2},{sj2}) '
                                f'sense={sense}：区间认证判通，采样判撞')


class TestRotations(unittest.TestCase):
    def test_rotations24(self):
        self.assertEqual(len(ROTATIONS24), 24)
        self.assertEqual(len(set(ROTATIONS24)), 24)

    def test_bar_symmetries(self):
        self.assertEqual(len(BAR_SYMMETRIES), 8)
        for m in BAR_SYMMETRIES:
            self.assertEqual(normalize_cells(rotate_cells(FULL_BAR_6, m)), FULL_BAR_6)

    def test_canonical_rotation_invariant(self):
        cells = von_kanel_piece(824)
        self.assertEqual(canonical_cells(cells), canonical_cells(von_kanel_piece(824)))
        for m in ROTATIONS24:
            rotated = normalize_cells(rotate_cells(cells, m))
            self.assertEqual(canonical_cells(rotated), canonical_cells(cells))


class TestVonKanelNumbering(unittest.TestCase):
    def test_reference_six_piece_set(self):
        ref = json.loads((ROOT / 'reference_voxels.json').read_text(encoding='utf-8'))
        expected = {'key': 1, '256': 256, '928': 928, '824': 824, '975': 975, '1024': 1024}
        self.assertEqual(set(ref), set(expected))
        for label, number in expected.items():
            cells = ref[label]
            self.assertEqual(von_kanel_number(cells), number, f'piece {label}')
            self.assertEqual(
                canonical_cells(cells),
                canonical_cells(von_kanel_piece(number)),
                f'piece {label} shape mismatch',
            )

    def test_chiral_pair_824_975(self):
        c824 = von_kanel_piece(824)
        c975 = von_kanel_piece(975)
        self.assertNotEqual(canonical_cells(c824), canonical_cells(c975))
        mirror = normalize_cells(rotate_cells(c824, MIRROR_X))
        self.assertEqual(canonical_cells(mirror), canonical_cells(c975))

    def test_full_bar_is_one(self):
        self.assertEqual(von_kanel_number(FULL_BAR_6), 1)
        self.assertEqual(von_kanel_piece(1), sorted(FULL_BAR_6))

    def test_piece_roundtrip_and_min_idempotent(self):
        for n in range(1, 4096):
            cells = von_kanel_piece(n)
            r = von_kanel_number(cells)
            self.assertIsNotNone(r)
            self.assertLessEqual(r, n)
            self.assertEqual(von_kanel_number(von_kanel_piece(r)), r)

    def test_not_rod6(self):
        self.assertIsNone(von_kanel_number([(0, 0, 0), (1, 0, 0), (0, 1, 0)]))
        # 2×2×5 棒，不在编号家族内
        bar5 = [(x, y, z) for x in range(2) for y in range(2) for z in range(5)]
        self.assertIsNone(von_kanel_number(bar5))
        with self.assertRaises(ValueError):
            von_kanel_piece(0)
        with self.assertRaises(ValueError):
            von_kanel_piece(4096)


class TestLibraries(unittest.TestCase):
    def test_connected_family_is_837(self):
        lib = enumerate_von_kanel_pieces(connected_only=True)
        self.assertEqual(len(lib), 837)
        ids = [vid for vid, _ in lib]
        self.assertEqual(ids, sorted(ids))
        self.assertTrue({1, 256, 824, 928, 975, 1024} <= set(ids))
        for vid, cells in lib:
            self.assertTrue(is_connected(cells))
            self.assertEqual(von_kanel_number(cells), vid)

    def test_disconnected_family_kept_separately(self):
        lib_all = enumerate_von_kanel_pieces(connected_only=False)
        self.assertEqual(len(lib_all), 1610)
        lib_conn = enumerate_von_kanel_pieces(connected_only=True)
        self.assertLess(len(lib_conn), len(lib_all))
        # 全棒以外的件中确有非连通件（如挖掉中间整层后剩下两段）
        self.assertTrue(any(not is_connected(cells) for _, cells in lib_all))

    def test_rod_families(self):
        self.assertEqual(len(enumerate_rod_pieces(3)), 5)
        self.assertEqual(len(enumerate_rod_pieces(4)), 28)
        for _, cells in enumerate_rod_pieces(4):
            self.assertEqual(sorted(bbox_span(cells)), [2, 2, 4])
            self.assertEqual(rod_length(list(cells))[0], 4)

    def test_rod_length_on_reference(self):
        ref = json.loads((ROOT / 'reference_voxels.json').read_text(encoding='utf-8'))
        axes = {'key': 0, '928': 0, '824': 1, '1024': 1, '256': 2, '975': 2}
        for label, axis in axes.items():
            self.assertEqual(rod_length(ref[label]), (6, axis), label)

    def test_piece_id_stable(self):
        ref = json.loads((ROOT / 'reference_voxels.json').read_text(encoding='utf-8'))
        self.assertEqual(piece_id(ref['824']), '824')
        self.assertEqual(piece_id(ref['key']), '1')
        odd = [(0, 0, 0), (1, 0, 0), (0, 1, 0), (1, 1, 0), (0, 0, 1)]
        pid = piece_id(odd)
        self.assertTrue(pid.startswith('p') and len(pid) == 9)
        self.assertEqual(piece_id(odd), pid)


if __name__ == '__main__':
    unittest.main(verbosity=2)
