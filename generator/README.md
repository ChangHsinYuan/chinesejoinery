# 鲁班锁生成器（generator）

> 三步计划第 1 步：开源的体素互锁拼装生成器。本文是工作文档，随讨论更新。
> 使用指南：[USAGE.md](USAGE.md)；能力边界与生成算法：[DESIGN.md](DESIGN.md)。
> 相关：`../assembly/`（第 2 步 零件装配数据集）；`../`（六根锁礼物工程，提供基准数据和打印管线）。

## 目标

输入约束（零件族、数量、包围盒、对称性、难度/互锁要求、可打印性），输出一个互锁体素拼装谜题：

- `puzzle.json`：带版本号的开放格式，同时是第 2 步数据集条目的格式；
- STL / 3mf / 装配动画；
- 完整证明：可解、互锁等级（level）、自由度档案、解是否唯一。

## 问题定义（数学建模）

### 几何层

- 全局格点 Z³，一个 1×1×1 格记作 cell。
- 零件 i：有限 cell 集合 S_i ⊂ Z³，面连通；本体坐标 D_i = S_i − 锚点（锚点取整数格）。
- 位姿 g_i = (R_i, x_i)：R_i ∈ 立方体 24 种旋转，x_i ∈ Z³；占据格子 R_i·D_i + x_i。
- 不干涉：(R_i·D_i + x_i) ∩ (R_j·D_j + x_j) = ∅，∀ i≠j。
- 包围盒 B = bbox(∪_i 占据集)，体积 |B| = W·D·H。

### 静态装配（约束满足）

- 硬约束：两两不干涉；零件族规则（如 2×2×L 柱形件、根数固定）；对称性：选定盒子对称群 H（旋转 24 / 含镜像 48），要求带位姿零件集合在 H 下不变（允许零件互换）。
- 目标：字典序 最小化 |B| → 最大化 |H| → 最大化 level（顺序可调）。
- 退化警告：只优化“包围盒最小 + 不干涉”会退化成一根实心块；必须把“锁”的约束（见下）和零件族作为硬约束。
- 基准：六根锁 6 根 2×2×6 柱，总 104 格，盒子 6×6×6 = 216 格，填充率 48%。

### 动态拆装（状态图可达性）

- 规则第一版写死：拆装只允许轴向平移，一次只动一根。
- 状态 s = (x_1,…,x_n) ∈ Z^(3n)；固定一根在原点去掉整体平移。合法状态 = 两两不干涉。
- 一步（宏步）：选一根 i、轴 a、整数步 k，x_i ← x_i + k·e_a，路径上每个中间整数位移都合法（格点单位立方体逐整数位移检查即可）。与 BurrTools `moves_text` / level 口径一致。
- 脱出（escape）：某根可沿某轴无碰撞平移任意远。完整拆解 = 按序脱出所有零件。
- 判定量：可解；level = 到第一次有零件脱出的最短宏步数；解的数量（模对称与同形零件互换）；拆解树。

### 自由度约束（“锁”而不是“搭积木”）

- 单根自由度锥（其他零件固定）：K_i(q) = {v ∈ R³ : 对所有接触面法向 n，n·v ≤ 0}；维数 0/1/2/3。
- 离散版：合法轴滑方向数 + 最大滑格数 L_i(s,d)（∞ = 可脱出）。集合：可动集 M(s)、逃逸集 E(s)。
- 约束（建议硬约束）：
  - C-DOF1 装配态：除至多一根 key 外所有零件 K_i(q0) = {0}（离散：可动方向 0）；key 只有 1 个轴的 1 维自由度。
  - proper 型（无 key，level ≥ 2）：E(q0) 为空，只允许有界的 1 维滑槽。
  - C-DOF2 级联：level ≥ L；可要求每个阶段 |E(s)| ≤ 1；同时可逃逸 ≥2 根 → 判为积木拒收。
  - 拒收：任一状态有零件出现 ≥2 个轴的可行方向。
- 六根锁实测（黄金基准）：
  - 装配态：只有 key 可动（±x 直接脱出）；其余 5 根一个方向一格都动不了（自由度 0）。
  - 抽 key 后：1024 可 +z 脱出；256 可 −z 但只能滑 2 格（有界）。
  - 抽 1024 后：256 可 −x 脱出；975 可 +y 脱出。
  - 抽 256 后：928 可 −y 1 格（有界）、−z 脱出；824 可 +y 1 格（有界）。
  - 最后两根直接取出。
  - 逃逸拆解（每步都直接抽出）：首根必为 key，第二根必为 1024；共 8 种零件顺序 / 192 种带方向序列；level = 1（最优解 2 个：key 的 ±x）。
- 结论：“锁” = 装配态卡死 + 自由度逐级释放；静态条件只负责紧凑与对称。

### 生成问题（双层）

```
找零件形状 S_i 和装配位姿 g_i，使得：
  硬约束：零件族规则、两两不干涉、对称性要求、
         可解、DOF 约束（C-DOF1/2）、level ≥ L、唯一解（可选）
  优化：字典序 min |B| → max |H| → max level（顺序可换）
```

外层搜“形状 + 摆位”，内层跑精确求解器；实现上用候选筛选管线，不做一步式求解。

## 系统设计

### 模块（规划）

1. 体素/位掩码表示：每根零件一个 Python int bitmask（盒子加一圈余量展开成格子编号）；平移 = 移位，碰撞 = 按位与。
2. solver（自研核心）：精确宏步状态图搜索；输出 level、解数量、拆解序列、自由度档案。
3. 规范化：零件形状模 24 旋转求 canonical（手性镜像算另一个零件）；谜题模盒子对称 + 同形零件互换去重，稳定 ID（哈希）。
4. generator：零件库 → 静态约束筛选 → 精确求解器 → 输出带标签条目。
5. export：puzzle.json / STL / 3mf / gif（复用 `../` 的 0.15 mm 侵蚀与切片管线）。
6. 外部 oracle（可选）：BurrTools（GPL-3.0，仅通过 CLI / `.xmpuzzle` 文件或独立进程调用，不链接进核心代码）。

### puzzle.json 字段（v0.1，实现于 `lubanlock/puzzle.py`）

- `schema_version`: `"0.1"`
- `id`, `name`, `provenance`（classic / generated：seed、generator_version、family、skeleton、mode、plan_moves、generation 统计、printability）
- `pieces`: `[{id, cells: [[x,y,z], …]}]`（本体坐标，最小角归零）
- `box`: `{dims: [W,D,H]}`
- `assembled`: `[{piece, rotation: "identity", translation: [tx,ty,tz]}]`（v0.1 仅 identity 旋转）
- `solution`: `{level, n_optimal, optimal_moves: [{piece, direction, steps}], escape_orders: {count, piece_order_count, example}}`
- `labels`: `{n_cells, density, dof_assembled: {piece: {方向: 最大滑格数或 null(脱出)}}}`

### CLI（实现于 `lubanlock/cli.py`，`python -m lubanlock`，在 `generator/` 目录下运行）

`gen` / `solve` / `verify` / `export` 四个动词：

```
python -m lubanlock gen --seed 0 --out examples/generated_seed0/puzzle.json
python -m lubanlock solve examples/generated_seed0/puzzle.json
python -m lubanlock verify examples/generated_seed0/puzzle.json [--oracle]
python -m lubanlock export examples/generated_seed0/puzzle.json --outdir out --stl --3mf --gif
```

- `gen` 选项：`--seed --out --level --mode {keyed,proper,any} --no-unique --no-printable --pre-moves --max-attempts --unit --clearance --name`；
- `export` 不给格式默认 STL+3mf；`--template none` 写纯几何 3mf；`--all` 三种全出；GIF 需 numpy + Pillow；
- `verify` 非零退出码表示有失败项（`--oracle` 额外跑 BurrTools 对拍）。

### 生成算法（M2 实现，`lubanlock/generator.py`）

经典六杆骨架：6 根 2×2×6 柱沿三轴各 2 根，盒 6×6×6，骨架 104 格；32 个「受争议」格（被 ≥2 根杆覆盖）归谁决定零件形状，其余格归属固定，每格候选 2–3 支。

1. 采样拆解计划 `sample_plan(rng)`：`pre_moves` 个有界滑动宏步 + 逐根脱出（每步指定件 / 方向 / 步数）；
2. 约束传播 `_apply_move_constraints`：每步滑行路径上「会撞的格对」做弧一致性（`domain(c)=={i}` ⇒ 从 `domain(c+s·d)` 去掉 `j`，反之亦然），任何域清空 ⇒ 计划不可行；
3. 连通剪枝 `_connectable_ok`：每件的强制格（`domain=={i}`）在「可能格」子图里必须连通；
4. 补全 `_completions`：对自由格穷举（上限 4096，超了随机抽），再滤连通；
5. 求解器过滤 `evaluate_pieces`：连通 / 不重叠 → 装配态自由度（keyed：恰 1 件可动、单轴、有脱出；proper：无脱出；拒收任一状态多轴可动）→ `BitSolver.solve_level`（level ≥ min_level；死锁 = `unsolvable` 拒收）→ `count_escape_orders` → `solve_assemblies(canonical=True, limit=2) == 1`（唯一装配）；
6. 可打印性过滤：`piece_report` 每件 0.15 mm 侵蚀 → `printability_ok`（网格闭合、定向、体积 > 0、桥接 ≤ `max_bridge_cm2`、床面 ≥ `min_bed_cm2`）；
7. 输出 `puzzle.json`（provenance 带 seed / 版本 / 骨架 / 计划 / 每件可打印性 / 生成统计）。

实测（本机 Windows，无 GPU，`D:/miniconda/python.exe`）：

- seed 0：0.9 s；零件 `1(24格) 103(20) 188(18) 1024×3(14)`；装配态仅 `1` 可 ±y 脱出，其余 5 件卡死；level=1、n_optimal=2；逃逸拆解 4512 序列 / 32 零件顺序；唯一装配；每件桥接 0、床面 9.73–11.76 cm²；`verify --oracle` 8 项全 PASS。
- seeds 0–9：全部成功（0.38–3.47 s/个），10 个锁互不相同，均为 keyed level-1、唯一装配、无桥接；逃逸序列数 576–4512 / 10–32 种零件顺序；零件格数常见 24+20+18+14×3、24+20+16+16+14+14 等。
- BurrTools 计数口径备注：`burrTxt -d -q` 的 assemblies 把同形零件按标签区分（seed 0 三件 1024 同形 → BurrTools 报 3 assemblies = 3 个标签轨道；我们 canonical 模区域对称 + 同形件互换 = 1）；`verify --oracle` 因此只比对 level 与「可装配（assemblies ≥ 1）」，不比 assembly 计数。
- 已知限制：在经典 6 杆**实心**骨架上，`min_level≥2` / `mode='proper'` 搜 150 个计划（pre_moves 1/2）全部失败（补齐的连通完成全是 level-1 `not_proper` 或死锁）——与 Cutler「实心六杆锁 level 全为 1」的穷举结论一致。API 保留 `mode='proper'` 与 `min_level` 过滤，换骨架（非实心 / 更多杆）才可能出 level≥2。

### 导出（`lubanlock/exporter.py` + `lubanlock/printability.py`）

- STL：每件 0.15 mm 侵蚀、长轴沿 X 平放、4 个滚转里挑「床面最大 / 悬空最小」、z_min=0、XY 居中；写二进制 STL + `report.json`（尺寸 / 三角数 / 体积 / 床面 / 桥接 / 姿态）。与根 `stl/report.json` 逐字段对拍一致（bed 舍入 11.761 vs 11.76）。
- 3mf：Bambu Studio 工程结构（对齐根 `make_project_3mf.py`）：`3D/Objects/object_1.model` 存网格、`3D/3dmodel.model` 组件 + 摆盘平移、`Metadata/model_settings.config` 零件名 / extruder=2 / 装配实例、`Metadata/project_settings.config` 复用本机切片模板（默认 `slicer_ref/V2_yellow/Metadata/project_settings.config`，不存在时只写几何；模板不入库）、`Metadata/filament_sequence.json`；默认摆盘中心与根 `POSITIONS` 一致 `(105,138),(175,138),(245,138),(105,182),(175,182),(245,182)`。
- GIF：取直接脱出序列倒序拼装（每件沿脱出反方向滑入），numpy + Pillow 渲染（可选依赖，缺失时 `export_gif` 抛 ImportError，CLI 给提示）；本机 base 环境无 numpy/PIL，GIF 用 `D:/miniconda/envs/rc-py312/python.exe` 实测（`tests/test_m2.py` 在缺依赖时自动 skip / 检查 ImportError）。
- 示例产物：`examples/generated_seed0/`（`puzzle.json`、`report.json` + 6 个 STL、`gen-burr6-seed0.3mf`（纯几何）、`assembly.gif` 61 帧约 620 KB）。

## 相关理论与工具

- von Känel 编号：编号 = 1 + 被挖掉 cubie 的二进制权重和（2×2×6 棱柱）；chinesejoinery 编号同源。
- Bill Cutler（1975 起）六根锁穷举：837 种零件；约 35,657,131,235 种相容摆法，约 59.5 亿种可构造；实心锁 119,979 种；notchable 59 种（25 种用于实心锁）；weight 12–32，六根和 > 32 不可能构成合法锁；实心锁 level 全为 1。
- BurrTools（Röver；GitHub fork `burr-tools/burr-tools`，GPL-3.0，v0.8.0）：assembler 用 DLX/exact cover + Cutler 思想；disassembler 用 Cutler 算法；Python 模块（`Puzzle` / `Shape` / `Problem` / `solve` → `Solution.level`、`moves_text`、`total_moves`、`placements`）；`.xmpuzzle` 格式；piece generation；STL 导出。
- 图形学：Making Burr Puzzles from 3D Models（Xin 等，ACM TOG）；Recursive Interlocking Puzzles（Song / Fu / Cohen-Or，SIGGRAPH Asia 2012）；Computational Design of Twisty Joints and Puzzles（Sun / Zheng，SIGGRAPH 2015）。
- 复杂度：滑块类可达性 PSPACE-complete（Hearn & Demaine）；固定小规模（6 根、6×6×6）状态空间有限，可穷举。

## 里程碑

- [x] M0a：自研精确求解器 `lubanlock/solver.py` + 六根锁黄金测试 `tests/test_six_piece_lock.py`（装配态仅 key 可动；level = 1 / n_optimal = 2；逃逸拆解 8 序 192 序列；DOF 级联）；合成 level-2 与死锁用例 `tests/test_solver_synthetic.py`；运行：`python -m unittest discover -s generator/tests -v`
- [x] M0b：`puzzle.json` v0.1 schema 与读写 `lubanlock/puzzle.py`（build/write/load/validate），示例 `examples/six_piece_lock.json`，测试 `tests/test_puzzle_schema.py`
- [x] M0.5：与 BurrTools 对拍 `lubanlock/burrtools.py` + `tests/test_burrtools_oracle.py`（无 burrTxt 自动 skip；`.tools/` 已 gitignore，GPL 二进制不入库）。结果：参考六根锁 BurrTools 判 level 1 / 1 assembly / 1 solution（与我们一致）；3 件 level-2 小例 BurrTools 同样判 level 2
- [x] M1a：零件库与编号 `lubanlock/pieces.py` + `tests/test_pieces.py`：24 真旋转（镜像算另一件）、canonical 形状、面连通、`2×2×L` 柱形识别、von Känel 编号（12 位权重，8 保棒旋转取最小有效号；用 chinesejoinery 六根锁 6 件标号校准，824/975 镜像对区分）、规范 ID（可编号用数字串，否则 `p`+8 位哈希）；枚举：2×2×6 连通族 **837 件**（含非连通 1610 件），2×2×3 **5 件**、2×2×4 **28 件**
- [x] M1b：装配器 `lubanlock/assembler.py` + `tests/test_assembler.py`：24 朝向 × 平移枚举放置、位掩码、Algorithm X 精确覆盖、模区域全等变换（含镜像）+ 同形件互换去重（口径对齐 BurrTools 源码：镜像变换需零件集合含镜像伙伴）。实测：参考六根锁 104 格并集 raw 24 → unique 1（区域自同构群 24 个 = 12 真旋转 + 12 含镜像；= BurrTools 1）；level-2 3 件例 raw 1 → unique 1（= BurrTools 1）；2×2×2 双角块 raw 8 → unique 1（= BurrTools 1）
- [x] M1c：位掩码加速求解器 `lubanlock/fastsolver.py` + `tests/test_fastsolver.py`：网格带余量、bit 索引 `ix + sx*(iy + sy*iz)`、平移 = 位移、碰撞 = 按位与、`occ & ~mask` 求其它件占用；`BitSolver` 提供 state_info / analyze_assembled / subset_slide_info / solve_level / count_escape_orders，越界自动加倍余量重试。与集合版逐项一致（参考锁、level-2、死锁例 + 20 个随机小拼图 90+ 合法状态模糊对拍）；小例上快约 3–4 倍（参考锁 (1,2,1) 装配分析 2.41→0.72 ms、escape orders 4.1→1.7 ms）
- [x] M1：限定族枚举（2×2×L 柱形件；对称剪枝；canonical ID；计数统计）—— 总里程碑，含 M1a/b/c
- [x] M2：带约束定向生成 + 可打印性过滤（0.15 mm 侵蚀、禁桥接）+ STL / 3mf / gif 导出 + CLI：`lubanlock/printability.py`、`generator.py`、`exporter.py`、`cli.py`（`python -m lubanlock {gen,solve,verify,export}`），测试 `tests/test_m2.py`（20 个）；实测与已知限制见上「生成算法」「导出」「CLI」三节；示例 `examples/generated_seed0/`
- [ ] 开源仓库包装（README、许可证、测试）

## 待定

- “鲁班锁”的目标族定义：截面 2×2 / 3×3？根数上限？是否递归 / 层叠？
- 默认产物是 keyed 型（有 key）还是 proper 型（无 key）
- 许可证：代码 MIT/Apache；数据 CC-BY/CC0；与 GPL BurrTools 隔离
- 旋转是否纳入后续版本
