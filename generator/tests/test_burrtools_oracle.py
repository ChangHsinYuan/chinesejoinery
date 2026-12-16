"""与 BurrTools（外部 oracle）对拍：导出 .xmpuzzle → burrTxt.exe → 解析 level / 计数。

本机没装 burrTxt 时整组测试自动 skip（core 不依赖 BurrTools）。
"""
import sys
import tempfile
import unittest
from pathlib import Path

ROOT = Path(__file__).resolve().parents[2]
sys.path.insert(0, str(ROOT / 'generator'))

from lubanlock import (
    assembled_cells,
    count_assemblies,
    find_burrtxt,
    load_puzzle,
    puzzle_to_xmpuzzle,
    run_burrtxt,
    solve_level,
    voxel_string,
    write_xmpuzzle,
)

# 3 件小拼图：装配态完全锁死；piece 2 沿 +y 滑 1 格后 piece 1 才能沿 +x 抽出；
# 之后剩下的件也能拆开（可完全拆解）。BurrTools 判 level 2、1 assembly、1 solution。
LEVEL2_FULL_PIECES = [
    [(0, 0, 1), (0, 1, 1), (1, 1, 0), (1, 1, 1), (1, 2, 0)],
    [(0, 0, 0), (1, 0, 0), (1, 0, 1), (1, 2, 1), (2, 0, 0), (2, 1, 0), (2, 2, 0), (2, 2, 1)],
    [(0, 1, 0), (0, 2, 1), (2, 0, 1)],
]


class TestBurrToolsOracle(unittest.TestCase):
    @classmethod
    def setUpClass(cls):
        if find_burrtxt() is None:
            raise unittest.SkipTest('burrTxt not available (put it in generator/.tools/burrtools)')

    def test_voxel_index_formula(self):
        # 索引 = x + sx*(y + sy*z)
        self.assertEqual(voxel_string([(1, 0, 0)], (2, 2, 2)), '_#______')
        self.assertEqual(voxel_string([(0, 1, 0)], (2, 2, 2)), '__#_____')
        self.assertEqual(voxel_string([(0, 0, 1)], (2, 2, 2)), '____#___')
        self.assertEqual(voxel_string([(1, 1, 1)], (2, 2, 2)), '_______#')

    def test_reference_six_piece_lock(self):
        puzzle = load_puzzle(ROOT / 'generator' / 'examples' / 'six_piece_lock.json')
        with tempfile.TemporaryDirectory() as tmp:
            path = Path(tmp) / 'six_piece_lock.xmpuzzle'
            puzzle_to_xmpuzzle(puzzle, path)
            bt = run_burrtxt(path)
        self.assertEqual(bt.level, puzzle['solution']['level'])
        self.assertEqual(bt.level, 1)
        self.assertEqual(bt.assemblies, 1)
        self.assertEqual(bt.solutions, 1)

    def test_level2_puzzle_agrees(self):
        ours = solve_level(LEVEL2_FULL_PIECES)
        self.assertEqual(ours.level, 2)
        union = [c for cells in LEVEL2_FULL_PIECES for c in cells]
        with tempfile.TemporaryDirectory() as tmp:
            path = Path(tmp) / 'level2.xmpuzzle'
            write_xmpuzzle(LEVEL2_FULL_PIECES, union, path)
            bt = run_burrtxt(path)
        self.assertEqual(bt.level, ours.level)
        self.assertEqual(bt.assemblies, 1)
        self.assertEqual(bt.solutions, 1)

    def test_assembler_counts_match_burrtools(self):
        corner = [(0, 0, 0), (1, 0, 0), (0, 1, 0), (0, 0, 1)]
        cube = [(x, y, z) for x in range(2) for y in range(2) for z in range(2)]
        region2 = sorted({c for p in LEVEL2_FULL_PIECES for c in p})
        puzzle = load_puzzle(ROOT / 'generator' / 'examples' / 'six_piece_lock.json')
        ref_pieces = assembled_cells(puzzle)
        ref_region = sorted({c for p in ref_pieces for c in p})
        with tempfile.TemporaryDirectory() as tmp:
            p1 = Path(tmp) / 'cube.xmpuzzle'
            write_xmpuzzle([corner, corner], cube, p1)
            bt1 = run_burrtxt(p1)
            p2 = Path(tmp) / 'level2b.xmpuzzle'
            write_xmpuzzle(LEVEL2_FULL_PIECES, region2, p2)
            bt2 = run_burrtxt(p2)
            p3 = Path(tmp) / 'refb.xmpuzzle'
            puzzle_to_xmpuzzle(puzzle, p3)
            bt3 = run_burrtxt(p3)
        self.assertEqual(count_assemblies([corner, corner], cube), bt1.assemblies)
        self.assertEqual(count_assemblies(LEVEL2_FULL_PIECES, region2), bt2.assemblies)
        self.assertEqual(count_assemblies(ref_pieces, ref_region), bt3.assemblies)


if __name__ == '__main__':
    unittest.main(verbosity=2)
