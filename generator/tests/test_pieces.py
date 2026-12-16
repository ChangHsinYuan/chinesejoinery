import json
import sys
import unittest
from pathlib import Path

ROOT = Path(__file__).resolve().parents[2]
sys.path.insert(0, str(ROOT / 'generator'))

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

MIRROR_X = ((-1, 0, 0), (0, 1, 0), (0, 0, 1))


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
