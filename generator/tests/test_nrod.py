"""通用 N 杆生成测试：库内杆数派发、structured/free 两条路线、CLI 开关与产物校验。"""
import json
import random
import sys
import tempfile
import unittest
from contextlib import redirect_stdout
from io import StringIO
from pathlib import Path

ROOT = Path(__file__).resolve().parents[2]
sys.path.insert(0, str(ROOT / 'generator'))

from lubanlock import (  # noqa: E402
    KNOWN_RODS,
    ROUTES,
    generate_nrod,
    generate_puzzle,
    validate_puzzle,
)
from lubanlock.cli import main as cli_main  # noqa: E402
from lubanlock.nrod import (  # noqa: E402
    RodSkeleton,
    _boxes_for,
    _candidate_splits,
    _keyed_terms,
    _MIN_PIECE_CELLS,
    _score_layout,
    _slots_from_layout,
    _strict_eval,
    _structured_Ls,
    _structured_layouts,
    _structured_splits,
    _UNIQUE_MAX_RODS,
)


def _strip_timing(puzzle):
    """去掉实测耗时字段，其余应与同 seed 的另一次生成完全一致。"""
    clone = json.loads(json.dumps(puzzle))
    clone['provenance']['generation'].pop('time_s', None)
    return json.dumps(clone, sort_keys=True)


class TestKnownRodsDispatch(unittest.TestCase):
    def test_known_rods_call_library_generator(self):
        for rods in sorted(KNOWN_RODS):
            family = KNOWN_RODS[rods]
            if rods != 6:  # 6 杆 0.6 s，其余族留给 test_extended 的既有耗时预算
                continue
            a, _ = generate_nrod(rods, seed=0)
            b, _ = generate_puzzle(seed=0, family=family)
            self.assertEqual(a, b)
            self.assertEqual(a['provenance']['family'], family)
            self.assertNotIn('route', a['provenance'])

    def test_known_rods_reject_explicit_route(self):
        for route in ('structured', 'free'):
            with self.assertRaises(ValueError):
                generate_nrod(9, route=route)

    def test_bad_arguments(self):
        with self.assertRaises(ValueError):
            generate_nrod(3)
        with self.assertRaises(ValueError):
            generate_nrod(True)
        with self.assertRaises(ValueError):
            generate_nrod(8, route='random')
        with self.assertRaises(ValueError):
            generate_nrod(8, time_limit=0)
        with self.assertRaises(ValueError):
            generate_nrod(8, min_piece_cells=-1)
        with self.assertRaises(ValueError):
            generate_nrod(8, min_piece_cells='4')
        with self.assertRaises(ValueError):
            generate_nrod(6, min_piece_cells=4)


class TestMinPieceCells(unittest.TestCase):
    """复评门槛：只剩一两格的碎件先拒收，别浪费求解器时间，也别印出一坨捏不住的东西。"""

    TINY = [[(0, 0, 0)], [(1, 0, 0), (1, 0, 1)]]

    def test_constant_is_one_full_cross_section(self):
        self.assertEqual(_MIN_PIECE_CELLS, 4)

    def test_tiny_piece_rejected_before_solver(self):
        got = _strict_eval(self.TINY, require_unique=False, max_bridge_cm2=None,
                           min_piece_cells=_MIN_PIECE_CELLS)
        self.assertEqual(got, (None, 'tiny_piece', {'min_cells': 1}))

    def test_gate_disabled_reports_other_reason(self):
        _result, reason, _metrics = _strict_eval(
            self.TINY, require_unique=False, max_bridge_cm2=None, min_piece_cells=0)
        self.assertNotEqual(reason, 'tiny_piece')

    def _cells_seen(self, rods, **kw):
        from lubanlock import nrod as nrod_mod
        seen = {}

        def fake(n, rng, stats, deadline, strict_cfg, **kwargs):
            seen['min_piece_cells'] = strict_cfg['min_piece_cells']
            return None

        orig = nrod_mod._search_structured
        nrod_mod._search_structured = fake
        try:
            with self.assertRaises(RuntimeError):
                generate_nrod(rods, seed=0, route='structured', time_limit=5.0, **kw)
        finally:
            nrod_mod._search_structured = orig
        return seen['min_piece_cells']

    def test_default_gate_applies_on_generic_route(self):
        self.assertEqual(self._cells_seen(13), _MIN_PIECE_CELLS)

    def test_explicit_gate_and_disable(self):
        self.assertEqual(self._cells_seen(13, min_piece_cells=6), 6)
        self.assertEqual(self._cells_seen(13, min_piece_cells=0), 0)

    def test_gate_recorded_in_provenance(self):
        puzzle = generate_nrod(7, seed=0, route='structured', time_limit=60.0,
                               require_unique=False, min_piece_cells=3)[0]
        gen = puzzle['provenance']['generation']
        self.assertEqual(gen['min_piece_cells'], 3)
        self.assertGreaterEqual(min(gen['sizes']), 3)


class TestStructuredGeometry(unittest.TestCase):
    def test_splits_only_allow_odd_nx_on_even_L(self):
        self.assertEqual(_structured_splits(8, 5), [(4, 2, 2), (2, 3, 3)])
        self.assertEqual(_structured_splits(7, 5), [])
        self.assertEqual(_structured_splits(7, 6),
                         [(5, 1, 1), (3, 2, 2), (1, 3, 3)])
        self.assertEqual(_structured_Ls(7), [6, 7])
        self.assertEqual(_structured_Ls(12), [5, 6])

    def test_layout_score_matches_skeleton_counts(self):
        layouts = _structured_layouts(8, 5, random.Random(0))
        layouts.sort(key=lambda item: item[0])
        score, split, xl, yl, contested = layouts[0]
        self.assertEqual(sum(split), 8)
        sk = RodSkeleton((5, 5, 5), _slots_from_layout(5, xl, yl))
        self.assertEqual(len(sk.region), score[0])
        self.assertEqual(sk.n_contested, contested)
        self.assertEqual(_score_layout(5, xl, yl), (score, contested))

    def test_keyed_terms_are_nonempty(self):
        layouts = _structured_layouts(8, 5, random.Random(0))
        layouts.sort(key=lambda item: item[0])
        _score, _split, xl, yl, _contested = layouts[0]
        sk = RodSkeleton((5, 5, 5), _slots_from_layout(5, xl, yl))
        terms = _keyed_terms(sk)
        self.assertTrue(terms)
        for key_idx, dname, ep, clauses in terms[:3]:
            self.assertGreater(len(ep), 0)
            # 阻塞子句：非 key 件 6 个方向各一条，key 沿逃逸轴只留垂直 4 个方向
            self.assertEqual(len(clauses), 6 * sk.n - 2)
            self.assertTrue(all(len(wit) for _piece, wit in clauses))


class TestFreeGeometry(unittest.TestCase):
    def test_boxes_and_splits(self):
        boxes = _boxes_for(8)
        self.assertEqual(len(boxes), 7)
        self.assertTrue(all(min(d) >= 5 for d in boxes))
        splits = _candidate_splits(8, (5, 5, 5))
        self.assertEqual(len(splits), 12)
        self.assertTrue(all(sum(s) == 8 for s in splits))
        self.assertNotIn((5, 2, 1), splits)  # x 向 5 根超过 5×5×5 的轴向容量 4


class TestGeneratedPuzzles(unittest.TestCase):
    @classmethod
    def setUpClass(cls):
        cls.eight = generate_nrod(8, seed=0, route='structured', time_limit=60.0)[0]
        cls.eight_free = generate_nrod(8, seed=0, route='free', time_limit=90.0)[0]

    def _assert_valid(self, puzzle, rods, route):
        prov = puzzle['provenance']
        self.assertEqual(validate_puzzle(puzzle), [])
        self.assertEqual(len(puzzle['pieces']), rods)
        self.assertEqual(prov['family'], f'burr{rods}')
        self.assertEqual(prov['mode'], 'keyed')
        self.assertEqual(prov['route'], route)
        self.assertEqual(sum(prov['split']), rods)
        self.assertEqual(len(prov['slots']), rods)
        self.assertEqual(prov['union'], sum(len(p['cells']) for p in puzzle['pieces']))
        movable = [pid for pid, moves in puzzle['labels']['dof_assembled'].items() if moves]
        self.assertEqual(len(movable), 1, f'keyed 锁应恰有一件可动：{movable}')
        self.assertGreaterEqual(puzzle['solution']['level'], 1)
        self.assertGreaterEqual(prov['disassembly_moves'], rods)
        for rep in prov['printability'].values():
            self.assertTrue(rep['closed'] and rep['oriented'])
            self.assertGreater(rep['volume_cm3'], 0)

    def test_structured_eight_rods(self):
        self._assert_valid(self.eight, 8, 'structured')

    def test_free_route_eight_rods(self):
        self._assert_valid(self.eight_free, 8, 'free')

    def test_same_seed_is_reproducible(self):
        again = generate_nrod(8, seed=0, route='structured', time_limit=60.0)[0]
        self.assertEqual(_strip_timing(self.eight), _strip_timing(again))

    def test_no_unique_still_valid(self):
        puzzle = generate_nrod(7, seed=0, route='structured', time_limit=60.0,
                               require_unique=False)[0]
        self.assertEqual(validate_puzzle(puzzle), [])
        self.assertEqual(len(puzzle['pieces']), 7)

    def test_require_unique_written_to_provenance(self):
        gen = self.eight['provenance']['generation']
        self.assertIs(gen['require_unique'], True)

    def _unique_seen(self, rods, **kw):
        """把搜索入口换成假实现，只读它拿到的 strict_cfg，不真的搜。"""
        from lubanlock import nrod as nrod_mod
        seen = {}

        def fake(n, rng, stats, deadline, strict_cfg, **kwargs):
            seen['require_unique'] = strict_cfg['require_unique']
            return None

        orig = nrod_mod._search_structured
        nrod_mod._search_structured = fake
        try:
            with self.assertRaises(RuntimeError):
                generate_nrod(rods, seed=0, route='structured', time_limit=5.0, **kw)
        finally:
            nrod_mod._search_structured = orig
        return seen['require_unique']

    def test_unique_default_follows_rod_count(self):
        self.assertEqual(_UNIQUE_MAX_RODS, 12)
        for rods in (8, 12):
            self.assertTrue(self._unique_seen(rods), f'{rods} 杆默认应要求唯一装配')
        for rods in (13, 15):
            self.assertFalse(self._unique_seen(rods), f'{rods} 杆默认应不要求唯一装配')

    def test_explicit_require_unique_overrides_default(self):
        self.assertTrue(self._unique_seen(13, require_unique=True))
        self.assertFalse(self._unique_seen(8, require_unique=False))


class TestCli(unittest.TestCase):
    def test_gen_rods_then_verify(self):
        with tempfile.TemporaryDirectory() as tmp:
            out = Path(tmp) / 'lock.json'
            buf = StringIO()
            with redirect_stdout(buf):
                rc = cli_main(['gen', '--rods', '8', '--seed', '3',
                               '--time-limit', '60', '--out', str(out)])
            text = buf.getvalue()
            self.assertEqual(rc, 0, text)
            self.assertIn('route=structured', text)
            self.assertIn('唯一装配：已要求', text)
            puzzle = json.loads(out.read_text(encoding='utf-8'))
            limit = puzzle['provenance']['print']['max_bridge_cm2']
            buf = StringIO()
            with redirect_stdout(buf):
                rc = cli_main(['verify', str(out),
                               '--max-bridge-cm2', f'{limit:.2f}'])
            self.assertEqual(rc, 0, buf.getvalue())
            self.assertIn('全部通过', buf.getvalue())

    def test_gen_rods_rejects_unsupported_flags(self):
        buf = StringIO()
        with redirect_stdout(buf):
            rc = cli_main(['gen', '--rods', '8', '--level', '2', '--multi'])
        self.assertEqual(rc, 2)
        self.assertIn('--level', buf.getvalue())
        self.assertIn('--multi', buf.getvalue())

    def test_family_and_rods_are_exclusive(self):
        with self.assertRaises(SystemExit):
            with redirect_stdout(StringIO()):
                cli_main(['gen', '--family', 'burr6', '--rods', '8'])

    def test_unique_flags_are_exclusive(self):
        with self.assertRaises(SystemExit):
            with redirect_stdout(StringIO()):
                cli_main(['gen', '--rods', '13', '--unique', '--no-unique'])

    def _cli_nrod_kwargs(self, rods, flags):
        """拦下 generate_nrod，只看 CLI 传出的关键字参数，不真的搜索。"""
        from lubanlock import cli as cli_mod
        seen = {}

        def stub(n, **kw):
            seen.update(kw)
            raise ValueError('stub')

        orig = cli_mod.generate_nrod
        cli_mod.generate_nrod = stub
        try:
            with redirect_stdout(StringIO()):
                rc = cli_main(['gen', '--rods', str(rods)] + flags)
        finally:
            cli_mod.generate_nrod = orig
        self.assertEqual(rc, 1)
        return seen

    def test_cli_unique_flags_are_tristate(self):
        kw = self._cli_nrod_kwargs(13, [])
        self.assertIsNone(kw['require_unique'])
        self.assertIsNone(kw['min_piece_cells'])
        self.assertIs(self._cli_nrod_kwargs(13, ['--unique'])['require_unique'], True)
        self.assertIs(self._cli_nrod_kwargs(8, ['--no-unique'])['require_unique'], False)

    def test_cli_min_piece_cells_is_passed(self):
        self.assertEqual(self._cli_nrod_kwargs(13, ['--min-piece-cells', '6'])
                         ['min_piece_cells'], 6)
        self.assertEqual(self._cli_nrod_kwargs(13, ['--min-piece-cells', '0'])
                         ['min_piece_cells'], 0)

    def test_library_rods_reject_min_piece_cells(self):
        for flags in (['--family', 'burr6'], ['--rods', '6']):
            buf = StringIO()
            with redirect_stdout(buf):
                rc = cli_main(['gen'] + flags + ['--min-piece-cells', '4'])
            self.assertEqual(rc, 2, buf.getvalue())
            self.assertIn('min-piece-cells', buf.getvalue())

    def test_unknown_route_reaches_generator_error(self):
        buf = StringIO()
        with redirect_stdout(buf):
            rc = cli_main(['gen', '--rods', '9', '--route', 'free'])
        self.assertEqual(rc, 1)
        self.assertIn('built-in family', buf.getvalue())


class TestRoutesConstant(unittest.TestCase):
    def test_routes(self):
        self.assertEqual(ROUTES, ('auto', 'structured', 'free'))


if __name__ == '__main__':
    unittest.main()
