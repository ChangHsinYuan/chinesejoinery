import json
import random
import sys
import unittest
from pathlib import Path

ROOT = Path(__file__).resolve().parents[2]
sys.path.insert(0, str(ROOT / 'generator'))

from lubanlock import (
    analyze_assembled,
    count_escape_orders,
    solve_level,
    state_analysis,
    subset_slide_info,
)
from lubanlock.fastsolver import BitSolver, OutOfRangeError

LEVEL2_FULL_PIECES = [
    [(0, 0, 1), (0, 1, 1), (1, 1, 0), (1, 1, 1), (1, 2, 0)],
    [(0, 0, 0), (1, 0, 0), (1, 0, 1), (1, 2, 1), (2, 0, 0), (2, 1, 0), (2, 2, 0), (2, 2, 1)],
    [(0, 1, 0), (0, 2, 1), (2, 0, 1)],
]
DEADLOCK_PIECES = [
    [(0, 0, 0), (1, 1, 0), (1, 0, 1), (0, 1, 1)],
    [(1, 0, 0), (0, 1, 0), (0, 0, 1), (1, 1, 1)],
]


def _random_partition(rng, dims, k):
    cells = [
        (x, y, z)
        for x in range(dims[0]) for y in range(dims[1]) for z in range(dims[2])
    ]
    seeds = rng.sample(cells, k)
    owner = {s: i for i, s in enumerate(seeds)}
    frontier = [(s, i) for i, s in enumerate(seeds)]
    remaining = set(cells) - set(seeds)
    nbr_dirs = ((1, 0, 0), (-1, 0, 0), (0, 1, 0), (0, -1, 0), (0, 0, 1), (0, 0, -1))
    while remaining:
        rng.shuffle(frontier)
        progressed = False
        for c, i in list(frontier):
            cand = [
                (c[0] + dx, c[1] + dy, c[2] + dz)
                for dx, dy, dz in nbr_dirs
            ]
            cand = [q for q in cand if q in remaining]
            if cand:
                q = rng.choice(cand)
                owner[q] = i
                remaining.remove(q)
                frontier.append((q, i))
                progressed = True
                break
        if not progressed:
            q = next(iter(remaining))
            remaining.remove(q)
            owner[q] = rng.randrange(k)
            frontier.append((q, owner[q]))
    pieces = [[] for _ in range(k)]
    for c, i in owner.items():
        pieces[i].append(list(c))
    return pieces


class TestBitSolverReference(unittest.TestCase):
    @classmethod
    def setUpClass(cls):
        ref = json.loads((ROOT / 'reference_voxels.json').read_text(encoding='utf-8'))
        cls.pieces = [ref[k] for k in ('key', '256', '928', '824', '975', '1024')]
        cls.bs = BitSolver(cls.pieces)

    def test_assembled_info_matches(self):
        self.assertEqual(self.bs.analyze_assembled(), analyze_assembled(self.pieces))

    def test_solve_level_matches(self):
        self.assertEqual(self.bs.solve_level(), solve_level(self.pieces))

    def test_escape_orders_match(self):
        self.assertEqual(self.bs.count_escape_orders(), count_escape_orders(self.pieces))

    def test_subset_slide_info_matches(self):
        for active in ([0, 1, 2, 3, 4], [0], [1, 2, 3], [2, 4, 5]):
            self.assertEqual(
                self.bs.subset_slide_info(active),
                subset_slide_info(self.pieces, active),
            )


class TestBitSolverSynthetic(unittest.TestCase):
    def test_level2_matches(self):
        a = solve_level(LEVEL2_FULL_PIECES)
        b = BitSolver(LEVEL2_FULL_PIECES).solve_level()
        self.assertEqual(a, b)
        self.assertEqual(b.level, 2)

    def test_deadlock_raises_like_set_solver(self):
        with self.assertRaises(RuntimeError):
            solve_level(DEADLOCK_PIECES, max_depth=2, max_states=1000)
        with self.assertRaises(RuntimeError):
            BitSolver(DEADLOCK_PIECES).solve_level(max_depth=2, max_states=1000)

    def test_out_of_range(self):
        ref = json.loads((ROOT / 'reference_voxels.json').read_text(encoding='utf-8'))
        pieces = [ref[k] for k in ('key', '256', '928', '824', '975', '1024')]
        bs = BitSolver(pieces, off_pad=1)
        with self.assertRaises(OutOfRangeError):
            bs.state_info([(5, 0, 0)] + [(0, 0, 0)] * 5)
        # solve_level 遇到越界会自动加倍余量重来
        self.assertEqual(BitSolver(pieces, off_pad=1).solve_level(), solve_level(pieces))


class TestBitSolverFuzz(unittest.TestCase):
    def test_random_puzzles_match(self):
        rng = random.Random(20261217)
        checked_states = 0
        for _ in range(20):
            dims = rng.choice([(2, 2, 2), (3, 2, 2), (3, 3, 2), (2, 2, 3)])
            k = rng.randint(2, 4)
            pieces = _random_partition(rng, dims, k)
            bs = BitSolver(pieces)
            self.assertEqual(bs.analyze_assembled(), analyze_assembled(pieces))
            for _ in range(4):
                state = [
                    (rng.randint(-2, 2), rng.randint(-2, 2), rng.randint(-2, 2))
                    for _ in range(k)
                ]
                occ = set()
                legal = True
                for p, (dx, dy, dz) in zip(pieces, state):
                    moved = {(c[0] + dx, c[1] + dy, c[2] + dz) for c in p}
                    if occ & moved:
                        legal = False
                        break
                    occ |= moved
                if not legal:
                    continue
                self.assertEqual(bs.state_info(state), state_analysis(pieces, state))
                checked_states += 1
            self.assertEqual(bs.count_escape_orders(), count_escape_orders(pieces))
            try:
                ra = solve_level(pieces, max_depth=3, max_states=3000)
            except RuntimeError as e:
                ra = ('err', str(e))
            try:
                rb = bs.solve_level(max_depth=3, max_states=3000)
            except RuntimeError as e:
                rb = ('err', str(e))
            self.assertEqual(ra, rb)
        self.assertGreater(checked_states, 20)


if __name__ == '__main__':
    unittest.main(verbosity=2)
