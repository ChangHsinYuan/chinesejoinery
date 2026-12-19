# 能力边界与生成算法

本文说明当前生成器**能做什么、不能做什么**，以及**生成算法怎么工作**。使用命令见 [USAGE.md](USAGE.md)。

## 一、能力边界

### 能做的事

- **任意杆数**：`gen --rods N`（N≥4）。N=6/9/10/11 直接转调下面四套内置骨架家族（逐字节等价）；其余杆数走 `lubanlock/nrod.py` 的两条通用路线（`--route structured` 对称定向骨架 / `--route free` 随机骨架自由探索 / `auto` 先前者后后者），产物是标准 `puzzle.json`，`solve` / `verify` / `export` 一视同仁。细节见「三、通用 N 杆路线」。
- 在**四套骨架**里按 `--seed` 生成不同的锁（`--family burr6` 默认 / `burr9` / `burr10` / `burr11`）：
  - **burr6 经典六杆**：6 根 2×2×6 柱形件，6×6×6 盒子，三轴各 2 根杆，骨架并集 104 格；32 个「争议格」（被 2–3 根杆同时覆盖的格子）分给谁不同 → 零件缺口形状不同；
  - **burr9 九杆**：9 根 2×2×10 柱形件，10×10×10 盒子，3+4+2 错位排布（x 向 2 根、y 向 4 根、z 向 3 根，排布取自 chinesejoinery 九根锁），骨架并集 288 格；56 个「争议格」（232 格单杆、40 格两杆、16 格三杆）；
  - **burr10 十杆**：在 burr9 骨架上多插 1 根平行 x 向杆 `(0,7,4)` → 3+4+3 排布，10 根 2×2×10 杆、10×10×10 盒子，骨架并集 312 格；72 个争议格（240 单杆 / 56 两杆 / 16 三杆）；
  - **burr11 十一杆**：再加 1 根平行 x 向杆 `(0,1,4)` → 4+4+3 排布，11 根杆、10×10×10 盒子，骨架并集 336 格；88 个争议格（248 单杆 / 72 两杆 / 16 三杆）。
- 产出保证（默认参数）：**keyed**（装配态恰 1 件可动、单轴、能脱出；其余件卡死）、**level = 1**、**唯一装配**、**可打印**（桥接 0、床面接触 > 0）、可导出 STL / 3mf / GIF（`--multi` / `--allow-empty` 时 `id` 带 `-multi` / `-empty` 后缀）。
- 可选扩展规则：
  - `--completion search`：回溯 + 逐件连通剪枝补全（杆多、自由格多时用）；默认 `random` 是均匀枚举/抽样补全。
  - `--multi [--max-group N]`：拆解计划允许同方向多件同时平移（move 组，默认一步最多 3 根），零件 keyed 检查仍按单件自由度；`puzzle.json` 的 `plan_moves` 里记 `{"pieces": [...], ...}`。
  - `--allow-empty`：争议格可以谁都不归（非实心锁，出现空格）。
  - `--planner llm`：拆解计划由任意 OpenAI 兼容 `/chat/completions` 大模型给出（环境变量或 CLI 参数配置，模型输出 `{"moves":[...]}`，本地用同一套传播 + 连通剪枝校验，被拒原因回传重试）。
- burr6 seed 0–9 实测全部成功（0.4–3.5 秒/个），10 把互不相同：

| seed | 6 件的 von Känel 编号 | 逃逸拆解（序列数 / 零件顺序数） |
|---|---|---|
| 0 | 1, 103, 188, 1024, 1024#2, 1024#3 | 4512 / 32 |
| 2 | 1, 52, 188, 1024, 1024#2, 1024#3 | 2400 / 30 |
| 6 | 1, 103, 736, 952, 1024, 1024#2 | 1368 / 22 |
| 8 | 1, 52, 928, 1007, 1024, 1024#2 | 576 / 10 |

- burr6 seed 0 的数据：零件格数 24 + 20 + 18 + 14 + 14 + 14 = 104；装配态仅 `1` 可沿 ±y 脱出；`level=1`、`n_optimal=2`；逃逸拆解 4512 序列 / 32 零件顺序；体积 23.17 / 19.17 / 17.14 / 13.26×3 cm³；床面 11.76 / 11.76 / 11.76 / 9.73×3 cm²；桥接全 0；三角数 576 / 528 / 516 / 372×3。
- burr9 seed 0 的数据：9 件 31 / 30×4 / 29 / 32 / 40 / 36 格 = 288；每件 99.7×19.7×19.7 mm、桥接 0、床面 16.61–19.64 cm²；装配态仅 `p54b65df0`（40 格）可沿 ±x 脱出；`level=1`、`n_optimal=2`；逃逸拆解 51840 序列 / 324 零件顺序；唯一装配（`verify --oracle` 8 项全 PASS，BurrTools 判 level=1、assemblies=24）；默认参数（含唯一装配）88.7 秒（装配器位掩码重写后 15.4 秒，见下），`--no-unique` 时 seeds 0–9 全部 0.42–2.90 秒成功（10 个 seed 出 9 把不同锁，seed 4/5 相同）；10/10 都不同于 chinesejoinery 参考九根锁（288 格 vs 280 格；每把 2–5 件与参考同形，9 件集合无一相等）。
- burr10 / burr11 seed 0（`--completion search --no-unique`）：burr10 0.85 秒出 10 件（40, 36, 36, 33, 31, 30, 27, 27, 26, 26 格 = 312 格）、`plans=10 → completions=7 → evaluated=4`（拒收 `not_keyed` 3、`plan_collision` 3）；burr11 0.85 秒出 11 件（40, 36, 36, 36, 33, 30, 30, 25, 25, 23, 22 格 = 336 格）、`plans=7 → completions=3 → evaluated=1`（拒收 `plan_collision` 2）。两者都是 keyed、level=1、可打印（99.7×19.7×19.7 mm、桥接 0）、`validate_puzzle` 通过。burr10 seed 0 完整示例已导出到 `examples/generated_burr10_seed0/`（10 件 STL + report、3mf、101 帧 GIF、5 张预览图；装配态仅 `p54b65df0` 可 ±z 脱出，逃逸拆解 1363680 序列 / 1890 零件顺序，`verify` 7 项全 PASS）。加唯一装配检查后：默认 `random` 补全 seed 0 实测 burr10 12.3 秒（`plans=12 → evaluated=6`，拒收 `disconnected` 17796、`not_unique` 3、`not_keyed` 2、`plan_collision` 10）、burr11 57.5 秒（`plans=18 → evaluated=7`，拒收 `disconnected` 27417、`not_unique` 6）都成功；`search` 补全下 burr9 22.7 秒、burr10 4.2 秒成功，burr11 seed 0 很慢（见下方实测）。这些是旧装配器的计时；位掩码重写后同一路径分别降到 burr11 random 17.5 秒、burr10 search 2.5 秒、burr11 search 175.7 秒完成（旧 8 分钟未完成），见下。
- burr11 seed 0 完整示例 `examples/generated_burr11_seed0/`（默认 `--family burr11 --seed 0` = `random` 补全 + 唯一装配，65.3 秒）：11 件 `p0d3959ca` 26、`p0e638baa`×3 30、`p54b65df0` 40（key）、`p895e594e` 28、`pa115b642`×2 22、`pb7183aaf`×3 36 = 336 格；`plans=18 → completions=27424 → evaluated=7`（拒收 `disconnected` 27417、`not_unique` 6）；装配态仅 key 可沿 ±y 脱出、level=1、唯一装配、逃逸拆解 322560 序列 / 120 零件顺序；11 件 STL（99.7×19.7×19.7 mm，桥接 0）+ report、3mf、111 帧 GIF、5 张预览图；`verify --oracle` 8 项 PASS（BurrTools 判 level=1、assemblies=72、solutions=72）。
- 多件平移（`--multi`，seed 0）：burr6 + `--completion search` 0.43 秒，6 件 24/17/17/16/15/15 格，计划里有 1 个多件步 `["1008","1935","888"] -y escape`（三根一起从 -y 抽出）；burr9 默认 `random` 补全 18.6 秒，9 件 40/34/33/33/30/30/30/30/28 格，计划含 2 个两件步 `["p3ae7a3f7","p0e638baa#3"] -x escape`、`["pfa4e6fa8","p0e638baa#4"] -y escape`。完整示例 `examples/generated_burr6_multi_seed0/`（`gen-burr6-seed0-multi`：6 件 `1` 24、`888` 16、`960` 15、`975` 17、`1008` 15、`1935` 17 格 = 104，计划 3 步 `1 +x` → `1008、1935、888 -y` → `960 +z`，单件逃逸序列 0 → 动画/预览由 `plan_moves` 倒序，31 帧 GIF；`verify --oracle` 8 项 PASS）。
- 空争议格（`--allow-empty`，seed 0）：burr6 默认 `random` 补全 11.3 秒出 6 件 20/19/16/14/14/14 = 97 格（骨架 104 格，7 格谁都不归）；burr9 `search` 96.9 秒出 9 件 35/32/31/31/30/30/30/30/25 = 274 格（骨架 288 格，14 格空着；`plans=18 → completions=656 → evaluated=656`，拒收 `multi_axis` 436、`not_keyed` 213、`unprintable` 6）。均通过 `validate_puzzle`。完整示例 `examples/generated_burr6_empty_seed0/`（`gen-burr6-seed0-empty`：`plans=40 → completions=162722 → evaluated=46`，拒收 `disconnected` 162676、`not_keyed` 33、`multi_axis` 6、`not_unique` 3、`unprintable` 3；key `292` ±y，level=1，唯一装配，逃逸拆解 2400 序列 / 30 零件顺序，60 帧 GIF；`verify --oracle` 8 项 PASS）。

### 不能做的事（当前硬限制）

1. **`--family` 仍只有四套骨架 `burr6` / `burr9` / `burr10` / `burr11`**。`generate_puzzle()` 只认 `family in _SKELETONS`（`{'burr6', 'burr9', 'burr10', 'burr11'}`），其他值直接 `ValueError`；这四套骨架写死在 `BURR6_DIMS/BURR6_SLOTS` … `BURR11_DIMS/BURR11_SLOTS`。任意杆数要走 `--rods N`（`lubanlock/nrod.py`，见「三、通用 N 杆路线」），它是现编骨架、不复用 `_SKELETONS`。
2. **杆数放开了，截面 / 零件形状没放开**：两条路线都还是 2×2×L 杆（`RodSkeleton` 的 slot 只有轴向 + 截面偏移），3×3 截面、非柱形件、非立方盒子（free 路线的随机盒是三边不等的长方体）不支持。历史上「12 根以上出不来」的真实原因不是骨架太松，而是当时的 `solve_assemblies` 太慢（每节点 ~60k 次操作、124 节点/秒）——位掩码重写后同一个 12 杆候选的精确覆盖在 9.9 秒内穷尽并证明唯一（见「三」节末尾），12 杆现在能搜；但每候选的严格复评要几十秒，默认 60 秒预算只够试 1–2 个候选，所以大杆数要显式给 `--time-limit`，实测见下表。内置家族里十 / 十一杆仍只是在九杆的 3+4+2 错位骨架上多插平行 x 向杆（`(0,7,4)` / 再加 `(0,1,4)`）。
3. **产不出 level≥2 / proper（无 key）型**。原因在搜索空间，不在求解器：
   - 经典六杆**实心骨架**上所有自洽拼法都是「实心六杆锁」，而 Cutler 的穷举结论是实心六杆锁 level 全为 1；
   - 我们实测用 `--level 2` / `--mode proper` 搜 150 个计划（pre_moves 1/2）全部失败：补齐的连通完成要么 level-1（`not_proper`），要么死锁（`unsolvable`）；
   - 九杆同理：pre_moves=1 采样 25000 个补全，连通的 53 个全是 `not_proper`；新加的 `search` 补全、`allow_empty`、`multi` 也没有改变这一点（本段未再专项搜索 level≥2）；
   - 求解器本身会解 level 2：M0.5 的 3 件 level-2 小例，以及 chinesejoinery 九根锁参考（level=2，最优 `4 号 +x 1 格 → 9 号 +z 脱出`；我们的 BitSolver 与 BurrTools 都判 2）；
   - 要出 level≥2 得换骨架 / 放开约束规则。API 里的 `mode='proper'` 和 `min_level` 过滤保留着，换骨架后可直接用。
4. **转动步（case 3）进了求解内核和动画，没进生成链**：`disasm.Rules(rotate=True, turn_play=…)` 会枚举绕轴 90° 换朝向，也能解出 BurrTools 自带的 `AAA_most_rotations`（见「与 BurrTools 的关系」）；`export_gif` 现在按位形渲染，能画转动步（来源是 `solution.general.steps`，见 USAGE「GIF 会画转动」）；带转动步的锁导出 STL 时会在 `report.json` 里单写 `assembly_turn_steps` / `assembly_warning`，因为逐件可打印性指标不覆盖「件在笼内转得动」这一条（见 [PRINCIPLES.md](PRINCIPLES.md) §10.7）。但生成链还是不通：`--moves` 只有 `strict` / `group` 两档（`lubanlock/nrod.py:706`），`sample_plan` / 严格复评都不会用转动步，`puzzle.py:_general_summary` 也固定用 `Rules()`（`rotate=False`），所以导出的 JSON 里目前不会出现转动步。结论：「非转不可才拆得开」的锁目前**生成不出来**，不是**解不出来**、也不是**画不出来**。
5. **v1.0 的计数口径仍是单件宏步**：`BitSolver.solve_level` / `count_escape_orders` 每步只动一件、且要求第一件单独脱出，puzzle.json 里 11 把锁记录的 `level` / `n_optimal` 都是这套口径的产物。v2 内核（`lubanlock/disasm.py`）才实现 BurrTools 的组移动 / case 99 合并 / 分裂递归，它复现的是同一批数值（`TestStrictParity` 逐示例对拍），不是替换。chinesejoinery 九根锁参考的 14 步拆解后半段主要是同向多件一起平移（如 6、7 号一起下移 10 格），`out/verify_kongming9.py` 实测参考件 + 参考 14 步（含 `(5,6) -z escape`、`(0,2,7) -x 1`、`(1,3) -x 1` 等组步）`_plan_conflict_free=True`、逐步传播全程不失败。
6. **空格规则已放开（`--allow-empty`）**：争议格可以谁都不归（非实心、有空格）的形状**能表达**了。但参考锁那套精确 9 件形状目前**没被生成器搜出来**：`out/verify_kongming9.py` 用参考件形状单独验证过它能过 `_plan_conflict_free`、传播（参考归属与传播后定义域一致；56 个争议格传播后定义域分布 {1:232, 2:28, 3:26, 4:2}）和 `evaluate_pieces(mode='proper', min_level=2)`（`ok=True`，求解器判 level=2、n_optimal=2）；但 `_completions` 枚举 20 万个补全仍未碰到参考形状（自由格组合空间大），随机/回溯补全都是按随机顺序试的（`--allow-empty` seed 0 实测：burr6 自动随机补全 97 格、burr9 search 274 格），没有以参考形状为目标专门搜索。默认（不传 `--allow-empty`）仍要求每个骨架格归某根杆。
7. 同 seed 结果确定；但**不是每个 seed 都保证成功**——搜索预算（`max_attempts=2000` 个计划）用完仍无解会抛 `RuntimeError`，CLI 返回 1。

### 与 BurrTools 的关系

- BurrTools 是**通用**求解器（任意体素形状、任意件数/盒子，装配 + 拆解；本地 `.tools\burrtools\examples\` 自带 `PelikanBurr.xmpuzzle`（98 步才抽出第一根）、`SolidSixPieceBurrs.xmpuzzle`（全部实心六杆零件库、每件可用 0–6 次让程序自己搜装配）、`Hexsticks.xmpuzzle` 等）。所以「解不了更多」不成立——限制来自生成器只建了四套骨架；BurrTools 本身也不会凭空发明新骨架，它是「给定零件库 + 目标外形」求装配/拆解。
- 我们只把它当**外部 oracle**：通过独立进程调 `burrTxt -d`（拆解），不链接进核心代码（BurrTools 是 GPL-3.0；`.tools/` 已 gitignore，二进制不入库）。
- **计数口径差异**：`burrTxt -d -q` 把同形零件按标签区分（seed 0 三件同形 1024 → 3 assemblies = 3 个标签轨道 × 24 对称）；我们 `solve_assemblies(canonical=True)` 模区域对称 + 同形件互换 = 1。`verify --oracle` 因此只比 `level` 与「可装配（assemblies ≥ 1）」，不比 assembly 计数。
- **拆解模型对齐情况（v2 内核 `lubanlock/disasm.py`）**：上游 `movementAnalysator_c::find()` 的三类额外后继——整组一起抽（case 1/2）、同步合并移动（case 99）、旋转步（case 3）——加「任何零件被移出即终止 + 两半各自递归」的判据，现在全部有对应开关（`groups` / `merge` / `rotate` / `goal='separate'`）。v1.0 的严格口径（每步只动一件、要求第一件单独脱出）保留成 `Rules.strict()`，实测与 `solve_level` 逐项一致，所以旧结论仍然成立：BurrTools 口径的 level ≤ 我们的，`not_disassemblable` 有可能是模型限制而非真锁死。逐条行号见 [PRINCIPLES.md](PRINCIPLES.md) 第 10 节。
- **转动口径我们只到 PATH_PURE**：上游把一步转动拆成五个路线族（`rotationgeometry.h:248-252`：PATH_PURE / PATH_WIGGLE / PATH_SLIDE / PATH_PLANNED / PATH_RAMP，只有纯轴向平移被排除），还建模倒角 bevel；我们只有「纯绕轴 90°、中途不夹带平移」，也不建模倒角。所以我们的转动步是上游的**可靠子集**——放行的一定能转，拒了的不一定真不能转。永远不要声称与 `burrTxt -R` 等价。
- **手边这版 burrTxt 没有转动代码**：`.tools/burrtools/*.exe` 三个二进制里 grep `'balanced'`、`'rotation'`、`'needs more play'` 全是 0 次命中（对照 `'using assembler'` 命中 2 次，说明不是搜不到），而 `.tools/bt_repo` 源码（99d0b0e，2026-12-10）已有完整的 `-R / -m / -P / -w`。结论：外部 oracle 只能证「纯平移拆不开」，转动那半要靠源码里上游自己的断言。
- **锚点 `AAA_most_rotations.xmpuzzle`（3 件 27+17+12=56 格，严丝合缝铺满 56 格 region）**：
  - 纯平移：burrTxt `-d -q` 报 `1 assemblies and 0 solutions`；我们的 strict / group / group+merge 三种口径同样判拆不开（各 0.1 秒）。两边一致。
  - 上游转动结论（`test/test_rotation_disassembly.cpp:342` 起）：`withoutRotations == nullptr`、`movesText() == "2.3"`、`sumRotations() == 2`，用的是 `model={play 0.081, bevel 0.032}` + `ROTATION_BALANCED`（带 planner）。
  - 我们（PATH_PURE、无倒角）随 play 的实测：0.03 → `7.5`（12 步里 4 步转动，4.5 秒）、0.1 → `6.4`（4/10）、0.2 → `2.3`（2/5，1.0 秒）、0.3 → `2.3`（2/5）。play≥0.2 时步数与上游的 2.3 撞上了，但那是不同口径碰出来的同一个数，**不能当等价证据**；口径差异见上一条。
  - 对拍测试：`tests/test_burrtools_oracle.py::TestRotationOracle`。

### BurrTools 能不能自己生成（调研结论，v0.8.0）

- **CLI 不能**：`burrTxt.exe` 的选项只有求解/分析用（`-d -p -r -s -q -n -o -t -x -a`），没有生成选项。
- **GUI 的「生成」= 零件库枚举**（官方 gui-doc `PieceGeneration.html`）：给一个基准形状 + 单个方块（piece range 0–10）+ 2×2×6 的 variable voxels，求解时勾 `Expensive rot. check` + `Keep Mirror Solutions`，枚举所有可能的零件（六杆例：1024 个解），再 File → Import Assms，加 `Filter disconnected pieces`、`Drop non notchable` 过滤得 52 个 notchable 零件库；可生成任意被外轮廓约束的 polycube 集合。限制：形状数巨大时不适用、导入不可撤销、镜像要开 Keep Mirror Solution。
- **Burr Design Tools 文档是占位**：`BurrDesignTools.html` 描述的 Constructing / Destruction / Growing 三种设计方法，原文写明 "written as if the features were already implemented"——v0.8.0 里没有实现（二进制里也搜不到对应功能字符串）。
- **examples 的用法**也是「零件库（每件 range 0–6）+ 外形 → 程序搜装配」（`SolidSixPieceBurrs.xmpuzzle`、`DemoPieceGenerator.xmpuzzle`）。
- 结论：BurrTools 的「生成」是枚举零件库 / 搜索装配，不是端到端发明新谜题或新骨架；和我们的「采样拆解计划 → 反推零件」是互补路线。

### 扩展新家族的路子

`RodSkeleton(dims, slots)` 本身是通用的；`generate_puzzle()` 用 `_SKELETONS = {family: builder}` 分发（现有 `burr6_skeleton()` / `burr9_skeleton()` / `burr10_skeleton()` / `burr11_skeleton()`）。加家族 = 写一个 builder 函数 + 注册进 `_SKELETONS`（CLI 的 `--family choices` 一并加上）；`sample_plan` 与约束传播都按 `skel.n` 自动适配任意杆数（多件 move 组也通用）。求解器（`solver.py` / `fastsolver.py`）、装配器（`assembler.py`）、可打印性（`printability.py`，`eroded_grid` 已按每轴最大坐标泛化到任意边长）、导出（`exporter.py`）都与骨架无关；`evaluate_pieces()` 的过滤管线可直接复用。

「不写死骨架、任意杆数现编」这条路已经实现为 `lubanlock/nrod.py`（`gen --rods N`，见「三、通用 N 杆路线」），所以现在的边界不再是「只有四套骨架」，而是「每候选的严格复评成本随杆数暴涨」。当年判定「新骨架不能太松」的观察仍然成立：`out/hunt_layouts.py` 草稿在纯随机松散布局上跑 150 个，keyed=0，所以 structured 路线把候选限制在绕 x 轴 90° 对称、并保证每轴都有干净杆的错位排布上；free 路线不限制排布，命中率明显低（八杆实测 44/100 keyed 命中 vs structured 117/137 唯一装配）。补全用 `completion='search'`（回溯 + 连通剪枝）在杆多 / 自由格多时明显更快。

## 二、生成算法

一句话：**随机（或大模型）给一种拆法 → 把拆法翻译成「哪个格归哪根杆」的约束 → 补全剩下的格（随机或回溯）→ 用求解器和可打印性把关；不过就换下一种拆法。**

实现见 `lubanlock/generator.py`（入口 `generate_puzzle()`）与 `lubanlock/llm_planner.py`（大模型规划）。

### 第 1 步：固定骨架

- **burr6**：6 根 2×2×6 的杆摆在 6×6×6 盒子里，x / y / z 每个方向各 2 根、互相穿插。6 根杆一共覆盖 **104 格**（盒子 216 格）：**72 格**只有一根杆经过（归属固定），**32 格**被 2–3 根杆同时覆盖（争议格，每格 2–3 个候选归属）。
- **burr9**：9 根 2×2×10 的杆按 3+4+2 错位排布摆在 10×10×10 盒子里（slots：x 向 `(0,5,4),(0,3,4)`；y 向 `(1,3,3),(1,5,5),(1,3,5),(1,5,3)`；z 向 `(2,4,4),(2,2,4),(2,6,4)`）。9 根杆一共覆盖 **288 格**：**232 格**单杆、**40 格**两杆、**16 格**三杆 → **56 个争议格**，每根杆 40 格。
- **burr10 / burr11**：在 burr9 的 slots 上追加平行 x 向杆 `(0,7,4)`（burr10：3+4+3 = 10 根，**312 格** / **72 争议格**：240 / 56 / 16）和再追加 `(0,1,4)`（burr11：4+4+3 = 11 根，**336 格** / **88 争议格**：248 / 72 / 16）。

争议格归谁，决定了每根杆被挖掉哪些缺口（即零件形状）；`allow_empty=True` 时争议格还可以「谁都不归」（空格）。

### 第 2 步：采一个拆解计划（`sample_plan` 或大模型 `plan_with_llm`）

- **随机路径（默认 `planner='random'`）**：先来 `pre_moves` 个有界「预步」（默认 0 个；要求 level≥2 时取 level-1 个）：随机挑一件、一个方向、滑 1–2 格；然后把 n 件逐个**脱出**：随机排顺序、随机挑方向，让它们滑出盒子。`multi=True` 时每步可以选一个组（大小 ≤ `max_group`，默认 3）同向移动。
- **大模型路径（`planner='llm'`）**：`llm_planner.plan_with_llm` 把骨架（盒子尺寸 + 每根杆的轴向与固定车道）写成中文提示词，POST 到 OpenAI 兼容的 `/chat/completions`（配置走 `LUBANLOCK_LLM_BASE_URL` / `LUBANLOCK_LLM_API_KEY` / `LUBANLOCK_LLM_MODEL` 或 CLI 参数，兜底 `OPENAI_BASE_URL` / `OPENAI_API_KEY`；不写死厂商），要求模型只输出 `{"moves":[{"pieces":[i,...],"direction":"+x","steps":1|"escape"}, ...]}`；`parse_plan` 容忍代码围栏 / 前后文字 / `piece` 单数 / 方向写作 `x+` 等，`verify_plan` 用和随机计划完全相同的传播 + 连通剪枝校验。

每试一步都做**约束传播**（`_apply_move_constraints`，弧一致性）：移动件（或 move 组）沿某方向滑动时，滑行路线上会撞到的格对 `(c, c2)` 不能一个归它、另一个归挡路的 j——某格确定归它就从 `c2` 的候选里删掉 j，反之亦然，反复推到不动；任何格候选被删空 ⇒ 这个计划不可能，作废（随机路径重采；LLM 路径把原因作为 feedback 回传模型重试）。另有**连通剪枝** `_connectable_ok`：每件已确定的格必须能通过它的候选格连成一片。`allow_empty=True` 时每格候选里多一个「空位」 (`EMPTY_OWNER=-1`)。

### 第 3 步：补全与计划核验（`_completions` / `_search_completions` + `_plan_conflict_free`）

- **`completion='random'`（默认）**：传播后剩下的自由格（候选 ≥2 个）穷举其归属，上限 4096 种组合（API 参数 `max_completion_combos`，超了随机抽 4096 种）；每种得到一个完整切割方案。有零件不连通的直接剔除（统计里记 `disconnected`）。
- **`completion='search'`**：回溯搜索自由格归属（先按候选数 MRV 排序），每放一个格立刻做逐件连通剪枝（`_piece_connectable`），每计划最多 `search_nodes=5000` 个节点。杆多、自由格多时比随机补全快得多（burr9 seed 0：随机补全试 1028 个才 1 个进评估、`search` 2 个计划 1 个补全即中；十/十一杆只有 `search` 能约 1 秒出锁）。
- 连通的补全还要过**计划核验** `_plan_conflict_free`：按计划从装配态逐步模拟平移（move 组按组平移），任何一步路径撞到别的件就判 `plan_collision` 拒收——弧一致性只传播「确定归属」的格对，自由格之间的冲突靠这步兜底（burr9 实测里 seed 0 有 2 个补全被它拦下）。

### 第 4 步：求解器过滤（`evaluate_pieces`，最花时间）

对每个连通且计划核验通过的候选方案：

1. **装配态自由度**：keyed 要求恰 1 件可动、只能沿一个轴、且能脱出；装配态出现多轴可动拒收（`multi_axis`）；没满足 keyed 拒收（`not_keyed`）；proper 要求装配态无逃逸（`not_proper`）；
2. **level**：位掩码求解器 `BitSolver.solve_level` 跑状态图 BFS，要求 `level ≥ min_level`；死锁判 `unsolvable` 拒收；状态数超限判 `state_limit` 拒收；
3. **逃逸拆解**：`count_escape_orders()` 数「每步直接抽出」的序列数；
4. **唯一装配**：精确覆盖装配器 `solve_assemblies(canonical=True, limit=2) == 1`（模盒子对称 + 同形件互换），否则 `not_unique` 拒收。九杆上这一步最慢（10×10×10 / 288 格，每个候选约 3 s）。内置家族（`--family`）默认始终要求；通用 N 杆（`--rods`）按杆数自动——≤12 杆要求、13 杆起不要求（`nrod._UNIQUE_MAX_RODS`，见第三节要点 3）。

### 第 5 步：可打印性过滤

每件向内侵蚀 0.15 mm 生成三角网格（`eroded_grid` 按每轴 `max_coord+1` 泛化，6×6×6 / 10×10×10 通用），检查网格闭合 / 定向 / 体积 > 0、桥接面积 ≤ `max_bridge_cm2`（默认 0）、床面接触 ≥ `min_bed_cm2`（默认 0）；不过记 `unprintable`。导出用的打印姿态在 4 个滚转里先挑床面最大、再挑桥接最小，面积按 `1e-6 mm²` 容差比较、并列取最小 k（#51：物理等分的滚转只差 ~1e-12 求和噪声，精确比较会让同形件随装配位置翻档）。

### 第 6 步：成功返回，否则换下一个计划

返回 `puzzle.json`（provenance 带 seed、生成器版本 `0.4`、骨架、`planner` / `completion`、这条拆解计划 `plan_moves`、每件可打印性报告、生成统计：`plans` / `feasible_plans` / `completions` / `evaluated` 与 `rejected` 拒收原因计数，多件组步骤记作 `{"pieces": [...]}`）。失败就换下一个计划：随机路径重采；LLM 路径把「计划过了几何传播但补全全被求解器拒收」写进 feedback 回传模型，让它换个拆法；最多试 `max_attempts=2000` 个计划，用完抛 `RuntimeError`。

### 预算参数

| 参数 | 默认 | 作用 |
|---|---|---|
| `max_attempts` | 2000 | 最多采多少个拆解计划（LLM 路径 = 最多调多少次模型 + 补全） |
| `max_completion_combos` | 4096 | `random` 补全每个计划最多枚举多少种所有权方案 |
| `search_nodes` | 5000 | `search` 补全每个计划最多搜索多少节点 |
| `max_slide` | 2 | 预步 / 有界滑动最多滑动格数 |
| `max_depth` / `max_states` | 8 / 200000 | 求解器 BFS 预算（生成阶段） |
| `pre_moves` | 0（level≤1）/ min_level-1 | 计划里的有界预步数 |
| `allow_empty` | False | 争议格可谁都不归 |
| `multi` / `max_group` | False / 3 | 允许同向多件同时平移；一步最多几根 |
| `completion` | `'random'` | 补全方式：`random` 枚举抽样 / `search` 回溯 + 连通剪枝 |
| `planner` | `'random'` | 拆解计划来源：`random` 采样 / `llm` OpenAI 兼容大模型 |

### seed 0 实跑数字

- **burr6**：耗时 0.88 秒；`plans=3`（试了 3 个计划）→ `feasible=3` → `completions=12`（12 个补全，其中 9 个 `disconnected` 剔除）→ `evaluated=3`（3 个连通方案进求解器，2 个 `not_unique` 拒收）→ 1 个通过：`1(24格) 103(20) 188(18) 1024×3(14)`，level=1，最优步 2 个（1 号 ±y 脱出），逃逸拆解 4512 序列 / 32 零件顺序。
- **burr6 + `--completion search` + `--multi`**：0.43 秒；6 件 24/17/17/16/15/15 格；`plan_moves` 含 1 个多件步 `["1008","1935","888"] -y escape`，其余为单件步。
- **burr6 + `--allow-empty`（`random` 补全）**：11.3 秒；6 件 20/19/16/14/14/14 = 97 格（骨架 104 格，7 格谁都不归），`validate_puzzle` 通过。
- **burr9**：默认参数（唯一装配 + 可打印）耗时 88.7 秒；`plans=17` → `feasible=17` → `completions=11521`（`disconnected` 11493、`plan_collision` 2 剔除）→ `evaluated=26`（25 个 `not_unique` 拒收）→ 1 个通过：9 件 31 / 30×4 / 29 / 32 / 40 / 36 格，level=1，最优步 2 个（`p54b65df0` ±x 脱出），逃逸拆解 51840 序列 / 324 零件顺序；耗时大头在唯一装配检查。`--no-unique` 时 seeds 0–9 全部 0.42–2.90 秒（10 个 seed 里 9 把互不相同，seed 4/5 同一把）。
- **burr9 + `--completion search`**：`--no-unique` 0.46 秒（`plans=2 → completions=1 → evaluated=1`），9 件 40/36/36/31/31/30/30/30/24 格；带唯一装配 22.7 秒（`plans=4 → evaluated=8`，拒收 `not_unique` 6、`unprintable` 1）。
- **burr10 + `--completion search`**：`--no-unique` 0.85 秒（`plans=10 → completions=7 → evaluated=4`，拒收 `not_keyed` 3、`plan_collision` 3），10 件 40/36/36/33/31/30/27/27/26/26 格；带唯一装配 4.2 秒（`plans=10 → evaluated=5`，拒收 `not_keyed` 3、`plan_collision` 3、`not_unique` 1）。
- **burr11 + `--completion search`**：`--no-unique` 0.85 秒（`plans=7 → completions=3 → evaluated=1`，拒收 `plan_collision` 2），11 件 40/36/36/36/33/30/30/25/25/23/22 格；带唯一装配（`search`）seed 0 很慢：每个候选过 `solve_assemblies` 约 4.2–8.7 秒，带计时的诊断运行 57 秒评估完 9 个候选且全是 `not_unique`，完整运行 8 分钟仍未完成（已终止）；默认 `random` 补全 + 唯一装配则 57.5 秒成功。推荐 burr11 用 `--no-unique` 或默认 `random` 路径。
- **burr9 + `--completion search --allow-empty`**（`require_unique=False`）：96.9 秒出 9 件 35/32/31/31/30/30/30/30/25 = 274 格（288 格骨架，14 格谁都不归；`plans=18 → completions=656 → evaluated=656`，拒收 `multi_axis` 436、`not_keyed` 213、`unprintable` 6）。
- **装配器位掩码重写后复测（seed 0，含唯一装配）**：上面几条带唯一装配的计时是旧 `solve_assemblies` 跑的，重写后同一 seed / 同一补全路径命中的锁与拒收计数逐字段不变（RNG 消费顺序没动），只有耗时变了——burr9 `random` 88.7 → **15.4 秒**（`plans=17 → evaluated=26`，拒收 `disconnected` 11493、`not_unique` 25、`plan_collision` 2）、burr9 `search` 22.7 → **4.7 秒**、burr10 `random` 12.3 → **6.7 秒**、burr10 `search` 4.2 → **2.5 秒**（`plans=10 → evaluated=5`，拒收 `not_keyed` 3、`plan_collision` 3、`not_unique` 1）、burr11 `random` 57.5 → **17.5 秒**（`plans=18 → evaluated=7`，拒收 `disconnected` 27417、`not_unique` 6）、burr6 默认 0.88 → **0.8 秒**。最关键的差别是 burr11 `search` + 唯一装配：旧实现 8 分钟没跑完（每个候选 4.2–8.7 秒全卡在唯一性穷尽），新实现 **175.7 秒完成**（`plans=60 → evaluated=2094`，拒收 `not_keyed` 1875、`not_unique` 218、`plan_collision` 81）——不再是「这条路径不可用」，只是慢。`--no-unique` 与 `--allow-empty` 那些数字本来就不经过唯一装配穷尽，保持不变。全量测试 109 个（base 59.7 秒 / rc-py312 68.7 秒，各跳过 1 个）。

### 模块地图

| 文件 | 职责 |
|---|---|
| `lubanlock/generator.py` | 骨架注册（burr6 / burr9 / burr10 / burr11）、计划采样（含多件组）、约束传播、补全（random / search）、计划核验、候选评估、LLM 反馈循环、输出 |
| `lubanlock/nrod.py` | 通用 N 杆路线：对称骨架枚举与解析评分、随机骨架、keyed 阻塞子句局部搜索、严格复评（求解器 → 完整拆解 → 网格 → 桥接/床面）、`generate_nrod` 分发 |
| `lubanlock/llm_planner.py` | 大模型拆解规划：`load_llm_config` / `chat_completion` / `plan_messages` / `parse_plan` / `verify_plan` / `plan_with_llm`（OpenAI 兼容，仅标准库 urllib） |
| `lubanlock/fastsolver.py` | 位掩码求解器：`analyze_assembled` / `solve_level` / `count_escape_orders` |
| `lubanlock/solver.py` | 集合版求解器（慢速参考实现）与方向常量 |
| `lubanlock/assembler.py` | 精确覆盖装配器 `solve_assemblies`（唯一性判定）：位掩码 DFS，`by_cell[pi][b]` 记「件 pi 的摆法 li 盖住格 b」、`bad[pi]` 增量累计被挡摆法，选空格 = 按位与 + `bit_count`；canonical 去重在搜索**过程中**做，所以 `limit` 能真正提前止损 |
| `lubanlock/pieces.py` | 连通、旋转规范化、von Känel 编号、规范 ID |
| `lubanlock/printability.py` | 0.15 mm 侵蚀、网格统计、打印姿态、桥接/床面 |
| `lubanlock/puzzle.py` | `puzzle.json` v0.2 读写 / 校验 / 装配并集（`rotation`：`"identity"` / 3×3 真旋转矩阵 / 0..23 朝向 id；`build_puzzle(..., body_rotations=)` 换存法不改全局格） |
| `lubanlock/exporter.py` | STL + report.json、Bambu Studio 3mf、GIF（`_assembly_steps`：逃逸序列倒序或 `plan_moves` 倒放，支持多件组步；`PIECE_PALETTE` 16 色） |
| `lubanlock/burrtools.py` | BurrTools 外部对拍（`.xmpuzzle` 导出 + burrTxt 调用） |
| `lubanlock/cli.py` | 命令行四动词 `gen` / `solve` / `verify` / `export`（`--family` 选族、`--rods/--route/--time-limit/--verbose` 通用路线、新规则开关、LLM 参数） |
| `scripts/render_preview.py` | 示例目录预览图渲染（01–05 PNG，numpy + Pillow；任何示例目录通用） |

## 三、通用 N 杆路线（`lubanlock/nrod.py`）

`--family` 是「人挑好骨架」，`--rods N` 是「让程序自己现编骨架」。两者产出的 `puzzle.json` 结构一致，区别只在骨架怎么来、候选怎么筛。

### 分发

`generate_nrod(rods, route=..., time_limit=...)`：

- `rods in KNOWN_RODS`（6 / 9 / 10 / 11）→ 直接 `return generate_puzzle(family=KNOWN_RODS[rods], ...)`，不走任何新代码（`tests/test_nrod.py` 断言这条路径的输出与直接调 `generate_puzzle` 逐字节相同，且不带 `route` 字段）；此时传 `--route` 会报 `ValueError`，因为路线只对现编骨架有意义。
- `rods < 4` → `ValueError`（4 杆是能保证三轴都有杆、且每轴至少 1 根的最小情形）。
- 其余杆数按 `route` 走两条路线之一（`auto` = 先 structured 用掉 60% 预算，再 free）。

### 路线 structured（对称定向搜索）

1. **盒尺寸**：`_structured_Ls(n)` 取第一个能让 `_structured_splits(n, L)` 非空的 L，搜索 L 和 L+1。split 是 `(nx, k, k)`：x 向 `nx` 根、y 向 `k` 根、z 向 `k` 根，`nx + 2k = n`。绕 x 轴 90° 的旋转把 y 向槽 `(a,b)` 映到 z 向槽 `(b, L-2-a)`，所以只需给 x 向截面列表 `xl` 和 y 向截面列表 `yl`，骨架就定了。
2. **枚举 + 解析评分**：`_structured_layouts(n, L, rng, combo_cap, set_cap, deadline)` 在 `L×L` 的截面上枚举 `_x_layouts`（x 杆截面，两两不冲突）与 `_disjoint_sets`（y 杆截面互不相交），组合后交给 `_score_layout` **纯解析**地算出 `(union, -min_deg, -clean)`：并集越小、跨轴交叉度越小、干净杆（没有被任何同向杆「贴满 2 格」的杆）越多越靠前。这一步不建 `RodSkeleton`、不求解，216 个 L=5 布局评完不到 0.1 秒。没有干净杆的布局直接丢弃（`clean == 0 → None`）。
3. **keyed 阻塞子句**：`_keyed_terms(sk)` 对「key 件 k 沿方向 d 零碰撞脱出、其余每根杆沿各自 6 个方向 1 步都卡死」生成子句，每子句带见证格列表。子句数 = `6·(n-1) + 4 = 6n-2`（8 杆 46 条，12 杆 70 条）。
4. **局部搜索**：`_Search` 是 WalkSAT 风格的归属搜索——状态是每个争议格归哪根杆， cost = 未满足子句加权和 + 零子句惩罚 + 断连惩罚，每步随机挑一个「在不满足子句里 / 自己或邻居断连」的争议格换主人。预算是纯步数（`steps=1500, restarts=1`）。

`_Search` 的断连修复有两种走法（把自己的边缘格送出去 / 把自己覆盖但归了别人的争议格抢回来），实测后一种「搭桥」是命中率的决定因素，只裁剪时几乎搜不到解。

### 路线 free（自由探索）

不做对称约束：`_boxes_for(n)` 给若干随机长方体盒（最小边 ≥5，保证每轴放得下 2×2 截面），`_random_skeleton(rng, n, boxes)` 在盒里按三方向平衡分配随机放 n 根杆，要求并集连通、每轴至少 1 根，`_candidate_splits` 只提供该盒尺寸下的分配上限。每个骨架最多试 `terms_per_skel=8` 个约束候选，最多换 `max_skeletons=200` 个骨架。形状比 structured 野（同尺寸下 union / contested 分布更散），命中率更低，但能出 structured 排不出来的杆数分配。

### 严格复评链（两条路线共用）

局部搜索给出的只是一份「争议格归属表」→ 零件形状，离一把合格的锁还差五道关，`_strict_eval` 按顺序过：

1. **最小格数门槛** `min_piece_cells`（默认 `_MIN_PIECE_CELLS = 4` = 一整个 2×2 断面）：任一零件格数低于门槛直接记 `tiny_piece` 拒收。放在最前面是因为它 O(N) 就能算，而下面的求解器要跑秒级——1 格碎件本来就不可打印，没必要为它花一次精确覆盖穷尽。`--min-piece-cells 0` 关闭。
2. `evaluate_pieces(mode='keyed', min_level=1, require_unique=..., max_depth=10, max_states=200_000)`：装配态恰 1 件可动、单轴、能脱出，level≥1；要唯一时走 `solve_assemblies(canonical=True)` 精确覆盖。
3. `_full_disassembly_plan`：反复 `solve_level` 取下一个最优步、把脱出的件从状态里删掉，直到 n 件全部取出。八杆脚本阶段的经验是「有 key 不等于拆得完」，所以这一关是硬要求，步数记进 `provenance.disassembly_moves`。
4. `piece_report` 网格：每件侵蚀 0.15 mm 后闭合、朝向一致、体积 > 0。
5. 桥接 / 床面阈值：`max_bridge_cm2=None`（默认）时不按桥接拒收，改把命中那把锁的实际最大桥接记进 `provenance.print.max_bridge_cm2`，`verify` 按这个阈值对账（CLI 会在生成完成时打印「verify 请加 `--max-bridge-cm2 X.XX`」）。

`--no-printable` 时第 5 关整个跳过。

### 时间预算与可复现性

`--time-limit`（默认 60 秒）是墙上时间，但只在**阶段之间**生效：局部搜索的每轮预算是纯步数（`steps=1500`、`restarts=1`），`_strict_eval` 在求解器关和拆解计划关之前各查一次截止，`_full_disassembly_plan` 每解一步查一次。单关内部不可中断，所以实际耗时 = 预算 + 最多一个阶段的溢出（12 杆实测一关 47.5 秒）。可复现性由此保证：同一 seed 只要命中，逐字节相同，唯一例外是 `provenance.generation.time_s`；`tests/test_nrod.py` 用剥掉 `time_s` 后的逐字节对拍测这条性质。

### 实测

下表除注明外是 `min_piece_cells` 门槛加入**之前**扫的（当时的默认没有格数门槛，所以会出现 1 格碎件）；门槛后的同口径对照见「要点四条」之后那张表。

| 杆数 | 路线 | seed / 预算 | 结果 | 墙上时间 | 骨架与拆解 |
|---|---|---|---|---|---|
| 4 | structured | seed 0 / 60 s | 命中（唯一装配） | 3.1 s | 5×5×5，split 2+1+1，union 58，4 件 10–17 格，拆 4 步，桥接 0.97 cm² |
| 4 | structured | seed 1 / 60 s | 命中 | 0.3 s | 同骨架，4 件 12–16 格，拆 4 步 |
| 5 | structured | seed 0 / 60 s | 命中 | 2.5 s | 6×6×6，split 1+2+2，union 80，5 件 15–19 格，拆 6 步，桥接 1.97 |
| 5 | structured | seed 1 / 60 s | 命中 | 1.1 s | 同骨架，5 件 13–23 格，拆 5 步，**桥接 0** |
| 7 | structured | seed 0 / 60 s | 命中 | 2.2 s | 6×6×6，split 3+2+2，union 108，7 件 12–19 格，拆 8 步，桥接 1.00 |
| 7 | structured | seed 1 / 60 s | 命中 | 1.0 s | 同骨架，拆 8 步，`rejected={}`（第一个候选就过） |
| 8 | structured | seed 0 / 60 s | 命中 | 1.3 s | 5×5×5，split 2+3+3，union 90，8 件 9–14 格，拆 9 步，桥接 1.94 |
| 8 | structured | seed 1 / 60 s | 命中 | 3.4 s | 同骨架，8 件 8–15 格，拆 8 步，桥接 1.97 |
| 12 | structured | seed 0 / 60 s（默认唯一装配） | **失败** | 60.1 s | 只跑到 1 个布局 / 17 个候选，2 个进复评各花 8.3 / 48.0 秒后预算耗尽 |
| 12 | structured | seed 0 / 240 s + 关唯一性 | 命中 | 16.8 s | 5×5×5，split 4+4+4，union 112，12 件 4–14 格，拆 12 步，桥接 2.91 |
| 12 | structured | seed 1 / 同上 | 命中 | 3.1 s | 同骨架，12 件 **1**–12 格（有一件只剩 1 格），拆 12 步 |
| 12 | structured | seed 2 / 同上 | 命中 | 10.0 s | 同骨架，12 件 5–15 格，拆 14 步 |
| 12 | free | seed 0 / 120 s + 关唯一性 | 命中 | 1.0 s | 6×7×7，split 4+4+4，union 213，12 件 10–23 格，拆 13 步，桥接 1.97 |
| 13 | structured | seed 0 / 60 s（**新默认**：13 杆起自动关唯一装配） | **命中** | 28.8 s | 6×6×6，split 5+4+4，union 160，13 件 1–18 格（含一件 1 格），拆 14 步（1 个中间滑步），桥接 2.94；`plans=113 → evaluated=39`，拒收 38 `not_disassemblable` |
| 13 | structured | seed 3 / 60 s（**新默认**） | **命中** | 15.4 s | 6×6×6，split 5+4+4，13 件 7–15 格，拆 14 步，桥接 1.97；`plans=49 → evaluated=14`，拒收 13 `not_disassemblable` |
| 13 | structured | seed 0 / 60 s（旧默认：当时 13 杆也要求唯一装配） | 失败 | 60.1 s | L=6 有 31832 个干净布局，试 6 布局 / 63 候选，复评只花 0.3–8.5 秒，拒收 18 `not_disassemblable` + 5 `deadline` |
| 14 | structured | seed 0 / 60 s（旧默认同上） | 失败 | 62.2 s | L=6 16586 布局，split 2+6+6，union 160，contested 144；28 候选，拒收 5 `not_unique`（单次最慢 20.4 秒）+ 5 `not_disassemblable` + 1 `deadline` |
| 13 | structured | seed 0–3 / 120 s + 关唯一性（`route=auto`，命中都落在 structured；等价于新默认） | **4/4 命中** | 17.9–32.3 s | 全部 6×6×6。seed 2 那把：split 5+4+4，union 160，contested 112，密度 0.741（160 = 13 件格数之和，实心），13 件 5–17 格，拆 13 步**全为直接抽出**，逃逸拆解 886896 序列 / 7904 零件顺序，桥接 1.97，`layouts=2`、67 计划 / 21 复评 / 20 拆不完；seed 0 拆 14 步（含 1 个中间滑步）且有一件仅 1 格 |
| 13 | structured | seed 0 / 300 s（`--unique` 手动加回唯一装配） | 命中 | 115.0 s | 零件集合与 id 和默认（关唯一性）的 seed 0 完全相同，拒收统计也一致（39 复评 / 38 拆不完）——唯一性一个候选都没刷掉，纯粹多花 3.5 倍时间；seed 1 同参数 140.9 秒命中 |
| 14 | structured | seed 0–3 / 120 s + 关唯一性（= 新默认） | **4/4 命中** | 7.5–32.2 s | 全部 6×6×6，14 件，拆 14–15 步，最小件 5–9 格，桥接 1.94–2.91 |
| 14 | structured | seed 0 / 300 s（`--unique`） | 失败 | 300 s | 拒收 105 个：93 `not_disassemblable` + 9 `not_unique` + 3 `deadline`；同参数 seed 1 用 73.2 秒命中 |
| 15 | structured | seed 0–3 / 120 s + 关唯一性（= 新默认） | 3/4 命中 | 29.1–47.9 s | 6×6×6，拆 15–20 步，最小件 3–4 格（零件开始变碎）；seed 2 未命中（8 布局 / 31 骨架 / 479 计划，152 拆不完 + 4 超时） |
| 13 杆拆解深度探针 | structured | seed 0 / 600 s | — | 31.3 s | 把 `_full_disassembly_plan` 换成会报「卡在第几步」的版本逐候选统计：38 个候选的直方图 `{1: 26, 2: 10, 3: 1, 4: 1}`，第 4 个骨架命中（拆 14 步）。失败模式是「抽出第一根后全死」而不是预算不够，所以放宽 `--time-limit` + 关唯一性就能出锁 |
| 6 / 9 / 10 / 11 | 分发 | 任意 / — | 与 `generate_puzzle` 逐字节相同 | 0.12 / 0.59 / 0.75 / 5.6 s | provenance 不含 `route` 字段 |

要点四条：

1. **预算守得住**：12 / 13 / 14 杆 `--time-limit 60` 实测 60.1–62.2 秒退出（溢出 <3 秒，来自最后一步 `solve_level` 的 BFS）。
2. **瓶颈是「完整拆解」这一关，不是几何搜索**：13 杆一个 L 就有上万个干净骨架候选，每个候选复评只花零点几到几秒，但几乎全被判 `not_disassemblable`——第一抽合法、拆到一半卡死。12 杆默认唯一装配路径同理（17 个候选只 2 个进复评，各花 8.3 / 48 秒）。不过这一关是**过得去的**：关唯一性 + 120 秒预算下 13 / 14 / 15 杆共 12 个 seed 命中 11 个（唯一失败是 15 杆 seed 2），命中即停本来就在三层做好（`_probe_terms` 首个通过严格复评即返回、`_search_structured` / `_search_free` 首个命中即返回、structured 命中后不再跑 free），所以之前「13 杆以上失败」其实是默认 60 秒 + 默认唯一装配两个默认值叠出来的。
3. **所以 13 杆起默认不要求唯一装配**（`_UNIQUE_MAX_RODS = 12`，`require_unique=None` 时按杆数自动，生效值写进 `provenance.generation.require_unique`）：唯一装配的精确覆盖在 12 杆上单候选就要 8–48 秒，13 杆整把 115–141 秒，14 杆 seed 0 在 300 秒内穷不尽；而对 13 杆它又刷不掉任何候选（seed 0 加 `--unique` 跑出的零件集合与 id 与默认完全相同）。改默认之后 `gen --rods 13` 空手就能出锁（门槛前 seed 0 28.8 秒、seed 3 15.4 秒；现在带格数门槛是 16.9–41.3 秒，见要点 4）。要唯一装配证明就显式 `--unique`，12 杆及以下仍是默认要求。
4. **附带代价是零件会变碎，所以复评加了最小格数门槛**：杆数多、盒子小（12 杆 5×5×5 只有 112 格）时局部搜索会把一根杆削到只剩 1 格（12 杆 seed 1、13 杆 seed 0 各有一件就是个 9.7 mm 立方）。这种碎件**确实锁得住**——13 杆 seed 0 那件 `paa9c9e43`（1 格，位于 (2,2,3)）逐方向量过：六个方向的滑动距离全是 0 格，6 个方向由 4 个不同邻居分担（+x 与 −y 是 `pe2946e35`、−x 是 `p0c5763b7`、+y 与 −z 是 `p4284ed25`、+z 是 `pad2c8a24`），拆解计划里它第 9 步沿 +x 抽出（这是 `provenance.plan_moves` 记录的那份；把件按 id 升序重新喂给求解器会刷出另一份等价计划，那里它第 6 步沿 −x 走——完整拆解计划不唯一，「六面滑动距离全 0」才是它锁得住的判据）。问题不在互锁而在手感：9.7 mm 立方手指捏不住，也不配叫「一根杆」。于是 `_strict_eval` 现在**第一件事**就是 `min_piece_cells`（默认 `_MIN_PIECE_CELLS = 4` = 一整个 2×2 断面，`--min-piece-cells 0` 关闭，生效值写进 `provenance.generation.min_piece_cells`，CLI 打印「最小零件：X 格」）。门槛排在求解器之前意味着它只多刷候选、不会让同一 seed 的命中变早，所以加了门槛之后某些 seed 会换成另一把锁而不是更早出锁。

**加门槛后重跑**（同一台机器单线程，`route=auto`、`require_unique` 交给默认、`min_piece_cells=4`，脚本 `out/sweep.py`）：

| 杆数 | 预算 | 结果 | 最小件格数（seed 0/1/2/3） | 用时 | 与门槛前差在哪 |
|---|---|---|---|---|---|
| 4 / 5 / 7 / 8 | 60 s | **16/16 命中** | 4 杆 10/12/10/13、5 杆 15/13/14/12、7 杆 12/12/11/13、8 杆 9/8/9/5 | 0.2–6.3 s | 一个候选都没被刷掉：杆数小时本来就是整根 2×2 断面 |
| 12（`--no-unique`） | 240 s | **4/4 命中** | 4 / 6 / 5 / 5 | 9.0–14.7 s | seed 0 与入库示例逐字段相同（已 diff 核对，只是拒收里分出 3 个 `tiny_piece`）；seed 1 原来含一件 1 格，换成最小件 6 格的另一把（3.1 → 9.0 秒） |
| 12（默认要唯一装配） | 120 s | 2/4（seed 2 / 3 由 free 路线救回） | — / — / 8 / 10 | 86.4 / 91.3 s | 失败的 seed 0 / 1 拒收里分别有 4 个、5 个 `tiny_piece`，门槛替求解器省下了这些秒级穷尽 |
| 13 | 120 s | **4/4 命中** | 4 / 5 / 5 / 7 | 16.9–41.3 s | seed 1/2/3 的件数与格数集合和门槛前完全相同；seed 0 从「1 格 + 拆 14 步」换成「4 格 + 拆 13 步」的另一把，32.3 → 41.3 秒 |
| 14 | 120 s | **4/4 命中** | 9 / 5 / 7 / 5 | 7.4–29.5 s | 四个 seed 的格数集合与拆解步数全部相同（本来就没碎件） |
| 15 | 120 s | **3/4 命中**（seed 2 仍失败） | 4 / 4 / — / 8 | 27.5–92.1 s | seed 1 相同（最小 4 格，正好过门槛）；seed 0 由 3 格换成 4 格、seed 3 由 3 格换成 8 格（47.9 → 92.1 秒）；seed 2 的 502 个计划里 27 个是碎件 |

结论：门槛没有让任何一档的命中率下降，代价是个别 seed 多刷几个候选；上表所有 seed 的最小件从原来的 1–9 格抬到 4 格以上。把门槛抬到 12 格时 8 杆 seed 0 在 25 秒内 189 个计划刷掉 46 个 `tiny_piece` 仍出不了锁，所以默认取 4（一整个 2×2 断面）而不是更激进的数。

**入库示例**：`examples/generated_burr12_seed0/` 就是表中 seed 0 / 240 秒那一把（`gen --rods 12 --seed 0 --no-unique --time-limit 240`，`provenance.generation.time_s=13.62`——墙上时间随机器状态在 13.6–16.8 秒之间浮动，零件逐字段不变：5×5×5、split 4+4+4、union 112、12 件 4–14 格、拆 12 步、桥接 2.91、`require_unique=false`、`min_piece_cells=4`；加门槛后拒收从「11 个拆不完」分成「3 个 `tiny_piece` + 8 个拆不完」，命中那把没变），导出链走全套 `export --all`（12 件 STL + `report.json` + 整锁 `assembled.stl` 49.7 mm 立方 / 2736 三角 / 105.5 cm³ + `gen-burr12-seed0.3mf` 带切片模板 + `assembly.gif` 118 帧 1305 KB + `preview/01…05`），`verify --max-bridge-cm2 2.91` 7 项全 PASS。`scripts/render_preview.py` 的零件一览页脚现在按 `provenance.print.max_bridge_cm2` 打印实际阈值（阈值 0 才写「无支撑可打印」，否则写「悬空面需支撑或放宽桥接」），八杆两个示例的 `03_parts_overview.png` 已按新页脚重渲染。

`examples/generated_burr13_seed2/` 是表中 13 杆 seed 2 那一把（新默认下重跑：`gen --rods 13 --seed 2 --time-limit 180`，`provenance.generation.time_s=19.35`，文档里出现过的 20.73 / 19.6 秒是同一条搜索的另几次墙上计时；6×6×6、split 5+4+4、union 160、13 件 5–17 格、拆 13 步全为直抽、桥接 1.97、`require_unique=false`、`min_piece_cells=4`；拒收由「20 个拆不完」分成「18 拆不完 + 2 个 `tiny_piece`」，命中那把不变），同一套导出链产出 13 件 STL + `report.json`（Σ 体积 151.1 cm³）+ 整锁 `assembled.stl` 59.7 mm 立方 / 4020 三角 + `gen-burr13-seed2.3mf` 带切片模板 + `assembly.gif` 126 帧 1582 KB + `preview/01…05`，`verify --max-bridge-cm2 1.97` 7 项全 PASS（含 `escape_orders` 886896 序列 / 7904 零件顺序对账）。
