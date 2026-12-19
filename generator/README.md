# 鲁班锁生成器（generator）

> 三步计划第 1 步：开源的体素互锁拼装生成器。本文是工作文档，随讨论更新。
> 使用指南：[USAGE.md](USAGE.md)；原理与数据结构：[PRINCIPLES.md](PRINCIPLES.md)；能力边界与生成算法：[DESIGN.md](DESIGN.md)；v2 拆解内核、盒内切块生成路线（`gen --shape free`，proper level 2/3、旋转锁）与六套生成示例：[README2.md](README2.md)。
> 相关：`../assembly/`（第 2 步 零件装配数据集）；`../`（六根锁礼物工程，提供基准数据和打印管线）。

## <font color="#FF0000"><b>输入一个杆数，它自己设计一把锁</b></font>

`python -m lubanlock gen --rods N`（N≥4）**不查任何内置骨架表**：盒子尺寸、每根杆摆在哪儿、每个争议格归谁，全是现场搜出来的，再经「卡死约束 → 补全 → 最小格数门槛 + 求解器复评 → 完整拆解」这条链，输出一把带证明的锁（`puzzle.json` + STL / 3mf / GIF 与内置家族同构）。6 / 9 / 10 / 11 杆命中内置骨架族时直接转调对应族（输出逐字节等价，provenance 不写 `route`）。

命中率随杆数衰减，这一点不藏着——实测（seed 0–3，`D:\miniconda\python.exe`，i7-11700）：

| 杆数 | 默认（60 秒预算；唯一装配 ≤12 杆要求、**13 杆起自动关闭**） | 备注 |
|---|---|---|
| 4 / 5 / 7 / 8 | **16/16 seed 全部命中**，0.2–6.3 秒 | 5×5×5 或 6×6×6 盒，拆 4–9 步；最小件 5–15 格，这道门槛一个候选都没刷掉（杆数小时本来就是整根杆） |
| 6 / 9 / 10 / 11 | **命中**（分发到内置家族），0.6 / 15.7 / 7.7 / 17.9 秒 | 与 `--family` 同一条代码路径；内置家族的杆天然是整根 2×2 断面，`--min-piece-cells` 对它不适用 |
| 12 | 默认（仍要求唯一装配）seed 0 / 1 在 120 秒内**未命中**，seed 2 / 3 由 free 路线 86.4 / 91.3 秒命中 | 12 杆仍默认要求唯一装配，加 `--no-unique` 后 **4/4 命中，9.0–14.7 秒**（最小件 4–6 格），seed 0 那把已入库 `examples/generated_burr12_seed0/` |
| 13 | **4/4 seed 命中，16.9–41.3 秒** | 6×6×6 / split 5+4+4，最小件 4–7 格；seed 2 那把已入库 `examples/generated_burr13_seed2/`。手动 `--unique` 加回唯一装配也能命中，只是慢（门槛之前实测：seed 0 115 秒、seed 1 140.9 秒，且 seed 0 零件集合与关唯一性时逐字段相同） |
| 14 / 15 | 14 杆 **4/4 命中**（7.4–29.5 秒）、15 杆 **3/4 命中**（27.5–92.1 秒，seed 2 放宽到 120 秒仍未命中） | 全部落在 6×6×6 盒；14 杆最小件 5–9 格、15 杆 4–8 格（seed 2 那 502 个计划里 27 个是被门槛先刷掉的碎件）；`--unique` 那档（门槛之前实测）14 杆 seed 1 73.2 秒命中、seed 0 300 秒未命中 |

瓶颈是「完整拆解」这一关，不是骨架数量（13 杆单个盒型就有 31832 个干净骨架）：13 杆 seed 0 前 4 个骨架复评的 38 个候选，拆解深度直方图是 `{1: 26, 2: 10, 3: 1, 4: 1}`——四分之三候选抽出第一根就全死。搜索侧**命中即停**已经做在三层（`_probe_terms` 返回第一个通过严格复评的候选；`_search_structured` / `_search_free` 首个命中即返回；structured 命中后不再跑 free），所以放宽预算立刻见效；也因为卡点是拆解而非唯一性，13 杆起把「要求唯一装配」改成默认关闭（`_UNIQUE_MAX_RODS = 12`，`--unique` 可强制打开）。复评最前面还有一道**最小格数门槛**（`_MIN_PIECE_CELLS = 4`，`--min-piece-cells 0` 关闭）：局部搜索会把杆削到只剩 1 格（一个 9.7 mm 立方，六面都有人挡着所以真锁得住，但手指捏不住；这颗孤零零的体素已入库为反例 `examples/generated_burr13_1cell_seed0/`），加了门槛后 12 / 13 / 14 / 15 杆的命中率一档没掉，只是个别 seed 要多种几个骨架（13 杆 seed 0 32.3 → 41.3 秒、15 杆 seed 3 47.9 → 92.1 秒）。要让 15 杆以上变稳定，得把「完整拆解」从后置过滤挪进局部搜索的目标函数（与当初 proper / level≥2 的搜索难点同源；proper level 2 / level 3 已由盒内切块路线生成，见 [README2.md](README2.md)）。

能力边界（2026-12-19 更新）：本节初版写的三件「还做不到」——proper / level≥2、非 2×2 截面与任意形状、需要旋转才能拆的锁——现在都已由盒内切块路线 `gen --shape free --box 3x3x3 --pieces 3` 打通（任意形状、proper level 2 / level 3、旋转锁都有生成示例与全套导出，见 [README2.md](README2.md)）；`gen --rods N` 与内置杆族仍只生成 keyed、level 1 的 2×2×N 杆锁。盒内切块路线目前的边界：只适合小盒少量件（3×3×3 ～ 3×3×5、2–3 件，盒大或件多会组合爆炸）；level≥4 还没试过、搜索侧没有 level 驱动力；旋转走 `--rotate`（rotor 采样器只构造 1×1×L 杆绕格棱转），`--moves` 仍只有 `strict|group`；`print_pose` 只试 4 个滚转。完整数据与原因见 [DESIGN.md](DESIGN.md) 第三节与 [README2.md](README2.md)。

## 效果预览（seed 0 示例）

### 六杆（`examples/generated_seed0/`）

装配态（颜色 = 6 件：`1` 24 格、`103` 20 格、`188` 18 格、`1024#`×3 14 格；装配态仅 `1` 号可沿 ±y 脱出，level = 1）：

![装配态（彩色 6 件）](examples/generated_seed0/preview/01_assembled_colored.png)

零件一览（打印姿态，0.15 mm 侵蚀后 59.7×19.7×19.7 mm，桥接 0）：

![零件一览](examples/generated_seed0/preview/03_parts_overview.png)

拼装 6 步（由逃逸拆解倒序：1024#3 → 188 → 1024#2 → 1024 → 103 → 1）：

![拼装步骤](examples/generated_seed0/preview/04_assembly_steps.png)

拼装动画（61 帧，`assembly.gif`）：

![拼装动画](examples/generated_seed0/assembly.gif)

其余预览见 `examples/generated_seed0/preview/`：`02_assembled_view2.png`（另一视角）、`05_gif_frames.png`（GIF 抽帧）。

### 九杆（`examples/generated_burr9_seed0/`）

同一套生成器换 `--family burr9`（10×10×10 盒、9 根 2×2×10 杆 3+4+2 排布；seed 0 默认参数，唯一装配）。

装配态（颜色 = 9 件：`p00be204f` 31 格、`p0e638baa`×4 30 格、`p18115d29` 29 格、`p51a221d8` 32 格、`p54b65df0` 40 格 = key、`pf1d60887` 36 格；装配态仅 key 可沿 ±x 脱出，level = 1）：

![九杆装配态（彩色 9 件）](examples/generated_burr9_seed0/preview/01_assembled_colored.png)

零件一览（9 件打印姿态，99.7×19.7×19.7 mm，桥接 0）：

![九杆零件一览](examples/generated_burr9_seed0/preview/03_parts_overview.png)

拼装 9 步（由逃逸拆解倒序）：

![九杆拼装步骤](examples/generated_burr9_seed0/preview/04_assembly_steps.png)

拼装动画（91 帧，`assembly.gif`）：

![九杆拼装动画](examples/generated_burr9_seed0/assembly.gif)

其余预览见 `examples/generated_burr9_seed0/preview/`：`02_assembled_view2.png`、`05_gif_frames.png`。

### 十杆（`examples/generated_burr10_seed0/`）

`--family burr10 --seed 0 --completion search --no-unique`（10×10×10 盒、10 根 2×2×10 杆 3+4+3 排布 = burr9 骨架多插 1 根平行 x 杆 `(0,7,4)`；10 件 30 / 27 / 40 / 36 / 26 / 27 / 36 / 31 / 33 / 26 格 = 312 格；装配态仅 key `p54b65df0` 可沿 ±z 脱出，level = 1，逃逸拆解 1363680 序列 / 1890 零件顺序，桥接全 0）。

![十杆装配态（彩色 10 件）](examples/generated_burr10_seed0/preview/01_assembled_colored.png)

零件一览（10 件打印姿态，99.7×19.7×19.7 mm，桥接 0）：

![十杆零件一览](examples/generated_burr10_seed0/preview/03_parts_overview.png)

拼装 10 步（由逃逸拆解倒序）：

![十杆拼装步骤](examples/generated_burr10_seed0/preview/04_assembly_steps.png)

拼装动画（101 帧，`assembly.gif`）：

![十杆拼装动画](examples/generated_burr10_seed0/assembly.gif)

其余预览见 `examples/generated_burr10_seed0/preview/`：`02_assembled_view2.png`、`05_gif_frames.png`。

### 十一杆（`examples/generated_burr11_seed0/`）

默认参数 `--family burr11 --seed 0`（10×10×10 盒、11 根 2×2×10 杆 4+4+3 排布 = burr10 骨架再加平行 x 杆 `(0,1,4)`；11 件：`p0d3959ca` 26 格、`p0e638baa`×3 30 格、`p54b65df0` 40 格 = key、`p895e594e` 28 格、`pa115b642`×2 22 格、`pb7183aaf`×3 36 格 = 336 格；唯一装配，生成 65.3 秒；装配态仅 key 可沿 ±y 脱出，level = 1，逃逸拆解 322560 序列 / 120 零件顺序，桥接全 0）。

![十一杆装配态（彩色 11 件）](examples/generated_burr11_seed0/preview/01_assembled_colored.png)

零件一览（11 件打印姿态，99.7×19.7×19.7 mm，桥接 0）：

![十一杆零件一览](examples/generated_burr11_seed0/preview/03_parts_overview.png)

拼装 11 步（由逃逸拆解倒序：pa115b642#2 → pa115b642 → p0d3959ca → p0e638baa#3 → p0e638baa#2 → p0e638baa → p895e594e → pb7183aaf#3 → pb7183aaf#2 → pb7183aaf → p54b65df0）：

![十一杆拼装步骤](examples/generated_burr11_seed0/preview/04_assembly_steps.png)

拼装动画（111 帧，`assembly.gif`）：

![十一杆拼装动画](examples/generated_burr11_seed0/assembly.gif)

其余预览见 `examples/generated_burr11_seed0/preview/`：`02_assembled_view2.png`、`05_gif_frames.png`。

### 多件同移（六杆，`examples/generated_burr6_multi_seed0/`）

`--family burr6 --seed 0 --completion search --multi`：拆解计划允许同方向多件同时平移（move 组）。6 件 `1` 24 格、`888` 16 格、`960` 15 格、`975` 17 格、`1008` 15 格、`1935` 17 格 = 104 格；装配态仅 `1` 可沿 ±x 脱出，level = 1；拆解计划 3 步：`1 +x 脱出` → `1008、1935、888 三件一起 -y 脱出` → `960 +z 脱出`（单件逃逸序列 = 0，动画和拼装步骤改由 `plan_moves` 倒序播放）。

装配态（颜色 = 6 件）：

![多件同移装配态（彩色 6 件）](examples/generated_burr6_multi_seed0/preview/01_assembled_colored.png)

零件一览（6 件打印姿态，59.7×19.7×19.7 mm，桥接 0）：

![多件同移零件一览](examples/generated_burr6_multi_seed0/preview/03_parts_overview.png)

拼装步骤（由拆解计划倒序：起始 975 先就位 → 第1步 放入 960 → 第2步 同时放入 1008、1935、888（3 件一起滑入）→ 第3步 放入 1）：

![多件同移拼装步骤](examples/generated_burr6_multi_seed0/preview/04_assembly_steps.png)

拼装动画（31 帧，`assembly.gif`，第 2 步三件同时滑入）：

![多件同移拼装动画](examples/generated_burr6_multi_seed0/assembly.gif)

其余预览见 `examples/generated_burr6_multi_seed0/preview/`：`02_assembled_view2.png`、`05_gif_frames.png`。

### 空争议格（六杆，`examples/generated_burr6_empty_seed0/`）

`--family burr6 --seed 0 --allow-empty`：争议格可以谁都不归（非实心锁）。6 件 `292` 20 格、`308` 19 格、`448` 16 格、`1024`×3 14 格 = 97 格（骨架 104 格里 7 格空着）；装配态仅 `292` 可沿 ±y 脱出，level = 1，唯一装配，逃逸拆解 2400 序列 / 30 零件顺序；生成 11.3 秒（`plans=40 → completions=162722 → evaluated=46`，拒收 `disconnected` 162676、`not_keyed` 33、`multi_axis` 6、`not_unique` 3、`unprintable` 3）。

装配态（颜色 = 6 件）：

![空争议格装配态（彩色 6 件）](examples/generated_burr6_empty_seed0/preview/01_assembled_colored.png)

零件一览（6 件打印姿态，59.7×19.7×19.7 mm，桥接 0）：

![空争议格零件一览](examples/generated_burr6_empty_seed0/preview/03_parts_overview.png)

拼装 6 步（由逃逸拆解倒序：1024#3 → 1024#2 → 448 → 1024 → 308 → 292）：

![空争议格拼装步骤](examples/generated_burr6_empty_seed0/preview/04_assembly_steps.png)

拼装动画（60 帧，`assembly.gif`）：

![空争议格拼装动画](examples/generated_burr6_empty_seed0/assembly.gif)

其余预览见 `examples/generated_burr6_empty_seed0/preview/`：`02_assembled_view2.png`、`05_gif_frames.png`。

### 八杆 · 路线 1：2+3+3 定向搜索（`examples/generated_burr8_route1_seed0/`）

按「xyz 三方向 2+3+3 排 8 根杆 → 挑并集最小/最对称的盒子 → 在争议格上搜缺口」思路（脚本 `scripts/probe_8rod*.py`、`ls_8rod.py`、`ls_terms.py`、`ls_batch.py`；布局 `L6_4666` 第 4 个候选）：6×6×6 盒、8 根 2×2×6 杆（x 2 根 + y 3 根 + z 3 根）、并集 139 格 / 50 争议格 / 密度 0.644；8 件 `p16f512a9` 17 格、`p500d4d0e` 15 格、`p88ff6a11` 20 格、`p8921a45a` 20 格、`pa0f33618` 16 格、`paeae0378` 16 格、`pc2f68f31` 16 格、`pe69af8f1` 19 格（key）；装配态仅 key `pe69af8f1` 可沿 ±y 脱出，level = 1、唯一装配；完整拆解 11 步 = 3 次滑 1 格 + 8 件脱出（直接逃离序列为 0，动画/拼装步骤按 `plan_moves` 倒序播放）。

![路线 1 装配态（彩色 8 件）](examples/generated_burr8_route1_seed0/preview/01_assembled_colored.png)

零件一览（8 件打印姿态，59.7×19.7×19.7 mm，桥接 0–1.00 cm²）：

![路线 1 零件一览](examples/generated_burr8_route1_seed0/preview/03_parts_overview.png)

拼装 11 步（由拆解计划倒序：前 6 步滑入 6 件 → 第 7–9 步 `pc2f68f31` / `p8921a45a` / `paeae0378` 各滑回 1 格 → 第 10 步 `p16f512a9` → 第 11 步 key `pe69af8f1`）：

![路线 1 拼装步骤](examples/generated_burr8_route1_seed0/preview/04_assembly_steps.png)

拼装动画（111 帧，`assembly.gif`）：

![路线 1 拼装动画](examples/generated_burr8_route1_seed0/assembly.gif)

其余预览见 `examples/generated_burr8_route1_seed0/preview/`：`02_assembled_view2.png`、`05_gif_frames.png`。

### 八杆 · 路线 2：正面硬试自由探索（`examples/generated_burr8_route2_seed0/`）

随机 8 杆骨架（盒子 5×5×5 … 7×7×7、三方向根数分配 12 种排列随机，共 100 个骨架）+ 短预算局部搜索直接解卡死约束（脚本 `scripts/free_8rod.py`）。本示例是 44 个 keyed 命中之一（`free21` 第 1 个候选）：7×7×7 盒、方向分配 (1,4,3)、并集 179 格 / 42 争议格 / 密度 0.522；8 件 `p01f191a3` 18 格、`p1ee1108e` 18 格、`p4c3bc76c` 23 格、`p52667aef` 22 格、`p5a8c7123` 26 格、`p5b77972b` 24 格、`pbfb86fef` 24 格、`pfb19c256` 24 格；装配态仅 key `p01f191a3` 可沿 ±z 脱出，level = 1、唯一装配、逃逸拆解 12072 序列 / 224 零件顺序，8 步全为直接抽出。

![路线 2 装配态（彩色 8 件）](examples/generated_burr8_route2_seed0/preview/01_assembled_colored.png)

零件一览（8 件打印姿态：7 件 69.7×19.7×19.7 mm、1 件 49.7×19.7×19.7 mm，桥接 0–1.03 cm²）：

![路线 2 零件一览](examples/generated_burr8_route2_seed0/preview/03_parts_overview.png)

拼装 8 步（由逃逸拆解倒序：`pfb19c256` → `p5a8c7123` → `p52667aef` → `p4c3bc76c` → `p1ee1108e` → `p5b77972b` → `pbfb86fef` → `p01f191a3`）：

![路线 2 拼装步骤](examples/generated_burr8_route2_seed0/preview/04_assembly_steps.png)

拼装动画（79 帧，`assembly.gif`）：

![路线 2 拼装动画](examples/generated_burr8_route2_seed0/assembly.gif)

其余预览见 `examples/generated_burr8_route2_seed0/preview/`：`02_assembled_view2.png`、`05_gif_frames.png`。

### 十二杆 · `gen --rods 12`（`examples/generated_burr12_seed0/`）

内置骨架族只到十一杆，这一把是通用 N 杆路线现场编骨架生成的（`python -m lubanlock gen --rods 12 --seed 0 --no-unique --time-limit 240`，十几秒命中——墙上时间随机器状态在 13.7–16.8 秒之间浮动，零件逐字段不变，`route=structured`）：5×5×5 盒、x/y/z 各 4 根共 12 根 2×2×5 杆（split 4+4+4）、并集 112 格 / 80 争议格 / 密度 0.896；12 件按文件编号顺序（id 升序，即 `step1_*.stl` … `step12_*.stl`，**不是**拆解顺序）14 / 12 / 11 / 7 / 11 / 8 / 7 / 11 / 9 / 12 / 6 / 4 格（key = `p6f35e7d0`，11 格；最小那件 `pfcc12fa6` 4 格 = 29.7×19.7×9.7 mm，正好踩在最小格数门槛上）；装配态仅 key 可沿 −x 脱出，level = 1、最优步 1 个；完整拆解 12 步全为直接抽出，逃逸拆解 65568 序列 / 460 零件顺序。搜索侧 70 个计划、12 个进复评，拒收 3 个 `tiny_piece`（不足 4 格的碎件）+ 8 个 `not_disassemblable`。12 杆仍属「默认要求唯一装配」那一档（`_UNIQUE_MAX_RODS = 12`），所以这一把显式加了 `--no-unique`（12 杆唯一装配穷尽一次要几十秒，见「通用 N 杆」一节），「装配唯一」未证明。最大桥接 2.91 cm²（`pa86d2901`，其余 0–1.00），打印需支撑或放宽阈值，`verify --max-bridge-cm2 2.91` 7 项全 PASS。

![十二杆装配态（彩色 12 件）](examples/generated_burr12_seed0/preview/01_assembled_colored.png)

零件一览（12 件打印姿态：5 件 49.7×19.7×19.7 mm、2 件 39.7×19.7×19.7 mm、其余更短，桥接 0–2.91 cm²）：

![十二杆零件一览](examples/generated_burr12_seed0/preview/03_parts_overview.png)

拼装 12 步（由逃逸拆解序列倒序：`p7965347d` → `p30ed4b2e` → `pcdeb1ea9` → `pfcc12fa6` → `pa86d2901` → `p150139f1` → `p7aaf7d94` → `pcce9935c` → `p06d7e6d9` → `pe09007da` → `p14df134f` → key `p6f35e7d0`）：

![十二杆拼装步骤](examples/generated_burr12_seed0/preview/04_assembly_steps.png)

拼装动画（118 帧，`assembly.gif`）：

![十二杆拼装动画](examples/generated_burr12_seed0/assembly.gif)

其余预览见 `examples/generated_burr12_seed0/preview/`：`02_assembled_view2.png`、`05_gif_frames.png`。

### 十三杆 · `gen --rods 13`（`examples/generated_burr13_seed2/`）

内置骨架族没有十三杆，这一把同样是通用 N 杆路线现场编出来的（`python -m lubanlock gen --rods 13 --seed 2 --time-limit 180`，19.4 秒命中，`route=structured`；13 杆起不再默认要求唯一装配，命令里不用再写 `--no-unique`）：6×6×6 盒、x/y/z 各 5/4/4 根共 13 根 2×2×≤6 杆（split 5+4+4）、并集 160 格 / 112 争议格 / 密度 0.741（160 = 13 件格数之和，实心无空腔）；13 件按文件编号顺序（id 升序，即 `step1_*.stl` … `step13_*.stl`，**不是**拆解顺序）12 / 12 / 10 / 17 / 17 / 14 / 13 / 5 / 11 / 11 / 9 / 13 / 16 格（key = `p17dfa966`，10 格；最小件 `pa11a085f` 5 格）；装配态仅 key 可沿 +z 脱出，level = 1、最优步 1 个；完整拆解 13 步全为直接抽出（无中间滑步），逃逸拆解 886896 序列 / 7904 零件顺序。搜索侧走了 67 个计划、21 个补全成功并复评、拒收 18 个拆不完 + 2 个不足 4 格的碎件（`layouts=2`）。这一把没走唯一装配检查（`provenance.generation.require_unique=false`），「装配唯一」未证明；同一批 seed 加 `--unique` 后零件与 id 逐字段不变，只是要 115 秒以上（门槛之前实测：seed 0 115.0 秒、seed 1 140.9 秒）。最大桥接 1.97 cm²，打印需支撑或放宽阈值，`verify --max-bridge-cm2 1.97` 7 项全 PASS；整锁 `assembled.stl` 59.7 mm 立方 / 4020 三角 / 151.1 cm³。

![十三杆装配态（彩色 13 件）](examples/generated_burr13_seed2/preview/01_assembled_colored.png)

零件一览（13 件打印姿态：11 件 59.7×19.7×19.7 mm、`pf145dd73` 49.7 mm、最短的 `pa11a085f` 29.7 mm / 5 格，桥接 0–1.97 cm²）：

![十三杆零件一览](examples/generated_burr13_seed2/preview/03_parts_overview.png)

拼装 13 步（由逃逸拆解序列倒序：`p5e657414` → `pf2a84d28` → `pdf2c6d9c` → `p0497735c` → `p9ea57b62` → `pf5147567` → `pf145dd73` → `pa11a085f` → `p63b269fc` → `pb40076d2` → `p53aa6c96` → `p167f70df` → key `p17dfa966`）：

![十三杆拼装步骤](examples/generated_burr13_seed2/preview/04_assembly_steps.png)

拼装动画（126 帧，`assembly.gif`）：

![十三杆拼装动画](examples/generated_burr13_seed2/assembly.gif)

其余预览见 `examples/generated_burr13_seed2/preview/`：`02_assembled_view2.png`、`05_gif_frames.png`。

### 十三杆 · 1 格碎件反例（`examples/generated_burr13_1cell_seed0/`）

上面那道最小格数门槛为什么存在，这一把就是答案——它是**关掉门槛**跑出来的同一颗种子（`python -m lubanlock gen --rods 13 --seed 0 --min-piece-cells 0 --time-limit 180`，29.4 秒命中；门槛打开后这个 seed 要多刷几个骨架、41.3 秒才命中）。用现在的代码重跑一遍，13 件的 id、格数、网格与入库这份逐字段一致，只有 `time_s` 差 0.3 秒：6×6×6 盒、x/y/z 各 5/4/4 根（split 5+4+4）、并集 160 格 / 112 争议格 / 密度 0.741（160 = 13 件格数之和，实心无空腔）；按文件编号顺序（id 升序，即 `step1_*.stl` … `step13_*.stl`，**不是**拆解顺序）7 / 15 / 14 / 13 / 16 / 18 / 14 / **1** / 15 / 12 / 12 / 15 / 8 格。

第 8 件 `paa9c9e43` 就是一个孤零零的体素：**9.7 × 9.7 × 9.7 mm、0.91 cm³、12 个三角、床面 0.94 cm²、桥接 0.00**，落在全局格 (2,2,3)。它确实锁得住——六个方向可滑距离全是 0，阻挡它的是 4 个不同邻居（−x `p0c5763b7`；+x / −y `pe2946e35`；+y / −z `p4284ed25`；+z `pad2c8a24`）。`provenance.plan_moves` 记录的拆解计划里它第 9 个宏步沿 +x 抽出（把件按 id 升序重新喂给求解器会刷出另一份等价计划，那里它第 6 步沿 −x 走——完整拆解计划不唯一，「六面滑动距离全 0」才是它锁得住的判据）。但 9.7 mm 的立方手指捏不住、上机也是最先掉的那一颗，所以现在的默认门槛把它判成 `tiny_piece` 直接拒收。其余指标与正例同级：key = `pabe7f274`（15 格）沿 −x 脱出，level = 1、n_optimal = 1；完整拆解 14 个宏步（13 件 + 1 个滑回步，`pad2c8a24` 先沿 −z 平移 1 格再沿 −y 抽出），因此 `escape_orders` 是 0 序列 / 0 零件顺序——含滑步的锁没有「每步一件直接抽出」的纯顺序解。搜索侧 113 个计划、39 个补全成功并复评、拒收 38 个 `not_disassemblable`（门槛关闭，所以 `tiny_piece` 为 0）；未要求唯一装配（13 杆起默认）。最大桥接 2.94 cm²（`pad2c8a24`），`verify --max-bridge-cm2 2.94` 7 项全 PASS；整锁 `assembled.stl` 59.7 mm 立方 / 4068 三角。

> 关于动画里"零件好像互相穿过去了"：**既不是几何干涉，也不是渲染画反了**，是正交投影读不出纵深。三组实测——① 几何：把每件当 9.7 mm 轴对齐立方体，与已放入的件做精确间距测试，14 个宏步 × 201 个时间点，**穿透采样 0 次**，途中最小间距 **0.30 mm**（正好是两侧各 0.15 mm 的设计余量），终态 0 重叠；② 遮挡：painter's algorithm（按三角形重心深度排序，无深度缓冲）与逐像素 z-buffer 对拍，差异像素 0.12–0.39%，且全部是 1 像素描边取整差，**成片遮挡错误 0.00%**；③ 成因：每件都从"脱出方向那一侧 95 mm 处"沿直线滑进锁里，而这个方向和视线只差约 43°。以第 2 步 `pad2c8a24` 为例，95 mm 行程里 **68.9 mm 是纯纵深**（往画面里退），落在屏幕上的只有 65 mm；它起飞时整件深度 60.3–107.9（比其余 12 件都靠前），落位后 −8.6–39.0（比其余 12 件都靠后），前后关系是沿路翻过来的。正交投影没有近大远小也没有阴影，这 69 mm 纵深在画面上不留线索，就只看成一块颜色从另一块身上抹过去。想看清前后关系换 `preview/02_assembled_view2.png` 那个视角，或把 `view` 调到与滑入轴更接近垂直。STL / 3mf 不受影响。

![1 格反例装配态（彩色 13 件）](examples/generated_burr13_1cell_seed0/preview/01_assembled_colored.png)

零件一览（第 8 件 `paa9c9e43` 就是那颗 9.7 mm 立方，其余 12 件 39.7–59.7 mm 长杆，桥接 0–2.94 cm²）：

![1 格反例零件一览](examples/generated_burr13_1cell_seed0/preview/03_parts_overview.png)

拼装 14 步（由拆解计划倒序：`p4284ed25` → `pad2c8a24` → 滑回 1 格 → `p0c5763b7` → `p804abf86` → **`paa9c9e43`（1 格）** → `pe2946e35` → `pa9f6547f` → `p422c3082` → `p5a785453` → `pedba509d` → `pa949cf9c` → `pfcf35117` → key `pabe7f274`）：

![1 格反例拼装步骤](examples/generated_burr13_1cell_seed0/preview/04_assembly_steps.png)

拼装动画（136 帧，`assembly.gif`）：

![1 格反例拼装动画](examples/generated_burr13_1cell_seed0/assembly.gif)

其余预览见 `examples/generated_burr13_1cell_seed0/preview/`：`02_assembled_view2.png`、`05_gif_frames.png`。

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

两套口径并存、互不覆盖：`lubanlock/solver.py` 是 v1.0 那套严格口径（入库的 11 把锁的 level
就钉在它上面），`lubanlock/disasm.py` 是照 BurrTools 拆解模型重建的 v2 内核。

**口径 A：严格单件（v1.0，默认）**

- 状态 s = (x_1,…,x_n) ∈ Z^(3n)；固定一根在原点去掉整体平移。合法状态 = 两两不干涉。
- 一步（宏步）：选一根 i、轴 a、整数步 k，x_i ← x_i + k·e_a，路径上每个中间整数位移都合法（格点单位立方体逐整数位移检查即可）。
- 脱出（escape）：某根可沿某轴无碰撞平移任意远。完整拆解 = 按序脱出所有零件。
- 判定量：可解；level = 到第一次有零件脱出的最短宏步数；解的数量（模对称与同形零件互换）；拆解树。
- `Rules.strict()` 就是这套语义。`tests/test_disasm.py::TestStrictParity` 逐示例比对，
  保证 v2 内核给出的 level / n_optimal 与 `solve_level` 一项不差。

**口径 B：BurrTools 拆解模型（`Rules()`，可选）**

- case 2 组移动：一步同时带动多件（开关 `groups`，组容量 = 现存件数 × `group_fraction`，默认 0.5，与 BurrTools 同）；
- case 99 合并：两个互不依赖的同向同距移动并成一步（开关 `merge`）；
- 目标换成「分裂」：任一件或任一组移出即把问题切成两半，两半各自递归（`goal='separate'`）；
- case 3 换朝向：一件绕平行于坐标轴的直线转 90°（开关 `rotate`，默认关——BurrTools 的 GUI、CLI、Python 三处也都默认关）。

`moves_text()` 用 BurrTools `separation_c::movesText()` 的记法：`2.3` = 走 2 步后分裂，
留下的那半再走 3 步；上游省掉末尾的 0，我们打印时不省（`2.3.0.0.0`）。

**case 3 的边界（不写清楚就会被误用）**

- 只枚举 90° 整转、轴必须平行坐标轴、轴心得过格角或格心（一奇一偶的棱中点轴把格点集
  映不到格点集上，BurrTools 同样 skip）；180° 不单独枚举，得走两步 90°。
- 合法性判**整段扫掠体**，不是只看终点：动件扫过的格集合与任何他件的占格有交集就拒。
- 我们的判据相当于 BurrTools 的 **PATH_PURE 单一路线族**（纯绕轴转，中途不许夹带平移）。
  上游还跑 PATH_WIGGLE / PATH_SLIDE / PATH_PLANNED / PATH_RAMP（边转边挪）并建模倒角 bevel。
  所以我们只会**多拒**、不会**造假**，也因此不能对外声称与 `burrTxt -R` 等价。
- `turn_play` = 转动判据里方格的内缩量（1 = 格边长），实测打印件约 0.03。
  我们接受 play=0（证不出分离就按挡处理）；BurrTools 反过来拒绝 play=0
  （`rotationgeometry.cpp:218`：真实零件总有间隙，play=0 时起始位形相切判不了）。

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
2. solver（自研核心）：精确宏步状态图搜索；输出 level、解数量、拆解序列、自由度档案。两套口径并存——`solver.py` / `fastsolver.py` 是 v1.0 的严格单件平移，`disasm.py` 是照 BurrTools 重建的 v2 内核（组移动 / 合并 / 分裂递归 / 绕轴 90° 换朝向），`Rules.strict()` 把 v2 退回 v1.0 语义以便逐示例对拍。
3. 规范化：零件形状模 24 旋转求 canonical（手性镜像算另一个零件）；谜题模盒子对称 + 同形零件互换去重，稳定 ID（哈希）。
4. generator：零件库 → 静态约束筛选 → 精确求解器 → 输出带标签条目。
5. export：puzzle.json / STL / 3mf / gif（复用 `../` 的 0.15 mm 侵蚀与切片管线）。
6. 外部 oracle（可选）：BurrTools（GPL-3.0，仅通过 CLI / `.xmpuzzle` 文件或独立进程调用，不链接进核心代码）。

### puzzle.json 字段（v0.2，实现于 `lubanlock/puzzle.py`）

- `schema_version`: `"0.2"`
- `id`, `name`, `provenance`（classic / generated：seed、generator_version、family、skeleton、mode、plan_moves、generation 统计、printability）
- `pieces`: `[{id, cells: [[x,y,z], …]}]`（本体坐标，最小角归零）
- `box`: `{dims: [W,D,H]}`
- `assembled`: `[{piece, rotation, translation: [tx,ty,tz]}]`（v0.2：`rotation` 可写 `"identity"`（缺省）、3×3 真旋转矩阵（行主序，每行每列恰一个 ±1 且 det=+1）或 0..23 朝向 id（`ROTATIONS24` 下标，0 = identity）；全局格 = R·cells + translation，镜像矩阵拒绝。现有 12 个示例全是 `"identity"`。`build_puzzle(..., body_rotations=)` 可先把本体形状转朝向 C 再存、装配朝向写 Cᵀ 并补偿平移，全局格与 `solution` / `labels` / STL / report.json / 整锁 STL / GIF 逐字节不变）
- `solution`: `{level, n_optimal, optimal_moves: [{piece, direction, steps}], escape_orders: {count, piece_order_count, example}, general: {rules, complete, status, moves_text, steps, tree}}`（`general` 是 v2 内核的 BurrTools 口径复算，`rules` 记 `groups/merge/rotate/goal/group_fraction`；由 `puzzle.py:_general_summary` 写入，现有 11 把入库锁导出早于该字段，还没有它。`general.steps` 里的转动步额外带 `turn: [{piece, r_from, r_to, axis, axis_index, sense, pivot2, drel}]`，`pivot2` 是轴线上一点的二倍格坐标；`_general_summary` 目前固定 `Rules()`（`rotate=False`），所以还写不出这种步骤，但 `export_gif` 已经能按它画转动，见 [USAGE.md](USAGE.md)「GIF 会画转动」）
- `labels`: `{n_cells, density, dof_assembled: {piece: {方向: 最大滑格数或 null(脱出)}}}`

### CLI（实现于 `lubanlock/cli.py`，`python -m lubanlock`，在 `generator/` 目录下运行）

`gen` / `solve` / `verify` / `export` 四个动词：

```
python -m lubanlock gen --seed 0 --out examples/generated_seed0/puzzle.json
python -m lubanlock solve examples/generated_seed0/puzzle.json
python -m lubanlock verify examples/generated_seed0/puzzle.json [--oracle]
python -m lubanlock export examples/generated_seed0/puzzle.json --outdir out --stl --assembled --3mf --gif
```

- `gen` 选项：`--seed --family {burr6,burr9,burr10,burr11} --rods N --route {auto,structured,free} --time-limit --verbose --out --level --mode {keyed,proper,any} --no-unique --unique --min-piece-cells --moves {strict,group} --no-printable --max-bridge-cm2 --pre-moves --max-attempts --max-depth --max-states --allow-empty --multi --max-group --completion {random,search} --search-nodes --planner {random,llm} --llm-base-url --llm-api-key --llm-model --llm-timeout --llm-temperature --unit --clearance --name`（`--family` 与 `--rods` 互斥，`--unique` 与 `--no-unique` 互斥；`--rods` 为内置杆数时直接分发，其余杆数只吃 `--seed --route --time-limit --verbose --out --no-unique --unique --min-piece-cells --moves --no-printable --unit --clearance --max-bridge-cm2 --name`，给了 `--level/--mode/--completion/--multi/--allow-empty/--planner/--pre-moves/--max-attempts/--max-depth/--max-states/--search-nodes` 会打印不支持清单并返回退出码 2；`--min-piece-cells` 与 `--moves` 反过来对内置杆数 / `--family` 返回退出码 2。`--moves` 定的是通用路线严格复评用哪套拆解口径（`strict` = v1.0 单件、要求第一件单独脱出；`group` = BurrTools 口径、一步可带多件、目标是分裂后两半各自递归），别和 `--multi` 混：`--multi` 只让库内零件族的**计划采样**出现组步，`--moves` 管的是**复评判据**）；
- 任意杆数示例：`python -m lubanlock gen --rods 8 --seed 0 --time-limit 60 --out out/burr8.json`（详见 `lubanlock/nrod.py` 一节与 USAGE「任意杆数」）；
- `planner=llm`：拆解计划由 OpenAI 兼容 `/chat/completions` 大模型给出（环境变量 `LUBANLOCK_LLM_BASE_URL` / `LUBANLOCK_LLM_API_KEY` / `LUBANLOCK_LLM_MODEL`，或上面 `--llm-*` 参数；缺 `LUBANLOCK_LLM_*` 时兜底 `OPENAI_BASE_URL` / `OPENAI_API_KEY`）。模型只输出 `{"moves":[...]}`，本地用与随机计划相同的弧一致性传播 + 连通剪枝校验，失败原因回传模型重试（`lubanlock/llm_planner.py`）；
- `export` 不给格式默认 STL+3mf；`--assembled` 额外写整锁装配态 `assembled.stl`；`--template none` 写纯几何 3mf；`--all` 全出（分件 STL / 整锁 STL / 3mf / GIF）；GIF 需 numpy + Pillow；
- `verify` 非零退出码表示有失败项（`--oracle` 额外跑 BurrTools 对拍）。

### 生成算法（M2 实现，`lubanlock/generator.py`）

骨架：`RodSkeleton(dims, slots)` 通用，`family` 选一套 slot——
- `burr6` 经典六杆：6 根 2×2×6 柱沿三轴各 2 根，盒 6×6×6，骨架 104 格（32 个受争议格）；
- `burr9` 九杆（chinesejoinery 九根锁 / cashlo Zhuge Liang 3.0 的 3+4+2 错位排布）：2 根 x 向 + 4 根 y 向 + 3 根 z 向 2×2×10 杆，盒 10×10×10，骨架 288 格（56 个受争议格，每根杆长 10、彼此错开 1 格）；
- `burr10` 十杆：burr9 骨架上多插 1 根平行 x 向杆 `(0,7,4)` → 3+4+3 排布，10 根杆，盒 10×10×10，骨架 312 格（72 个受争议格：240 单杆 / 56 两杆 / 16 三杆）；
- `burr11` 十一杆：再加 1 根平行 x 向杆 `(0,1,4)` → 4+4+3 排布，11 根杆，盒 10×10×10，骨架 336 格（88 个受争议格：248 / 72 / 16）。

「受争议」格 = 被 ≥2 根杆覆盖，归谁决定零件形状，其余格归属固定，每格候选 2–3 支（`allow_empty=True` 时争议格还可以谁都不归，即空格）。

1. 采样拆解计划 `sample_plan(rng)`：`pre_moves` 个有界滑动宏步 + 逐根（或 `multi=True` 时逐组、同向、≤`max_group` 根）脱出；另一条路是 `planner='llm'` 让大模型给计划（`lubanlock/llm_planner.py`：提示词写骨架 → 模型输出 `{"moves":[...]}` → 本地校验，被拒原因 feedback 重试）；
2. 约束传播 `_apply_move_constraints`：每步滑行路径上「会撞的格对」做弧一致性（`domain(c)=={i}` ⇒ 从 `domain(c+s·d)` 去掉 `j`，反之亦然），任何域清空 ⇒ 计划不可行；
3. 连通剪枝 `_connectable_ok`：每件的强制格（`domain=={i}`）在「可能格」子图里必须连通；
4. 补全：默认 `completion='random'` 用 `_completions` 对自由格穷举（上限 4096，超了随机抽）再滤连通；`completion='search'` 用 `_search_completions` 回溯 + MRV 排序 + 每步逐件连通剪枝（节点上限 `search_nodes=5000`），杆多 / 自由格多时明显更快；
5. 计划核验 `_plan_conflict_free`：按计划逐步模拟平移（多件组按组平移），补全出的零件必须真能走通计划（弧一致性只传播「确定归属」的格对，自由格之间的冲突靠这步兜底）；
6. 求解器过滤 `evaluate_pieces`：连通 / 不重叠 → 装配态自由度（keyed：恰 1 件可动、单轴、有脱出；proper：无脱出；拒收任一状态多轴可动）→ `BitSolver.solve_level`（level ≥ min_level；死锁 = `unsolvable` 拒收）→ `count_escape_orders` → `solve_assemblies(canonical=True, limit=2) == 1`（唯一装配）；
7. 可打印性过滤：`piece_report` 每件 0.15 mm 侵蚀 → `printability_ok`（网格闭合、定向、体积 > 0、桥接 ≤ `max_bridge_cm2`、床面 ≥ `min_bed_cm2`）；
8. 输出 `puzzle.json`（provenance 带 seed / 版本 / 骨架 / `planner` / `completion` / 计划 `plan_moves` / 每件可打印性 / 生成统计）。

实测（本机 Windows，无 GPU，`D:/miniconda/python.exe`）：

- seed 0：0.9 s；零件 `1(24格) 103(20) 188(18) 1024×3(14)`；装配态仅 `1` 可 ±y 脱出，其余 5 件卡死；level=1、n_optimal=2；逃逸拆解 4512 序列 / 32 零件顺序；唯一装配；每件桥接 0、床面 9.73–11.76 cm²；`verify --oracle` 8 项全 PASS。
- seeds 0–9：全部成功（0.38–3.47 s/个），10 个锁互不相同，均为 keyed level-1、唯一装配、无桥接；逃逸序列数 576–4512 / 10–32 种零件顺序；零件格数常见 24+20+18+14×3、24+20+16+16+14+14 等。
- BurrTools 计数口径备注：`burrTxt -d -q` 的 assemblies 把同形零件按标签区分（seed 0 三件 1024 同形 → BurrTools 报 3 assemblies = 3 个标签轨道；我们 canonical 模区域对称 + 同形件互换 = 1）；`verify --oracle` 因此只比对 level 与「可装配（assemblies ≥ 1）」，不比 assembly 计数。
- 已知限制：在经典 6 杆**实心**骨架上，`min_level≥2` / `mode='proper'` 搜 150 个计划（pre_moves 1/2）全部失败（补齐的连通完成全是 level-1 `not_proper` 或死锁）——与 Cutler「实心六杆锁 level 全为 1」的穷举结论一致。API 保留 `mode='proper'` 与 `min_level` 过滤，换骨架（非实心 / 更多杆）才可能出 level≥2。
- burr9 实测（`--family burr9`）：seed 0 默认参数（唯一装配 + 可打印）88.7 s：9 件 `p00be204f`(31格) / `p0e638baa`×4(30格) / `p18115d29`(29格) / `p51a221d8`(32格) / `p54b65df0`(40格) / `pf1d60887`(36格)，每件 99.7×19.7×19.7 mm、桥接 0、床面 16.61–19.64 cm²；装配态仅 `p54b65df0` 可 ±x 脱出；level=1；逃逸拆解 51840 序列 / 324 零件顺序；`verify --oracle` 8 项 PASS（BurrTools 判 level=1、assemblies=24）。耗时大头是唯一装配检查（`solve_assemblies` 在 10×10×10 / 288 格上每个候选约 3 s；装配器位掩码重写后同参数同 seed 15.4 s，拒收计数逐字段不变）；`--no-unique` 时 seeds 0–9 全部 0.42–2.90 s 成功，均为 keyed level-1、可打印、逃逸序列 2304–709632；10 个 seed 出 9 把不同的锁（seed 4/5 撞成同一把），且 10/10 都不同于 chinesejoinery 参考九根锁（288 格 vs 280 格；每把只有 2–5 件与参考同形，9 件集合无一相等）。
- 九杆参考与限制：chinesejoinery 九根锁（九柱 / 第三代孔明锁，cashlo Zhuge Liang Puzzle 3.0，CC BY-SA 4.0）正是 3+4+2 错位骨架 2×2×10，14 步拆解里后半段要**多件同时平移**（如 6、7 号一起下移 10 格）；现在生成计划支持同向多件 move 组（`--multi`），`plan_moves` 能表达这种步，但 `BitSolver` 求解器仍按单件宏步搜索，所以参考锁的 level=2 可复现（4 号 +x 1 格 → 9 号 +z 脱出；BurrTools 同判 2），完整逃逸拆解序列仍 = 0。`proper` / `min_level≥2` 在四个骨架上仍未生成出来（随机/回溯补全与 allow_empty 都没改变这一点；参考锁的 9 件形状在 `out/verify_kongming9.py` 里被单独验证过能过 `evaluate_pieces(proper, level≥2)` 与传播校验，但生成器还没有以参考形状为目标搜出它）。
- 十杆 / 十一杆（`--family burr10/burr11` + `--completion search --no-unique`）：seed 0 都约 0.85 秒（burr10 10 件 312 格、burr11 11 件 336 格），都是 10×10×10 盒、keyed level-1、可打印、`validate_puzzle` 通过；`search` 补全比默认 `random` 在杆多时快得多（burr9 seed 0：random 试 1028 个补全才 1 个进评估，search 2 个计划 1 个补全即中）。带唯一装配检查：默认 `random` 补全 seed 0 实测 burr10 12.3 秒、burr11 57.5 秒成功；`search` 补全 burr9 22.7 秒、burr10 4.2 秒成功，burr11 seed 0 很慢（跑 8 分钟未完成，已测候选全是 `not_unique`；burr11 先推荐 `--no-unique` 或默认 `random`）。装配器位掩码重写后同一批命令复测（命中的锁与拒收计数逐字段不变）：burr9 `random` 15.4 秒、`search` 4.7 秒，burr10 `random` 6.7 秒、`search` 2.5 秒，burr11 `random` 17.5 秒，burr11 `search` 175.7 秒**完成**（旧实现 8 分钟未完成）——burr11 现在也能走 `search` + 唯一装配，只是最慢的一条。
- 多件平移（`--multi`，seed 0）：burr6 + `search` 0.43 秒，6 件 24/17/17/16/15/15 格，计划含多件步 `["1008","1935","888"] -y escape`；burr9 默认 `random` 补全 18.6 秒，9 件 40/34/33/33/30/30/30/30/28 格，计划含 2 个两件步（`-x escape`、`-y escape`）。
- 空争议格（`--allow-empty`，seed 0）：burr6 默认 `random` 补全 11.3 秒出 6 件共 97 格（骨架 104 格）；burr9 `search` 96.9 秒出 9 件 35/32/31/31/30/30/30/30/25 = 274 格（骨架 288 格，14 格谁都不归）。均通过 `validate_puzzle`。
- LLM 辅助规划（`--planner llm`）：`lubanlock/llm_planner.py` 走任意 OpenAI 兼容 `/chat/completions`（环境变量 `LUBANLOCK_LLM_BASE_URL/API_KEY/MODEL/TIMEOUT/TEMPERATURE` 或 CLI `--llm-*`，兜底 `OPENAI_*`）；模型输出 `{"moves":[...]}` → 本地 `parse_plan` + `verify_plan`（与随机计划同一套传播 + 连通剪枝）→ 补全评估；校验失败或补全全被拒时把原因回传模型重试，最多 `max_attempts` 次。离线用本地假 HTTP 服务器测试（`tests/test_extended.py` 的 `TestLLMPlanner`：正常生成、feedback 重试、CLI、HTTP 500 报错），没有真实 API key 的实测记录。

### 八杆两条路线（脚本 `scripts/`，`lubanlock` 核心未改）

骨架不限于内置家族：`RodSkeleton(dims, slots)`（2×2×全跨度柱）+ 其 `cover` / `region` / `n_contested` 直接描述任意杆数骨架，缺口归属就是争议格的归属问题。

- **路线 1（2+3+3 定向搜索）**：`probe_8rod.py` / `probe_8rod_gen.py` 枚举「x 向 2 根 + y/z 各 3 根、绕 x 轴 90° 对称、y/z 成对错位」的骨架并按（并集，−最小交叉度）排序（clean 布局：L=5 有 328 个、L=6 有 6734 个）；`ls_8rod.py` + `ls_terms.py` 在争议格归属上做局部搜索——阻塞子句（keyed：非 key 件 6 个方向 1 步内撞墙 + key 垂直 4 向撞墙 + key 沿选定方向零碰撞；proper：所有件 6 向都不能整体逃出 + 选定 (件, 方向) 滑 1 步零碰撞）+ 每件连通性惩罚 + 阻塞子句/零项增量维护，`_check` 交 `evaluate_pieces` 判定；`ls_batch.py` 批量跑并存 `out/ls_results/*.json`（记录 slots + 每件 cells）。
- **路线 2（自由探索）**：`free_8rod.py` 随机骨架（盒子 7 种 × 三方向分配 12 种，要求杆连通）+ 两条探索路：① 随机拆解计划 → `_completions` 补全；② 每个骨架拿 0.5 秒预算、从 `escape_pairs` 里随机挑 4 个 keyed 项 + 1 个 proper 项直接解约束。
- **完整拆解门槛（关键）**：局部搜索只保证「装配态第一抽 / 第一滑」合法，**不保证拆得完**。`eval_results.py` / `eval_free.py` 的 `disasm_full` 从装配态反复调 `solve_level` 取下一最优步、移除脱出件（或累计滑动偏移）后继续，直到全部拆完或 `solve_level` 报错；`export_best8.py` 只导出能完整拆解的候选，并用同一迭代生成 `plan_moves`。
- **路线 1 实测**：30 个布局有候选存档（L=5 22 个、L=6 8 个），共 137 个候选；严格复评（唯一装配 + level≥1）117 个合法唯一（keyed 114 + proper 3；20 个 `not_unique` 淘汰），网格全部闭合定向（mesh_ok 137），桥接 0.97–2.97 cm²（无桥接为 0 个，≤2 的 128 个）；**完整拆解只有 21 个，全是 keyed**；3 个 proper 命中都是真 level 2（`_check` 通过）但拆到一半卡死（拆 7 步剩 3 件 / 3 步剩 6 件 / 2 步剩 7 件）。最佳为 `L6_4666#4`（见效果预览）。
- **路线 2 实测**：100 个随机骨架全部连通；盒子分布 (5,5,5) 16 / (5,6,6) 14 / (6,6,6) 14 / (6,6,7) 7 / (5,6,7) 22 / (6,7,7) 16 / (7,7,7) 11，填充率 0.455–0.896（均值 0.657），争议格 32–64（均值 47.1）。计划引导补全 607 次评估全是松锁（600 `loose_multi_axis` + 7 `loose_single_axis`，全 level 1）——盲目拟计划几乎碰不出紧锁。局部搜索探测：keyed 试 226 次解出 44（19.5%，另 86 个差一点 = 未满足子句 0、零项 ≤1、断连 ≤1）、proper 试 59 次 0 解出（28 个接近）；31 个骨架有产出、44 个 keyed 命中；严格复评 43 个唯一合法（1 个 `not_unique`），**完整拆解 6 个**：7×7×7 (1,4,3) 179 格 8 步、5×6×6 (2,4,2) 131 格 10 步、5×6×6 (2,2,4) 126 格 8 步、5×5×5 (3,3,2) 94 格 8 步、5×6×6 (4,1,3) 124 格 9 步、5×6×7 (3,2,3) 127 格 8 步；命中尺寸覆盖全部 7 种盒子，最小件 4–20 格，桥接 0.97–2.97 cm²。导出示例为 `free21#1`（见效果预览）。
- **可打印性**：8 杆锁都有悬空桥接（约 1 个 10×10 mm 格面 = 0.97–1.03 cm²，部分 2–3 cm²），默认 `max_bridge_cm2=0` 过不了；示例导出阈值取自身最大桥接（路线 1 = 0.999、路线 2 = 1.029），`python -m lubanlock verify examples/generated_burr8_route1_seed0/puzzle.json --max-bridge-cm2 1.0` 和 `...generated_burr8_route2_seed0/puzzle.json --max-bridge-cm2 1.03` 均 7/7 PASS（打印需支撑或放宽阈值）。
- **8 杆路线（2×2×N 杆锁）上的 proper / level≥2 仍缺**：8 杆上 proper 只拿到 3 个第一滑合法、拆不完整的候选（路线 1）和 0 个命中（路线 2）；下一步应把「完整拆解」作为约束加进搜索（目前是事后过滤）。（2026-12-19：proper level 2 / level 3 与旋转锁已改走盒内切块路线 `gen --shape free` 生成，见 [README2.md](README2.md)；这里记的是 8 杆柱形杆路线的历史限制。）
- 复现命令（在 `generator/` 下，结果写到 gitignored 的 `out/`）：

```
python -u scripts/ls_batch.py L6 4666 2.0 D      # 路线 1 单个布局 -> out/ls_results/L6_4666_D.json
python -u scripts/free_8rod.py 100 0             # 路线 2：100 个随机骨架 -> out/free_results.json
python -u scripts/eval_results.py                # 路线 1 复评（唯一性/可打印性/完整拆解）-> out/ls_eval.json
python -u scripts/eval_free.py                   # 路线 2 复评 -> out/free_eval.json
python -u scripts/export_best8.py ls L6_4666 4 examples/generated_burr8_route1_seed0
python -u scripts/export_best8.py free 21 1 examples/generated_burr8_route2_seed0
```

### 通用 N 杆（`lubanlock/nrod.py`，`gen --rods N`）

八杆的两条路线原本是 `scripts/` 下的一次性草稿，现在升格为核心模块：`generate_nrod(rods, seed, route, time_limit)`，CLI 用 `gen --rods N [--route structured/free/auto] [--time-limit 秒] [--verbose]` 暴露，产物与内置家族同构（`solve` / `verify` / `export` 一视同仁）。

- **分发**：`KNOWN_RODS = {6, 9, 10, 11}` 的杆数直接转调 `generate_puzzle`（`tests/test_nrod.py` 断言输出逐字节等价、且不写 `route` 字段）；其余杆数 N≥4 现编骨架，N<4 报 `ValueError`。
- **structured**（对应路线 1）：`_structured_Ls` 选盒 L，`_structured_layouts` 枚举「x 向 `nx` 根 + y/z 各 `k` 根、绕 x 轴 90° 对称」的骨架，`_score_layout` 纯解析评分（并集 / 最小跨轴交叉度 / 干净杆数，不算体素）排序，`_keyed_terms` 生成 `6N-2` 条阻塞子句，`_Search` 在争议格归属上做 WalkSAT 式局部搜索。断连修复必须允许「把覆盖但归别人的争议格抢回来」这条搭桥走法，只裁剪自己边缘格时命中率接近 0。
- **free**（对应路线 2）：`_boxes_for` 随机盒（最小边 ≥5）+ `_random_skeleton` 随机连通摆放，不做对称约束。
- **严格复评**（两路线共用，`_strict_eval`）：**单件最少格数门槛**（`min_piece_cells`，默认 `_MIN_PIECE_CELLS = 4` = 一整个 2×2 断面，小于就记 `tiny_piece` 直接拒，放在求解器之前省时间）→ `evaluate_pieces`（keyed、level≥1、唯一装配按 `require_unique`）→ `_full_disassembly_plan`（反复 `solve_level` 直到 N 件全部取出，八杆脚本阶段验证过「有 key ≠ 拆得完」，这里做成硬门槛）→ 侵蚀网格闭合/定向 → 桥接与床面阈值。`require_unique=None` 时按杆数自动（`_UNIQUE_MAX_RODS = 12`：≤12 杆要求，≥13 杆不要求），生效值写进 `provenance.generation.require_unique` 并由 CLI 打印一行；`min_piece_cells` 同理写进 `provenance.generation.min_piece_cells`，CLI 打印「最小零件：X 格（门槛 4 格）」，`--min-piece-cells 0` 关闭。默认不按桥接拒收，改为把命中那把锁的实际最大桥接写进 `provenance.print.max_bridge_cm2`，CLI 提示 `verify --max-bridge-cm2 X.XX`。
- **预算与可复现**：局部搜索每轮预算是纯步数（`steps=1500, restarts=1`），墙上时间只在候选/阶段之间生效；`solve_assemblies` 新增 `deadline=` 参数（到点抛 `EnumerationTimeout`，因为「没枚举完」判不了唯一），`_full_disassembly_plan` 每解一步查一次。于是 12 杆 `--time-limit 60` 实测 60.1 秒退出（重写前会拖到 148 秒以上），同一 seed 命中即逐字节可复现（仅 `provenance.generation.time_s` 会变）。
- **装配器重写（本次的地基）**：`solve_assemblies` 改为位掩码增量 DFS——`by_cell[pi][b]` 记「件 pi 的摆法 li 盖住格 b」、`bad[pi]` 增量累计被已盖格挡掉的摆法，选未覆盖格退化成按位与 + `bit_count`；canonical 去重从「先穷举再过滤」改成搜索过程中直接判重，`limit` 才真能提前止损。8 个已入库示例的原始方案多重集与旧实现完全一致，速度 4–6 倍；burr11 例的唯一装配穷尽 3.1 秒（旧实现报 4.2–8.7 秒/候选、`search` 补全路径曾跑到 8 分钟未完成）。
- **实测**：见 [DESIGN.md](DESIGN.md) 「三、通用 N 杆路线」的表。要点（都是当前默认：`route=auto`、唯一装配按杆数自动、`min_piece_cells=4`）：4 / 5 / 7 / 8 杆 seed 0–3 共 16 跑全部命中，0.2–6.3 秒，最小件 5–15 格，门槛一个候选都没刷掉；6 / 9 / 10 / 11 杆走分发（0.12–5.6 秒，逐字节等价）；12 杆默认（仍要求唯一装配）seed 0 / 1 在 120 秒内未命中（单候选复评 8–48 秒），`--no-unique` 后 seed 0–3 用 9.0–14.7 秒 4/4 命中（`5×5×5` / split `4+4+4` / 完整拆解 12–14 步 / 最大桥接 2.91 / 最小件 4–6 格），门槛把原来 seed 1 那件 1 格的刷成了 6 格的另一把；13 / 14 / 15 杆 seed 0–3 命中率 4/4、4/4、3/4（13 杆 16.9–41.3 秒、14 杆 7.4–29.5 秒、15 杆 27.5–92.1 秒，全部 6×6×6），拒收几乎全是 `not_disassemblable`（13 杆 seed 0 的 38 个候选拆解深度直方图 `{1: 26, 2: 10, 3: 1, 4: 1}`，那是门槛之前的扫描）；门槛加进来之后命中率一档没掉，只是个别 seed 多种几个骨架（13 杆 seed 0 32.3 → 41.3 秒、15 杆 seed 3 47.9 → 92.1 秒）；把 `--unique` 加回去时 13 杆 seed 0/1 用 115 / 140.9 秒命中且零件与 id 逐字段相同、14 杆 seed 1 73.2 秒命中而 seed 0 300 秒未命中（这一档是门槛之前的实测）——即唯一装配只影响耗时，不影响 13 杆能不能出锁。把门槛抬到 12 格时 8 杆 seed 0 在 25 秒内 189 个计划刷掉 46 个 `tiny_piece` 仍出不了锁，说明 4 这个默认值取得是温和的。十二杆 seed 0 与十三杆 seed 2 这两把已导出完整产物（`examples/generated_burr12_seed0/`、`examples/generated_burr13_seed2/`，见效果预览）。
- **测试**：`tests/test_nrod.py`（29 个）覆盖分发等价、非法参数（含 `min_piece_cells` 负数 / 非整数 / 库内杆数）、structured/free 几何与子句数、生成结果的 `validate_puzzle` 与自由度 / 完整拆解门槛、同 seed 逐字节复现、`require_unique` 按杆数取默认与显式覆盖、`_strict_eval` 的 `tiny_piece` 拒收与 `min_piece_cells=0` 关闭、门槛值进 `strict_cfg` 与 provenance、CLI `--rods` 全链路与冲突开关退出码。全量 `python -m unittest discover -s tests` 当时 122 个（skipped=1），现 236 个（含 `tests/test_boxcut.py` 22 个）。

### 导出（`lubanlock/exporter.py` + `lubanlock/printability.py`）

- STL：每件 0.15 mm 侵蚀、长轴沿 X 平放、4 个滚转里挑「床面最大 / 悬空最小」（面积按 1e-6 mm² 容差比较、并列取最小滚转 k——实心 2×2×3 杆四个滚转物理等分，旧实现精确比浮点会随格子顺序翻档；#51 实测相邻真实姿态最小面积差 0.09 mm²）、z_min=0、XY 居中；写二进制 STL + `report.json`（尺寸 / 三角数 / 体积 / 床面 / 桥接 / 姿态）。与根 `stl/report.json` 逐字段对拍一致（bed 舍入 11.761 vs 11.76；唯一例外是 824 的 `roll_deg`：根脚本那版精确比较被浮点噪声挑到 90°，新版淘汰噪声后 0° 与 90° 物理等分、取最小 k=0）。
- 整锁 STL（`export_assembled_stl`，CLI `--assembled`，文件名 `assembled.stl`）：所有件按装配坐标合并进一个二进制 STL，保持装配姿态不转动（盒子轴对齐）、整体 XY 居中、底面 z=0；每件仍各自 0.15 mm 侵蚀（相邻件间留 0.3 mm 缝，是多壳闭合网格，查看时能看出件与件的分界），用于整体查看 / 展示外形而非打印。
- 3mf：Bambu Studio 工程结构（对齐根 `make_project_3mf.py`）：`3D/Objects/object_1.model` 存网格、`3D/3dmodel.model` 组件 + 摆盘平移、`Metadata/model_settings.config` 零件名 / extruder=2 / 装配实例、`Metadata/project_settings.config` 复用本机切片模板（默认 `slicer_ref/V2_yellow/Metadata/project_settings.config`，不存在时只写几何；模板不入库）、`Metadata/filament_sequence.json`；默认摆盘中心与根 `POSITIONS` 一致 `(105,138),(175,138),(245,138),(105,182),(175,182),(245,182)`。
- GIF：取直接脱出序列倒序拼装（每件从脱出方向那一侧沿反方向滑入）；多件组步 / 单件逃逸序列为 0 的锁（如 `--multi`）退回拆解计划 `plan_moves` 倒放（组步几件同时滑入），`_assembly_steps` 统一给动画与 `scripts/render_preview.py` 提供拼装步骤；零件配色 `PIECE_PALETTE` 16 色（≥16 件才循环）；numpy + Pillow 渲染（可选依赖，缺失时 `export_gif` 抛 ImportError，CLI 给提示）；本机 base 环境无 numpy/PIL，GIF 用 `D:/miniconda/envs/rc-py312/python.exe` 实测（`tests/test_m2.py` 在缺依赖时自动 skip / 检查 ImportError）。
- 示例产物：`examples/generated_seed0/`（`puzzle.json`、`report.json` + 6 个 STL、`gen-burr6-seed0.3mf`（纯几何）、`assembly.gif` 61 帧约 612 KB、`preview/01…05_*.png`）；九杆示例 `examples/generated_burr9_seed0/`（`puzzle.json`、`report.json` + 9 个 STL、`gen-burr9-seed0.3mf`（纯几何）、`assembly.gif` 91 帧约 940 KB、`preview/01…05_*.png`）；十杆示例 `examples/generated_burr10_seed0/`（`puzzle.json`、`report.json` + 10 个 STL、`gen-burr10-seed0.3mf`（带切片模板）、`assembly.gif` 101 帧约 1081 KB、`preview/01…05_*.png`）；十一杆示例 `examples/generated_burr11_seed0/`（`puzzle.json`、`report.json` + 11 个 STL、`gen-burr11-seed0.3mf`（带切片模板）、`assembly.gif` 111 帧约 1149 KB、`preview/01…05_*.png`）；多件同移示例 `examples/generated_burr6_multi_seed0/`（`puzzle.json`、`report.json` + 6 个 STL、`gen-burr6-seed0-multi.3mf`（带切片模板）、`assembly.gif` 31 帧约 362 KB、`preview/01…05_*.png`）；空争议格示例 `examples/generated_burr6_empty_seed0/`（`puzzle.json`、`report.json` + 6 个 STL、`gen-burr6-seed0-empty.3mf`（带切片模板）、`assembly.gif` 60 帧约 606 KB、`preview/01…05_*.png`）；八杆路线 1 示例 `examples/generated_burr8_route1_seed0/`（`puzzle.json`、`report.json` + 8 个 STL、整锁 `assembled.stl`（59.7 mm 立方、3564 三角、132.4 cm³）、`gen-burr8-seed0-L6_4666-4.3mf`（带切片模板）、`assembly.gif` 111 帧约 1149 KB、`preview/01…05_*.png`）；八杆路线 2 示例 `examples/generated_burr8_route2_seed0/`（`puzzle.json`、`report.json` + 8 个 STL、整锁 `assembled.stl`（69.7 mm 立方、4848 三角、171.29 cm³）、`gen-burr8-seed0-free21-1.3mf`（带切片模板）、`assembly.gif` 79 帧约 761 KB、`preview/01…05_*.png`）；十二杆示例（通用路线首把）`examples/generated_burr12_seed0/`（`puzzle.json`、`report.json` + 12 个 STL、整锁 `assembled.stl`（49.7 mm 立方、2736 三角、105.5 cm³）、`gen-burr12-seed0.3mf`（带切片模板）、`assembly.gif` 118 帧约 1305 KB、`preview/01…05_*.png`）；十三杆示例（通用路线最高杆数入库）`examples/generated_burr13_seed2/`（`puzzle.json`、`report.json` + 13 个 STL、整锁 `assembled.stl`（59.7 mm 立方、4020 三角、151.1 cm³）、`gen-burr13-seed2.3mf`（带切片模板）、`assembly.gif` 126 帧约 1564 KB、`preview/01…05_*.png`）；1 格碎件反例 `examples/generated_burr13_1cell_seed0/`（`puzzle.json`、`report.json` + 13 个 STL、整锁 `assembled.stl`（59.7 mm 立方、4068 三角）、`gen-burr13-seed0.3mf`（带切片模板）、`assembly.gif` 136 帧约 1428 KB、`preview/01…05_*.png`）。

## 相关理论与工具

- von Känel 编号：编号 = 1 + 被挖掉 cubie 的二进制权重和（2×2×6 棱柱）；chinesejoinery 编号同源。
- chinesejoinery 九根锁（九柱 / 第三代孔明锁，cashlo Zhuge Liang Puzzle 3.0，CC BY-SA 4.0）：9 根 2×2×10 杆按 3+4+2 错位排布（盒 10×10×10，骨架 288 格 / 56 争议格，参考成品 280 格——8 个争议格谁都不占）；14 步拆解、level 2，含多件同时移动。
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
- [x] M2.5：九杆族 `burr9`（`--family burr9`）：10×10×10 九杆槽位（chinesejoinery 九根锁 3+4+2 排布）；`_plan_conflict_free` 计划核验（修补自由格冲突漏检）；可打印性 `eroded_grid` 泛化到任意边长（原写死 6×6×6）；测试 `tests/test_burr9.py`（9 个）；实测见上；示例 `examples/generated_burr9_seed0/`，预览渲染脚本 `scripts/render_preview.py`
- [x] M2.6（v0.4）：拓宽能力边界：新家族 `burr10` / `burr11`（burr9 骨架上加平行 x 向杆 `(0,7,4)` / `(0,1,4)`，10×10×10）；回溯补全 `completion='search'`（`_search_completions`，MRV + 逐件连通剪枝）；`multi=True` 同向多件平移 move 组（`plan_moves` 记 `pieces`）；`allow_empty=True` 争议格可空（`EMPTY_OWNER=-1`）；LLM 辅助规划 `lubanlock/llm_planner.py`（OpenAI 兼容 `/chat/completions`，env/CLI 配置，`parse_plan` / `verify_plan` / feedback 重试）；CLI 新选项 `--allow-empty --multi --max-group --completion --search-nodes --planner --llm-*`；测试 `tests/test_extended.py`（16 个，含本地假 HTTP 服务器离线测 LLM 链路），全量 91 tests；`GENERATOR_VERSION` 0.3→0.4；示例 `examples/generated_burr11_seed0/`、`examples/generated_burr6_multi_seed0/`、`examples/generated_burr6_empty_seed0/`（`id` 带 `-multi` / `-empty` 后缀）；拼装动画/预览修滑入方向（从脱出方向一侧滑回）并支持多件组步与 `plan_moves` 倒放（`_assembly_steps`）
- [x] M2.7：八杆锁两条路线（脚本 `scripts/probe_8rod*.py`、`ls_8rod.py`、`ls_terms.py`、`ls_batch.py`、`free_8rod.py`、`eval_results.py`、`eval_free.py`、`export_best8.py`）：路线 1 2+3+3 对称骨架局部搜索（30 布局 / 137 候选 / 117 唯一 / 21 完整拆解），路线 2 100 随机骨架自由探索（44 keyed 命中 / 43 唯一 / 6 完整拆解）；完整拆解校验 `disasm_full`；示例 `examples/generated_burr8_route1_seed0/`、`examples/generated_burr8_route2_seed0/`（各 8 STL + 整锁 `assembled.stl` + 3mf + gif + preview，verify 7/7，桥接阈值 1.0 / 1.03 cm²）；`lubanlock` 核心未改（`GENERATOR_VERSION` 仍 0.4）
- [x] M2.8（v0.5）：通用 N 杆 `lubanlock/nrod.py`——`gen --rods N [--route structured/free/auto] [--time-limit] [--verbose] [--max-bridge-cm2]`，库内杆数（6/9/10/11）直接分发，其余杆数现编骨架走八杆两条路线；固定 keyed + level≥1 + 完整拆解门槛；`solve_assemblies` 位掩码增量 DFS 重写（canonical 去重进搜索、`limit` 真提前停止、新增 `deadline` / `EnumerationTimeout`），示例方案多重集与旧实现一致、快 4–6 倍；`evaluate_pieces` 增加 `deadline`；CLI `--family` / `--rods` 互斥并拒绝通用路线不支持的开关（退出码 2）；测试 `tests/test_nrod.py`（16 个，含逐字节复现）+ `test_assembler.py` 的 deadline 用例，全量 109 tests；内置家族含唯一装配的耗时随装配器重写下降（burr9 88.7→15.4 s、burr11 `random` 57.5→17.5 s、burr11 `search` 由 8 分钟未完成→175.7 s 完成）；示例 `examples/generated_burr12_seed0/`（`gen --rods 12`，12 件 5×5×5、完整拆解 12 步）、`examples/generated_burr13_seed2/`（`gen --rods 13 --no-unique`，20.7 秒命中，13 件 6×6×6、完整拆解 13 步全为直抽）；13 / 14 / 15 杆命中率扫描（`--no-unique --time-limit 120`：4/4、4/4、3/4）；`GENERATOR_VERSION` 0.4→0.5
- [x] M2.9：唯一装配改成**按杆数自动**——`nrod._UNIQUE_MAX_RODS = 12`，`generate_nrod(require_unique=None)` 时 ≤12 杆要求、≥13 杆不要求（依据：13 杆加 `--unique` 跑出的零件与 id 同默认完全相同，只是 115 秒 vs 28.8 秒）；CLI `--unique` / `--no-unique` 互斥，完成时打印「唯一装配：已要求 / 未要求」，生效值写进 `provenance.generation.require_unique`；`tests/test_nrod.py` 增至 21 个（默认随杆数、显式覆盖、CLI 三态与互斥），全量 114 tests；`examples/generated_burr12_seed0/`、`examples/generated_burr13_seed2/` 的 `puzzle.json` 按新代码重跑重导（零件 / 网格 / GIF 帧不变）
- [x] M2.10：严格复评加了**单件最少格数门槛**——`_strict_eval` 第一件事就是数每件几格，低于 `min_piece_cells`（默认 `_MIN_PIECE_CELLS = 4` = 一整个 2×2 断面）记 `tiny_piece` 拒收；动机是实测 12 杆 seed 1 / 13 杆 seed 0 各有一件被局部搜索削成 9.7 mm 立方（量过：六面滑动距离全 0、6 个方向由 4 个不同邻居挡着，确实锁得住，但手指捏不住）。CLI `--min-piece-cells N`（`0` 关闭，内置杆数 / `--family` 给了就退出码 2），生效值写进 `provenance.generation.min_piece_cells`，完成时打印「最小零件：X 格（门槛 4 格，--min-piece-cells 0 关闭）」；`generate_nrod(min_piece_cells=None)` 取默认。实测代价（seed 0–3，120 秒预算）：4/5/7/8 杆 16/16、12 杆 `--no-unique` 4/4、13 杆 4/4、14 杆 4/4、15 杆 3/4 —— 命中率与门槛前完全一致，只有个别 seed 变慢（13 杆 seed 0 32.3→41.3 秒、15 杆 seed 3 47.9→92.1 秒），所有 seed 的最小件从 1–9 格抬到 4–9 格；两个入库示例重跑后零件 / id / 网格逐字段不变（`rejected` 里分出 3 与 2 个 `tiny_piece`），`verify` 仍 7 项全 PASS；`tests/test_nrod.py` 21→29 个，全量 122 tests（skipped=1）；被门槛刷掉的那颗 1 格体素作为反例入库 `examples/generated_burr13_1cell_seed0/`（`--min-piece-cells 0` 重跑，13 件 id / 格数 / 网格逐字段一致，verify 7/7）
- [x] M3：重构拆解内核 `lubanlock/disasm.py` + `lubanlock/pieces.py` 的转动几何——照 BurrTools 的 `movementAnalysator_c` / `disassembler_0_c` 重写，覆盖组移动（case 1/2）、case 99 合并、分裂递归与 case 3 换朝向；状态记 `(r, dx, dy, dz)`（`r` 是朝向索引），`Rules` 四个口径开关 + `group_fraction=0.5` 与上游一致，`Rules.strict()` 退回 v1.0 语义。**不替换 solver.py / fastsolver.py**：`Rules.strict()` 与 `solve_level` 在 11 把入库锁上逐项一致（level / n_optimal），这条由 `tests/test_disasm.py::TestStrictParity` 钉住。转动几何对齐 `rotationgeometry.cpp`（内缩 `half=(1−play)/2`、区间认证、只枚举 90°、轴心奇偶限制），且只有 PATH_PURE 一族、不建模倒角；独立参考实现 `tests/ref_geometry.py`（Sutherland–Hodgman 多边形裁剪 + 逐角度采样）与引擎对拍，抓出并修掉一处会让引擎放行假转动的 bug（`pieces._arc_distance` 负转向弧终点写成 `-mv`，应为 `-mu`）。BurrTools 自带样例 `AAA_most_rotations` 作为转动锚点：纯平移 burrTxt 报 `0 solutions`、我们 strict/group/group+merge 同样判拆不开；开 rotate 后 play 0.03→`7.5`、0.1→`6.4`、0.2/0.3→`2.3`（2 次转动 / 5 步）。CLI 侧新增 `gen --rods --moves strict|group`（`puzzle.json` 多 `solution.general`），转动暂未进生成链与 `--moves`，但**已经能画进拼装 GIF**：`solution.general.steps` 里的转动步带全几何（`r_from/r_to/axis/sense/pivot2/drel`），`export_gif` 按位形渲染、中途帧是绕那条固定轴线的纯转。`tests/test_export_pose.py` 20 项钉住五件事——入库 11 把锁的 `assembly.gif` 重渲后逐字节不变（实测 11/11 相同，测试里固定比对 `generated_burr6_multi_seed0`）、转动结束那一帧逐顶点闭合（格集合 / 刚体网格 / 渲染器组合三层各验一次）、转轴跟着件先前的滑移走（`pivot2` 写在未平移的 base 帧，漏加偏移会让「先滑后转」的件偏掉一格）、负坐标的件也能画（`eroded_grid` 只定义在非负坐标上，需要时才归零）、转动通道不静默通过（`export --stl` 数出序列里的转动步，有则在 `report.json` 写 `assembly_turn_steps` + `assembly_warning` 并打印一行告警，无则一个键都不加）。测试 122 → **190**（`test_disasm.py` 33 / `test_pieces.py` 23（新增 `TestQuarterTurnGeometry` 10 项）/ `test_burrtools_oracle.py` 9（新增 `TestRotationOracle` 5 项）/ `test_export_pose.py` 20（导出侧位形渲染、转动插值与转动告警）），全量 `Ran 190 tests in 125.4 s OK (skipped=1)`；`GENERATOR_VERSION` 未动（0.5）
- [x] M3.1（schema v0.2 / `GENERATOR_VERSION` 0.6）：`assembled[i].rotation` 支持 3×3 真旋转矩阵与 0..23 朝向 id（`puzzle.rotation_matrix` / `rotation_to_json`，`_ROTATION_SET` 查 `ROTATIONS24` 表，镜像与非旋转矩阵拒绝），`assembled_cells` / `validate_puzzle` 按 `全局格 = R·cells + translation` 算；`build_puzzle(..., body_rotations=)` 支持按件换存法（先转本体 C、装配写 Cᵀ 并补偿平移），全局格 / `solution` / `labels` 不变；12 个示例 JSON 只改 `schema_version` 0.1→0.2（1 行 diff），`GENERATOR_VERSION` 0.5→0.6。测试：`tests/test_puzzle_schema.py::TestRotationV02` 6 项（存法透明、矩阵 / 朝向 id 互认、dict 指定、9 种坏 rotation 拒绝、rotation 真生效、JSON 往返）+ `tests/test_export_pose.py::TestRotatedStorageExport` 4 项（换存法后 6 个 STL + report.json / 整锁 STL / GIF 逐字节相同），全量 `Ran 200 tests in 128.3 s OK (skipped=1)`
- [x] M3.2：打印姿态的滚转选择去掉浮点噪声（#51）——`printability.print_pose` 原来对 4 个滚转的 `(床面, −桥接, k)` 精确比 `max`，物理等分的滚转只差 ~1e-12 求和噪声，会随格子迭代顺序 / 装配位置翻档（实心 2×2×3 杆平移三次得 270/90/180；抽 26 件 4 件翻档；旧版甚至可能因为 bed 的 1e-13 噪声选到桥接更差的姿态）。新口径 `_POSE_AREA_EPS = 1e-6` mm²（实测相邻真实姿态最小面积差 0.09 mm²：`generated_burr12_seed0/p06d7e6d9` 的 576.18 vs 576.27）：先筛床面在容差内最大者、再筛桥接在容差内最小者、并列取最小 k；参考件 824 的 0°/90° 等分落到 0°（根 `stl/report.json` 由旧根脚本生成仍记 90°，其余件逐字段一致），975 的 180°/270° 落到 180°。9 个示例原地重导对齐：14 件 `roll_deg` 变、4 件桥接改善（`p06d7e6d9` 1.0→0.97、`p0c5763b7` 1.94→0.97、`pf5147567` 0.97→0.0、`pfb19c256` 1.0→0.0），重出 `report.json` / `puzzle.json`（仅 `provenance.printability`）/ 变化件的 stepN STL / 3mf / `03_parts_overview.png`，gif、其余 4 张预览、`assembled.stl` 逐字节不变；剩余 2 张页脚陈旧的 03 预览（`generated_seed0`、`generated_burr11_seed0`）也顺手重渲（像素差只在页脚 18 px 一行），11/11 页脚统一。`tests/test_export_pose.py` 新增 `TestPrintPoseTieBreaking` 2 项（实心杆平移 / 打乱不变、参考 824 / 975 取最小 k），`test_m2.py` 对拍对 824 特判 `(90, 0)`；全量 `Ran 202 tests in 135.1 s OK (skipped=1)`（rc-py312）/ `Ran 202 tests in 83.8 s OK (skipped=5)`（base）；`GENERATOR_VERSION` 未动（0.6）
- [ ] 开源仓库包装（README、许可证、测试）
## 待定

- “鲁班锁”的目标族定义：截面 2×2 / 3×3？根数上限？是否递归 / 层叠？
- 默认产物是 keyed 型（有 key）还是 proper 型（无 key）
- 许可证：代码 MIT/Apache；数据 CC-BY/CC0；与 GPL BurrTools 隔离
- 旋转：已进生成链——`gen --shape free --rotate`（rotor 采样器）可生成旋转锁（`designs/boxcut_rotate_3x3x5_k3`），内核支持（`Rules(rotate=True, turn_play=…)`，只有 PATH_PURE 一族），GIF 也能画转动步（M3），schema v0.2 的 `assembled[i].rotation` 已能记录朝向（M3.1）；`--moves` 仍只有 `strict|group`，rotor 只构造 1×1×L 杆绕格棱转
