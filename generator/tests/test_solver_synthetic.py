import sys
import unittest
from pathlib import Path

ROOT = Path(__file__).resolve().parents[2]
sys.path.insert(0, str(ROOT / 'generator'))

from lubanlock import solve_level

# 随机搜索得到的小型 level-2 例子：必须先走一步 (piece 2 +y 1 格)，才能抽出 piece 2 (+z)
LEVEL2_PIECES = [
    [(1, 0, 1), (1, 1, 0), (1, 1, 1), (2, 2, 0)],
    [(0, 0, 0), (0, 1, 1), (1, 0, 0), (1, 2, 0), (2, 0, 0), (2, 1, 0), (2, 2, 1)],
    [(0, 1, 0), (0, 2, 1), (2, 0, 1)],
]

# 2x2x2 立方体按棋盘奇偶分成两块：六个方向全部封死，任何一步都动不了
DEADLOCK_PIECES = [
    [(0, 0, 0), (1, 1, 0), (1, 0, 1), (0, 1, 1)],
    [(1, 0, 0), (0, 1, 0), (0, 0, 1), (1, 1, 1)],
]


class TestSolverSynthetic(unittest.TestCase):
    def test_level_two_example(self):
        res = solve_level(LEVEL2_PIECES)
        self.assertEqual(res.level, 2)
        self.assertEqual(res.n_optimal, 1)
        self.assertEqual(res.states_explored, 2)
        self.assertEqual(res.optimal_moves, [(2, '+y', 1), (2, '+z', None)])

    def test_deadlock_raises(self):
        with self.assertRaises(RuntimeError):
            solve_level(DEADLOCK_PIECES, max_depth=2, max_states=1000)


if __name__ == '__main__':
    unittest.main(verbosity=2)
