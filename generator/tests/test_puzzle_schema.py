import json
import sys
import tempfile
import unittest
from pathlib import Path

ROOT = Path(__file__).resolve().parents[2]
sys.path.insert(0, str(ROOT / 'generator'))

from lubanlock import (
    SCHEMA_VERSION,
    assembled_cells,
    build_puzzle,
    load_puzzle,
    validate_puzzle,
    write_puzzle,
)

ORDER = ['256', '928', '824', '975', '1024', 'key']
PROVENANCE = {
    'kind': 'classic',
    'source': 'https://chinesejoinery.com/zh/luban-lock/',
    'reference': 'reference_voxels.json',
}


def reference_pieces():
    with open(ROOT / 'reference_voxels.json', encoding='utf-8') as f:
        vox = json.load(f)
    return [(name, vox[name]) for name in ORDER]


class TestPuzzleSchema(unittest.TestCase):
    @classmethod
    def setUpClass(cls):
        cls.source = reference_pieces()
        cls.puzzle = build_puzzle(
            cls.source, id='classic-six-piece-burr', name='六根鲁班锁（参考套件）',
            provenance=PROVENANCE,
        )

    def test_header_and_box(self):
        p = self.puzzle
        self.assertEqual(p['schema_version'], SCHEMA_VERSION)
        self.assertEqual(p['id'], 'classic-six-piece-burr')
        self.assertEqual(p['box'], {'dims': [6, 6, 6]})
        self.assertEqual([x['id'] for x in p['pieces']], ORDER)
        self.assertEqual([x['piece'] for x in p['assembled']], ORDER)

    def test_round_trip_reconstructs_cells(self):
        with tempfile.TemporaryDirectory() as tmp:
            path = Path(tmp) / 'puzzle.json'
            write_puzzle(self.puzzle, path)
            loaded = load_puzzle(path)
        self.assertEqual(loaded, self.puzzle)
        self.assertEqual(validate_puzzle(loaded), [])
        rebuilt = assembled_cells(loaded)
        for (name, original), got in zip(self.source, rebuilt):
            self.assertEqual(sorted(map(tuple, original)), sorted(got), name)

    def test_body_cells_are_normalized(self):
        for p in self.puzzle['pieces']:
            for axis in range(3):
                self.assertEqual(min(c[axis] for c in p['cells']), 0)
        # key 是 2x2x6 实心柱，平移应落在 [0,2,3]
        placement = {a['piece']: a for a in self.puzzle['assembled']}['key']
        self.assertEqual(placement, {
            'piece': 'key', 'rotation': 'identity', 'translation': [0, 2, 3],
        })

    def test_solution_block(self):
        sol = self.puzzle['solution']
        self.assertEqual(sol['level'], 1)
        self.assertEqual(sol['n_optimal'], 2)
        self.assertEqual(len(sol['optimal_moves']), 1)
        move = sol['optimal_moves'][0]
        self.assertEqual(move['piece'], 'key')
        self.assertIn(move['direction'], ('+x', '-x'))
        self.assertIsNone(move['steps'])
        eo = sol['escape_orders']
        self.assertEqual(eo['count'], 192)
        self.assertEqual(eo['piece_order_count'], 8)
        self.assertEqual(len(eo['example']), 6)
        self.assertEqual(eo['example'][0]['piece'], 'key')

    def test_labels_block(self):
        labels = self.puzzle['labels']
        self.assertEqual(labels['n_cells'], 104)
        self.assertAlmostEqual(labels['density'], 104 / 216, places=6)
        dof = labels['dof_assembled']
        self.assertEqual(dof['key'], {'+x': None, '-x': None})
        for name in ('256', '928', '824', '975', '1024'):
            self.assertEqual(dof[name], {}, name)

    def test_validate_catches_errors(self):
        bad = json.loads(json.dumps(self.puzzle))
        bad['schema_version'] = 'bad'
        self.assertTrue(any('schema_version' in e for e in validate_puzzle(bad)))

        bad = json.loads(json.dumps(self.puzzle))
        bad['assembled'][0]['translation'] = [5, 5, 5]
        self.assertTrue(validate_puzzle(bad))

        bad = json.loads(json.dumps(self.puzzle))
        bad['assembled'][0]['rotation'] = 'r90x'
        self.assertTrue(any('rotation' in e for e in validate_puzzle(bad)))


if __name__ == '__main__':
    unittest.main(verbosity=2)
