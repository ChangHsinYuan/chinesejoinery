# 能力边界与生成算法

本文说明当前生成器**能做什么、不能做什么**，以及**生成算法怎么工作**。使用命令见 [USAGE.md](USAGE.md)。

## 一、能力边界

### 能做的事

- 在**经典六杆骨架**里按 `--seed` 生成不同的六根锁：
  - 6 根 2×2×6 柱形件，6×6×6 盒子，三轴各 2 根杆，骨架并集 104 格；
  - 32 个「争议格」（被 2–3 根杆同时覆盖的格子）分给谁不同 → 零件缺口形状不同。
- 产出保证：**keyed**（装配态恰 1 件可动、单轴、能脱出；其余 5 件卡死）、**level = 1**、**唯一装配**、**可打印**（桥接 0、床面接触 > 0）、可导出 STL / 3mf / GIF。
- seed 0–9 实测全部成功（0.4–3.5 秒/个），10 把互不相同：

| seed | 6 件的 von Känel 编号 | 逃逸拆解（序列数 / 零件顺序数） |
|---|---|---|
| 0 | 1, 103, 188, 1024, 1024#2, 1024#3 | 4512 / 32 |
| 2 | 1, 52, 188, 1024, 1024#2, 1024#3 | 2400 / 30 |
| 6 | 1, 103, 736, 952, 1024, 1024#2 | 1368 / 22 |
| 8 | 1, 52, 928, 1007, 1024, 1024#2 | 576 / 10 |

- seed 0 的数据：零件格数 24 + 20 + 18 + 14 + 14 + 14 = 104；装配态仅 `1` 可沿 ±y 脱出；`level=1`、`n_optimal=2`；逃逸拆解 4512 序列 / 32 零件顺序；体积 23.17 / 19.17 / 17.14 / 13.26×3 cm³；床面 11.76 / 11.76 / 11.76 / 9.73×3 cm²；桥接全 0；三角数 576 / 528 / 516 / 372×3。

### 不能做的事（当前硬限制）

1. **只有一个零件族 `burr6`**。`generate_puzzle()` 只认 `family='burr6'`，其他值直接 `ValueError`；骨架写死为 `burr6_skeleton()` = `BURR6_DIMS=(6,6,6)` + `BURR6_SLOTS`。
2. **换不了杆数 / 截面 / 盒子 / 零件形状**：9 根、18 根、3×3 截面、其他包围盒、非 2×2×L 柱形件都不支持。
3. **产不出 level≥2 / proper（无 key）型**。原因在搜索空间，不在求解器：
   - 经典六杆**实心骨架**上所有自洽拼法都是「实心六杆锁」，而 Cutler 的穷举结论是实心六杆锁 level 全为 1；
   - 我们实测用 `--level 2` / `--mode proper` 搜 150 个计划（pre_moves 1/2）全部失败：补齐的连通完成要么 level-1（`not_proper`），要么死锁（`unsolvable`）；
   - 求解器本身会解 level 2：M0.5 的 3 件 level-2 小例，我们的求解器和 BurrTools 都判 level 2；
   - 要出 level≥2 得换骨架（如空心六杆、9 根 / 18 根等）。API 里的 `mode='proper'` 和 `min_level` 过滤保留着，换骨架后可直接用。
4. **拆解规则只有「单件轴向平移」**：没有旋转拆解、没有两件同时动。
5. 同 seed 结果确定；但**不是每个 seed 都保证成功**——搜索预算（`max_attempts=2000` 个计划）用完仍无解会抛 `RuntimeError`，CLI 返回 1。

### 与 BurrTools 的关系

- BurrTools 是**通用**求解器（任意体素形状、任意件数/盒子，装配 + 拆解；本地 `.tools\burrtools\examples\` 自带 `PelikanBurr.xmpuzzle`（98 步才抽出第一根）、`SolidSixPieceBurrs.xmpuzzle`（全部实心六杆零件库、每件可用 0–6 次让程序自己搜装配）、`Hexsticks.xmpuzzle` 等）。所以「解不了更多」不成立——限制来自生成器只建了一种骨架；BurrTools 本身也不会凭空发明新骨架，它是「给定零件库 + 目标外形」求装配/拆解。
- 我们只把它当**外部 oracle**：通过独立进程调 `burrTxt -d`（拆解），不链接进核心代码（BurrTools 是 GPL-3.0；`.tools/` 已 gitignore，二进制不入库）。
- **计数口径差异**：`burrTxt -d -q` 把同形零件按标签区分（seed 0 三件同形 1024 → 3 assemblies = 3 个标签轨道 × 24 对称）；我们 `solve_assemblies(canonical=True)` 模区域对称 + 同形件互换 = 1。`verify --oracle` 因此只比 `level` 与「可装配（assemblies ≥ 1）」，不比 assembly 计数。

### 扩展新家族的路子

`RodSkeleton(dims, slots)` 本身是通用的，`generate_puzzle()` 里只硬编码了 `skel = burr6_skeleton()` 和 family 检查。求解器（`solver.py` / `fastsolver.py`）、装配器（`assembler.py`）、可打印性（`printability.py`）、导出（`exporter.py`）都与骨架无关。换骨架 = 参数化骨架定义 + 提供对应的争议格/拆解计划采样；`evaluate_pieces()` 的过滤管线可直接复用。

## 二、生成算法

一句话：**随机试一种拆法 → 把拆法翻译成「哪个格归哪根杆」的约束 → 补全剩下的格 → 用求解器和可打印性把关；不过就换下一种拆法。**

实现见 `lubanlock/generator.py`（入口 `generate_puzzle()`）。

### 第 1 步：固定骨架

6 根 2×2×6 的杆摆在 6×6×6 盒子里：x / y / z 每个方向各 2 根、互相穿插。6 根杆一共覆盖 **104 格**（盒子 216 格）：

- **72 格**只有一根杆经过 → 归属固定；
- **32 格**被 2–3 根杆同时覆盖 → 争议格，每格有 2–3 个候选归属。这些格归谁，决定了每根杆被挖掉哪些缺口（即零件形状）。

### 第 2 步：随机采一个拆解计划（`sample_plan`）

- 先来 `pre_moves` 个有界「预步」（默认 0 个；要求 level≥2 时取 level-1 个）：随机挑一件、一个方向、滑 1–2 格；
- 然后把 6 件逐个**脱出**：随机排顺序、随机挑方向，让它们滑出盒子。

每试一步都做**约束传播**（`_apply_move_constraints`，弧一致性）：件 i 沿某方向滑动时，滑行路线上会撞到的格对 `(c, c2)` 不能一个归 i、另一个归挡路的 j——某格确定归 i 就从 `c2` 的候选里删掉 j，反之亦然，反复推到不动；任何格候选被删空 ⇒ 这个计划不可能，作废重采。另有**连通剪枝** `_connectable_ok`：每件已确定的格必须能通过它的候选格连成一片。

### 第 3 步：补全（`_completions`）

传播后剩下的自由格（候选 ≥2 个）穷举其归属，上限 4096 种组合（API 参数 `max_completion_combos`，超了随机抽 4096 种）；每种得到一个完整 6 件切割方案。有零件不连通的直接剔除（统计里记 `disconnected`）。

### 第 4 步：求解器过滤（`evaluate_pieces`，最花时间）

对每个连通候选方案：

1. **装配态自由度**：keyed 要求恰 1 件可动、只能沿一个轴、且能脱出；装配态出现多轴可动拒收（`multi_axis`）；没满足 keyed 拒收（`not_keyed`）；proper 要求装配态无逃逸（`not_proper`）；
2. **level**：位掩码求解器 `BitSolver.solve_level` 跑状态图 BFS，要求 `level ≥ min_level`；死锁判 `unsolvable` 拒收；状态数超限判 `state_limit` 拒收；
3. **逃逸拆解**：`count_escape_orders()` 数「每步直接抽出」的序列数；
4. **唯一装配**：精确覆盖装配器 `solve_assemblies(canonical=True, limit=2) == 1`（模盒子对称 + 同形件互换），否则 `not_unique` 拒收。

### 第 5 步：可打印性过滤

每件向内侵蚀 0.15 mm 生成三角网格，检查网格闭合 / 定向 / 体积 > 0、桥接面积 ≤ `max_bridge_cm2`（默认 0）、床面接触 ≥ `min_bed_cm2`（默认 0）；不过记 `unprintable`。

### 第 6 步：成功返回，否则换下一个计划

返回 `puzzle.json`（provenance 带 seed、生成器版本、骨架、这条拆解计划 `plan_moves`、每件可打印性报告、生成统计）；失败就换下一个随机计划，最多试 `max_attempts=2000` 个。

### 预算参数

| 参数 | 默认 | 作用 |
|---|---|---|
| `max_attempts` | 2000 | 最多采多少个拆解计划 |
| `max_completion_combos` | 4096 | 每个计划最多补全多少种所有权方案 |
| `max_slide` | 2 | 预步最多滑动格数 |
| `max_depth` / `max_states` | 8 / 200000 | 求解器 BFS 预算（生成阶段） |
| `pre_moves` | 0（level≤1）/ min_level-1 | 计划里的有界预步数 |

### seed 0 实跑数字

耗时 0.88 秒；`plans=3`（试了 3 个计划）→ `feasible=3` → `completions=12`（12 个补全，其中 9 个 `disconnected` 剔除）→ `evaluated=3`（3 个连通方案进求解器，2 个 `not_unique` 拒收）→ 1 个通过：`1(24格) 103(20) 188(18) 1024×3(14)`，level=1，最优步 2 个（1 号 ±y 脱出），逃逸拆解 4512 序列 / 32 零件顺序。

### 模块地图

| 文件 | 职责 |
|---|---|
| `lubanlock/generator.py` | 骨架、计划采样、约束传播、补全、候选评估、输出 |
| `lubanlock/fastsolver.py` | 位掩码求解器：`analyze_assembled` / `solve_level` / `count_escape_orders` |
| `lubanlock/solver.py` | 集合版求解器（慢速参考实现）与方向常量 |
| `lubanlock/assembler.py` | 精确覆盖装配器 `solve_assemblies`（唯一性判定） |
| `lubanlock/pieces.py` | 连通、旋转规范化、von Känel 编号、规范 ID |
| `lubanlock/printability.py` | 0.15 mm 侵蚀、网格统计、打印姿态、桥接/床面 |
| `lubanlock/puzzle.py` | `puzzle.json` v0.1 读写 / 校验 / 装配并集 |
| `lubanlock/exporter.py` | STL + report.json、Bambu Studio 3mf、GIF |
| `lubanlock/burrtools.py` | BurrTools 外部对拍（`.xmpuzzle` 导出 + burrTxt 调用） |
| `lubanlock/cli.py` | 命令行四动词 `gen` / `solve` / `verify` / `export` |
