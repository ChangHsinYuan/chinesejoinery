"""通用拆解引擎 lubanlock.disasm 的测试。

四条主线：
1. 严格口径（Rules.strict()）必须与 v1.0 的 solve_level 逐项一致——这是「不破坏现有代码」的证据；
2. BurrTools 口径（组移动 / case 99 合并 / 分离递归）只能在严格口径之上放宽，不能收紧；
3. 拆解树结构合法：每片叶子恰好覆盖每件一次；
4. case 3（换朝向）：引擎靠「扫掠格集合不相交」放行，这里用完全不相干的连续采样逐步复核。
"""
import sys
import unittest
from pathlib import Path

ROOT = Path(__file__).resolve().parents[2]
sys.path.insert(0, str(ROOT / 'generator'))
sys.path.insert(0, str(Path(__file__).resolve().parent))

from lubanlock import solve_level
from lubanlock.disasm import (
    Board,
    Move,
    OutOfRangeError,
    Rules,
    disassemble,
    first_separation,
    solve,
)
from lubanlock.pieces import QUARTER_TURNS, normalize_cells, turn_cells, turn_swept_cells
from lubanlock.puzzle import assembled_cells, load_puzzle
from ref_geometry import turn_is_clear

ORDER = ['256', '928', '824', '975', '1024', 'key']
KEY = ORDER.index('key')

# 随机搜索得到的 level-2 例子（与 tests/test_solver_synthetic.py 同一份几何）
LEVEL2_PIECES = [
    [(1, 0, 1), (1, 1, 0), (1, 1, 1), (2, 2, 0)],
    [(0, 0, 0), (0, 1, 1), (1, 0, 0), (1, 2, 0), (2, 0, 0), (2, 1, 0), (2, 2, 1)],
    [(0, 1, 0), (0, 2, 1), (2, 0, 1)],
]

# 2×2×2 按奇偶分块：六向全封死，组移动也带不动（组外没有件可撞，但两件互相咬死）
DEADLOCK_PIECES = [
    [(0, 0, 0), (1, 1, 0), (1, 0, 1), (0, 1, 1)],
    [(1, 0, 0), (0, 1, 0), (0, 0, 1), (1, 1, 1)],
]

# 随机搜索（seed 7，4000 副）得到的三副「单件口径彻底动不了、组移动一步就散」的拼图。
# 严格口径下 root 状态的合法单件步数为 0，所以 explored=1 即穷尽。
GROUP_ONLY = [
    [
        [(0, 2, 2), (2, 0, 1), (2, 1, 2), (2, 2, 1)],
        [(0, 0, 2), (0, 1, 2), (1, 0, 0), (2, 1, 1)],
        [(0, 1, 1), (1, 0, 1), (1, 1, 1), (1, 1, 2)],
        [(0, 0, 1), (1, 0, 2), (1, 2, 2), (2, 2, 2)],
    ],
    [
        [(0, 1, 1), (1, 0, 0), (1, 2, 0), (2, 0, 2)],
        [(1, 0, 2), (1, 1, 0), (2, 1, 1), (2, 2, 0)],
        [(0, 1, 0), (0, 2, 2), (1, 2, 1), (2, 0, 0)],
        [(0, 2, 0), (1, 0, 1), (1, 1, 1), (1, 2, 2)],
    ],
    [
        [(0, 1, 1), (2, 0, 0), (2, 1, 2), (2, 2, 1)],
        [(0, 1, 2), (1, 0, 0), (1, 1, 1), (1, 1, 2)],
        [(0, 2, 2), (1, 0, 2), (1, 1, 0), (2, 2, 2)],
        [(0, 0, 1), (0, 1, 0), (1, 0, 1), (2, 1, 0)],
    ],
]

STRICT = Rules.strict()
GROUPS = Rules()

# 手搓的「必须转一下」场景：杆 A（3 格，沿 z）被笼子 B 六向封死——严格口径下 root 状态
# 一个合法移动都没有（explored=1 即穷尽），开着组移动+合并但不许转也拆不开。
# 机关在 z=1 那一层：笼子挡 ±y 用的格子是 (0,-1,0) 和 (0,1,2)，而 A 绕 x 转 90° 需要的
# 格子是 (0,±1,1)、(0,1,0)、(0,-1,2)——「平移要一整条直廊、转动只要一个拐角」的差集。
# 转完杆身躺进 y 向，就能沿 +y 抽出。实测 play=0.03 还转不动，≥0.08 才有第一步转动。
TURN_ROD = [(0, 0, 0), (0, 0, 1), (0, 0, 2)]
TURN_CAGE = [(-1, 0, 1), (-1, 0, 0), (-1, 0, -1), (0, 0, -1), (1, 0, -1), (1, 0, 0),
             (1, 0, 1), (0, -1, -1), (0, -1, 0), (0, 1, 3), (0, 0, 3), (0, 1, 2),
             (1, 0, 2), (1, 0, 3)]
TURN_SCENE = [TURN_ROD, TURN_CAGE]
NO_ROT = Rules(groups=False, merge=False, rotate=False, goal='separate')


def rot_rules(play=0.2, **kw):
    kw.setdefault('groups', False)
    kw.setdefault('merge', False)
    kw.setdefault('goal', 'separate')
    return Rules(rotate=True, turn_play=play, **kw)


def reachable_turns(board, rules, max_states=3000):
    """BFS 一遍，收集 (状态, 转动步)——给逐步审计用。"""
    seen = {board.init_state}
    frontier = [board.init_state]
    found = []
    while frontier and len(seen) < max_states:
        nxt = []
        for st in frontier:
            for mv in board.moves(st, rules):
                if mv.turn:
                    found.append((st, mv))
                ns = board.apply(st, mv)
                if ns not in seen:
                    seen.add(ns)
                    nxt.append(ns)
        frontier = nxt
    return found



def reference_six():
    import json
    with open(ROOT / 'reference_voxels.json', encoding='utf-8') as f:
        vox = json.load(f)
    return [vox[name] for name in ORDER]


def leaves(node, acc=None):
    """拆解树所有叶子上的原始件号。"""
    acc = [] if acc is None else acc
    if node.left is None and node.right is None:
        acc.extend(node.ids)
    else:
        for child in (node.left, node.right):
            if child is not None:
                leaves(child, acc)
    return acc


def example_puzzles():
    for path in sorted((ROOT / 'generator' / 'examples').glob('*/puzzle.json')):
        puzzle = load_puzzle(path)
        yield path.parent.name, assembled_cells(puzzle), puzzle


class TestRules(unittest.TestCase):
    def test_strict_is_the_v1_model(self):
        self.assertEqual(STRICT, Rules(groups=False, merge=False, rotate=False, goal='escape'))

    def test_rotation_defaults_to_off(self):
        """与 BurrTools 一致：GUI/CLI/Python 都把转动当可选项，默认关。"""
        self.assertFalse(Rules().rotate)
        self.assertFalse(Rules.strict().rotate)
        self.assertEqual(Rules().turn_play, 0.0)

    def test_turn_play_must_be_a_fraction(self):
        with self.assertRaises(ValueError):
            Rules(turn_play=1.0)
        with self.assertRaises(ValueError):
            Rules(turn_play=-0.01)

    def test_unknown_goal_rejected(self):
        with self.assertRaises(ValueError):
            Rules(goal='explode')


class TestRotation(unittest.TestCase):
    """case 3（绕轴换朝向）：只放宽不收紧 + 每一步转动都从几何重新审计一遍。"""

    def assert_turn_sound(self, board, state, mv, play):
        p, r_from, r_to, axis, sense, pivot2, drel = mv.turn[0]
        self.assertEqual(mv.direction, 'turn')
        self.assertEqual(len(mv.turn), 1)
        self.assertEqual((mv.slides, mv.removed, mv.steps), ((), (), 0))
        src = board.cells_at(state, p)
        self.assertEqual(state[p][0], r_from)
        nxt = board.apply(state, mv)
        got = board.cells_at(nxt, p)
        # 1) 状态里的 (r, 偏移) 与矩阵算出的格集合必须一致
        want = frozenset(turn_cells(src, QUARTER_TURNS[axis][sense], pivot2))
        self.assertEqual(got, want)
        self.assertEqual(board.orient_of[p][normalize_cells(got)], r_to)
        mn = tuple(min(q[a] for q in want) for a in range(3))
        off = nxt[p][1:]
        self.assertEqual(mn, tuple(board.box_lo[p][r_to][a] + off[a] for a in range(3)))
        self.assertEqual(tuple(state[p][a + 1] + drel[a] for a in range(3)), off)
        # 2) 绕轴转动不改沿轴坐标，格数也不变
        self.assertEqual(sorted(q[axis] for q in src), sorted(q[axis] for q in got))
        self.assertEqual(len(src), len(got))
        # 3) 其余件一动不动
        for q in board.alive(state):
            if q != p:
                self.assertEqual(board.cells_at(nxt, q), board.cells_at(state, q))
        others = [cell for q in board.alive(state) if q != p
                  for cell in board.cells_at(state, q)]
        # 4) 引擎靠「扫掠格集合 ∩ 别的件 = ∅」放行，这里换成位掩码无关的算法再判一次
        sw = set(turn_swept_cells(src, axis, sense, pivot2, play))
        self.assertFalse(set(others) & sw, sorted(set(others) & sw))
        self.assertTrue(turn_is_clear(sorted(src), others, axis, sense, pivot2, play))

    def test_groups_and_merge_without_rotation_leave_it_deadlocked(self):
        self.assertIsNone(first_separation(Board.from_pieces(TURN_SCENE), NO_ROT,
                                           max_depth=8)[0])
        _b, sep = solve(TURN_SCENE, Rules(rotate=False), max_depth=8)
        self.assertIsNone(sep)

    def test_rotation_opens_the_scene(self):
        _b, sep = solve(TURN_SCENE, rot_rules(0.2), max_depth=8)
        self.assertIsNotNone(sep)
        path = sep.flat_path()
        self.assertEqual(len(path), 2)
        self.assertTrue(path[0].turn, '第一步必须是换朝向')
        self.assertEqual(path[0].movers, (0,))
        self.assertTrue(path[1].removed)
        self.assertEqual(path[1].direction, '+y')
        self.assertEqual(sep.sum_moves(), 2)

    def test_tighter_clearance_never_adds_turns(self):
        board = Board.from_pieces(TURN_SCENE, twist=True, off_pad=16)
        counts = [len([m for m in board.moves(board.init_state, rot_rules(p)) if m.turn])
                  for p in (0.0, 0.03, 0.1, 0.2, 0.3, 0.5)]
        self.assertEqual(counts[0], 0)
        self.assertEqual(counts, sorted(counts), counts)
        self.assertEqual(first_separation(board, rot_rules(0.03), max_depth=8)[0], None)

    def test_rotate_never_drops_a_translational_move(self):
        def sig(moves):
            return {(m.slides, m.removed, m.direction, m.steps) for m in moves if not m.turn}

        for name, cells, _p in example_puzzles():
            if len(cells) > 7:        # 12 杆以上的转动枚举太慢，小样例外另有全量测试覆盖
                continue
            with self.subTest(name):
                plain = Board.from_pieces(cells)
                twist = Board.from_pieces(cells, twist=True)
                off = plain.moves(plain.init_state, Rules(rotate=False))
                on = twist.moves(twist.init_state, Rules(rotate=True, turn_play=0.2))
                self.assertEqual(sig(off), sig(on))

    def test_turn_moves_are_never_merged_or_grouped(self):
        board = Board.from_pieces(TURN_SCENE, twist=True, off_pad=16)
        wide = Rules(groups=True, merge=True, rotate=True, turn_play=0.3, goal='separate')
        for mv in board.moves(board.init_state, wide):
            if mv.turn:
                self.assertEqual(len(mv.turn), 1)
                self.assertFalse(mv.slides)
                self.assertFalse(mv.removed)
                self.assertEqual(len(mv.movers), 1)

    def test_audit_every_turn_move_of_the_scene(self):
        """把可达状态里**每一步**转动都从连续几何重判一遍，不留抽样余地。

        状态预算要压住：实测 cap=400 会吐出 60646 步转动，按相对位形去重还剩
        56866 种（杆子每挪一格都算一种），逐步复核 25ms 一步 = 8 分钟。这里取
        cap=120（410 步，约 15 秒），机关本身在前几十个状态里就已经全走到了。
        """
        board = Board.from_pieces(TURN_SCENE, twist=True, off_pad=6)
        rules = rot_rules(0.3)
        found = reachable_turns(board, rules, max_states=120)
        self.assertGreaterEqual(len(found), 100, len(found))
        for state, mv in found:
            self.assert_turn_sound(board, state, mv, 0.3)

    def test_tree_carries_turn_steps_in_its_counts(self):
        _b, sep = solve(TURN_SCENE, rot_rules(0.2), max_depth=8)
        labels = [m.label() for m in sep.all_steps()]
        self.assertIn('绕', labels[0])
        self.assertEqual(sep.moves_text().split('.')[0], '2')

    def test_all_shipped_examples_keep_level_with_rotation_off(self):
        """开 rotate 之前先把「关 rotate」的全量口径钉住：示例的 level/n_optimal 不许动。"""
        for name, cells, puzzle in example_puzzles():
            with self.subTest(name):
                board = Board.from_pieces(cells, twist=True)
                path, stats = first_separation(board, STRICT)
                self.assertEqual(len(path), puzzle['solution']['level'])
                self.assertEqual(stats['n_optimal'], puzzle['solution']['n_optimal'])


class TestStrictParity(unittest.TestCase):
    """严格口径必须复现 v1.0 的 level 与 n_optimal。"""

    def test_reference_six_piece_lock(self):
        board = Board.from_pieces(reference_six())
        path, stats = first_separation(board, STRICT)
        self.assertEqual(len(path), 1)
        self.assertEqual(stats['n_optimal'], 2)
        self.assertEqual(stats['explored'], 1)
        mv = path[0]
        self.assertEqual(mv.removed, (KEY,))
        self.assertIn(mv.direction, ('+x', '-x'))
        self.assertTrue(mv.steps == 0)

    def test_level_two_example(self):
        board = Board.from_pieces(LEVEL2_PIECES)
        path, stats = first_separation(board, STRICT)
        self.assertEqual([m.label() for m in path], ['2 +y 1', '2 抽出（+z）'])
        self.assertEqual(stats['n_optimal'], 1)

    def test_deadlock_has_no_move(self):
        board = Board.from_pieces(DEADLOCK_PIECES)
        self.assertEqual(board.moves(board.init_state, STRICT), [])
        path, stats = first_separation(board, STRICT, max_depth=2, max_states=1000)
        self.assertIsNone(path)
        self.assertEqual(stats['explored'], 1)

    def test_all_shipped_examples_match_puzzle_json(self):
        for name, cells, puzzle in example_puzzles():
            with self.subTest(name):
                board = Board.from_pieces(cells)
                path, stats = first_separation(board, STRICT)
                recorded = puzzle['solution']
                self.assertIsNotNone(path)
                self.assertEqual(len(path), recorded['level'])
                self.assertEqual(stats['n_optimal'], recorded['n_optimal'])

    def test_all_shipped_examples_match_solver_module(self):
        for name, cells, _puzzle in example_puzzles():
            with self.subTest(name):
                expected = solve_level(cells).level
                board = Board.from_pieces(cells)
                path, _stats = first_separation(board, STRICT)
                self.assertEqual(len(path), expected)


class TestGroupMoves(unittest.TestCase):
    def test_group_rules_never_harder_than_strict(self):
        for name, cells, _puzzle in example_puzzles():
            with self.subTest(name):
                board = Board.from_pieces(cells)
                sp, _ = first_separation(board, STRICT)
                gp, _ = first_separation(board, GROUPS)
                self.assertIsNotNone(gp)
                self.assertLessEqual(len(gp), len(sp))

    def test_group_only_puzzles(self):
        for i, pieces in enumerate(GROUP_ONLY):
            with self.subTest(i):
                board = Board.from_pieces(pieces)
                self.assertEqual(board.moves(board.init_state, STRICT), [])
                sp, _ = first_separation(board, STRICT, max_depth=8, max_states=400_000)
                self.assertIsNone(sp)
                gp, _ = first_separation(board, GROUPS, max_depth=8, max_states=400_000)
                self.assertIsNotNone(gp)
                self.assertTrue(gp[-1].removed)

    def test_multi_route_lock_needs_groups(self):
        """generated_burr6_multi_seed0 的出厂计划第 2 步同时抽 3 件。"""
        for name, cells, puzzle in example_puzzles():
            if name != 'generated_burr6_multi_seed0':
                continue
            self.assertEqual(puzzle['solution']['escape_orders']['count'], 0)
            strict = disassemble(Board.from_pieces(cells), STRICT)
            groups = disassemble(Board.from_pieces(cells), GROUPS)
            self.assertIsNone(strict)
            self.assertIsNotNone(groups)
            break
        else:
            self.fail('example not found')

    def test_escape_goal_refuses_group_removal(self):
        board = Board.from_pieces(GROUP_ONLY[0])
        goal_only = Rules(groups=True, merge=False, goal='escape')
        path, _ = first_separation(board, goal_only, max_depth=8, max_states=400_000)
        self.assertIsNone(path)

    def test_group_size_is_capped(self):
        board = Board.from_pieces(GROUP_ONLY[0])
        narrow = Rules(group_fraction=0.25)   # 4 件 → 上限 1 件，等同禁用组移动
        wide = Rules(group_fraction=0.5)      # 4 件 → 上限 2 件
        self.assertEqual(board.moves(board.init_state, narrow), [])
        self.assertTrue(any(mv.removed and len(mv.removed) == 2
                            for mv in board.moves(board.init_state, wide)))


class TestMergeMoves(unittest.TestCase):
    def test_case99_pairs_two_independent_slides(self):
        # 三件在一条线上隔开摆放：0 号和 1 号各自能沿 +x 走 1 格，互不依赖
        board = Board.from_pieces([
            [(0, 0, 0)],
            [(2, 0, 0)],
            [(4, 0, 0), (4, 1, 0), (4, 2, 0)],
        ])
        solo = board.moves(board.init_state, Rules(groups=False, merge=False))
        merged = board.moves(board.init_state, Rules(groups=False, merge=True))
        pairs = [mv for mv in merged if len(mv.movers) == 2]
        self.assertEqual([mv for mv in solo if len(mv.movers) == 2], [])
        self.assertTrue(pairs)
        for mv in pairs:
            self.assertFalse(mv.removed)
            self.assertEqual(mv.slides[0][1], mv.slides[1][1])
        sig = {(tuple(sorted(m.movers)), m.direction, m.steps) for m in pairs}
        self.assertIn(((0, 1), '+x', 1), sig)

    def test_merge_never_removes_a_group(self):
        for pieces in GROUP_ONLY:
            board = Board.from_pieces(pieces)
            moves = board.moves(board.init_state, Rules(groups=False, merge=True))
            self.assertTrue(all(len(mv.removed) <= 1 for mv in moves))


class TestTree(unittest.TestCase):
    def test_leaves_partition_pieces(self):
        for name, cells, _puzzle in example_puzzles():
            for label, rules in (('strict', STRICT), ('groups', GROUPS)):
                with self.subTest(f'{name}/{label}'):
                    board, sep = solve(cells, rules)
                    if sep is None:
                        continue
                    self.assertEqual(sorted(leaves(sep)), list(range(len(cells))))
                    self.assertEqual(sorted(sep.ids), list(range(len(cells))))

    def test_sum_moves_counts_every_step(self):
        board, sep = solve(reference_six(), STRICT)
        self.assertEqual(sep.sum_moves(), 5)
        self.assertEqual(sep.moves_text(), '1.1.1.1.1.0.0.0.0.0.0')
        self.assertEqual(len(sep.flat_path()), 5)

    def test_group_tree_can_be_shorter(self):
        board, strict = solve(reference_six(), STRICT)
        _b2, groups = solve(reference_six(), GROUPS)
        self.assertLessEqual(len(groups.flat_path()), len(strict.flat_path()))
        self.assertTrue(any(mv.removed and len(mv.removed) > 1
                            for mv in groups.flat_path()))

    def test_subboard_of_removed_group_is_disassembled(self):
        """被整组抽出的两件必须在自己的子棋盘上继续拆开，否则树不完整。"""
        _board, sep = solve(reference_six(), GROUPS)
        node = sep
        while node.left is not None and not any(len(mv.removed) > 1 for mv in node.path):
            node = node.left
        big = [mv for mv in node.path if len(mv.removed) > 1]
        self.assertTrue(big)
        self.assertEqual(len(node.removed), 2)
        self.assertTrue(node.right.path, '抽出的两件应能在子棋盘上继续分开')


class TestBoardPlumbing(unittest.TestCase):
    def test_from_pieces_single_orientation_only(self):
        board = Board.from_pieces(LEVEL2_PIECES)
        self.assertEqual(board.n, 3)
        self.assertEqual(len(board.init_state), 3)
        self.assertTrue(all(s == (0, 0, 0, 0) for s in board.init_state))
        for p in range(board.n):
            self.assertEqual(len(board.norm[p]), 1)

    def test_multiple_orientations_are_indexed_by_r(self):
        piece = [(0, 0, 0), (1, 0, 0), (2, 0, 0)]
        turned = [(0, 0, 0), (0, 1, 0), (0, 2, 0)]      # 同一根杆换个朝向
        other = [(0, 0, 1), (1, 0, 1), (2, 0, 1), (3, 0, 1)]
        board = Board([[piece, turned], [other]])
        self.assertEqual(len(board.norm[0]), 2)
        self.assertEqual(len(board.norm[1]), 1)
        turned_state = ((1, 0, 0, 0), board.init_state[1])
        self.assertEqual(board.cells_at(board.init_state, 0), frozenset(piece))
        self.assertEqual(board.cells_at(turned_state, 0), frozenset(turned))
        self.assertNotEqual(board.mask_of(board.init_state, 0), board.mask_of(turned_state, 0))

    def test_shift_out_of_grid_raises(self):
        board = Board.from_pieces(LEVEL2_PIECES)
        mask = board.base[0][0]
        far = board.sz + 1
        with self.assertRaises(OutOfRangeError):
            board.shift(mask, (0, 0, far))
        with self.assertRaises(OutOfRangeError):
            board.shift(mask, (0, 0, -far))

    def test_apply_marks_removed_pieces(self):
        board = Board.from_pieces(LEVEL2_PIECES)
        mv = Move(removed=(1,), direction='+x')
        nxt = board.apply(board.init_state, mv)
        self.assertEqual(nxt[1], (None, 0, 0, 0))
        self.assertEqual(board.alive(nxt), (0, 2))
        self.assertEqual(board.mask_of(nxt, 1), 0)
        with self.assertRaises(ValueError):
            board.cells_at(nxt, 1)

    def test_move_label_format(self):
        self.assertEqual(Move(slides=((2, (0, 1, 0)),), direction='+y', steps=1).label(), '2 +y 1')
        self.assertEqual(Move(removed=(3, 4), direction='-x').label(), '3、4 抽出（-x）')


if __name__ == '__main__':
    unittest.main(verbosity=2)
