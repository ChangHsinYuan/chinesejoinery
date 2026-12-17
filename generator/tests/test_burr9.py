"""九杆族 burr9：10×10×10 盒、2×2×10 杆、3+4+2 错位骨架（chinesejoinery 九根锁排布）。"""
import contextlib
import io
import json
import sys
import tempfile
import unittest
from pathlib import Path

ROOT = Path(__file__).resolve().parents[2]
sys.path.insert(0, str(ROOT / 'generator'))

from lubanlock import (
    FAMILY_BURR9,
    assembled_cells,
    generate_puzzle,
    is_connected,
    piece_report,
    printability_ok,
    validate_puzzle,
)
from lubanlock.cli import main as cli_main
from lubanlock.generator import (
    BURR9_DIMS,
    BURR9_SLOTS,
    RodSkeleton,
    _plan_conflict_free,
    burr9_skeleton,
)


class TestBurr9Skeleton(unittest.TestCase):
    def test_structure(self):
        skel = burr9_skeleton()
        self.assertEqual(skel.dims, (10, 10, 10))
        self.assertEqual(skel.n, 9)
        self.assertEqual(len(skel.region), 288)
        self.assertEqual(skel.n_contested, 56)
        axes = [sum(1 for s in skel.slots if s[0] == a) for a in range(3)]
        self.assertEqual(axes, [2, 4, 3])
        for cells in skel.slot_sets:
            self.assertEqual(len(cells), 40)

    def test_custom_skeleton_same(self):
        self.assertEqual(RodSkeleton(BURR9_DIMS, BURR9_SLOTS).region, burr9_skeleton().region)

    def test_unknown_family(self):
        with self.assertRaises(ValueError):
            generate_puzzle(family='burr12', max_attempts=1)


class TestBurr9Generator(unittest.TestCase):
    @classmethod
    def setUpClass(cls):
        cls.puzzle, cls.info = generate_puzzle(
            seed=0, family=FAMILY_BURR9, require_unique=False, printable=True)

    def test_puzzle(self):
        p = self.puzzle
        self.assertEqual(validate_puzzle(p), [])
        self.assertEqual(p['box']['dims'], [10, 10, 10])
        self.assertEqual(p['id'], 'gen-burr9-seed0')
        pieces = assembled_cells(p)
        self.assertEqual(len(pieces), 9)
        self.assertEqual(sum(len(c) for c in pieces), 288)
        slots = burr9_skeleton().slot_sets
        for cells in pieces:
            self.assertTrue(is_connected(cells))
            span = sorted(max(c[a] for c in cells) - min(c[a] for c in cells) + 1
                          for a in range(3))
            self.assertLessEqual(max(span), 10)
            self.assertEqual(span[:2], [2, 2])
            self.assertTrue(any(set(cells) <= set(s) for s in slots))
        prov = p['provenance']
        self.assertEqual(prov['family'], 'burr9')
        self.assertEqual(prov['skeleton'], 'burr9')
        self.assertEqual(prov['mode'], 'keyed')
        self.assertEqual(prov['min_level'], 1)

    def test_solution(self):
        sol = self.puzzle['solution']
        self.assertEqual(sol['level'], 1)
        self.assertEqual(sol['n_optimal'], 2)
        self.assertEqual(len(sol['optimal_moves']), 1)
        self.assertIsNone(sol['optimal_moves'][0]['steps'])
        dof = self.puzzle['labels']['dof_assembled']
        movable = [pid for pid, m in dof.items() if m]
        self.assertEqual(len(movable), 1)
        moves = dof[movable[0]]
        self.assertEqual(len({d[1] for d in moves}), 1)
        self.assertTrue(all(lim is None for lim in moves.values()))
        eo = sol['escape_orders']
        self.assertGreater(eo['count'], 0)
        self.assertEqual(eo['example'][0]['piece'], movable[0])

    def test_plan_moves_valid(self):
        p = self.puzzle
        ids = [x['id'] for x in p['pieces']]
        idx = {pid: i for i, pid in enumerate(ids)}
        moves = []
        for mv in p['provenance']['plan_moves']:
            s = None if mv['steps'] == 'escape' else mv['steps']
            moves.append((idx[mv['piece']], mv['direction'], s))
        self.assertTrue(_plan_conflict_free(assembled_cells(p), moves,
                                            p['box']['dims']))

    def test_printable(self):
        reps = self.info['reports']
        self.assertEqual(len(reps), 9)
        for rep in reps:
            self.assertTrue(rep['closed'] and rep['oriented'])
            self.assertEqual(rep['bridge_cm2'], 0.0)
            self.assertGreater(rep['bed_contact_cm2'], 5.0)
            self.assertTrue(printability_ok(rep))
            self.assertEqual(rep['size_mm'], [99.7, 19.7, 19.7])

    def test_eroded_grid_long_rod(self):
        bar = [(x, y, z) for x in range(10) for y in range(2) for z in range(2)]
        rep = piece_report(bar, 10.0, 0.15)
        self.assertTrue(rep['closed'] and rep['oriented'])
        self.assertEqual(rep['size_mm'], [99.7, 19.7, 19.7])
        self.assertEqual(rep['volume_cm3'], 38.69)
        self.assertEqual(rep['bridge_cm2'], 0.0)

    def test_cli_gen_burr9(self):
        with tempfile.TemporaryDirectory() as tmp:
            out = Path(tmp) / 'b9.json'
            buf = io.StringIO()
            with contextlib.redirect_stdout(buf):
                rc = cli_main(['gen', '--family', 'burr9', '--seed', '0',
                               '--no-unique', '--out', str(out)])
            self.assertEqual(rc, 0, buf.getvalue())
            self.assertIn('gen-burr9-seed0', buf.getvalue())
            self.assertIn('99.7×19.7×19.7 mm', buf.getvalue())
            puzzle = json.loads(out.read_text(encoding='utf-8'))
            self.assertEqual(validate_puzzle(puzzle), [])


if __name__ == '__main__':
    unittest.main(verbosity=2)
