# 鲁班锁生成器 v2：BurrTools 口径拆解内核与新模式设计

> 本文只写「照 BurrTools 源码大改」之后的部分：v2 拆解内核（组移动 / 合并 / 转动 / 分裂递归）、schema v0.2 朝向存法、打印姿态容差（#51）、转动动画，以及三套新模式设计示例（旋转锁 / 任意形状 / proper level-2）。
> 之前的内容不在这里重复：[README.md](README.md)（v1.0 完整工作文档，六杆到十五杆示例、导出管线）、[USAGE.md](USAGE.md)（使用指南）、[PRINCIPLES.md](PRINCIPLES.md)（原理与数据结构）、[DESIGN.md](DESIGN.md)（能力边界与生成算法）。
> 时间线：tag `v1.0`（commit `c08f3b8`）是重构前冻结的完整可用版本；重构是 commit `1a629e0`（M3 / M3.1 / M3.2）；本文件同时记录之后新增的三套设计（M3.3）。

## 一页速览

- 拆解口径从 v1.0 的「单件平移、目标逃逸」换成 BurrTools 拆解模型：一步可带动多件（case 2）、互不依赖的同向同距移动合并（case 99）、移出即分裂递归（`goal='separate'`）、一件绕轴转 90°（case 3，`rotate=True`）。
- `Rules.strict()` 退回去就是 v1.0 语义，11 把入库锁的 level / n_optimal 与旧求解器逐项一致（`tests/test_disasm.py::TestStrictParity`）。
- 转动只在拆解内核 + 动画 + 预览里；随机生成链（`gen`）还不会搜旋转锁 / proper / level≥2 / 任意形状 —— 见「能力边界」。
- 三套新模式设计放在 `designs/`（固定几何，`scripts/build_design_examples.py` 一键重建），`examples/` 没动（测试钉死 `examples/` 里的步骤无转动）。
- 全量测试 214 个通过（`Ran 214 tests in 159.8 s OK (skipped=1)`，rc-py312），比重构前多 12 个（`tests/test_designs.py`）。

## 效果预览：三套新模式设计

### 旋转锁（`designs/designed_rotate_cage/`）

3 件 22 格、整锁 29×29×49 mm：`rod` 3 格（1×1×3）、`cage` 17 格、`pin` 2 格。装配态只有 `pin` 可沿 +y 脱出（level = 1、n_optimal = 1、纯逃逸序列 0）；拆解 3 步：`pin +y 脱出` → `rod` 在笼内绕平行 x 轴的格棱（过 y=1.5、z=2.5）逆时针转 90° 躺成 y 向 → `rod +y 脱出`（`solution.general` 3 步 `1.2.0.0.0`）。只允许平移时（strict、默认组移动）都拆不开；转动判据取 `turn_play=0.1`（10 mm 格 ⇒ 1 mm 间隙、每面侵蚀 0.5 mm），实测 play=0.07 引擎判 `None`、0.08 / 0.1 / 0.2 都 3 步拆完，独立参考 `tests/ref_geometry.py` 的阈值完全一致。

装配态（颜色 = 3 件：`rod`、`cage`、`pin`）：

![旋转锁装配态（彩色 3 件）](designs/designed_rotate_cage/preview/01_assembled_colored.png)

零件一览（打印姿态，侵蚀 0.5 mm/面：`rod` 29.0×9.0×9.0 mm 桥接 0；`cage` 49.0×29.0×29.0 mm 桥接 7.20 cm² 需支撑；`pin` 19.0×9.0×9.0 mm 桥接 0）：

![旋转锁零件一览](designs/designed_rotate_cage/preview/03_parts_overview.png)

拼装步骤（由通用拆解倒序（v2 内核，含转动步）：起始 `cage` 先就位 → 第1步 放入 `rod` → 第2步 `rod` 绕 x 轴顺时针转 90°（图示为转完后的朝向）→ 第3步 放入 `pin`）：

![旋转锁拼装步骤](designs/designed_rotate_cage/preview/04_assembly_steps.png)

拼装动画（31 帧，`assembly.gif`）：

![旋转锁拼装动画](designs/designed_rotate_cage/assembly.gif)

其余预览见 `designs/designed_rotate_cage/preview/`：`02_assembled_view2.png`、`05_gif_frames.png`（第二行 4 帧是杆在笼内旋转的中间帧）。

### 任意形状拼块锁（`designs/designed_shape_jigsaw/`）

3×3×3 实心盒 27 格切成 3 块任意形状（都不是 2×2 杆）：`key` 11 格、`hook` 10 格、`core` 6 格。装配态只有 `key` 可沿 -y 直接脱出（level = 1、n_optimal = 1、逃逸拆解 12 序列 / 2 零件顺序）；随后 `hook` 沿 -z 脱出，`core` 留在盒里（`solution.general` 2 步 `1.1.0.0.0`）。唯一装配；严格口径（`Rules.strict()`）2 步拆完（`key -y`、`hook -z`，剩 `core` 单件）。

装配态（颜色 = 3 件：`key`、`hook`、`core`）：

![拼块锁装配态（彩色 3 件）](designs/designed_shape_jigsaw/preview/01_assembled_colored.png)

零件一览（打印姿态，侵蚀 0.15 mm/面：三件毛料均 29.7×29.7×19.7 mm；桥接 0 / 0.97 / 0 cm²，`hook` 一处悬空需支撑）：

![拼块锁零件一览](designs/designed_shape_jigsaw/preview/03_parts_overview.png)

拼装 3 步（由逃逸拆解倒序：第1步 放入 `core` → 第2步 放入 `hook` → 第3步 放入 `key`）：

![拼块锁拼装步骤](designs/designed_shape_jigsaw/preview/04_assembly_steps.png)

拼装动画（27 帧，`assembly.gif`）：

![拼块锁拼装动画](designs/designed_shape_jigsaw/assembly.gif)

其余预览见 `designs/designed_shape_jigsaw/preview/`：`02_assembled_view2.png`、`05_gif_frames.png`。

### proper level-2 锁（`designs/designed_proper_level2/`）

3×3×3 盒 23/27 格（4 格空位）分属 3 块：`bolt` 9 格、`latch` 3 格、`base` 11 格。装配态没有任何一件能直接抽出（proper）：`bolt` 只可沿 +z 滑 1 格、`base` 只可沿 -z 滑 1 格、`latch` 卡死；level = 2、n_optimal = 7，最短解是 `bolt +z 滑 1 格 → bolt -x 抽出 → latch +y 脱出`（`solution.general` 3 步 `2.1.0.0.0`，纯逃逸序列 0）；唯一装配；严格口径 3 步同样拆完（`bolt +z 1`、`bolt -x 脱出`、`latch +y 脱出`）。`latch` 只有 3 格、低于生成器的 `min_piece_cells=4` 门槛，这是手设计示例不是生成产物。

装配态（颜色 = 3 件：`bolt`、`latch`、`base`）：

![proper level-2 装配态（彩色 3 件）](designs/designed_proper_level2/preview/01_assembled_colored.png)

零件一览（打印姿态，侵蚀 0.15 mm/面：`bolt` 29.7×29.7×29.7 mm 桥接 1.94；`latch` 19.7×19.7×9.7 mm 桥接 0；`base` 29.7×29.7×29.7 mm 桥接 1.94 cm²，`bolt` / `base` 需支撑）：

![proper level-2 零件一览](designs/designed_proper_level2/preview/03_parts_overview.png)

拼装步骤（由通用拆解倒序（v2 内核）：起始 `base` 先就位 → 第1步 放入 `latch` → 第2步 放入 `bolt` → 第3步 `bolt` 滑回 1 格才落到最终位置）：

![proper level-2 拼装步骤](designs/designed_proper_level2/preview/04_assembly_steps.png)

拼装动画（30 帧，`assembly.gif`）：

![proper level-2 拼装动画](designs/designed_proper_level2/assembly.gif)

其余预览见 `designs/designed_proper_level2/preview/`：`02_assembled_view2.png`、`05_gif_frames.png`。

## 问题定义（v2 拆解口径，实现于 `lubanlock/disasm.py`）

两套口径并存、互不覆盖：`solver.py` / `fastsolver.py` 是 v1.0 的严格单件平移；`disasm.py` 是照 BurrTools 的 `movementAnalysator_c` / `disassembler_0_c` 重建的 v2 内核。状态记 `(r, dx, dy, dz)`（`r` 是朝向索引，0 = 装配态原朝向）。

**口径 A：严格单件（v1.0）**：`Rules.strict()` = `Rules(groups=False, merge=False, rotate=False, goal='escape')`；一步一件沿一轴平移整数格，路径上每个中间位移都合法；目标按序全部逃逸。`tests/test_disasm.py::TestStrictParity` 在 11 把入库锁上逐项比对 `Rules.strict()` 与 `solve_level` 的 level / n_optimal，一项不差。

**口径 B：BurrTools 拆解模型（`Rules()`，默认）**：

- case 2 组移动：一步同时带动多件（`groups=True`，组容量 = 现存件数 × `group_fraction`，默认 0.5，与 BurrTools 同）；
- case 99 合并：两个互不依赖的同向同距移动并成一步（`merge=True`）；
- 目标换成「分裂」：任一件或任一组移出即把问题切成两半，两半各自递归（`goal='separate'`）；
- case 3 换朝向：一件绕平行于坐标轴的直线转 90°（`rotate=True`，默认关——BurrTools 的 GUI、CLI、Python 三处也都默认关）。

`moves_text()` 用 BurrTools `separation_c::movesText()` 的记法：`2.3` = 走 2 步后分裂，留下的那半再走 3 步；上游省掉末尾的 0，我们打印时不省（`2.3.0.0.0`）。

### case 3 的边界（不写清楚就会被误用）

- 只枚举 90° 整转、轴必须平行坐标轴、轴心得过格角或格心（一奇一偶的棱中点轴把格点集映不到格点集上，BurrTools 同样 skip）；180° 不单独枚举，得走两步 90°。
- 合法性判**整段扫掠体**，不是只看终点：动件扫过的格集合与任何他件的占格有交集就拒。
- 我们的判据相当于 BurrTools 的 **PATH_PURE 单一路线族**（纯绕轴转，中途不许夹带平移）。上游还跑 PATH_WIGGLE / PATH_SLIDE / PATH_PLANNED / PATH_RAMP（边转边挪）并建模倒角 bevel；所以我们只会**多拒**、不会**造假**，也因此不能对外声称与 `burrTxt -R` 等价。
- `turn_play` = 转动判据里方格的内缩量（1 = 格边长）：10 mm 格 `turn_play=0.1` ⇔ 相邻格间隙 1 mm ⇔ 打印侵蚀 0.5 mm/面。我们接受 play=0（证不出分离就按挡处理）；BurrTools 反过来拒绝 play=0（`rotationgeometry.cpp:218`：真实零件总有间隙，play=0 时起始位形相切判不了）。
- 实测阈值（`design-rotate-cage`）：play=0.07 引擎判 `None`（杆端在转动中会蹭到笼格）；0.08 / 0.1 / 0.2 都 3 步拆完。独立参考 `tests/ref_geometry.py::turn_is_clear`（Sutherland–Hodgman 多边形裁剪 + 逐角度采样，与引擎算法完全不同）在 0.07 判 False、0.08 / 0.1 / 0.2 判 True，两边一致。独立参考还抓出并修掉一处会让引擎放行假转动的 bug（`pieces._arc_distance` 负转向弧终点写成 `-mv`，应为 `-mu`）。
- BurrTools 自带样例 `AAA_most_rotations` 作转动锚点：纯平移 `burrTxt` 报 `0 solutions`，我们 strict / group / group+merge 同样判拆不开；开 rotate 后 play 0.03→`7.5`、0.1→`6.4`、0.2/0.3→`2.3`（2 次转动 / 5 步）。

## 已接通的接口

### `solution.general` 与 `build_puzzle(..., general_rules=None)`

- `solution.general` = v2 内核复算：`{rules, complete, status('ok'/'stuck'/'budget'), moves, total_moves, moves_text, max_group, steps, tree}`；转动步带 `turn: [{piece, r_from, r_to, axis, axis_index, sense, pivot2, drel}]`，`pivot2` 是轴线上一点的二倍格坐标。
- `build_puzzle(pieces, *, id, name, provenance=None, body_rotations=None, general_rules=None)`：不传 `general_rules` 时用 `Rules()`（旧行为不变）；旋转锁传入 `Rules(groups=True, merge=True, rotate=True, turn_play=0.1, goal='separate')`，`solution.general.rules` 里会多写 `turn_play`。
- schema v0.2：`assembled[i].rotation` 可写 `"identity"`（缺省）、3×3 真旋转矩阵（行主序，每行每列恰一个 ±1 且 det=+1）或 0..23 朝向 id（`ROTATIONS24` 下标）；镜像矩阵拒绝。`build_puzzle(..., body_rotations=)` 先转本体形状、装配朝向写逆矩阵并补偿平移，全局格 / `solution` / `labels` / STL / report.json / 整锁 STL / GIF 逐字节不变；12 个示例 JSON 只把 `schema_version` 0.1→0.2。

### CLI（`lubanlock/cli.py`）

- `gen --rods N --moves strict|group`：定通用 N 杆路线严格复评用哪套拆解口径（`strict` = v1.0 单件、要求第一件单独脱出；`group` = BurrTools 口径、一步可带多件、分裂后两半各自递归）。别和 `--multi` 混：`--multi` 只让计划采样出现组步，`--moves` 管复评判据。`--family` 给 `--moves` / `--min-piece-cells`、`--rods` 给 `--level/--mode/--completion/...` 都返回退出码 2 并打印不支持清单。
- 转动暂未进生成链与 `--moves`（`--moves` 只有 `strict` / `group` 两个值）。
- `export --stl` 遇到序列里有转动步时，`report.json` 写 `assembly_turn_steps` + `assembly_warning` 并打印一行告警（提示逐件指标不含「件能在笼内转起来」）；没有转动步时一个键都不加（入库产物保持逐字节不变）。

### 动画与预览

- `_assembly_steps(puzzle, travel=95.0, unit=10.0)` 来源优先级：① solver 逃逸序倒序 ② `provenance.plan_moves` 倒序 ③ `solution.general.steps`（`complete` 且非空，`source='general'`）。转动步在拼装动画里倒放：`r_from/r_to` 互换、`sense` 取反、`pivot2` 原样，`from`/`to` 由 `drel` 算；`export_gif` 绕 `pivot = pivot2·unit/2 + to` 做刚体纯转，中间帧连续插值不是瞬移。
- 转动三层闭合都有测试（`tests/test_export_pose.py`）：格集合一层（`turn_cells` + `drel`）、顶点一层（侵蚀网格做刚体转动）、渲染器组合一层（归零网格 + `from+origin` 摆位 + 绕 pivot 纯转）；转轴跟着件先前的滑移走（`pivot2` 写在未平移的 base 帧，漏加偏移会让「先滑后转」的件偏掉一格）；`eroded_grid` 只定义在非负坐标上，渲染路径「需要时才归零」。11 把入库锁的 `assembly.gif` 重渲后逐字节不变。
- `scripts/render_preview.py`：读 `provenance.print` 里的 `unit_mm` / `clearance_mm`（没有时回落 10 / 0.15）；第 03 张毛料尺寸按件跨度泛化；第 04 张改成按 `_assembly_steps` 逐帧渲染真实状态（`r>0` 用 `disasm._orientations` 生成朝向网格，转动步图示转完后的朝向），支持 `place` / `slide` / `turn` 三种 tile；页脚显示直接脱出 / proper / level / 通用拆解步骤（含转动步数）。老示例副本冒烟跑过，输出正常。

### 打印姿态（#51）

打印姿态侧（`printability.print_pose`）仍是「长轴沿 X + 4 个滚转里挑床面最大 / 悬空最小」，但比较改成按 `_POSE_AREA_EPS = 1e-6` mm² 容差：先筛床面在容差内最大者、再筛桥接在容差内最小者、并列取最小滚转 k。实心 2×2×3 杆四个滚转物理等分（旧实现精确比浮点求和顺序会随装配位置翻档到 270/90/180），现在 0° 稳定；参考件 824 的 0°/90° 并列稳定落到 0°，975 落到 180°；相邻真实姿态最小面积差 0.09 mm²。三套设计件实测全部 24 朝向的桥接面积与 `piece_report` 相同（`print_pose` 的 4 个滚转没漏掉更优姿态）。

## 三套设计怎么造出来的（`scripts/build_design_examples.py`）

几何固定写死在脚本里（不随机），每次重跑重新解一遍并写 `puzzle.json`。自检链：

1. `validate_puzzle` 无错；
2. `evaluate_pieces(cells, mode='proper' if proper else 'keyed', min_level=..., require_unique=True)` 通过且 `n_assemblies == 1`（唯一装配）；
3. `solution.general.status == 'ok'`；
4. 旋转锁额外断言 general 恰有 1 个转动步且是 `rod`、`disassemble_pieces(cells, Rules.strict()) is None`、`disassemble_pieces(cells, Rules()) is None`；其余两套断言 `Rules.strict()` 拆解非 None。

`provenance` 记 `kind: designed`、`design_note`、`printability`、`print`；旋转锁额外记 `design_rules`（`rotate: true`、`turn_play: 0.1`、`gap_mm: 1.0`）。

| 设计（目录） | 件（格数） | 盒 | level / n_optimal | 严格口径 | 通用拆解（general） | 间隙 | 最大桥接 | GIF |
|---|---|---|---|---|---|---|---|---|
| `designed_rotate_cage` | rod 3、cage 17、pin 2 | 3×3×5（22 格） | 1 / 1（pin +y） | 拆不开（连组移动也不行） | ok 3 步 `1.2.0.0.0`，1 个转动步 | 0.5 mm（play 0.1） | 7.20 cm²（cage） | 31 帧 / 190 KB |
| `designed_shape_jigsaw` | key 11、hook 10、core 6 | 3×3×3（实心 27 格） | 1 / 1（key -y） | 2 步拆完 | ok 2 步 `1.1.0.0.0` | 0.15 mm | 0.97 cm²（hook） | 27 帧 / 216 KB |
| `designed_proper_level2` | bolt 9、latch 3、base 11 | 3×3×3（23/27 格） | 2 / 7（bolt +z 1 → -x 脱出） | 3 步拆完 | ok 3 步 `2.1.0.0.0` | 0.15 mm | 1.94 cm²（bolt / base 各 1.94） | 30 帧 / 276 KB |

打印注意：

- 旋转锁的 clearance 0.5 mm 是设计值（普通示例是 0.15 mm）：`turn_play=0.1` 对应相邻格 1 mm 间隙，杆在笼里转起来靠的就是这 1 mm；`turn_play≤0.07` 时几何上会蹭。建议先试打 `step2_cage` + `step1_rod` 确认能转动；`cage` 桥接 7.20 cm² 需要支撑。
- 拼块锁 `hook` 桥接 0.97 cm²、proper 锁 `bolt` / `base` 各 1.94 cm²，打印需支撑或放宽桥接阈值。
- proper 锁的 `latch` 3 格低于生成器 `min_piece_cells=4` 门槛，是手设计示例不是生成产物。

产物（每个 `designs/<dir>/`）：`puzzle.json`、`report.json`、整锁 `assembled.stl`（492 / 672 / 528 三角）、每件一个 `stepN_<件>.stl`、`<id>.3mf`（Bambu Studio 模板复用）、`assembly.gif`、`preview/01..05_*.png`。

复现命令（在 `generator/` 下；base python 只够重建 `puzzle.json`，导出 / GIF / 预览要 rc-py312 的 numpy + Pillow；Windows GBK 控制台需 `PYTHONUTF8=1`，否则 CLI 打印 `cm²` 会 `UnicodeEncodeError`）：

```
D:/miniconda/python.exe scripts/build_design_examples.py
PYTHONUTF8=1 D:/miniconda/envs/rc-py312/python.exe -X utf8 -m lubanlock export designs/designed_rotate_cage/puzzle.json --outdir designs/designed_rotate_cage --all --clearance 0.5 --unit 10
PYTHONUTF8=1 D:/miniconda/envs/rc-py312/python.exe -X utf8 -m lubanlock export designs/designed_shape_jigsaw/puzzle.json --outdir designs/designed_shape_jigsaw --all --clearance 0.15 --unit 10
PYTHONUTF8=1 D:/miniconda/envs/rc-py312/python.exe -X utf8 -m lubanlock export designs/designed_proper_level2/puzzle.json --outdir designs/designed_proper_level2 --all --clearance 0.15 --unit 10
PYTHONUTF8=1 D:/miniconda/envs/rc-py312/python.exe -X utf8 scripts/render_preview.py designs/designed_rotate_cage
PYTHONUTF8=1 D:/miniconda/envs/rc-py312/python.exe -X utf8 scripts/render_preview.py designs/designed_shape_jigsaw
PYTHONUTF8=1 D:/miniconda/envs/rc-py312/python.exe -X utf8 scripts/render_preview.py designs/designed_proper_level2
```

为什么放 `designs/` 而不是 `examples/`：`tests/test_disasm.py::example_puzzles()` glob `examples/*/puzzle.json`；`tests/test_export_pose.py` 的 `test_step_structure_has_no_turns` / `test_shipped_puzzles_have_no_turn_steps` 要求 `examples/` 里的步骤无 turn、来源仅 `solver` / `plan`。旋转锁放进 `examples/` 会把它们跑红，所以新目录单列。

## 能力边界（三个问题的答案）

1. **带旋转的鲁班锁**：能，但只在 Python 内核 + 导出/预览层。只支持 90° 整转（绕格棱或格心）、保守扫掠（PATH_PURE，不建模倒角）、间隙不够（本设计 play≤0.07）会判不过——这是几何上真会撞。**旋转没有进随机生成链**：`gen` 搜不出旋转锁，`--moves` 也只有 `strict|group`，旋转锁要像这三套一样手摆几何。
2. **非长方体条（任意形状）**：能。求解器（`BitSolver` / `solver` / `disasm`）、装配唯一性计数、可打印性（侵蚀网格 / 闭合 / 桥接）、导出都只吃格子集合，不假设杆；`evaluate_pieces` 的 `keyed` / `proper` / `any` 对任意连通件都适用。**生成器的骨架仍是 2×2 杆**（`FAMILY_BURR*` / `nrod` 路线），任意形状目前靠外部搜索（本轮：3×3×3 盒随机切 3 块 + 严格复评筛选）再写成固定设计，没有 `gen --shape=free` 入口。`print_pose` 只试 4 个滚转，不遍历全 24 朝向（本次 3 件实测全 24 朝向桥接相同）。
3. **level 2 或 proper**：求解器早就支持。`BitSolver.solve_level` 本来就算 level≥2（先滑 k 格再脱出）；`evaluate_pieces` 有 `mode='proper'`（装配态不允许任何直接脱出）与 `keyed` / `any`。卡点在随机生成搜索：2×2 杆 + 固定骨架（burr6/9/10/11、nrod）的计划采样很难长出 proper / level≥2，本轮改用任意形状在 3×3×3 盒里搜才找到这把 proper level-2。

## 测试

- 新增 `tests/test_designs.py` 12 项：三份设计 `validate_puzzle`；旋转锁规则记录、唯一转动步且是 `rod`、`Rules.strict()` 与 `Rules()` 都拆不开、独立几何参考 `turn_is_clear` 在 0.1 / 0.08 通过 / 0.07 拒绝、`_assembly_steps` 来源 `general` 且步骤 `['place', 'turn', 'place']`、`count_turn_steps == 1`；拼块锁三件都不是 2×2 杆、`evaluate_pieces(keyed)` 唯一 level-1、严格拆解 2 步、general `1.1.0.0.0`；proper 锁 dof 无直接脱出且有人可滑（`bolt {'+z': 1}` / `base {'-z': 1}` / `latch {}`）、`evaluate_pieces(proper, min_level=2)` 唯一 level-2、general `2.1.0.0.0`。
- 全量 `python -m unittest discover -s tests`（rc-py312）：`Ran 214 tests in 159.8 s OK (skipped=1)` —— 原 202 个 + 新增 12 个，旧行为没破。
- `examples/` 目录没有任何改动；`render_preview.py` 泛化后在老示例副本（`out/_tmp_old_example`）上冒烟渲染正常，未覆盖入库预览图。

## 里程碑（v2 部分）

- [x] M3：重构拆解内核 `lubanlock/disasm.py`——照 BurrTools `movementAnalysator_c` / `disassembler_0_c` 重写，覆盖组移动（case 1/2）、case 99 合并、分裂递归、case 3 换朝向；`Rules.strict()` 退回 v1.0 语义且与 `solve_level` 在 11 把入库锁上逐项一致（`TestStrictParity`）；转动几何对齐 `rotationgeometry.cpp`（`half=(1−play)/2`、区间认证、只枚举 90°、轴心奇偶限制、只有 PATH_PURE、不建模倒角），独立参考 `tests/ref_geometry.py` 对拍并抓出 `_arc_distance` 负转向弧终点 `-mv`→`-mu` 的假转动 bug；`AAA_most_rotations` 锚点（纯平移 0 solutions；rotate play 0.03→`7.5`、0.1→`6.4`、0.2/0.3→`2.3`，2 次转动 / 5 步）；CLI `gen --rods --moves strict|group`；`export_gif` 能画转动步、`export_stl` 转动告警；`tests/test_export_pose.py` 钉住 11 把锁 GIF 重渲逐字节不变、转动三层闭合、转轴跟滑移、负坐标件、告警通道；测试 122 → 190
- [x] M3.1（schema v0.2 / `GENERATOR_VERSION` 0.6）：`assembled[i].rotation` 支持 3×3 真旋转矩阵与 0..23 朝向 id；`build_puzzle(..., body_rotations=)` 存法透明（全局格 / solution / labels / STL / report / 整锁 STL / GIF 逐字节不变）；12 个示例 JSON 只改 `schema_version` 0.1→0.2；测试 190 → 200
- [x] M3.2：打印姿态滚转选择去掉浮点噪声（#51）——`_POSE_AREA_EPS = 1e-6` mm² 容差比较 + 并列取最小 k；实心 2×2×3 杆平移 / 打乱不变、824 的 0°/90° 并列落到 0°；9 个示例原地重导（14 件 `roll_deg` 变、4 件桥接改善）；测试 200 → 202
- [x] M3.3：三套新模式设计示例入库 `designs/`（旋转锁 / 任意形状拼块锁 / proper level-2，含全量产物与预览）；`build_puzzle(..., general_rules=None)` 让转动规则（含 `turn_play`）进 `solution.general.rules`；`render_preview.py` 读 `provenance.print`、第 04 张按真实状态渲染（支持转动步）、页脚显示 proper / level / 通用拆解；`scripts/build_design_examples.py` 固定几何 + 自检；`tests/test_designs.py` 12 项，全量 214 tests（skipped=1）

## 待定 / 还没做

- 旋转进生成链：`gen --moves rotate` / `evaluate_pieces` 的 rotate 复评（`_orientations` 朝向表与转动步的 `solution.general` 已就位，缺随机搜索分支）
- 任意形状的生成入口（如 `gen --shape=free`：盒内随机切块 + 复评，本轮的设计是手工挑的）
- proper / level≥2 进搜索目标（目前是事后过滤）
- `print_pose` 遍历全部 24 朝向（现在只 4 个滚转）
- 旋转的 PATH_WIGGLE / PATH_SLIDE / PATH_PLANNED / PATH_RAMP 与倒角 bevel
