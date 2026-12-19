# 鲁班锁生成器 v2：BurrTools 口径拆解内核与新模式设计

> 本文只写「照 BurrTools 源码大改」之后的部分：v2 拆解内核（组移动 / 合并 / 转动 / 分裂递归）、schema v0.2 朝向存法、打印姿态容差（#51）、转动动画、三套手设计的新模式示例（旋转锁 / 任意形状 / proper level-2），以及盒内切块通用生成路线 `gen --shape free` 和它的六套生成示例（含两套 proper level-3）。
> 之前的内容不在这里重复：[README.md](README.md)（v1.0 完整工作文档，六杆到十五杆示例、导出管线）、[USAGE.md](USAGE.md)（使用指南）、[PRINCIPLES.md](PRINCIPLES.md)（原理与数据结构）、[DESIGN.md](DESIGN.md)（能力边界与生成算法）。
> 时间线：tag `v1.0`（commit `c08f3b8`）是重构前冻结的完整可用版本；重构是 commit `1a629e0`（M3 / M3.1 / M3.2）；手设计三套设计是 M3.3；盒内切块生成路线是 M3.4；两套 proper level-3 生成示例是 M3.5（不改搜索代码，走已有的 `--mode proper --level 3`）。

## 一页速览

- 拆解口径从 v1.0 的「单件平移、目标逃逸」换成 BurrTools 拆解模型：一步可带动多件（case 2）、互不依赖的同向同距移动合并（case 99）、移出即分裂递归（`goal='separate'`）、一件绕轴转 90°（case 3，`rotate=True`）。
- `Rules.strict()` 退回去就是 v1.0 语义，11 把入库锁的 level / n_optimal 与旧求解器逐项一致（`tests/test_disasm.py::TestStrictParity`）。
- 生成链新增「盒内切块」路线 `gen --shape free --box 3x3x3 --pieces 3`（`lubanlock/boxcut.py`）：三种采样器（随机切块 `cut` / 爬山 `climb` / 转子 `rotor`）→ 求解器复评（keyed / proper / level≥2 / rotate）→ 唯一装配与可打印性筛选 → 命中即停。任意形状、proper、level 2 / level 3、旋转锁现在都能从 `gen` 直接生成（六套生成示例在 `designs/boxcut_*`，`scripts/build_boxcut_examples.py` 一键重建）。
- 三套手设计的新模式设计放在 `designs/designed_*`（固定几何，`scripts/build_design_examples.py` 一键重建），`examples/` 没动（测试钉死 `examples/` 里的步骤无转动）。
- 全量测试 236 个通过（base python：`Ran 236 tests in 122.6 s OK (skipped=5)`；rc-py312：`Ran 236 tests in 177.7 s OK (skipped=1)`），比 M3 多 22 个（`tests/test_boxcut.py`）。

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

## 盒内切块通用生成（`gen --shape free`）与六套生成示例

M3.3 的三套设计是手摆几何；M3.4 把「盒里随机切 k 块 → 求解器复评 → 唯一性与可打印性筛选 → 命中即停」做成正式路线 `lubanlock/boxcut.py`，入口 `gen --shape free --box 3x3x3 --pieces 3`（也接受 `--box 4×2×3`、`4*2*3`、Python API 三元组）。任意形状、proper、level 2 / level 3、旋转锁都能从这条路直接生成，结果带完整的 `solution.general` / `provenance.printability` / `provenance.print`，可直接导出 STL / 3mf / GIF / 预览（和 `designed_*` 走同一套导出与 `render_preview.py`）。

### 怎么搜（三种采样器 + 复评链）

- `cut`：Kruskal 随机生成树随机切 k−1 条树边 → k 个连通块。keyed（level 1）默认，命中快。
- `climb`：随机切块后用边界移格爬山（`_CLIMB_STEPS=400`，`_CLIMB_TEMP=0.05`），打分 `escapes×4 + multi_axis×2 + (3 if 无件可动)`，接受条件 `nsc<=sc or rng.random()<0.05`，把「直接逃逸数 / 多轴件 / 死锁」压到 0。`k>=3` 且（proper 或 min_level>=2）时自动选它。**爬山打分里没有 level**（不直接奖励步数）：level≥3 是爬出 proper 形状后再由复评链的 `level_too_low` 过滤 + 预算 / 种子筛出来的（k=3 climb：3×3×4 seed0 8.4 s、3×3×3 seed1 29.1 s 命中 level 3，见下）。
- `rotor`：旋转锁构造式采样 —— 先放一根 1×1×L 杆（`_ROTOR_ROD_MAX=3`，3×3×3 / 3×3×5 实测极限）+ 一次合法 90° 转动（`pieces.turn_cells` / `turn_swept_cells`），把扫掠区和转后出口通道留空作 forbidden，其余格随机切成 k−1 块。`--rotate` 时自动选它。
- `--sampler auto|cut|climb|rotor`：auto = rotate→rotor；`k>=3 and (proper or min_level>=2)`→climb；否则 cut。不合法组合（rotor 不带 rotate、climb 带 rotate / keyed）抛 `ValueError`。
- `holes`：`None`（默认）= 自动 —— proper / min_level>=2 取 `0..min(体积−件数, max(1, 体积//4))`（3×3×3 → 0..6），其余模式取 0；也可以给 int、`'1-4'` 或 `(1, 4)`，每次尝试在区间内随机取一个洞数。**为什么 auto 要挖洞**：实心盒 `holes=0` 时 proper 在 3×3×3 里几乎切不出来（probe 8 s 6483 次评估 0 命中，boxcut 30 s 0 命中）；放开 0..6 随机挖洞后 cut k=2 20 s 命中 7 次（26310 次尝试）、climb k=3 20 s 命中 19 次。
- 复评链 `_evaluate_candidate`：最少格数门槛 `min_piece_cells`（free 默认 2，允许 2–3 格小钥匙）→ `evaluate_pieces`（mode / min_level / 唯一装配；`multi_axis` 直接拒 `reject='multi_axis'`）→ 完整拆解计划：非 rotate 用 `moves='strict'|'group'`；rotate 先要求 `Rules()`（纯平移 + 组移动）拆不开（否则拒 `no_rotation_needed`），再用 `Rules(groups=True, merge=True, rotate=True, turn_play=…, goal='separate')` 求拆解；可打印性（桥接默认只记录，传 `--max-bridge-cm2` 才拒收）。rotate 的有效打印间隙 = `max(clearance, turn_play×unit/2)`（默认 0.1×10/2 = 0.5 mm），`provenance` 记 `turn_play` / `turn_gap_mm`。
- id：`gen-free-seed{seed}-{dx}x{dy}x{dz}-k{k}-{mode}[-rot]`（例：`gen-free-seed0-3x3x3-k3-keyed`），同 seed 可复现（`tests/test_boxcut.py::test_same_seed_is_reproducible` 钉住）。

### 六套生成示例（`designs/boxcut_*`，`scripts/build_boxcut_examples.py` 一键重建）

| 示例目录 | 命令要点 | 件（格数） | 采样器 / 洞 | level / n_optimal / 逃逸序列 | 通用拆解（general） | 间隙 | 最大桥接 | GIF |
|---|---|---|---|---|---|---|---|---|
| `boxcut_keyed_3x3x3_k3` | `--box 3x3x3 --pieces 3 --seed 0` | p0da28966 6、p20f9341e 10、p8a42785a 11 | cut / 0 | 1 / 1 / 12（p8a42785a +z） | ok `1.1.0.0.0` | 0.15 mm | 1.00 cm² | 28 帧 / 236 KB |
| `boxcut_proper_3x3x3_k2` | `--box 3x3x3 --pieces 2 --mode proper --level 2 --seed 0` | pc5311c13 9、pcff6b233 15 | cut / 0..6 | 2 / 4 / 0（proper） | ok `2.0.0` | 0.15 mm | 1.94 cm² | 31 帧 / 283 KB |
| `boxcut_proper_3x3x3_k3` | `--box 3x3x3 --pieces 3 --mode proper --level 2 --seed 0` | p93203a7a 9、pa27c73ef 7、pf879f468 8 | climb / 0..6 | 2 / 5 / 0（proper） | ok `2.1.0.0.0` | 0.15 mm | 1.94 cm² | 35 帧 / 291 KB |
| `boxcut_proper_l3_3x3x4_k2` | `--box 3x3x4 --pieces 2 --mode proper --level 3 --seed 0` | p18e037d1 24、p6c181e13 11 | cut / 0..9 | 3 / 16 / 0（proper） | ok `3.0.0` | 0.15 mm | 0.97 cm² | 41 帧 / 312 KB |
| `boxcut_proper_l3_3x3x3_k3` | `--box 3x3x3 --pieces 3 --mode proper --level 3 --seed 1` | p1927af1c 13、p53036b23 3、pa9b7dd90 10 | climb / 0..6 | 3 / 6 / 0（proper） | ok `3.1.0.0.0` | 0.15 mm | 1.94 cm² | 49 帧 / 437 KB |
| `boxcut_rotate_3x3x5_k3` | `--box 3x3x5 --pieces 3 --rotate --seed 1` | p05d9fe6b 28、p2693fa10 3、p8b2b8306 7 | rotor / 0 | 1 / 1 / 0（需转动） | ok `1.2.0.0.0`（1 个转动步） | 0.5 mm（play 0.1） | 2.00 cm² | 31 帧 / 299 KB |

proper / level 的口径（读下面四个 proper 示例前先对齐）：`proper` 只是 `evaluate_pieces` 的过滤器名 —— 装配态 `escapes` 为空（没有任何 (件, 方向) 能一路滑出盒外，`lubanlock/generator.py:515-517`），允许有界滑槽，不限定要几步。`level` 是 `fastsolver.py:123-200` 的 BFS 最少步数：一步 = 单件沿一轴滑 k≥1 格（途中不碰撞，k 任意），level = 到某件能无限滑出的步数（含脱出那一步）；level 1 = 直接抽出，level 2 = 1 步铺垫 + 脱出，level 3 = 2 步铺垫 + 脱出。下面两套 level-2 生成示例是 **level 2 的最浅形态**：同一件先滑 1 格换向（有界滑槽）再沿垂直方向脱出，只铺垫 1 步 1 格、其余件不动；**两套 level-3 示例**才是「两次铺垫再脱出」：`boxcut_proper_l3_3x3x4_k2` 是同一件两步 L 形换向再脱出（`+x 1 → -y 1 → +x 脱出`），`boxcut_proper_l3_3x3x3_k3` 是两件接力铺垫（`pa9b7dd90 +x 1 → p1927af1c -z 1 → p53036b23 -x 脱出`，脱出的甚至是第三件 3 格小钥匙）。

level≥3 怎么搜出来的（M3.5 实测，**没改搜索代码**，全是现成参数）：`--mode proper --level 3` 即可，但搜索侧没有 level 驱动力（`climb` 只把 escapes / multi_axis / 死锁压到 0，`level_too_low` 只做过滤），所以命中靠盒大小 / 件数 / 采样器 / seed：
- k=2 `cut` 换大盒很快出 level 3（同件两步换向再脱出）：3×3×4 seed0 3.6 s（7340 次尝试 / 4622 次评估，level 3 1 次）、3×4×4 seed0 1.5 s、4×4×4 seed0 4.5 s、3×3×5 seed0 7.5 s —— 都在 12 s 探测窗口内首命中；但同是 3×3×4 k=2 `cut` 换 seed1 跑 15 s（16767 次评估、level 2 21 次）level 3 仍是 0，命中带运气成分，换 seed 命中要多久没系统测。
- 3×3×3 上 k=2 `cut` 基本切不出 level 3：seed0 15 s（32875 次尝试 / 20455 次评估、level 2 11 次）level 3 0 次，45 s seed2（100614 次尝试 / 62686 次评估、level 2 34 次）还是 0 次。
- k≥3 的 proper 必须 `climb`（`cut` 15 s：3×3×4 10695 次评估里 10693 次 `not_proper`、3×4×4 8996 次评估里 8985 次 `not_proper`，一条 proper 都没有）；`climb` 命中 level 3：3×3×4 seed0 8.4 s（186 次尝试 → 15 次评估，两件接力）、3×3×3 seed1 29.1 s（754 次尝试 → 25 次评估，rejected tiny_piece 491 / climb_miss 238 / level_too_low 24，两件接力）；3×4×4 seed0 12 s 探测窗口内也命中过（同件两步，未入库）。3×3×4 k=4 `climb` 12 s 只评估到 1 个候选（level 2，climb_miss 76），没出 level 3。

### keyed 任意形状 3×3×3 三件（`designs/boxcut_keyed_3x3x3_k3/`）

实心 27 格切成 6 / 10 / 11 格三块任意形状。装配态只有 `p8a42785a` 可沿 +z 直接脱出（level 1、n_optimal 1、逃逸序列 12）。`solution.general` 2 步 `1.1.0.0.0`。生成统计：2417 次尝试 / 897 次评估，拒因 `tiny_piece` 1520、`multi_axis` 891、`not_keyed` 5，0.87 s 命中。

装配态（颜色 = 3 件：`p0da28966`、`p20f9341e`、`p8a42785a`）：

![keyed 生成示例装配态](designs/boxcut_keyed_3x3x3_k3/preview/01_assembled_colored.png)

零件一览（侵蚀 0.15 mm/面：`p0da28966` 6 格 29.7×19.7×19.7 mm 桥接 0；`p20f9341e` 10 格 29.7×29.7×29.7 mm 桥接 0.97 cm²；`p8a42785a` 11 格 29.7×29.7×19.7 mm 桥接 1.00 cm²）：

![keyed 零件一览](designs/boxcut_keyed_3x3x3_k3/preview/03_parts_overview.png)

拼装步骤（由逃逸拆解倒序：`p20f9341e` → `p0da28966` → `p8a42785a`）：

![keyed 拼装步骤](designs/boxcut_keyed_3x3x3_k3/preview/04_assembly_steps.png)

拼装动画（28 帧，`assembly.gif`）：

![keyed 拼装动画](designs/boxcut_keyed_3x3x3_k3/assembly.gif)

其余预览见 `designs/boxcut_keyed_3x3x3_k3/preview/`：`02_assembled_view2.png`、`05_gif_frames.png`。

### proper level-2 两件（`designs/boxcut_proper_3x3x3_k2/`）

装配态无人能直接脱出（proper，逃逸序列 0）：`pc5311c13` 可沿 -z 滑 1 格、`pcff6b233` 可沿 +z 滑 1 格；level 2、n_optimal 4，最短解 `pc5311c13 -z 1 格 → -x 脱出`；`solution.general` 2 步 `2.0.0`。生成统计：465 次尝试 / 302 次评估，拒因 `multi_axis` 265、`tiny_piece` 163、`not_proper` 34、`unsolvable` 2，0.19 s 命中。

装配态（颜色 = 2 件：`pc5311c13`、`pcff6b233`）：

![proper k2 装配态](designs/boxcut_proper_3x3x3_k2/preview/01_assembled_colored.png)

零件一览（侵蚀 0.15 mm/面：`pc5311c13` 9 格 29.7×29.7×29.7 mm 桥接 0.97 cm²；`pcff6b233` 15 格 29.7×29.7×29.7 mm 桥接 1.94 cm²）：

![proper k2 零件一览](designs/boxcut_proper_3x3x3_k2/preview/03_parts_overview.png)

拼装步骤（由拆解计划倒序：放入 `pc5311c13` → 放入 `pcff6b233` → `pcff6b233` 滑回 1 格；页脚：装配态无直接脱出（proper），2 件可滑动；level = 2；通用拆解 2 步 `2.0.0`）：

![proper k2 拼装步骤](designs/boxcut_proper_3x3x3_k2/preview/04_assembly_steps.png)

拼装动画（31 帧，`assembly.gif`）：

![proper k2 拼装动画](designs/boxcut_proper_3x3x3_k2/assembly.gif)

其余预览见 `designs/boxcut_proper_3x3x3_k2/preview/`：`02_assembled_view2.png`、`05_gif_frames.png`。

### proper level-2 三件（`designs/boxcut_proper_3x3x3_k3/`）

同上参数但 3 件（9 / 7 / 8 格），走 climb 采样器、9 次尝试就命中（0.07 s）：装配态 `p93203a7a` 可 +x 滑 1 格、`pa27c73ef` 可 -x 滑 1 格、`pf879f468` 卡死；level 2、n_optimal 5，最短解 `p93203a7a +x 1 格 → +y 脱出`；`solution.general` 3 步 `2.1.0.0.0`。

装配态（颜色 = 3 件：`p93203a7a`、`pa27c73ef`、`pf879f468`）：

![proper k3 装配态](designs/boxcut_proper_3x3x3_k3/preview/01_assembled_colored.png)

零件一览（侵蚀 0.15 mm/面：`p93203a7a` 9 格 29.7×29.7×29.7 mm 桥接 1.94 cm²；`pa27c73ef` 7 格 29.7×29.7×29.7 mm 桥接 1.94 cm²；`pf879f468` 8 格 29.7×29.7×19.7 mm 桥接 0）：

![proper k3 零件一览](designs/boxcut_proper_3x3x3_k3/preview/03_parts_overview.png)

拼装步骤（由拆解计划倒序：放入 `p93203a7a` → 放入 `pf879f468` → 放入 `pa27c73ef` → `pa27c73ef` 滑回 1 格；页脚：装配态无直接脱出（proper），2 件可滑动；level = 2；通用拆解 3 步 `2.1.0.0.0`）：

![proper k3 拼装步骤](designs/boxcut_proper_3x3x3_k3/preview/04_assembly_steps.png)

拼装动画（35 帧，`assembly.gif`）：

![proper k3 拼装动画](designs/boxcut_proper_3x3x3_k3/assembly.gif)

其余预览见 `designs/boxcut_proper_3x3x3_k3/preview/`：`02_assembled_view2.png`、`05_gif_frames.png`。

### proper level-3 两件（3×3×4，`designs/boxcut_proper_l3_3x3x4_k2/`）

`--level 3` 的第一套：盒 3×3×4、2 件（24 / 11 格，自动挖洞 0..9），走 `cut` 采样器，3.87 s 命中（7340 次尝试 / 4622 次评估；拒因 `tiny_piece` 2718、`multi_axis` 3980、`not_proper` 540、`unsolvable` 95、`level_too_low` 6）。装配态无人能直接脱出（proper，逃逸序列 0）：`p18e037d1` 可沿 +x 滑 1 格、`p6c181e13` 可沿 -x 滑 1 格；level 3、n_optimal 16，最短解是**同一件两步 L 形换向再脱出**：`p18e037d1 +x 1 → -y 1 → +x 脱出`；严格口径完整拆解 4 步（`p6c181e13 -x 1 → +y 1 → -x 脱出 → p18e037d1 +x 脱出`，即 `plan_moves`，动画按它倒序）；`solution.general` 3 步 `3.0.0`。

装配态（颜色 = 2 件：`p18e037d1`、`p6c181e13`）：

![proper l3 k2 装配态](designs/boxcut_proper_l3_3x3x4_k2/preview/01_assembled_colored.png)

零件一览（侵蚀 0.15 mm/面：`p18e037d1` 24 格 39.7×29.7×29.7 mm 桥接 0.97 cm²；`p6c181e13` 11 格 39.7×29.7×29.7 mm 桥接 0.97 cm²）：

![proper l3 k2 零件一览](designs/boxcut_proper_l3_3x3x4_k2/preview/03_parts_overview.png)

拼装步骤（由 `plan_moves` 倒序：放入 `p18e037d1` → 放入 `p6c181e13` → `p6c181e13` 滑回 1 格（脱出方向 +y 的反向）→ `p6c181e13` 再滑回 1 格（脱出方向 -x 的反向）；页脚：装配态无直接脱出（proper），2 件可滑动；level = 3；通用拆解 3 步 `3.0.0`）：

![proper l3 k2 拼装步骤](designs/boxcut_proper_l3_3x3x4_k2/preview/04_assembly_steps.png)

拼装动画（41 帧，`assembly.gif`）：

![proper l3 k2 拼装动画](designs/boxcut_proper_l3_3x3x4_k2/assembly.gif)

其余预览见 `designs/boxcut_proper_l3_3x3x4_k2/preview/`：`02_assembled_view2.png`、`05_gif_frames.png`。

### proper level-3 三件（3×3×3，`designs/boxcut_proper_l3_3x3x3_k3/`）

同盒 3×3×3 切 3 块（13 / 3 / 10 格，自动挖洞 0..6），走 `climb` 采样器、29.1 s 命中（754 次尝试 / 25 次评估；拒因 `tiny_piece` 491、`climb_miss` 238、`level_too_low` 24）。装配态无人能直接脱出（proper，逃逸序列 0），只有 `pa9b7dd90` 可沿 +x 滑 1 格，另外两件卡死；level 3、n_optimal 6，最短解是**两件接力铺垫**：`pa9b7dd90 +x 1 → p1927af1c -z 1 → p53036b23 -x 脱出`（脱出的是 3 格小钥匙 `p53036b23`，另外两件各让 1 格）；严格口径完整拆解 5 步（`pa9b7dd90 +x 1 → p1927af1c -z 1 → pa9b7dd90 +x 脱出 → p1927af1c +x 脱出 → p53036b23 +x 脱出`，即 `plan_moves`，动画按它倒序）；`solution.general` 4 步 `3.1.0.0.0`。

装配态（颜色 = 3 件：`p1927af1c`、`p53036b23`、`pa9b7dd90`）：

![proper l3 k3 装配态](designs/boxcut_proper_l3_3x3x3_k3/preview/01_assembled_colored.png)

零件一览（侵蚀 0.15 mm/面：`p1927af1c` 13 格 29.7×29.7×29.7 mm 桥接 1.94 cm²；`p53036b23` 3 格 19.7×19.7×9.7 mm 桥接 0；`pa9b7dd90` 10 格 29.7×29.7×29.7 mm 桥接 1.94 cm²）：

![proper l3 k3 零件一览](designs/boxcut_proper_l3_3x3x3_k3/preview/03_parts_overview.png)

拼装步骤（由 `plan_moves` 倒序：放入 `p53036b23` → 放入 `p1927af1c` → 放入 `pa9b7dd90` → `p1927af1c` 滑回 1 格（脱出方向 -z 的反向）→ `pa9b7dd90` 滑回 1 格（脱出方向 +x 的反向）；页脚：装配态无直接脱出（proper），1 件可滑动；level = 3；通用拆解 4 步 `3.1.0.0.0`）：

![proper l3 k3 拼装步骤](designs/boxcut_proper_l3_3x3x3_k3/preview/04_assembly_steps.png)

拼装动画（49 帧，`assembly.gif`）：

![proper l3 k3 拼装动画](designs/boxcut_proper_l3_3x3x3_k3/assembly.gif)

其余预览见 `designs/boxcut_proper_l3_3x3x3_k3/preview/`：`02_assembled_view2.png`、`05_gif_frames.png`。

### 旋转锁 3×3×5 三件（`designs/boxcut_rotate_3x3x5_k3/`）

`--rotate` 自动走 rotor 采样器（48 805 次尝试 / 62 次采样 / 46 次评估，4.75 s 命中）。`p2693fa10` 3 格小杆、`p05d9fe6b` 28 格大件、`p8b2b8306` 7 格钥匙；装配态只有 `p8b2b8306` 可沿 -y 脱出（level 1 / n_optimal 1 / 纯逃逸序列 0，因为剩下的拆法必须转动），拆解 3 步：`p8b2b8306 -y 脱出` → `p05d9fe6b` 绕 x 轴转 90° → `+x 脱出`（`solution.general` `1.2.0.0.0`，含 1 个转动步，`Rules()` 纯平移拆不开由测试钉住）。`provenance.print.clearance_mm = 0.5`（`turn_play=0.1`、`turn_gap_mm=1.0`）；`export --all` 时 `report.json` 自动写 `assembly_turn_steps: 1` + `assembly_warning`（逐件指标不含「件能在笼内转起来」）。

装配态（颜色 = 3 件：`p05d9fe6b`、`p2693fa10`、`p8b2b8306`）：

![旋转锁（生成）装配态](designs/boxcut_rotate_3x3x5_k3/preview/01_assembled_colored.png)

零件一览（侵蚀 0.5 mm/面：`p05d9fe6b` 28 格 49.0×29.0×29.0 mm 桥接 2.00 cm²；`p2693fa10` 3 格 29.0×9.0×9.0 mm 桥接 0；`p8b2b8306` 7 格 29.0×19.0×19.0 mm 桥接 0）：

![旋转锁（生成）零件一览](designs/boxcut_rotate_3x3x5_k3/preview/03_parts_overview.png)

拼装步骤（由通用拆解倒序（v2 内核，含转动步）：起始 `p2693fa10` 先就位 → 第1步 放入 `p05d9fe6b` → 第2步 `p05d9fe6b` 绕 x 轴逆时针转 90°（转轴过 y=1.5、z=2.5，图示为转完后的朝向）→ 第3步 放入 `p8b2b8306`；页脚：装配态直接脱出 `p8b2b8306` -y；level = 1；通用拆解 3 步（`1.2.0.0.0`），含 1 个转动步）：

![旋转锁（生成）拼装步骤](designs/boxcut_rotate_3x3x5_k3/preview/04_assembly_steps.png)

拼装动画（31 帧，`assembly.gif`）：

![旋转锁（生成）拼装动画](designs/boxcut_rotate_3x3x5_k3/assembly.gif)

其余预览见 `designs/boxcut_rotate_3x3x5_k3/preview/`：`02_assembled_view2.png`、`05_gif_frames.png`（第二行 4 帧是 `p05d9fe6b` 绕 x 轴旋转的中间帧）。

六套示例的产物清单（每个 `designs/boxcut_*/`）：`puzzle.json`、`report.json`、整锁 `assembled.stl`（684 / 612 / 540 / 900 / 636 / 1068 三角）、每件 `stepN_<件>.stl`、`<id>.3mf`、`assembly.gif`、`preview/01..05_*.png`。

复现命令（在 `generator/` 下；`build_boxcut_examples.py` 在 base python 跑，6 个示例合计约 45 s（两套 level-3 占 3.9 s + 29 s），导出 / GIF / 预览要 rc-py312）：

```
D:/miniconda/python.exe scripts/build_boxcut_examples.py
PYTHONUTF8=1 D:/miniconda/envs/rc-py312/python.exe -X utf8 -m lubanlock export designs/boxcut_keyed_3x3x3_k3/puzzle.json --outdir designs/boxcut_keyed_3x3x3_k3 --all --clearance 0.15 --unit 10
PYTHONUTF8=1 D:/miniconda/envs/rc-py312/python.exe -X utf8 -m lubanlock export designs/boxcut_proper_3x3x3_k2/puzzle.json --outdir designs/boxcut_proper_3x3x3_k2 --all --clearance 0.15 --unit 10
PYTHONUTF8=1 D:/miniconda/envs/rc-py312/python.exe -X utf8 -m lubanlock export designs/boxcut_proper_3x3x3_k3/puzzle.json --outdir designs/boxcut_proper_3x3x3_k3 --all --clearance 0.15 --unit 10
PYTHONUTF8=1 D:/miniconda/envs/rc-py312/python.exe -X utf8 -m lubanlock export designs/boxcut_proper_l3_3x3x4_k2/puzzle.json --outdir designs/boxcut_proper_l3_3x3x4_k2 --all --clearance 0.15 --unit 10
PYTHONUTF8=1 D:/miniconda/envs/rc-py312/python.exe -X utf8 -m lubanlock export designs/boxcut_proper_l3_3x3x3_k3/puzzle.json --outdir designs/boxcut_proper_l3_3x3x3_k3 --all --clearance 0.15 --unit 10
PYTHONUTF8=1 D:/miniconda/envs/rc-py312/python.exe -X utf8 -m lubanlock export designs/boxcut_rotate_3x3x5_k3/puzzle.json --outdir designs/boxcut_rotate_3x3x5_k3 --all --clearance 0.5 --unit 10
PYTHONUTF8=1 D:/miniconda/envs/rc-py312/python.exe -X utf8 scripts/render_preview.py designs/boxcut_keyed_3x3x3_k3
PYTHONUTF8=1 D:/miniconda/envs/rc-py312/python.exe -X utf8 scripts/render_preview.py designs/boxcut_proper_3x3x3_k2
PYTHONUTF8=1 D:/miniconda/envs/rc-py312/python.exe -X utf8 scripts/render_preview.py designs/boxcut_proper_3x3x3_k3
PYTHONUTF8=1 D:/miniconda/envs/rc-py312/python.exe -X utf8 scripts/render_preview.py designs/boxcut_proper_l3_3x3x4_k2
PYTHONUTF8=1 D:/miniconda/envs/rc-py312/python.exe -X utf8 scripts/render_preview.py designs/boxcut_proper_l3_3x3x3_k3
PYTHONUTF8=1 D:/miniconda/envs/rc-py312/python.exe -X utf8 scripts/render_preview.py designs/boxcut_rotate_3x3x5_k3
```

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

- `gen --shape free --box 3x3x3 --pieces 3`：盒内切块路线（`lubanlock/boxcut.py`）。专属开关：`--box`（`3x3x3` / `4×2×3` / `4*2*3`）、`--pieces`（≥2）、`--holes`（省略=自动，或 int / `lo-hi`）、`--rotate`、`--turn-play`（默认 0.1）、`--sampler auto|cut|climb|rotor`（默认 auto）。`--shape free` 可以省略：只要出现任一专属开关就自动走 free；`--family` / `--rods` 与 free 专属开关互斥（rc 2），`--pre-moves` / `--allow-empty` / `--multi` / `--max-group` / `--completion` / `--search-nodes` / `--planner` / `--max-attempts` / `--route` 在 free 路线下不支持（rc 2 并列出开关名）。free 路线复用 `--mode` / `--level` / `--moves` / `--min-piece-cells`（默认 2）/ `--no-unique` / `--no-printable` / `--max-bridge-cm2` / `--max-depth` / `--max-states` / `--unit` / `--clearance` / `--name`。`--rotate` 时 `--moves` 固定为「组移动 + 转动」，首行打印 `box=...、k=...、sampler=...、rotate=True`，统计行打印 `attempts/sampled/evaluated/rejected`。
- `gen --rods N --moves strict|group`：定通用 N 杆路线严格复评用哪套拆解口径（`strict` = v1.0 单件、要求第一件单独脱出；`group` = BurrTools 口径、一步可带多件、分裂后两半各自递归）。别和 `--multi` 混：`--multi` 只让计划采样出现组步，`--moves` 管复评判据。`--family` 给 `--moves` / `--min-piece-cells`、`--rods` 给 `--level/--mode/--completion/...` 都返回退出码 2 并打印不支持清单；free 专属开关传给 `--shape rods` / `--shape family` 同样 rc 2。
- `--moves` 仍只有 `strict` / `group` 两个值；转动锁走 `--shape free --rotate`（free 专属，cli 里自动切换成 `Rules(rotate=True)`，不改 `--moves` 取值）。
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

1. **带旋转的鲁班锁**：能。只支持 90° 整转（绕格棱或格心）、保守扫掠（PATH_PURE，不建模倒角）、间隙不够（play≤0.07）会判不过——这是几何上真会撞。**旋转已经进生成链**：`gen --shape free --rotate`（rotor 采样器：1×1×L 杆 + 一次合法 90° 转动，扫掠区/出口通道留空，其余格随机切块；复评要求 `Rules()` 拆不开 + `Rules(rotate=True)` 拆得开），`designs/boxcut_rotate_3x3x5_k3` 就是它生成的。`--moves` 仍只有 `strict|group`（rotate 是 free 专属开关）；rotor 目前只构造 1×1×L 杆绕格棱转（`_ROTOR_ROD_MAX=3`），不构造合页 / 多件联动转。
2. **非长方体条（任意形状）**：能。求解器（`BitSolver` / `solver` / `disasm`）、装配唯一性计数、可打印性（侵蚀网格 / 闭合 / 桥接）、导出都只吃格子集合，不假设杆；`evaluate_pieces` 的 `keyed` / `proper` / `any` 对任意连通件都适用。**生成器现在有任意形状入口** `gen --shape free`（`lubanlock/boxcut.py`：盒内随机切连通块 + 复评 + 命中即停），2×2 杆家族（`FAMILY_BURR*` / `nrod`）保留为特例路线。代价是组合爆炸：只适合小盒、少量件（3×3×3 / 3×3×5、2–3 件），盒一大或件一多搜索会爆炸。`print_pose` 只试 4 个滚转，不遍历全 24 朝向（三套手设计实测全 24 朝向桥接相同）。
3. **level 2 / level 3 / proper**：能。求解器 `BitSolver.solve_level` 本来就算 level≥2；`evaluate_pieces` 有 `mode='proper'`（装配态不允许任何直接脱出）与 `keyed` / `any`，`min_level` 直接过滤 `level_too_low`。**proper / level≥2 / level≥3 已进生成链**：`gen --shape free --mode proper --level 2|3` 自动走 `climb` 采样器（k≥3）或 `cut`（k=2）并自动随机挖 `0..min(体积−件数, max(1, 体积//4))` 个洞（实心盒里几乎切不出 proper）；level 2 两套 `designs/boxcut_proper_3x3x3_k2`（0.19 s）/ `boxcut_proper_3x3x3_k3`（0.07 s），level 3 两套 `designs/boxcut_proper_l3_3x3x4_k2`（3.87 s，同件两步 L 形换向）/ `boxcut_proper_l3_3x3x3_k3`（29.1 s，两件接力）都是生成产物。限制（实测）：搜索侧没有 level 驱动力（`climb` 打分不含 level，`level_too_low` 只过滤）；3×3×4 上 k=2 `cut` seed0 3.6 s 命中但 seed1 15 s 没中，3×3×3 上 k=2 `cut` 15 s（seed0）/ 45 s（seed2）都没出过 level 3；3×3×3 要 level 3 得 k=3 `climb`（seed1 29 s，其他 seed 未系统摸）；level≥4 与更大盒还没试。2×2 杆 + 固定骨架（burr6/9/10/11、nrod）路线没有改，仍很难长出 proper / level≥2。

## 测试

- 新增 `tests/test_designs.py` 12 项：三份设计 `validate_puzzle`；旋转锁规则记录、唯一转动步且是 `rod`、`Rules.strict()` 与 `Rules()` 都拆不开、独立几何参考 `turn_is_clear` 在 0.1 / 0.08 通过 / 0.07 拒绝、`_assembly_steps` 来源 `general` 且步骤 `['place', 'turn', 'place']`、`count_turn_steps == 1`；拼块锁三件都不是 2×2 杆、`evaluate_pieces(keyed)` 唯一 level-1、严格拆解 2 步、general `1.1.0.0.0`；proper 锁 dof 无直接脱出且有人可滑（`bolt {'+z': 1}` / `base {'-z': 1}` / `latch {}`）、`evaluate_pieces(proper, min_level=2)` 唯一 level-2、general `2.1.0.0.0`。
- `tests/test_boxcut.py` 22 项（M3.4 的 20 项 + M3.5 的 2 项）：`parse_box` 各种写法与坏输入；`_parse_holes` auto / 固定 / 区间 / 坏输入（3×3×3 → (0, 6)，8 格 → (0, 2)）；`generate_boxcut` 六类产物（keyed cut、proper k=2 cut、proper k=3 climb、proper level-3 k=2 cut 3×3×4、proper level-3 k=3 climb 3×3×4、rotate 3×3×5 rotor）逐一核对 id / provenance / level / dof / general（含转动步与 `Rules()` 拆不开）/ `plan_moves` / 可打印性 / 同 seed 可复现；两套 level-3 测试额外钉住 `min_level=3` 生效（level≥3）、无直接脱出、`optimal_moves` 3 步（`steps` 为 `[1, 1, None]`）且 k=2 是同一件两步 / k=3 是两件接力；坏参数（pieces=1、rotate+min_piece_cells=4、keyed+level2、rotor 无 rotate、climb+rotate、climb+keyed、sampler 未知、holes 越界、turn_play=1.0、moves='beam'、time_limit=0）；CLI `--shape free` 端到端 + 隐式 free 判定 + 开关透传 + 互斥 / 不支持开关 rc 2。
- 全量 `python -m unittest discover -s tests`（base python，无 numpy）：`Ran 236 tests in 122.6 s OK (skipped=5)` —— 原 214 个 + `tests/test_boxcut.py` 22 个，旧行为没破；两套 level-3 生成测试合计约 12.4 s（3×3×4 k=2 cut + k=3 climb）。
- `examples/` 目录没有任何改动；`render_preview.py` 泛化后在老示例副本（`out/_tmp_old_example`）上冒烟渲染正常，未覆盖入库预览图。

## 里程碑（v2 部分）

- [x] M3：重构拆解内核 `lubanlock/disasm.py`——照 BurrTools `movementAnalysator_c` / `disassembler_0_c` 重写，覆盖组移动（case 1/2）、case 99 合并、分裂递归、case 3 换朝向；`Rules.strict()` 退回 v1.0 语义且与 `solve_level` 在 11 把入库锁上逐项一致（`TestStrictParity`）；转动几何对齐 `rotationgeometry.cpp`（`half=(1−play)/2`、区间认证、只枚举 90°、轴心奇偶限制、只有 PATH_PURE、不建模倒角），独立参考 `tests/ref_geometry.py` 对拍并抓出 `_arc_distance` 负转向弧终点 `-mv`→`-mu` 的假转动 bug；`AAA_most_rotations` 锚点（纯平移 0 solutions；rotate play 0.03→`7.5`、0.1→`6.4`、0.2/0.3→`2.3`，2 次转动 / 5 步）；CLI `gen --rods --moves strict|group`；`export_gif` 能画转动步、`export_stl` 转动告警；`tests/test_export_pose.py` 钉住 11 把锁 GIF 重渲逐字节不变、转动三层闭合、转轴跟滑移、负坐标件、告警通道；测试 122 → 190
- [x] M3.1（schema v0.2 / `GENERATOR_VERSION` 0.6）：`assembled[i].rotation` 支持 3×3 真旋转矩阵与 0..23 朝向 id；`build_puzzle(..., body_rotations=)` 存法透明（全局格 / solution / labels / STL / report / 整锁 STL / GIF 逐字节不变）；12 个示例 JSON 只改 `schema_version` 0.1→0.2；测试 190 → 200
- [x] M3.2：打印姿态滚转选择去掉浮点噪声（#51）——`_POSE_AREA_EPS = 1e-6` mm² 容差比较 + 并列取最小 k；实心 2×2×3 杆平移 / 打乱不变、824 的 0°/90° 并列落到 0°；9 个示例原地重导（14 件 `roll_deg` 变、4 件桥接改善）；测试 200 → 202
- [x] M3.3：三套新模式设计示例入库 `designs/`（旋转锁 / 任意形状拼块锁 / proper level-2，含全量产物与预览）；`build_puzzle(..., general_rules=None)` 让转动规则（含 `turn_play`）进 `solution.general.rules`；`render_preview.py` 读 `provenance.print`、第 04 张按真实状态渲染（支持转动步）、页脚显示 proper / level / 通用拆解；`scripts/build_design_examples.py` 固定几何 + 自检；`tests/test_designs.py` 12 项，全量 214 tests（skipped=1）
- [x] M3.4：盒内切块生成路线 `lubanlock/boxcut.py`——`cut` / `climb` / `rotor` 三种采样器、auto 选型、`holes` 自动随机挖洞（proper / level≥2 取 0..max(1, 体积//4)）、复评链（evaluate_pieces + strict/group/rotate 拆解计划 + 唯一性 + 可打印性，rotate 有效间隙 `max(clearance, turn_play×unit/2)`）、id 带 `-{mode}[-rot]`；CLI `gen --shape free --box --pieces [--holes --rotate --turn-play --sampler]` + 隐式 free 判定 + 冲突 / 不支持开关 rc 2；`scripts/build_boxcut_examples.py` 生成四套示例入库 `designs/boxcut_*`（keyed k3 / proper k2 / proper k3 / rotate 3×3×5 k3，含 STL / 3mf / GIF / 预览）；`tests/test_boxcut.py` 20 项，全量 234 tests
- [x] M3.5：proper level-3 两套生成示例入库 `designs/boxcut_proper_l3_3x3x4_k2`（cut，3.87 s，同件两步 L 形换向再脱出）与 `designs/boxcut_proper_l3_3x3x3_k3`（climb，29.1 s，两件接力铺垫，3 格小钥匙脱出），含全量产物与预览；**不改搜索代码**（`--mode proper --level 3` 现成参数 + 摸底定位到合适的盒 / 采样器）；`scripts/build_boxcut_examples.py` 扩到 6 个示例 + proper 自检按 `min_level` 校验；`tests/test_boxcut.py` 加 2 项 level-3 测试（全量 236 tests）

## 待定 / 还没做

- 更大盒 / 更多件的搜索效率：`boxcut` 现在适合小盒少量件（3×3×3 / 3×3×5、2–3 件），盒一大组合数爆炸；可以让 `climb` / `rotor` 直接以目标函数构造，或给 `cut` 加对称性剪枝
- 搜索侧没有 level 驱动力：level≥3 靠 `level_too_low` 过滤慢慢筛（3×3×3 k=3 climb 约 29 s 命中）；level≥4 还没试，估计要改 `climb` 打分（把 `solve_level` 的步数奖励写进去）或换构造式采样器
- `rotor` 只构造 1×1×L 杆（L≤3）绕格棱的 90° 转动；合页式 / 多件联动转 / 绕格心转还没进采样器
- `--moves` 仍只有 `strict|group`；`evaluate_pieces` 还没有独立的 rotate 复评模式（rotate 在 boxcut 的复评链里做）
- `print_pose` 遍历全部 24 朝向（现在只 4 个滚转）
- 旋转的 PATH_WIGGLE / PATH_SLIDE / PATH_PLANNED / PATH_RAMP 与倒角 bevel
