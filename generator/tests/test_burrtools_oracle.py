"""与 BurrTools（外部 oracle）对拍：导出 .xmpuzzle → burrTxt.exe → 解析 level / 计数。

本机没装 burrTxt 时整组测试自动 skip（core 不依赖 BurrTools）。
转动口径（case 3）的对拍单独一组：手边的 burrTxt 是转动功能之前的构建，
它只能否证「纯平移拆得开」，转动的结论要靠仓库源码里的上游断言来锚。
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
    read_xmpuzzle,
    run_burrtxt,
    solve_level,
    voxel_string,
    write_xmpuzzle,
)
from lubanlock.disasm import Rules, solve

BT_EXAMPLES = ROOT / 'generator' / '.tools' / 'bt_repo' / 'examples'
AAA = BT_EXAMPLES / 'AAA_most_rotations.xmpuzzle'
AAA_UPSTREAM_TEST = ROOT / 'generator' / '.tools' / 'bt_repo' / 'test' / 'test_rotation_disassembly.cpp'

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


class TestRotationOracle(unittest.TestCase):
    """转动口径的对拍。AAA_most_rotations 是 BurrTools 自带样例里最硬的锚点。

    手边这版 burrTxt 编译于转动功能之前（二进制里搜不到 'balanced' / 'rotation'
    任何一处），所以它只能回答「纯平移拆不拆得开」；转动那一步的结论取自仓库源码
    里上游自己的断言（test/test_rotation_disassembly.cpp），本组测试把它钉住，
    而不是假装我们和它等价——上游用 ROTATION_BALANCED（带 planner 路径族）和
    model={play 0.081, bevel 0.032}，我们只有 PATH_PURE、且完全不建模倒角。
    """

    @classmethod
    def setUpClass(cls):
        if not AAA.exists():
            raise unittest.SkipTest(f'example puzzle not available: {AAA}')

    def test_aaa_is_exactly_tiled_by_three_pieces(self):
        pieces, region = read_xmpuzzle(AAA)
        self.assertEqual([len(p) for p in pieces], [27, 17, 12])
        union = [c for p in pieces for c in p]
        self.assertEqual(len(union), len(set(union)), '件与件重叠')
        self.assertEqual(sorted(set(union)), sorted(set(region)))

    def test_reader_refuses_what_we_cannot_model(self):
        for name, why in (('PelikanBurr', '"+"'), ('SolidSixPieceBurrs', 'min')):
            path = BT_EXAMPLES / f'{name}.xmpuzzle'
            if not path.exists():
                continue
            with self.subTest(name):
                with self.assertRaises(NotImplementedError) as cm:
                    read_xmpuzzle(path)
                self.assertIn(why, str(cm.exception))

    def test_translations_alone_leave_aaa_locked(self):
        """burrTxt -d -q 报 0 solution；我们三种纯平移口径也都判拆不开。"""
        pieces, _region = read_xmpuzzle(AAA)
        for name, rules in (('strict', Rules.strict()),
                            ('groups', Rules(rotate=False)),
                            ('groups+merge', Rules())):
            with self.subTest(name):
                _b, tree = solve(pieces, rules, max_depth=12, max_states=200_000)
                self.assertIsNone(tree)
        if find_burrtxt() is None:
            return
        bt = run_burrtxt(AAA)
        self.assertEqual(bt.assemblies, 1)
        self.assertEqual(bt.solutions, 0)

    def test_rotation_is_what_opens_it(self):
        pieces, _region = read_xmpuzzle(AAA)
        _b, tree = solve(pieces, Rules(rotate=True, turn_play=0.2),
                         max_depth=12, max_states=200_000)
        self.assertIsNotNone(tree)
        self.assertEqual(tree.moves_text(), '2.3.0.0.0')
        self.assertEqual(tree.sum_moves(), 5)
        self.assertEqual(sum(1 for mv in tree.all_steps() if mv.turn), 2)

    @unittest.skipUnless(AAA_UPSTREAM_TEST.exists(), 'BurrTools source tree not available')
    def test_upstream_expectation_is_still_the_one_we_cite(self):
        src = AAA_UPSTREAM_TEST.read_text(encoding='utf-8', errors='replace')
        for claim in ('s.model = { 0.081, 0.032 };',
                      'CHECK(aaa().withoutRotations == nullptr);',
                      'CHECK(da->movesText() == "2.3");',
                      'CHECK(da->sumRotations() == 2);'):
            self.assertIn(claim, src)


if __name__ == '__main__':
    unittest.main(verbosity=2)
