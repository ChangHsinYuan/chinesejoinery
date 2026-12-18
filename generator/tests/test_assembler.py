import json
import sys
import time
import unittest
from pathlib import Path

ROOT = Path(__file__).resolve().parents[2]
sys.path.insert(0, str(ROOT / 'generator'))

from lubanlock import (
    EnumerationTimeout,
    count_assemblies,
    distinct_orientations,
    placements_for_piece,
    region_symmetries,
    solve_assemblies,
    von_kanel_piece,
)

LEVEL2_FULL_PIECES = [
    [(0, 0, 1), (0, 1, 1), (1, 1, 0), (1, 1, 1), (1, 2, 0)],
    [(0, 0, 0), (1, 0, 0), (1, 0, 1), (1, 2, 1), (2, 0, 0), (2, 1, 0), (2, 2, 0), (2, 2, 1)],
    [(0, 1, 0), (0, 2, 1), (2, 0, 1)],
]
CORNER = [(0, 0, 0), (1, 0, 0), (0, 1, 0), (0, 0, 1)]
CUBE2 = [(x, y, z) for x in range(2) for y in range(2) for z in range(2)]
CUBE6 = [(x, y, z) for x in range(6) for y in range(6) for z in range(6)]


class TestPlacements(unittest.TestCase):
    def test_orientations(self):
        self.assertEqual(len(distinct_orientations(von_kanel_piece(1))), 3)
        self.assertEqual(len(distinct_orientations(von_kanel_piece(824))), 24)

    def test_placement_counts(self):
        self.assertEqual(len(placements_for_piece([(0, 0, 0)], CUBE2)), 8)
        self.assertEqual(len(placements_for_piece(von_kanel_piece(1), CUBE6)), 75)
        self.assertEqual(len(placements_for_piece(von_kanel_piece(824), CUBE6)), 600)
        masks = [m for m, _ in placements_for_piece(von_kanel_piece(1), CUBE6)]
        self.assertEqual(len(masks), len(set(masks)))

    def test_region_symmetries(self):
        self.assertEqual(len(region_symmetries([(0, 0, 0)])), 48)
        self.assertEqual(len(region_symmetries(CUBE2)), 48)
        box321 = [(x, y, z) for x in range(3) for y in range(2) for z in range(1)]
        self.assertEqual(len(region_symmetries(box321)), 8)


class TestAssemblies(unittest.TestCase):
    def _ref_lock(self):
        ref = json.loads((ROOT / 'reference_voxels.json').read_text(encoding='utf-8'))
        pieces = [ref[k] for k in ('key', '256', '928', '824', '975', '1024')]
        region = sorted({tuple(c) for p in pieces for c in p})
        return pieces, region

    def test_reference_lock_assembly_unique(self):
        pieces, region = self._ref_lock()
        self.assertEqual(len(region), 104)
        syms = region_symmetries(region)
        self.assertEqual(len(syms), 24)
        raw = solve_assemblies(pieces, region, canonical=False)
        self.assertEqual(len(raw), 24)
        for assembly in raw:
            cells = [c for placement in assembly for c in placement]
            self.assertEqual(len(cells), 104)
            self.assertEqual(len(set(cells)), 104)
            self.assertEqual(set(cells), set(region))
        unique = solve_assemblies(pieces, region)
        self.assertEqual(len(unique), 1)
        self.assertEqual(count_assemblies(pieces, region), 1)

    def test_level2_assembly_unique(self):
        region = sorted({c for p in LEVEL2_FULL_PIECES for c in p})
        self.assertEqual(len(region), 16)
        self.assertEqual(count_assemblies(LEVEL2_FULL_PIECES, region, canonical=False), 1)
        self.assertEqual(count_assemblies(LEVEL2_FULL_PIECES, region), 1)

    def test_identical_pieces_and_cube_symmetry(self):
        self.assertEqual(count_assemblies([CORNER, CORNER], CUBE2, canonical=False), 8)
        self.assertEqual(count_assemblies([CORNER, CORNER], CUBE2), 1)
        self.assertEqual(len(solve_assemblies([CORNER, CORNER], CUBE2, limit=1)), 1)

    def test_mismatch_and_impossible(self):
        self.assertEqual(solve_assemblies([CORNER], CUBE2), [])
        self.assertEqual(solve_assemblies([[(0, 0, 0)], [(0, 0, 0)]], [(0, 0, 0)]), [])
        self.assertEqual(
            solve_assemblies([[(0, 0, 0), (1, 1, 0)]], [(0, 0, 0), (1, 0, 0)]),
            [],
        )

    def test_deadline_raises_instead_of_partial_result(self):
        # 部分枚举结果判不了「唯一」，所以到点必须抛，不能返回短列表
        pieces, region = self._ref_lock()
        with self.assertRaises(EnumerationTimeout):
            solve_assemblies(pieces, region, limit=2, deadline=time.time() - 1)
        self.assertEqual(len(solve_assemblies(pieces, region, canonical=False)), 24)


if __name__ == '__main__':
    unittest.main(verbosity=2)
