"""扩展能力测试：回溯补全、同向多件平移、争议格可空、10/11 杆新家族、LLM 辅助规划。"""
import contextlib
import io
import json
import os
import random
import sys
import tempfile
import threading
import unittest
from http.server import BaseHTTPRequestHandler, ThreadingHTTPServer
from pathlib import Path
from unittest import mock

ROOT = Path(__file__).resolve().parents[2]
sys.path.insert(0, str(ROOT / 'generator'))

from lubanlock import (
    FAMILY_BURR6,
    FAMILY_BURR9,
    FAMILY_BURR10,
    FAMILY_BURR11,
    LLMConfig,
    PlanError,
    assembled_cells,
    generate_puzzle,
    load_llm_config,
    parse_plan,
    plan_move_pieces,
    printability_ok,
    validate_puzzle,
    verify_plan,
)
from lubanlock.cli import main as cli_main
from lubanlock.generator import (
    EMPTY_OWNER,
    _apply_move_constraints,
    _plan_conflict_free,
    burr6_skeleton,
    burr9_skeleton,
    sample_plan,
)


def _plan_json(moves):
    return json.dumps({'moves': [
        {'pieces': list(g), 'direction': d,
         'steps': 'escape' if k is None else k}
        for g, d, k in moves
    ]})


class _FakeLLMHandler(BaseHTTPRequestHandler):
    def do_POST(self):
        n = int(self.headers.get('Content-Length', 0))
        body = json.loads(self.rfile.read(n).decode('utf-8'))
        self.server.requests.append({
            'path': self.path,
            'auth': self.headers.get('Authorization'),
            'body': body,
        })
        if self.server.status != 200:
            out = b'{"error": "boom"}'
            self.send_response(self.server.status)
        else:
            text = self.server.responses.pop(0) if self.server.responses else '{}'
            out = json.dumps(
                {'choices': [{'message': {'role': 'assistant', 'content': text}}]}
            ).encode('utf-8')
            self.send_response(200)
        self.send_header('Content-Type', 'application/json')
        self.send_header('Content-Length', str(len(out)))
        self.end_headers()
        self.wfile.write(out)

    def log_message(self, *args):
        pass


@contextlib.contextmanager
def _fake_llm(responses, status=200):
    srv = ThreadingHTTPServer(('127.0.0.1', 0), _FakeLLMHandler)
    srv.requests = []
    srv.responses = list(responses)
    srv.status = status
    thread = threading.Thread(target=srv.serve_forever, daemon=True)
    thread.start()
    try:
        cfg = LLMConfig(
            base_url=f'http://127.0.0.1:{srv.server_address[1]}/v1',
            model='fake-model', api_key='sk-test', timeout=10, temperature=0.0)
        yield srv, cfg
    finally:
        srv.shutdown()
        srv.server_close()


class TestPlanRules(unittest.TestCase):
    def test_group_slide_ignores_group_members(self):
        pieces = [[(0, 0, 0)], [(0, 1, 0)], [(3, 1, 0)]]
        self.assertTrue(_plan_conflict_free(pieces, [((0, 1), '+x', 2)], (5, 3, 1)))
        self.assertFalse(_plan_conflict_free(pieces, [((0, 1), '+x', 3)], (5, 3, 1)))
        # 单件 0 沿 +x 滑 3 格：y=0 车道没被 C(y=1) 挡住
        self.assertTrue(_plan_conflict_free(pieces, [((0,), '+x', 3)], (5, 3, 1)))

    def test_apply_move_constraints_multi_tighter_than_single(self):
        skel = burr6_skeleton()
        offs = [(0, 0, 0)] * skel.n
        present = set(range(skel.n))
        single = _apply_move_constraints(skel.initial_domain, skel, 0, '+x', None,
                                         offs, present)
        group = _apply_move_constraints(skel.initial_domain, skel, (0, 1), '+x', None,
                                        offs, present)
        self.assertIsNotNone(single)
        self.assertIsNotNone(group)
        self.assertNotEqual(group, skel.initial_domain)
        for c in skel.region:
            self.assertTrue(group[c] <= single[c] <= skel.initial_domain[c])

    def test_verify_plan_errors(self):
        skel = burr6_skeleton()
        domain, moves = sample_plan(random.Random(0), skel)
        got_domain, norm = verify_plan(skel, moves)
        self.assertEqual(len(norm), len(moves))
        self.assertEqual(set(got_domain), set(domain))
        with self.assertRaises(PlanError) as ctx:
            verify_plan(skel, [((0,), '+x', None)])
        self.assertIn('未脱出', str(ctx.exception))
        with self.assertRaises(PlanError) as ctx:
            verify_plan(skel, [((0,), '+x', None), ((0,), '+x', None)])
        self.assertIn('已经脱出', str(ctx.exception))
        with self.assertRaises(PlanError):
            verify_plan(skel, [((0,), 'x', None)])
        with self.assertRaises(PlanError):
            verify_plan(skel, [((0,), '+x', 0)])

    def test_verify_plan_multi_group(self):
        skel = burr6_skeleton()
        multi_plan = None
        for seed in range(20):
            sampled = sample_plan(random.Random(seed), skel, multi=True)
            if sampled is not None and any(len(g) > 1 for g, _, _ in sampled[1]):
                multi_plan = sampled[1]
                break
        self.assertIsNotNone(multi_plan)
        with self.assertRaises(PlanError):
            verify_plan(skel, multi_plan, multi=False)
        _, norm = verify_plan(skel, multi_plan, multi=True)
        self.assertTrue(any(len(g) > 1 for g, _, _ in norm))

    def test_parse_plan_cases(self):
        text = '```json\n{"moves": [\n'
        text += '  {"pieces": [3], "direction": "z-", "steps": "escape"},\n'
        text += '  {"piece": 1, "direction": "+Y", "steps": "2"}\n]}\n```'
        moves = parse_plan(text, 6, max_slide=2)
        self.assertEqual(moves, [((3,), '-z', None), ((1,), '+y', 2)])
        bare = parse_plan('[{"pieces": [0, 2], "direction": "+x", "steps": 1}]',
                          6, multi=True, max_group=3)
        self.assertEqual(bare, [((0, 2), '+x', 1)])
        bad_cases = [
            'not json at all',
            '{"moves": []}',
            '{"moves": [{"pieces": [0], "direction": "x", "steps": "escape"}]}',
            '{"moves": [{"pieces": [0], "direction": "+x", "steps": 5}]}',
            '{"moves": [{"pieces": [9], "direction": "+x", "steps": "escape"}]}',
            '{"moves": [{"pieces": [0], "direction": "+x"}]}',
            '{"moves": [{"pieces": [0, 1], "direction": "+x", "steps": 1}]}',
        ]
        for bad in bad_cases:
            with self.assertRaises(PlanError, msg=bad):
                parse_plan(bad, 6, max_slide=2)


class TestExtendedGeneration(unittest.TestCase):
    @classmethod
    def setUpClass(cls):
        cls.puzzles = {}
        for fam in (FAMILY_BURR9, FAMILY_BURR10, FAMILY_BURR11):
            cls.puzzles[fam] = generate_puzzle(
                seed=0, family=fam, completion='search', require_unique=False,
                printable=True)

    def _check_family(self, fam, n_pieces, n_cells):
        puzzle, info = self.puzzles[fam]
        self.assertEqual(validate_puzzle(puzzle), [])
        self.assertEqual(puzzle['box']['dims'], [10, 10, 10])
        self.assertEqual(len(puzzle['pieces']), n_pieces)
        pieces = assembled_cells(puzzle)
        self.assertEqual(sum(len(c) for c in pieces), n_cells)
        self.assertEqual(puzzle['solution']['level'], 1)
        prov = puzzle['provenance']
        self.assertEqual(prov['family'], fam)
        self.assertEqual(prov['completion'], 'search')
        self.assertEqual(prov['planner'], 'random')
        dof = puzzle['labels']['dof_assembled']
        movable = [pid for pid, m in dof.items() if m]
        self.assertEqual(len(movable), 1)
        self.assertEqual(len({d[1] for d in dof[movable[0]]}), 1)
        self.assertTrue(any(lim is None for lim in dof[movable[0]].values()))
        ids = [p['id'] for p in puzzle['pieces']]
        idx = {pid: i for i, pid in enumerate(ids)}
        moves = []
        for mv in prov['plan_moves']:
            group = tuple(idx[p] for p in plan_move_pieces(mv))
            steps = None if mv['steps'] == 'escape' else mv['steps']
            moves.append((group, mv['direction'], steps))
        self.assertTrue(_plan_conflict_free(pieces, moves, puzzle['box']['dims']))
        reps = info['reports']
        self.assertEqual(len(reps), n_pieces)
        for rep in reps:
            self.assertTrue(printability_ok(rep))
            self.assertEqual(rep['bridge_cm2'], 0.0)
            self.assertEqual(rep['size_mm'], [99.7, 19.7, 19.7])

    def test_burr9_search(self):
        self._check_family(FAMILY_BURR9, 9, 288)
        puzzle, _ = self.puzzles[FAMILY_BURR9]
        self.assertLessEqual(puzzle['provenance']['generation']['total']['completions'], 5)

    def test_burr10(self):
        self._check_family(FAMILY_BURR10, 10, 312)

    def test_burr11(self):
        self._check_family(FAMILY_BURR11, 11, 336)

    def test_multi_piece_moves(self):
        skel = burr6_skeleton()
        self.assertEqual(len(skel.region), 104)
        puzzle, _ = generate_puzzle(
            seed=0, family=FAMILY_BURR6, multi=True, completion='search',
            require_unique=False, printable=False)
        self.assertEqual(validate_puzzle(puzzle), [])
        self.assertEqual(puzzle['id'], 'gen-burr6-seed0-multi')
        prov = puzzle['provenance']
        self.assertTrue(prov['generation']['multi'])
        self.assertEqual(prov['generation']['max_group'], 3)
        pm = prov['plan_moves']
        multi = [mv for mv in pm if 'pieces' in mv]
        self.assertTrue(multi)
        for mv in multi:
            self.assertGreater(len(plan_move_pieces(mv)), 1)
            self.assertTrue(set(plan_move_pieces(mv)) <= {p['id'] for p in puzzle['pieces']})
        for mv in pm:
            self.assertEqual(len(plan_move_pieces(mv)) >= 1, True)
            self.assertIn('direction', mv)
            self.assertIn('steps', mv)
        ids = [p['id'] for p in puzzle['pieces']]
        idx = {pid: i for i, pid in enumerate(ids)}
        moves = []
        for mv in pm:
            group = tuple(idx[p] for p in plan_move_pieces(mv))
            steps = None if mv['steps'] == 'escape' else mv['steps']
            moves.append((group, mv['direction'], steps))
        self.assertTrue(_plan_conflict_free(assembled_cells(puzzle), moves,
                                            puzzle['box']['dims']))
        # 单件脱出序为 0（必须组步才能拆）→ 动画退回 plan_moves 倒放
        from lubanlock.exporter import _approach_animation_plan, _assembly_steps
        with self.assertRaises(ValueError):
            _approach_animation_plan(puzzle)
        anim = _assembly_steps(puzzle)
        self.assertEqual(anim['source'], 'plan')
        moved = {p for mv in pm for p in plan_move_pieces(mv)}
        self.assertEqual([ids[i] for i, _ in anim['initial']],
                         [pid for pid in ids if pid not in moved])
        self.assertTrue(any(len(st['group']) > 1
                            for st in anim['steps'] if st['kind'] == 'place'))
        offsets = {i: off for i, off in anim['initial']}
        for st in anim['steps']:
            for pos, i in enumerate(st['group']):
                if st['kind'] == 'place':
                    self.assertNotIn(i, offsets)
                    self.assertEqual(st['to'][pos], (0.0, 0.0, 0.0))
                    self.assertEqual(st['from'][pos],
                                     tuple(95.0 * v for v in st['vec']))
                else:
                    self.assertIn(i, offsets)
                offsets[i] = st['to'][pos]
        self.assertEqual(set(offsets), set(range(len(ids))))
        self.assertTrue(all(v == (0.0, 0.0, 0.0) for v in offsets.values()))

    def test_allow_empty(self):
        skel = burr9_skeleton(allow_empty=True)
        contested = [c for c in skel.region if len(skel.cover[c]) > 1]
        self.assertTrue(contested)
        for c in contested:
            self.assertIn(EMPTY_OWNER, skel.initial_domain[c])
        single = [c for c in skel.region if len(skel.cover[c]) == 1]
        for c in single:
            self.assertNotIn(EMPTY_OWNER, skel.initial_domain[c])
        solid, _ = generate_puzzle(seed=0, family=FAMILY_BURR6,
                                   require_unique=False, printable=False)
        self.assertEqual(sum(len(p['cells']) for p in solid['pieces']), 104)
        holed, _ = generate_puzzle(seed=0, family=FAMILY_BURR6, allow_empty=True,
                                   require_unique=False, printable=False)
        self.assertEqual(validate_puzzle(holed), [])
        n_cells = sum(len(p['cells']) for p in holed['pieces'])
        self.assertLess(n_cells, 104)
        self.assertTrue(holed['provenance']['generation']['allow_empty'])
        self.assertEqual(holed['id'], 'gen-burr6-seed0-empty')

    def test_bad_options(self):
        with self.assertRaises(ValueError):
            generate_puzzle(family='burr99', max_attempts=1)
        with self.assertRaises(ValueError):
            generate_puzzle(family=FAMILY_BURR6, completion='beam', max_attempts=1)
        with self.assertRaises(ValueError):
            generate_puzzle(family=FAMILY_BURR6, planner='magic', max_attempts=1)
        with self.assertRaises(ValueError):
            generate_puzzle(family=FAMILY_BURR6, multi=True, max_group=1, max_attempts=1)


class TestLLMPlanner(unittest.TestCase):
    @classmethod
    def setUpClass(cls):
        _, cls.plan_moves = sample_plan(random.Random(0), burr6_skeleton())

    def test_load_llm_config_env(self):
        env = {
            'LUBANLOCK_LLM_BASE_URL': 'http://llm.local/v1',
            'LUBANLOCK_LLM_API_KEY': 'sk-abc',
            'LUBANLOCK_LLM_MODEL': 'demo-model',
        }
        with mock.patch.dict(os.environ, env, clear=True):
            cfg = load_llm_config()
            self.assertEqual(cfg.base_url, 'http://llm.local/v1')
            self.assertEqual(cfg.api_key, 'sk-abc')
            self.assertEqual(cfg.model, 'demo-model')
            self.assertEqual(cfg.timeout, 60.0)
            override = load_llm_config(model='other', timeout=5, temperature=0.7)
            self.assertEqual(override.model, 'other')
            self.assertEqual(override.timeout, 5.0)
            self.assertEqual(override.temperature, 0.7)
        with mock.patch.dict(os.environ, {}, clear=True):
            with self.assertRaises(ValueError):
                load_llm_config()
        with mock.patch.dict(os.environ, {
                'OPENAI_BASE_URL': 'http://gw.local/v1',
                'OPENAI_API_KEY': 'sk-gw',
                'LUBANLOCK_LLM_MODEL': 'm'}, clear=True):
            cfg = load_llm_config()
            self.assertEqual(cfg.base_url, 'http://gw.local/v1')
            self.assertEqual(cfg.api_key, 'sk-gw')

    def test_generate_with_fake_llm(self):
        payload = _plan_json(self.plan_moves)
        with _fake_llm([payload]) as (srv, cfg):
            puzzle, _ = generate_puzzle(
                seed=0, planner='llm', llm_config=cfg, completion='search',
                require_unique=False, printable=False, max_attempts=1)
            self.assertEqual(len(srv.requests), 1)
        req = srv.requests[0]
        self.assertEqual(req['path'], '/v1/chat/completions')
        self.assertEqual(req['auth'], 'Bearer sk-test')
        self.assertEqual(req['body']['model'], 'fake-model')
        msgs = req['body']['messages']
        self.assertEqual([m['role'] for m in msgs], ['system', 'user'])
        self.assertIn('0:', msgs[1]['content'])
        self.assertEqual(validate_puzzle(puzzle), [])
        self.assertEqual(len(puzzle['pieces']), 6)
        prov = puzzle['provenance']
        self.assertEqual(prov['planner'], 'llm')
        self.assertEqual(prov['llm_model'], 'fake-model')
        self.assertEqual(prov['generation']['planner'], 'llm')
        self.assertEqual(len(prov['plan_moves']), len(self.plan_moves))
        self.assertEqual([m['direction'] for m in prov['plan_moves']],
                         [d for _, d, _ in self.plan_moves])
        self.assertTrue(all(m['steps'] == 'escape' for m in prov['plan_moves']))

    def test_feedback_retry(self):
        part = self.plan_moves
        bad = json.dumps({'moves': [
            {'pieces': [0], 'direction': '+x', 'steps': 'escape'},
            {'pieces': [0], 'direction': '+x', 'steps': 'escape'},
        ]})
        with _fake_llm([bad, _plan_json(part)]) as (srv, cfg):
            puzzle, _ = generate_puzzle(
                seed=0, planner='llm', llm_config=cfg, completion='search',
                require_unique=False, printable=False, max_attempts=2)
            self.assertEqual(len(srv.requests), 2)
            second_user = srv.requests[1]['body']['messages'][1]['content']
        self.assertIn('被拒绝', second_user)
        self.assertIn('已经脱出', second_user)
        self.assertEqual(validate_puzzle(puzzle), [])

    def test_cli_gen_llm(self):
        payload = _plan_json(self.plan_moves)
        with _fake_llm([payload]) as (srv, cfg):
            with tempfile.TemporaryDirectory() as tmp:
                out = Path(tmp) / 'llm.json'
                buf = io.StringIO()
                with contextlib.redirect_stdout(buf):
                    rc = cli_main([
                        'gen', '--family', 'burr6', '--planner', 'llm',
                        '--completion', 'search', '--no-unique', '--no-printable',
                        '--max-attempts', '1',
                        '--llm-base-url', cfg.base_url, '--llm-api-key', 'sk-test',
                        '--llm-model', 'fake-model', '--out', str(out),
                    ])
                self.assertEqual(rc, 0, buf.getvalue())
                self.assertIn('planner=llm(fake-model)', buf.getvalue())
                puzzle = json.loads(out.read_text(encoding='utf-8'))
                self.assertEqual(validate_puzzle(puzzle), [])

    def test_llm_http_error(self):
        with _fake_llm([], status=500) as (srv, cfg):
            with self.assertRaises(RuntimeError) as ctx:
                generate_puzzle(seed=0, planner='llm', llm_config=cfg,
                                require_unique=False, printable=False,
                                max_attempts=1)
        self.assertIn('HTTP 500', str(ctx.exception))


if __name__ == '__main__':
    unittest.main(verbosity=2)
