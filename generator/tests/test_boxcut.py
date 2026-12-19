"""盒内切块路线（gen --shape free）测试：解析、三种采样器、复评链与 CLI 接入。"""
import json
import sys
import tempfile
import unittest
from contextlib import redirect_stdout
from io import StringIO
from pathlib import Path

ROOT = Path(__file__).resolve().parents[2]
sys.path.insert(0, str(ROOT / 'generator'))

from lubanlock import (  # noqa: E402
    SAMPLERS,
    assembled_cells,
    generate_boxcut,
    parse_box,
    validate_puzzle,
)
from lubanlock.boxcut import _parse_holes  # noqa: E402
from lubanlock.cli import main as cli_main  # noqa: E402
from lubanlock.disasm import Rules, disassemble_pieces  # noqa: E402
from lubanlock.exporter import count_turn_steps  # noqa: E402


def _strip_timing(puzzle):
    clone = json.loads(json.dumps(puzzle))
    clone['provenance']['generation'].pop('time_s', None)
    return json.dumps(clone, sort_keys=True)


class TestParseBox(unittest.TestCase):
    def test_accepts_string_forms_and_triples(self):
        self.assertEqual(parse_box('3x3x3'), (3, 3, 3))
        self.assertEqual(parse_box(' 4X2x3 '), (4, 2, 3))
        self.assertEqual(parse_box('4×2×3'), (4, 2, 3))
        self.assertEqual(parse_box('4*2*3'), (4, 2, 3))
        self.assertEqual(parse_box((5, 5, 5)), (5, 5, 5))
        self.assertEqual(parse_box([2, 3, 4]), (2, 3, 4))

    def test_rejects_bad_specs(self):
        for bad in ('3x3', '3x3x3x3', '', 'axbxc', '3x0x3', (3, 3), (3, 3, 3, 3),
                    (3, 3, True), 3, None, '3xx3'):
            with self.assertRaises(ValueError, msg=f'{bad!r}'):
                parse_box(bad)


class TestHolesSpec(unittest.TestCase):
    def test_auto_and_explicit(self):
        self.assertEqual(_parse_holes(None, 27, 3, auto=True), (0, 6))
        self.assertEqual(_parse_holes(None, 27, 3, auto=False), (0, 0))
        self.assertEqual(_parse_holes(2, 27, 3, auto=True), (2, 2))
        self.assertEqual(_parse_holes('1-4', 27, 3, auto=False), (1, 4))
        self.assertEqual(_parse_holes((0, 5), 27, 3, auto=False), (0, 5))

    def test_rejects_bad_holes(self):
        for bad in (-1, (2, 1), (0, 25), 'x-y', True, 1.5, (1, 2, 3)):
            with self.assertRaises(ValueError, msg=f'{bad!r}'):
                _parse_holes(bad, 27, 3, auto=False)

    def test_auto_holes_shrink_for_big_piece_count(self):
        # 2×2×2 盒切 4 件：volume=8, volume//4=2 → 0..2，且不超过 volume - pieces = 4
        self.assertEqual(_parse_holes(None, 8, 4, auto=True), (0, 2))
        # 2×2×2 盒切 8 件：volume - pieces = 0，只能挖 0 格
        self.assertEqual(_parse_holes(None, 8, 8, auto=True), (0, 0))


class TestGenerateBoxcut(unittest.TestCase):
    def test_keyed_cut_3x3x3_k3(self):
        pz, info = generate_boxcut('3x3x3', 3, seed=0, time_limit=30)
        prov = pz['provenance']
        sol = pz['solution']
        self.assertEqual(validate_puzzle(pz), [])
        self.assertEqual(pz['id'], 'gen-free-seed0-3x3x3-k3-keyed')
        self.assertEqual(len(pz['pieces']), 3)
        self.assertEqual(prov['shape'], 'free')
        self.assertEqual(prov['route'], 'boxcut')
        self.assertEqual(prov['sampler'], 'cut')
        self.assertEqual(info['sampler'], 'cut')
        self.assertEqual(prov['box'], [3, 3, 3])
        self.assertEqual(prov['k'], 3)
        self.assertEqual(prov['holes'], 0)
        self.assertIs(prov['rotate'], False)
        self.assertEqual(prov['mode'], 'keyed')
        self.assertEqual(sol['level'], 1)
        dof = pz['labels']['dof_assembled']
        movable = [pid for pid, m in dof.items() if m]
        self.assertEqual(len(movable), 1)
        self.assertTrue(any(lim is None for lim in dof[movable[0]].values()))
        self.assertEqual(count_turn_steps(pz), 0)
        self.assertTrue(sol['general']['complete'])
        self.assertIs(sol['general']['rules']['rotate'], False)
        self.assertEqual(prov['disassembly_moves'], len(prov['plan_moves']))
        self.assertTrue(all(len(p['cells']) >= 2 for p in pz['pieces']))
        self.assertEqual(sorted(prov['generation']['sizes']),
                         sorted(len(p['cells']) for p in pz['pieces']))
        self.assertEqual(prov['generation']['moves'], 'strict')

    def test_same_seed_is_reproducible(self):
        a, _ = generate_boxcut('3x3x3', 3, seed=0, time_limit=30)
        b, _ = generate_boxcut('3x3x3', 3, seed=0, time_limit=30)
        self.assertEqual(_strip_timing(a), _strip_timing(b))

    def test_proper_k2_level2_cut(self):
        pz, info = generate_boxcut('3x3x3', 2, seed=0, time_limit=30,
                                   mode='proper', min_level=2)
        prov = pz['provenance']
        sol = pz['solution']
        self.assertEqual(validate_puzzle(pz), [])
        self.assertEqual(prov['sampler'], 'cut')
        self.assertEqual(prov['mode'], 'proper')
        self.assertEqual(prov['holes'], [0, 6])
        self.assertGreaterEqual(sol['level'], 2)
        self.assertEqual(sol['escape_orders']['count'], 0)
        for moves in pz['labels']['dof_assembled'].values():
            for lim in moves.values():
                self.assertIsNotNone(lim)
        self.assertTrue(sol['general']['complete'])
        self.assertEqual(count_turn_steps(pz), 0)

    def test_proper_k3_level2_climb(self):
        pz, info = generate_boxcut('3x3x3', 3, seed=0, time_limit=60,
                                   mode='proper', min_level=2)
        prov = pz['provenance']
        sol = pz['solution']
        self.assertEqual(validate_puzzle(pz), [])
        self.assertEqual(len(pz['pieces']), 3)
        self.assertEqual(prov['sampler'], 'climb')
        self.assertEqual(prov['mode'], 'proper')
        self.assertGreaterEqual(sol['level'], 2)
        self.assertEqual(sol['escape_orders']['count'], 0)
        self.assertTrue(sol['general']['complete'])
        self.assertEqual(prov['holes'], [0, 6])

    def test_proper_l3_k2_cut_3x3x4(self):
        pz, info = generate_boxcut('3x3x4', 2, seed=0, time_limit=60,
                                   mode='proper', min_level=3)
        prov = pz['provenance']
        sol = pz['solution']
        self.assertEqual(validate_puzzle(pz), [])
        self.assertEqual(prov['sampler'], 'cut')
        self.assertEqual(prov['mode'], 'proper')
        self.assertGreaterEqual(sol['level'], 3)
        self.assertEqual(sol['escape_orders']['count'], 0)
        for moves in pz['labels']['dof_assembled'].values():
            for lim in moves.values():
                self.assertIsNotNone(lim)
        opt = sol['optimal_moves']
        self.assertEqual(len(opt), 3)
        self.assertEqual(len({m['piece'] for m in opt}), 1)  # 同件两步铺垫再脱出
        self.assertEqual([m['steps'] for m in opt], [1, 1, None])
        self.assertTrue(sol['general']['complete'])
        self.assertEqual(count_turn_steps(pz), 0)

    def test_proper_l3_k3_climb_3x3x4(self):
        pz, info = generate_boxcut('3x3x4', 3, seed=0, time_limit=60,
                                   mode='proper', min_level=3)
        prov = pz['provenance']
        sol = pz['solution']
        self.assertEqual(validate_puzzle(pz), [])
        self.assertEqual(len(pz['pieces']), 3)
        self.assertEqual(prov['sampler'], 'climb')
        self.assertEqual(prov['mode'], 'proper')
        self.assertGreaterEqual(sol['level'], 3)
        self.assertEqual(sol['escape_orders']['count'], 0)
        for moves in pz['labels']['dof_assembled'].values():
            for lim in moves.values():
                self.assertIsNotNone(lim)
        opt = sol['optimal_moves']
        self.assertEqual(len(opt), 3)
        self.assertEqual(len({m['piece'] for m in opt}), 2)  # 两件接力铺垫
        self.assertEqual([m['steps'] for m in opt], [1, 1, None])
        self.assertTrue(sol['general']['complete'])
        self.assertEqual(count_turn_steps(pz), 0)

    def test_mode_defaults_to_proper_when_level_2(self):
        pz, _ = generate_boxcut('3x3x3', 3, seed=0, time_limit=60, min_level=2)
        self.assertEqual(pz['provenance']['mode'], 'proper')
        self.assertEqual(pz['provenance']['sampler'], 'climb')

    def test_rotate_3x3x5_k3(self):
        pz, info = generate_boxcut('3x3x5', 3, seed=1, time_limit=30, rotate=True)
        prov = pz['provenance']
        sol = pz['solution']
        gen = sol['general']
        self.assertEqual(validate_puzzle(pz), [])
        self.assertEqual(prov['sampler'], 'rotor')
        self.assertIs(prov['rotate'], True)
        self.assertEqual(prov['holes'], 0)
        self.assertEqual(prov['generation']['moves'], 'rotate')
        self.assertEqual(prov['turn_play'], 0.1)
        self.assertEqual(prov['turn_gap_mm'], 1.0)
        self.assertEqual(prov['print']['clearance_mm'], 0.5)
        self.assertGreaterEqual(count_turn_steps(pz), 1)
        self.assertTrue(any(m.get('direction') == 'turn' for m in prov['plan_moves']))
        self.assertTrue(gen['complete'])
        self.assertIs(gen['rules']['rotate'], True)
        self.assertIs(gen['rules']['groups'], True)
        self.assertIs(gen['rules']['merge'], True)
        self.assertEqual(gen['rules']['goal'], 'separate')
        self.assertEqual(gen['rules']['turn_play'], 0.1)
        # 纯平移（组移动）拆不开：转动步是必需的，不是装饰
        cells = assembled_cells(pz)
        self.assertIsNone(disassemble_pieces(cells, Rules()))
        self.assertIsNotNone(disassemble_pieces(
            cells, Rules(groups=True, merge=True, rotate=True, turn_play=0.1,
                         goal='separate')))

    def test_bad_arguments(self):
        cases = (
            dict(pieces=1),
            dict(pieces=True),
            dict(rotate=True, min_piece_cells=4),
            dict(mode='keyed', min_level=2),
            dict(sampler='rotor'),
            dict(rotate=True, sampler='climb'),
            dict(sampler='climb', mode='keyed'),
            dict(sampler='nope'),
            dict(holes=-1),
            dict(turn_play=1.0),
            dict(moves='beam'),
            dict(time_limit=0),
        )
        for kw in cases:
            kw = dict(kw)
            pieces = kw.pop('pieces', 3)
            time_limit = kw.pop('time_limit', 1.0)
            with self.assertRaises(ValueError, msg=f'{kw!r}'):
                generate_boxcut('3x3x3', pieces, time_limit=time_limit, **kw)

    def test_unknown_box_rejected(self):
        with self.assertRaises(ValueError):
            generate_boxcut('3x3', 3, time_limit=1.0)

    def test_samplers_constant(self):
        self.assertEqual(SAMPLERS, ('auto', 'cut', 'rotor', 'climb'))


class TestCliFree(unittest.TestCase):
    def test_gen_free_then_verify(self):
        with tempfile.TemporaryDirectory() as tmp:
            out = Path(tmp) / 'free.json'
            buf = StringIO()
            with redirect_stdout(buf):
                rc = cli_main(['gen', '--shape', 'free', '--box', '3x3x3',
                               '--pieces', '3', '--seed', '0',
                               '--time-limit', '30', '--out', str(out)])
            text = buf.getvalue()
            self.assertEqual(rc, 0, text)
            self.assertIn('shape=free', text)
            self.assertIn('sampler=cut', text)
            self.assertIn('validate 通过', text)
            puzzle = json.loads(out.read_text(encoding='utf-8'))
            self.assertEqual(puzzle['provenance']['route'], 'boxcut')
            limit = puzzle['provenance']['print']['max_bridge_cm2']
            buf = StringIO()
            with redirect_stdout(buf):
                rc = cli_main(['verify', str(out),
                               '--max-bridge-cm2', f'{limit:.2f}'])
            self.assertEqual(rc, 0, buf.getvalue())
            self.assertIn('全部通过', buf.getvalue())

    def test_free_flags_imply_free_shape(self):
        # 不写 --shape free，只要带 free 专属开关（--box/--pieces）也走 free
        from lubanlock import cli as cli_mod
        seen = {}

        def stub(box, pieces, **kw):
            seen.update(kw, box=box, pieces=pieces)
            raise ValueError('stub')

        orig = cli_mod.generate_boxcut
        cli_mod.generate_boxcut = stub
        try:
            with redirect_stdout(StringIO()):
                rc = cli_main(['gen', '--box', '3x3x3', '--pieces', '2'])
        finally:
            cli_mod.generate_boxcut = orig
        self.assertEqual(rc, 1)
        self.assertEqual(seen['box'], '3x3x3')
        self.assertEqual(seen['pieces'], 2)

    def _cli_free_kwargs(self, flags):
        from lubanlock import cli as cli_mod
        seen = {}

        def stub(box, pieces, **kw):
            seen.update(kw, box=box, pieces=pieces)
            raise ValueError('stub')

        orig = cli_mod.generate_boxcut
        cli_mod.generate_boxcut = stub
        try:
            with redirect_stdout(StringIO()):
                rc = cli_main(['gen', '--shape', 'free', '--box', '3x3x3',
                               '--pieces', '3'] + flags)
        finally:
            cli_mod.generate_boxcut = orig
        self.assertEqual(rc, 1)
        return seen

    def test_cli_free_passes_flags(self):
        kw = self._cli_free_kwargs(['--rotate', '--turn-play', '0.2',
                                    '--holes', '0-4', '--sampler', 'rotor',
                                    '--level', '1', '--moves', 'group',
                                    '--min-piece-cells', '2', '--unique',
                                    '--time-limit', '12'])
        self.assertIs(kw['rotate'], True)
        self.assertEqual(kw['turn_play'], 0.2)
        self.assertEqual(kw['holes'], '0-4')
        self.assertEqual(kw['sampler'], 'rotor')
        self.assertEqual(kw['moves'], 'group')
        self.assertEqual(kw['min_piece_cells'], 2)
        self.assertIs(kw['require_unique'], True)
        self.assertEqual(kw['time_limit'], 12.0)

    def test_cli_free_defaults_are_auto(self):
        kw = self._cli_free_kwargs([])
        self.assertEqual(kw['sampler'], 'auto')
        self.assertEqual(kw['turn_play'], 0.1)
        self.assertIsNone(kw['holes'])
        self.assertIs(kw['rotate'], False)
        self.assertIs(kw['require_unique'], True)
        self.assertEqual(kw['moves'], 'strict')
        self.assertEqual(kw['mode'], None)
        self.assertEqual(kw['min_level'], 1)
        kw = self._cli_free_kwargs(['--no-unique'])
        self.assertIs(kw['require_unique'], False)

    def test_cli_free_requires_box_and_pieces(self):
        for flags in (['--shape', 'free'],
                      ['--shape', 'free', '--box', '3x3x3'],
                      ['--shape', 'free', '--pieces', '3']):
            buf = StringIO()
            with redirect_stdout(buf):
                rc = cli_main(['gen'] + flags)
            self.assertEqual(rc, 2, buf.getvalue())
            self.assertIn('--box', buf.getvalue())
            self.assertIn('--pieces', buf.getvalue())

    def test_cli_free_conflicts_and_unsupported(self):
        cases = (
            (['--shape', 'free', '--box', '3x3x3', '--pieces', '3',
              '--family', 'burr6'], '互斥'),
            (['--shape', 'free', '--box', '3x3x3', '--pieces', '3',
              '--multi'], '--multi'),
            (['--shape', 'free', '--box', '3x3x3', '--pieces', '3',
              '--route', 'free'], '--route'),
            (['--shape', 'free', '--box', '3x3x3', '--pieces', '3',
              '--planner', 'llm'], '--planner'),
            (['--shape', 'rods', '--box', '3x3x3'], '--box'),
            (['--family', 'burr6', '--rotate'], '--rotate'),
            (['--shape', 'rods'], '--rods'),
        )
        for flags, needle in cases:
            buf = StringIO()
            with redirect_stdout(buf):
                rc = cli_main(['gen'] + flags)
            self.assertEqual(rc, 2, f'{flags}: {buf.getvalue()}')
            self.assertIn(needle, buf.getvalue())


if __name__ == '__main__':
    unittest.main()
