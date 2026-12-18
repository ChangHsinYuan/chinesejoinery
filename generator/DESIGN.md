# 能力边界与生成算法

本文说明当前生成器**能做什么、不能做什么**，以及**生成算法怎么工作**。使用命令见 [USAGE.md](USAGE.md)。

## 一、能力边界

### 能做的事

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
- burr9 seed 0 的数据：9 件 31 / 30×4 / 29 / 32 / 40 / 36 格 = 288；每件 99.7×19.7×19.7 mm、桥接 0、床面 16.61–19.64 cm²；装配态仅 `p54b65df0`（40 格）可沿 ±x 脱出；`level=1`、`n_optimal=2`；逃逸拆解 51840 序列 / 324 零件顺序；唯一装配（`verify --oracle` 8 项全 PASS，BurrTools 判 level=1、assemblies=24）；默认参数（含唯一装配）88.7 秒，`--no-unique` 时 seeds 0–9 全部 0.42–2.90 秒成功（10 个 seed 出 9 把不同锁，seed 4/5 相同）；10/10 都不同于 chinesejoinery 参考九根锁（288 格 vs 280 格；每把 2–5 件与参考同形，9 件集合无一相等）。
- burr10 / burr11 seed 0（`--completion search --no-unique`）：burr10 0.85 秒出 10 件（40, 36, 36, 33, 31, 30, 27, 27, 26, 26 格 = 312 格）、`plans=10 → completions=7 → evaluated=4`（拒收 `not_keyed` 3、`plan_collision` 3）；burr11 0.85 秒出 11 件（40, 36, 36, 36, 33, 30, 30, 25, 25, 23, 22 格 = 336 格）、`plans=7 → completions=3 → evaluated=1`（拒收 `plan_collision` 2）。两者都是 keyed、level=1、可打印（99.7×19.7×19.7 mm、桥接 0）、`validate_puzzle` 通过。burr10 seed 0 完整示例已导出到 `examples/generated_burr10_seed0/`（10 件 STL + report、3mf、101 帧 GIF、5 张预览图；装配态仅 `p54b65df0` 可 ±z 脱出，逃逸拆解 1363680 序列 / 1890 零件顺序，`verify` 7 项全 PASS）。加唯一装配检查后：默认 `random` 补全 seed 0 实测 burr10 12.3 秒（`plans=12 → evaluated=6`，拒收 `disconnected` 17796、`not_unique` 3、`not_keyed` 2、`plan_collision` 10）、burr11 57.5 秒（`plans=18 → evaluated=7`，拒收 `disconnected` 27417、`not_unique` 6）都成功；`search` 补全下 burr9 22.7 秒、burr10 4.2 秒成功，burr11 seed 0 很慢（见下方实测）。
- burr11 seed 0 完整示例 `examples/generated_burr11_seed0/`（默认 `--family burr11 --seed 0` = `random` 补全 + 唯一装配，65.3 秒）：11 件 `p0d3959ca` 26、`p0e638baa`×3 30、`p54b65df0` 40（key）、`p895e594e` 28、`pa115b642`×2 22、`pb7183aaf`×3 36 = 336 格；`plans=18 → completions=27424 → evaluated=7`（拒收 `disconnected` 27417、`not_unique` 6）；装配态仅 key 可沿 ±y 脱出、level=1、唯一装配、逃逸拆解 322560 序列 / 120 零件顺序；11 件 STL（99.7×19.7×19.7 mm，桥接 0）+ report、3mf、111 帧 GIF、5 张预览图；`verify --oracle` 8 项 PASS（BurrTools 判 level=1、assemblies=72、solutions=72）。
- 多件平移（`--multi`，seed 0）：burr6 + `--completion search` 0.43 秒，6 件 24/17/17/16/15/15 格，计划里有 1 个多件步 `["1008","1935","888"] -y escape`（三根一起从 -y 抽出）；burr9 默认 `random` 补全 18.6 秒，9 件 40/34/33/33/30/30/30/30/28 格，计划含 2 个两件步 `["p3ae7a3f7","p0e638baa#3"] -x escape`、`["pfa4e6fa8","p0e638baa#4"] -y escape`。完整示例 `examples/generated_burr6_multi_seed0/`（`gen-burr6-seed0-multi`：6 件 `1` 24、`888` 16、`960` 15、`975` 17、`1008` 15、`1935` 17 格 = 104，计划 3 步 `1 +x` → `1008、1935、888 -y` → `960 +z`，单件逃逸序列 0 → 动画/预览由 `plan_moves` 倒序，31 帧 GIF；`verify --oracle` 8 项 PASS）。
- 空争议格（`--allow-empty`，seed 0）：burr6 默认 `random` 补全 11.3 秒出 6 件 20/19/16/14/14/14 = 97 格（骨架 104 格，7 格谁都不归）；burr9 `search` 96.9 秒出 9 件 35/32/31/31/30/30/30/30/25 = 274 格（骨架 288 格，14 格空着；`plans=18 → completions=656 → evaluated=656`，拒收 `multi_axis` 436、`not_keyed` 213、`unprintable` 6）。均通过 `validate_puzzle`。完整示例 `examples/generated_burr6_empty_seed0/`（`gen-burr6-seed0-empty`：`plans=40 → completions=162722 → evaluated=46`，拒收 `disconnected` 162676、`not_keyed` 33、`multi_axis` 6、`not_unique` 3、`unprintable` 3；key `292` ±y，level=1，唯一装配，逃逸拆解 2400 序列 / 30 零件顺序，60 帧 GIF；`verify --oracle` 8 项 PASS）。

### 不能做的事（当前硬限制）

1. **只有四个零件族 `burr6` / `burr9` / `burr10` / `burr11`**。`generate_puzzle()` 只认 `family in _SKELETONS`（`{'burr6', 'burr9', 'burr10', 'burr11'}`），其他值直接 `ValueError`；骨架写死在 `BURR6_DIMS/BURR6_SLOTS` … `BURR11_DIMS/BURR11_SLOTS`。
2. **换不了其他杆数 / 截面 / 盒子 / 零件形状**：12 根及以上、3×3 截面、其他包围盒、非 2×2×L 柱形件都不支持。十 / 十一杆只是在九杆的 3+4+2 错位骨架上多插平行 x 向杆（`(0,7,4)` / 再加 `(0,1,4)`）；试过的其他排布（手写 4+4+4、12 根、dims 12、加 z 杆等）都失败——随机生成的松散布局里，连通补全几乎全被 `multi_axis` 或 `not_keyed` 拒收（`out/hunt_layouts.py` 草稿实测 150 个随机布局 keyed=0）。能加杆是因为这个错位骨架跨轴杆对交叉很紧，新增平行杆的位置被约束住。
3. **产不出 level≥2 / proper（无 key）型**。原因在搜索空间，不在求解器：
   - 经典六杆**实心骨架**上所有自洽拼法都是「实心六杆锁」，而 Cutler 的穷举结论是实心六杆锁 level 全为 1；
   - 我们实测用 `--level 2` / `--mode proper` 搜 150 个计划（pre_moves 1/2）全部失败：补齐的连通完成要么 level-1（`not_proper`），要么死锁（`unsolvable`）；
   - 九杆同理：pre_moves=1 采样 25000 个补全，连通的 53 个全是 `not_proper`；新加的 `search` 补全、`allow_empty`、`multi` 也没有改变这一点（本段未再专项搜索 level≥2）；
   - 求解器本身会解 level 2：M0.5 的 3 件 level-2 小例，以及 chinesejoinery 九根锁参考（level=2，最优 `4 号 +x 1 格 → 9 号 +z 脱出`；我们的 BitSolver 与 BurrTools 都判 2）；
   - 要出 level≥2 得换骨架 / 放开约束规则。API 里的 `mode='proper'` 和 `min_level` 过滤保留着，换骨架后可直接用。
4. **拆解规则：单件轴向平移 + 同向多件同时平移（`--multi`）**，没有旋转拆解、也没有「不同方向 / 不同步数的多件同时动」。`--multi` 时一步可以是一组杆（默认最多 3 根，`--max-group` 可调）沿同一方向一起滑 / 脱出，组内相对位置不变；`sample_plan`、`_apply_move_constraints`、`_plan_conflict_free`、`verify_plan` 都认 move 组，`puzzle.json` 的 `plan_moves` 里多件步记 `{"pieces": [...], "direction": ..., "steps": ...}`。chinesejoinery 九根锁参考的 14 步拆解后半段主要是同向多件一起平移（如 6、7 号一起下移 10 格），`out/verify_kongming9.py` 实测参考件 + 参考 14 步（含 `(5,6) -z escape`、`(0,2,7) -x 1`、`(1,3) -x 1` 等组步）`_plan_conflict_free=True`、逐步传播全程不失败；但求解器（`BitSolver.solve_level` / `count_escape_orders`）仍按**单件宏步**搜索，只把多件组当作生成阶段的一种计划步，所以参考锁的完整拆解仍复现不了（level=2 前两步可复现；`count_escape_orders`=0）。
5. **空格规则已放开（`--allow-empty`）**：争议格可以谁都不归（非实心锁，零件只要求面连通），所以参考九根锁那种 280 格 / 骨架 288 格（8 格谁都不占）的形状**能表达**了。但参考锁那套精确 9 件形状目前**没被生成器搜出来**：`out/verify_kongming9.py` 用参考件形状单独验证过它能过 `_plan_conflict_free`、传播（参考归属与传播后定义域一致；56 个争议格传播后定义域分布 {1:232, 2:28, 3:26, 4:2}）和 `evaluate_pieces(mode='proper', min_level=2)`（`ok=True`，求解器判 level=2、n_optimal=2）；但 `_completions` 枚举 20 万个补全仍未碰到参考形状（自由格组合空间大），随机/回溯补全都是按随机顺序试的（`--allow-empty` seed 0 实测：burr6 自动随机补全 97 格、burr9 search 274 格），没有以参考形状为目标专门搜索。默认（不传 `--allow-empty`）仍要求每个骨架格归某根杆。
6. 同 seed 结果确定；但**不是每个 seed 都保证成功**——搜索预算（`max_attempts=2000` 个计划）用完仍无解会抛 `RuntimeError`，CLI 返回 1。

### 与 BurrTools 的关系

- BurrTools 是**通用**求解器（任意体素形状、任意件数/盒子，装配 + 拆解；本地 `.tools\burrtools\examples\` 自带 `PelikanBurr.xmpuzzle`（98 步才抽出第一根）、`SolidSixPieceBurrs.xmpuzzle`（全部实心六杆零件库、每件可用 0–6 次让程序自己搜装配）、`Hexsticks.xmpuzzle` 等）。所以「解不了更多」不成立——限制来自生成器只建了四套骨架；BurrTools 本身也不会凭空发明新骨架，它是「给定零件库 + 目标外形」求装配/拆解。
- 我们只把它当**外部 oracle**：通过独立进程调 `burrTxt -d`（拆解），不链接进核心代码（BurrTools 是 GPL-3.0；`.tools/` 已 gitignore，二进制不入库）。
- **计数口径差异**：`burrTxt -d -q` 把同形零件按标签区分（seed 0 三件同形 1024 → 3 assemblies = 3 个标签轨道 × 24 对称）；我们 `solve_assemblies(canonical=True)` 模区域对称 + 同形件互换 = 1。`verify --oracle` 因此只比 `level` 与「可装配（assemblies ≥ 1）」，不比 assembly 计数。

### BurrTools 能不能自己生成（调研结论，v0.8.0）

- **CLI 不能**：`burrTxt.exe` 的选项只有求解/分析用（`-d -p -r -s -q -n -o -t -x -a`），没有生成选项。
- **GUI 的「生成」= 零件库枚举**（官方 gui-doc `PieceGeneration.html`）：给一个基准形状 + 单个方块（piece range 0–10）+ 2×2×6 的 variable voxels，求解时勾 `Expensive rot. check` + `Keep Mirror Solutions`，枚举所有可能的零件（六杆例：1024 个解），再 File → Import Assms，加 `Filter disconnected pieces`、`Drop non notchable` 过滤得 52 个 notchable 零件库；可生成任意被外轮廓约束的 polycube 集合。限制：形状数巨大时不适用、导入不可撤销、镜像要开 Keep Mirror Solution。
- **Burr Design Tools 文档是占位**：`BurrDesignTools.html` 描述的 Constructing / Destruction / Growing 三种设计方法，原文写明 "written as if the features were already implemented"——v0.8.0 里没有实现（二进制里也搜不到对应功能字符串）。
- **examples 的用法**也是「零件库（每件 range 0–6）+ 外形 → 程序搜装配」（`SolidSixPieceBurrs.xmpuzzle`、`DemoPieceGenerator.xmpuzzle`）。
- 结论：BurrTools 的「生成」是枚举零件库 / 搜索装配，不是端到端发明新谜题或新骨架；和我们的「采样拆解计划 → 反推零件」是互补路线。

### 扩展新家族的路子

`RodSkeleton(dims, slots)` 本身是通用的；`generate_puzzle()` 用 `_SKELETONS = {family: builder}` 分发（现有 `burr6_skeleton()` / `burr9_skeleton()` / `burr10_skeleton()` / `burr11_skeleton()`）。加家族 = 写一个 builder 函数 + 注册进 `_SKELETONS`（CLI 的 `--family choices` 一并加上）；`sample_plan` 与约束传播都按 `skel.n` 自动适配任意杆数（多件 move 组也通用）。求解器（`solver.py` / `fastsolver.py`）、装配器（`assembler.py`）、可打印性（`printability.py`，`eroded_grid` 已按每轴最大坐标泛化到任意边长）、导出（`exporter.py`）都与骨架无关；`evaluate_pieces()` 的过滤管线可直接复用。经验：新骨架不能太松——随机布局下连通补全几乎全被 `multi_axis` / `not_keyed` 拒收；当前能稳定出锁的加杆方式是在 burr9 的 3+4+2 错位骨架上加平行 x 向杆（burr10/burr11）；12 根及以上还没找到能出 keyed 锁的紧致排布。补全用 `completion='search'`（回溯 + 连通剪枝）在杆多 / 自由格多时明显更快。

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
4. **唯一装配**：精确覆盖装配器 `solve_assemblies(canonical=True, limit=2) == 1`（模盒子对称 + 同形件互换），否则 `not_unique` 拒收。九杆上这一步最慢（10×10×10 / 288 格，每个候选约 3 s）。

### 第 5 步：可打印性过滤

每件向内侵蚀 0.15 mm 生成三角网格（`eroded_grid` 按每轴 `max_coord+1` 泛化，6×6×6 / 10×10×10 通用），检查网格闭合 / 定向 / 体积 > 0、桥接面积 ≤ `max_bridge_cm2`（默认 0）、床面接触 ≥ `min_bed_cm2`（默认 0）；不过记 `unprintable`。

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

### 模块地图

| 文件 | 职责 |
|---|---|
| `lubanlock/generator.py` | 骨架注册（burr6 / burr9 / burr10 / burr11）、计划采样（含多件组）、约束传播、补全（random / search）、计划核验、候选评估、LLM 反馈循环、输出 |
| `lubanlock/llm_planner.py` | 大模型拆解规划：`load_llm_config` / `chat_completion` / `plan_messages` / `parse_plan` / `verify_plan` / `plan_with_llm`（OpenAI 兼容，仅标准库 urllib） |
| `lubanlock/fastsolver.py` | 位掩码求解器：`analyze_assembled` / `solve_level` / `count_escape_orders` |
| `lubanlock/solver.py` | 集合版求解器（慢速参考实现）与方向常量 |
| `lubanlock/assembler.py` | 精确覆盖装配器 `solve_assemblies`（唯一性判定） |
| `lubanlock/pieces.py` | 连通、旋转规范化、von Känel 编号、规范 ID |
| `lubanlock/printability.py` | 0.15 mm 侵蚀、网格统计、打印姿态、桥接/床面 |
| `lubanlock/puzzle.py` | `puzzle.json` v0.1 读写 / 校验 / 装配并集 |
| `lubanlock/exporter.py` | STL + report.json、Bambu Studio 3mf、GIF（`_assembly_steps`：逃逸序列倒序或 `plan_moves` 倒放，支持多件组步；`PIECE_PALETTE` 12 色） |
| `lubanlock/burrtools.py` | BurrTools 外部对拍（`.xmpuzzle` 导出 + burrTxt 调用） |
| `lubanlock/cli.py` | 命令行四动词 `gen` / `solve` / `verify` / `export`（`--family` 选族、新规则开关、LLM 参数） |
| `scripts/render_preview.py` | 示例目录预览图渲染（01–05 PNG，numpy + Pillow；任何示例目录通用） |
