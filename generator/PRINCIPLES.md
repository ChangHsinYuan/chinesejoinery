# 原理：一把鲁班锁是怎么被算出来、又是怎么被动画放出来的

这份文档讲机制和数据结构，不讲里程碑。想跑命令看 [USAGE.md](USAGE.md)，想看决策与取舍看 [DESIGN.md](DESIGN.md)。

文中所有数字都是本机实测打印的，除了明确标注"编的"那一个演示用例。复现脚本在 `out/` 下（gitignore，不入库）。

---

## 0. 全景

```
骨架 skeleton ──采样──▶ 拆解计划 plan_moves ──反推──▶ 零件集合 cells
 (哪些格归谁)             (N+若干滑步)                (每件的格子列表)
                                                     │
                       装配校验 assembler(精确覆盖) ◀─┘
                                │ 拼法唯一？
                                ▼
              严格复评 _strict_eval ── 求解器 solve_level / count_escape_orders
                                │        可打印性 eroded_grid / bridge / bed
                                ▼
                          puzzle.json ──▶ STL / 3mf / GIF / report.json
```

四句话概括：

1. 零件就是**一组整数格子坐标**；
2. 一把锁的**状态**就是"每件被平移了多少格"；
3. 一步**宏移动**就是"某件沿一根轴平移 k 格，途中每个整数位置都不撞别人"；
4. 求解器干的事，是在这个状态空间里做广度优先搜索，找"第一次有件能整根抽出去"要几步。

---

## 1. 零件在磁盘上长什么样

`examples/generated_seed0/puzzle.json` 顶层九个键：

```
schema_version, id, name, provenance, box, pieces, assembled, solution, labels
```

`pieces` 和 `assembled` 是刻意分开的：

```json
pieces[0]    = {"id": "1", "cells": [[0,0,0],[0,0,1],[0,1,0], ... 共 24 个]}
assembled[0] = {"piece": "1", "rotation": "identity", "translation": [3, 0, 2]}
```

- `pieces[i]['cells']`：**零件自己的局部坐标**，从 (0,0,0) 起数它占了哪几格。这就是打印出来的那根东西。
- `assembled[i]`：这根怎么摆回盒子里——先按 `rotation` 转，再平移 `translation`。`rotation` 有三种写法（schema v0.2）：`"identity"`（不转，现有 12 个示例全是它）、3×3 整数矩阵（行主序，每行每列恰一个 ±1 且行列式 +1，即 24 个真旋转之一）、或 0..23 朝向编号（`pieces.ROTATIONS24` 下标，0 = `"identity"`）。镜像矩阵会被拒。

`assembled_cells(puzzle)`（`puzzle.py:236`）把两者合起来：**全局格 = rotation · 局部格 + translation**。`build_puzzle(..., body_rotations=...)` 还能换一种存法：把零件的本体形状先转一个朝向 C 再归一化写进 `pieces.cells`，`assembled[i].rotation` 写 Cᵀ（逆）、`translation` 补偿回原位置——全局格、`solution`、`labels` 与下游导出（STL / report.json / 整锁 STL / GIF）逐字节不变，有测试钉住（`tests/test_puzzle_schema.py::TestRotationV02`、`tests/test_export_pose.py::TestRotatedStorageExport`）。六杆实测：

| 件 | id | 格数 |
|---|---|---|
| 0 | `1` | 24 |
| 1 | `103` | 20 |
| 2 | `188` | 18 |
| 3 | `1024` | 14 |
| 4 | `1024#2` | 14 |
| 5 | `1024#3` | 14 |

合计 104 格，正好填满 6×6×6 盒子里被占的那些格。返回类型是 `list[list[(int,int,int)]]`。后面所有计算吃的都是这个。

`id` 是 von Känel 编号：编号 = 1 + 被挖掉 cubie 的二进制权重和（2×2×6 棱柱）。所以 `1024` 意思是"一格没挖"= 实心 2×2×6 棱柱，`1` 是挖了最低位那一格。

---

## 2. 位掩码：把三维形状变成一个整数

这是地基，慢慢讲。

### 2.1 先造一个有余量的网格

盒子是 6×6×6，但搜索过程中零件会被推来推去，得留空间。`BitSolver`（`fastsolver.py:19`）取 `off_pad = 6`（等于最大跨度），再 `slack = off_pad + max_span = 12`，四周各扩 12 格，网格变成 **30×30×30**。

### 2.2 给每个格子编号

格子 `(ix, iy, iz)` 对应一个 bit 序号：

```
序号 = ix + 30*iy + 900*iz        （900 = 30*30，即 stride = (1, 30, 900)）
```

整个网格 30×30×30 = **27000 个格子 = 27000 个 bit**。

### 2.3 零件 = 一个大整数

属于它的格子置 1，其余 0。Python 的 `int` 没有位数上限，直接放得下。实测：

```
base[i].bit_count() = [24, 20, 18, 14, 14, 14]    ← 与 §1 的格数逐一对上
```

### 2.4 于是四个几何操作变成四个位运算

| 想干什么 | 写法 | 为什么成立 |
|---|---|---|
| 零件沿 (dx,dy,dz) 平移 | `mask << delta`，`delta = dx + 30*dy + 900*dz` | 每个 1 都挪了同样的位数 |
| 盒子里被占了哪些格 | `occ = m0 \| m1 \| ... \| m5` | 按位或 |
| 除了我以外谁占着 | `others = occ & ~masks[i]` | 取反再与 |
| 挪 k 格撞不撞 | `(mask << k*stride[axis]) & others` 是否为 0 | 撞了才有 1 |

网格不够用时抛 `OutOfRangeError`，`solve_level` 接住它、把 `off_pad` 翻倍重建再解（`fastsolver.py:123`）。

`fastsolver.py` 与 `solver.py` 语义完全一致，只是快；`tests/test_fastsolver.py` 逐字段对拍两版。

---

## 3. 一个"状态" = 每件一个平移偏移

```python
state = ((0,0,0), (0,0,0), (0,0,0), (0,0,0), (0,0,0), (0,0,0))   # n 个三元组
```

全零 = 装配态。搜索中零件被挪开，偏移就不再是零。

`state_info(state)` 返回 `dict[int, dict[str, int|None]]`：**每件 → 每个方向能连续走几格**，`None` 表示一路到边界都不撞 = 能整根抽出去（术语"逃逸"）。

六杆装配态实测：

```
件0 id=1     : {'+y': None, '-y': None}     ← 能沿 y 整根抽出，两个方向都行
件1 id=103   : {}                            ← 六个方向一格都动不了
件2 id=188   : {}
件3 id=1024  : {}
件4 id=1024#2: {}
件5 id=1024#3: {}
```

这六行就是"这把锁此刻什么样"的完整答案。注意 `limit == 0` 的方向被丢弃（`solver.py:56` 的 `if limit is None or limit > 0`），因为"能走 0 格"等于动不了。

---

## 4. `slide_limit`：一个方向到底怎么判

`solver.py:21`。给定"我的格子集合、别人的格子集合、方向"，返回能连续走几格，或 `None`。

1. 取方向所在的轴 `axis` 和符号 `sign`；
2. 算上界 `bound`：正向是 `对方最大坐标 - 我的最小坐标`，负向是 `我的最大坐标 - 对方的最小坐标`；
3. `bound <= 0` 说明对方整堆都在我后面，扫都不用扫 → **直接 `None`**；
4. 否则 `k = 1, 2, ... bound` 逐格试：把我的所有格平移 k，看有没有落进 `others`；第一次撞上就返回 `k-1`；
5. 扫完都不撞 → `None`。

六杆装配态的真实逐格扫描（`out/slide_trace.py`）：

```
件0 id=1  24 格  y 范围 0..5
    +y: 扫完 5 格全净 → None（逃逸）  [k=1:净 k=2:净 k=3:净 k=4:净 k=5:净]
    -y: 扫完 5 格全净 → None（逃逸）  [k=1:净 k=2:净 k=3:净 k=4:净 k=5:净]
    +x: 能走 0 格  [k=1:撞]
    -x: 能走 0 格  [k=1:撞]
    +z: 能走 0 格  [k=1:撞]
    -z: 能走 0 格  [k=1:撞]

件2 id=188  18 格  y 范围 0..5
    +y: 能走 0 格  [k=1:撞]
    -y: 能走 0 格  [k=1:撞]
    ...
```

件0 能抽是因为它是实心 2×2×6 棱柱，沿 y 铺满整条通道，它自己那条"槽"里确实没别人。件2 的 y 范围也是 0..5，但它的形状有缺口，缺口处正对着别人的实体，所以 k=1 就撞——**跨度铺满 ≠ 能走，必须逐格扫**。

### 一维手算例（这组数据是我现编的，只为演示）

槽位 0–4，三件 A={0,1}、B={3}、C={4}，只看 +x：

- **C**：`bound = o_max - c_min = 4 - 4 = 0` → `bound <= 0` → **`None`，能抽走**。
- **B**：`bound = 4 - 3 = 1`；试 k=1，B 到 {4}，撞上 C → 返回 0 → 动不了。
- **A**：`bound = 4 - 0 = 4`；k=1 → {1,2} 干净；k=2 → {2,3} 撞上 B → 返回 1 → 能挪 1 格。

结论：抽走 C 就开，所以 level = 1。

---

## 5. `solve_level`：广度优先找"第一次能抽"

`solver.py:105`。要回答"想让第一根出来，最少几步"。

三个容器：

```python
frontier = {state: ways}   # 本层的状态；ways = 有多少条不同路径走到它
dist     = {state: depth}  # 首次到达的深度，兼当查重表
parent   = {state: (上一个state, 那一步)}   # 事后回溯出路径
```

循环体：

1. 对本层每个状态调 `state_info`；
2. 只要看见某个方向是 `None` → 这层就能逃逸，**`level = depth + 1`**；沿 `parent` 回溯出前面的步，末尾补上那步逃逸（`k=None`），返回；
3. 一个逃逸都没有 → 把所有合法后继（每件 × 每方向 × 每个可走的 k）塞进下一层，`depth += 1`，回第 1 步。

`frontier` 里带 `ways` 计数，所以顺手给出 `n_optimal`（等价最优路径条数）。

六杆实测：

```
level=1  n_optimal=2  states_explored=1  optimal_moves=[(0, '+y', None)]
```

`states_explored=1` = 只看初始状态那一层就命中（装配态下件0 本来就能抽）。`n_optimal=2` = `+y` 和 `-y` 两条等价最优。

护栏：`max_depth=20`；`max_states` 生成时 20 万、单独调用默认 200 万，超了抛错而不是无限跑。

---

## 6. 完整拆解计划 = 把 §5 反复调用

§5 只算"抽出第一根"。要拆整把锁，`nrod.py:666 _full_disassembly_plan`：

```python
present = list(range(n))     # 还在盒子里的件
offsets = [[0,0,0]] * n      # 被挪出去的件挪了多少（格）
while present:
    cur = [每件格坐标 + 自己的 offset]      # 按当前真实位置重建输入
    res = solve_level(cur)
    for i, 方向, k in res.optimal_moves:
        if k is None:  plan.append(...); present.pop(i)   # 抽走了，从 present 删
        else:          offsets[原编号] += 方向 * k         # 只是挪开，还在盒子里
```

结果存进 `provenance.plan_moves`。13 杆反例那份是 **14 个宏步 = 13 件 + 1 个滑回步**（`pad2c8a24` 先沿 −z 退 1 格让路，之后才沿 −y 抽出）。

注意：**完整拆解计划不唯一**。同一把锁，`plan_moves` 记的那份和"把件按 id 升序重新喂给求解器"刷出的那份，步序和方向都可能不同。判"锁得住"的依据是"六面可滑距离全为 0"，不是某一份计划。

另有一条独立统计 `count_escape_orders`（`solver.py:186`）：**只准每步直接抽出一件，不许滑来滑去**。它在"还剩哪些件"这个集合上做 `lru_cache` 记忆化，返回 `count`（序列数）和 `piece_order_count`（零件顺序数）。六杆有解；13 杆反例是 **0 / 0**，因为它必须用那个滑回步。

---

## 7. 装配和拆解不是逆过程吗？为什么分开算

直觉上"装回去"就是"拆出来"倒放，但两者问的是**不同的问题**，输入输出都不一样。

| | 装配 | 拆解 |
|---|---|---|
| 问什么 | 这堆零件能不能恰好填满这个外形，有几种填法 | 从填满状态出发，能不能一步步把件挪出来 |
| 约束 | 只看**最终**：不重叠、不留空 | 看**过程**：每一步的每个中间位置都不能穿模 |
| 数学身份 | 精确覆盖（NP 完全） | 带几何约束的可达性（滑块类可达性是 PSPACE-complete，Hearn & Demaine） |
| 输出 | 拼法计数 | level、最优步序列、逃逸序列计数 |
| 代码 | `assembler.py` | `solver.py` / `fastsolver.py` |

关键差别是**时序**。装配只判"最终那张快照对不对"，它不知道也不关心"你是按什么顺序放进去的"。所以完全可能出现：**装得满，但拆不开**——所有件在终态里严丝合缝，可任何一个方向上第一下就全被别件挡住，没有第一根能出来。

这不是理论担忧，是生产中的主要淘汰项。13 杆反例那次搜索：113 个计划、39 个补全成功并复评、**拒收 38 个 `not_disassemblable`**——这 38 个全都是"装配成立、拆解无解"。瓶颈是"完整拆解"这一关，不是骨架数量。（口径提醒：这里的"无解"是**只许单件移动**的规则下无解，BurrTools 允许整组同抽，判据更宽，见 §10.5。）

反过来，倒放拆解计划来当拼装动画是安全的，因为宏移动可逆：直接抽出 ↔ 从远处沿同轴滑入；挪 k 格 ↔ 沿反方向挪 k 格。

---

## 8. 从 puzzle.json 到 GIF

GIF 要的是**拼装**，所以把拆解倒过来放。`_assembly_steps`（`exporter.py`）返回：

```python
{'source': 'solver',          # 或 'plan'：单件逃逸序列存在就用 solver
 'initial': [],               # 开局已在盒里的件（多件组步场景会出现）
 'steps': [{'group': [5], 'direction': '+x', 'vec': (1, 0, 0),
            'from': [(95.0, 0.0, 0.0)],
            'to':   [(0.0, 0.0, 0.0)],
            'kind': 'place'}, ...]}
```

- `group`：这一步同时放入哪几件（多件组步时长度 > 1）；
- `from`：起飞位置——沿脱出方向外推 `travel = 95.0` **毫米**；
- `to`：落位（全零）。

渲染链：`assembled_cells` → `eroded_grid(cells, 10.0, 0.15)`（每格缩成 9.7 mm 立方，每面留 0.15 mm）→ `grid_to_tris`（三角形）→ 每帧给每件加当前偏移 → painter's algorithm 按三角形重心深度排序 → Pillow 落盘。

**"看着像穿模"不是 bug。** 每件从 95 mm 外沿直线滑进来，而这个方向和视线夹角只有约 43°，所以 95 mm 行程里大部分花在纵深上。正交投影没有近大远小也没有阴影，纵深差不留线索，就只看成一块颜色从另一块身上抹过去。详细实测见 [README.md](README.md) 十三杆 1 格反例一节。

---

## 9. 单位对照表（最容易踩的坑）

| 名字 | 类型 | 单位 | 例 |
|---|---|---|---|
| `pieces[i]['cells']` | `list[[x,y,z]]` | 格（局部） | `[[0,0,0],[0,0,1],...]` |
| `assembled_cells(p)[i]` | `list[(x,y,z)]` | 格（全局） | `[(3,0,2),(3,0,3),...]` |
| `BitSolver.base[i]` | `int` | 位（30×30×30 网格） | `bit_count()==24` |
| `state` | `tuple[(dx,dy,dz)]×n` | 格 | `((0,0,0),)*6` |
| `state_info` 的 value | `dict[str, int\|None]` | 格数 / None=逃逸 | `{'+y': None}` |
| `anim['steps'][i]['from']` | `list[(x,y,z)]` | **毫米** | `[(95.0, 0.0, 0.0)]` |
| `unit` | float | 毫米/格 | `10.0` |
| `clearance` | float | 毫米/面 | `0.15`（→ 立方 9.7 mm、件间缝 0.30 mm） |

`cells` 是**格**，动画偏移是**毫米**，`unit` 是两者之间的桥。写跨层代码时先确认自己在哪一侧。

---

## 10. 和 BurrTools 的分工

| 文件 | 干什么 | 与 BurrTools 的关系 |
|---|---|---|
| `lubanlock/assembler.py` | 装配（精确覆盖） | **照它的思路写**：位掩码、DLX/Algorithm X、镜像去重条件、同形件互换 |
| `lubanlock/solver.py` | 拆解（集合版，可读优先） | 思路同源（都写明白是抄 Bill Cutler），但**只搬了"单件移动"那一半**，见 §10.2 |
| `lubanlock/fastsolver.py` | 拆解（位掩码版，快） | 同上 |
| `lubanlock/disasm.py` | 拆解 v2 内核：组移动 / case 99 合并 / 分裂递归 / case 3 换朝向 | **照它的 `movementAnalysator_c` + `disassembler_0_c` 重建**，口径开关见 §10.2 与 §10.6；`Rules.strict()` 退回 v1.0 语义 |
| `lubanlock/pieces.py` | 体素几何：24 真旋转、90° 整转、扫掠格集合 | 判据对齐 `rotationgeometry.cpp`，见 §10.6 |
| `lubanlock/burrtools.py` | 导出 `.xmpuzzle` + 起子进程跑 `burrTxt.exe` | GPL-3.0，只跨进程调用，不链接进核心 |

- **不复用其代码的原因**：GPL-3.0 传染（项目定位是代码 MIT/Apache、数据 CC-BY/CC0）；它的 CLI 没有生成选项，"生成"能力是零件库枚举而非端到端发明新骨架；我们要的产物（`puzzle.json`、可打印性指标、3mf 工程、GIF）它不产。详见 [DESIGN.md](DESIGN.md) 的"BurrTools 能不能自己生成"一节。
- **对账口径差异**：`burrTxt -d -q` 把同形零件按标签区分（seed 0 三件同形 → 它报 3 assemblies，我们 canonical 后 = 1），所以 `verify --oracle` 只比 `level` 与"可装配（assemblies ≥ 1）"，不比 assembly 计数。
- 实测一致：参考六根锁 level 1 / 1 assembly / 1 solution；3 件 level-2 小例同判 2；九根参考锁 level 2 双方同判。但**这只是数值巧合，不是等价证明**，原因见 §10.5。

### 10.1 它的源码读过了：思路同源

源码 clone 在 `.tools/bt_repo/`（gitignore，GPL-3.0 二进制与源码都不入库、不分发；上游 `github.com/burr-tools/burr-tools`）。下面每条都是原文行号，不是推测。

它自己点名了思路出处：

- 拆解：`src/lib/movementanalysator.h:46` "It is implemented using Bill Cutlers algorithm"；`movementanalysator.cpp:757-758` 进一步给出手册名《Computer Analysis of All 6 Piece Burrs》。
- 装配：`assembler_0.h:43` "more or less identical to Don Knuths idea"（并注明 "can not handle ranges or multi-pieces"）；`assembler_1.h:46` "written with ideas from Wei-Hwa Huang"，支持 range 和同形多件。

所以 README 里"DLX/exact cover + Cutler 思想"这句站得住。

### 10.2 但它的搜索空间比我们大一圈

核心是 `movementAnalysator_c::find()` 这个状态机（`movementanalysator.cpp:767`，主体 `:775-905`），它从一个状态生成的后继分五类：

| case | 行 | 注释原文 | v2 内核（`disasm.py`）有没有 |
|---|---|---|---|
| 0 | 775-776 | "check, if a single piece can be removed" | 有，v1.0 口径的全部 |
| 1 | 790-791 | "check, if a group of pieces can be removed" | 有，开关 `groups`（`Board.moves` 里"撞上进组"的循环） |
| 2 | 806-808 | "check, if pieces can be moved"（`nextstep` 递增） | 有（§4 的 k 格滑） |
| 99 | 849-860 | "this is a special state that takes the last found node and creates mergers"——把两个已找到的移动合并成一步，条件是两者同方向、同格数 | 有，开关 `merge`（`_merge_into`） |
| 3 | 881-882 | "rotation moves, only when rotation tables were given" | 有，开关 `rotate`（默认关，与它一致）；但只到 PATH_PURE，见 §10.6 |

"组"是怎么长出来的：`checkmovement(maxPieces, nextstep)`（`:333`）做一次闭包扩散——想把某件推 `nextstep` 格，凡是跟不上这个位移的零件就并进"一起来动"集合，集合超过 `maxPieces` 就判这个方向作废。case 0 传 `maxPieces=1`（只许单件），case 1/2 传 `next_pn/2`（最多带动一半零件，不然等于整体平移没意义）。位移矩阵在 `prepare()`（`:48`）里过一遍 Roy–Floyd–Warshall 传递闭包（`:78` 调 `closureFull()`，`:235`，带 AVX-512/AVX2/NEON kernel）。

### 10.3 状态表示和搜索的工程差异

- **状态归一化**：`disassemblernode.cpp:106`（hash）和 `:133`（`operator==`）比较的都是 `dat[4i+k] - dat[k]`，即**减掉 0 号件的坐标**只存相对位移，整副锁平移不产生新状态；0 号件的朝向 `dat[3]` 仍单独参与比较。我们 `solver.py:109` 的 `state` 存每件绝对偏移，不做这个归一化。
- **只留 3 层滚动 closed 集**：`disassembler_0.cpp:80` 的 `nodeHash closed[3]`，注释 `:49-77` 解释得很细——只保留 old/current/new 三个同距离前沿，更老的直接释放（引用计数自动回收）。这是它内存能撑住大搜索的原因，我们的 `dist`/`parent` 字典是全量留着的。
- **一步 = 一次位移，跟"滑几格"无关**：`maxstep` 默认无限（`movementanalysator.h:97`），所以 case 2 会把"推 1 格""推 2 格""推 3 格"都作为**同一步**的后继发出去。这和 §5 我们的 `for k in range(1, limit+1)` 全部落在 `depth+1` 是同一个口径。（`completeFind` 里那句 `maxstep = 1` 容易误读，但全仓库只有 GUI 的 `src/gui/movementbrowser.cpp:409` 调它，拆解主流程不走。）
- **具体实现只有一个**：`disassembler_a.h:49` 是抽象基类，`disassembler_0.h:37` 是唯一子类；`disassemblerpool.cpp:52`（单线程分支 `:71`）默认就 new `disassembler_0_c`。

### 10.4 目标函数不一样：它要"分裂"，我们要"第一件脱出"

- 终止判据 `disassemblernode.cpp:149` `is_separation()`：**只要有任何一件被移出**就算分离（组分离时能同时移出好几件），并不要求"单独一件能脱出"。
- 分离之后它**对两半各自递归**（`disassembler_0.cpp:31-36` 头注释；子问题在 `disassembler_a.cpp:104` `checkSubproblems`），产出的是拆解**树**；`burrTxt.cpp:659` 打印的 `level:` 是根节点的 `getMoves()`（`disassembly.h:303` = `states.size()-1`，只到第一次分裂），而 `:178` 打印的是 `movesText()`——点号分隔的每支步数，例如 `2.1.1`。
- **找到第一个分裂点就 commit，不换分法**：`disassembler_0.cpp:148-157`，注释 "the search of this level is over"，清掉三个前沿和 open list 后直接 `return checkSubproblems(...)`。而 `disassembler_a.cpp:198` 的注释写着 "one of the subproblems was unsolvable in this case the whole puzzle is unsolvable, so we can as well stop here"——子问题拆不动就整体返回 0，**不回溯去试同层其他分离点**。
- 但它有个反向逃生口：`disassembler_a.cpp:98` 是 `*ok = res || subProbGrouping(pn)`，递归失败时若剩余零件能并进同一个 group（语义见 `grouping.h:43-53`）也算通过。

结论：它给出的"可完全拆解"既可能因不回溯而**偏保守**，也可能因分组豁免而**偏宽松**，不是纯粹的存在性判定。

### 10.5 对我们 level 数字的影响

偏差有两条，但**方向是一致的，都往"我们报得更大"这边压**：

1. 它允许组移动 / 合并移动 / 旋转步，它的合法步集合包含我们的（`solver.py:158-162` 每步只改一个零件的偏移），所以同一副锁它能在更少的步数里找到出路。
2. 它的终止条件更松：`is_separation()` 只要**任何**零件（或一组零件）被移出就停；我们要求"单独第一件脱出"。一次"两件一起抽出来"对它是终点，对我们根本不是——那两件互相挡着，谁都不满足 `limit is None`。

于是：**我们 `solution.level` 是"只许单件平移"这个受限规则下的答案，是它口径的上界，可能偏大**；而且严格复评里的 `not_disassemblable` 也可能是这么来的——不是锁真拆不开，是我们的模型不允许那一步。

所以 §10 开头那三个 level 相同只能说明：**我们生成的这类 2×2×L 杆件锁，组移动和旋转这两条支路暂时没被用上**，不能当成"两套求解器等价"。反过来，如果哪天出现"它判可拆、我们判不可拆"，第一嫌疑就是这个口径差，而不是我们的求解器有 bug。

### 10.6 转动那一步的几何到底怎么判（case 3）

`Rules(rotate=True, turn_play=p)` 打开后多出来的后继，判据逐条对得上上游源码（行号来自 `.tools/bt_repo`，99d0b0e）：

- **只枚举 90° 整转**：`movementanalysator.cpp:1465` 只取 quarter turn，180° 与"转了但面内轴没换"的恒等都不在其中。我们 `pieces.QUARTER_TURNS` 每轴两个矩阵（±90°），180° 要走两步。
- **轴心得过格角或格心**：`movementanalysator.cpp:1481-1483` 把一奇一偶的棱中点轴直接 skip（那种轴把格点集映不到格点集上）。我们 `pieces.pivot_ok` 同一条件，注意两边的奇偶约定相反（我们格心为奇数）。
- **间隙怎么进判据**：`rotationgeometry.cpp:204` 的 `half(0.5 * (1.0 - model.play))`——动、静两个方格各内缩 play/2，所以相邻两格的分离间距恰好是 play。我们 `_clearance_at` 同式。
- **play=0 的处理是反的**：`rotationgeometry.cpp:218` 直接拒绝 play=0（"Without play the cubes touch at the start pose… undecided. Real pieces always have play"）；我们接受 play=0，把"证不出分离"按挡处理。于是 play=0 时我们只会比它更保守。
- **判整段路径不是判终点**：`:746` 的 `hitRange = √2(1−play)+shift+1e-6` 先剔除不可能的格对，`:330` `certifySegment` 再用 Lipschitz 区间认证——中点量到间距 cl 就证明 `(θ−cl/L, θ+cl/L)` 整段安全，两头继续二分，步长小于 `MIN_DISPLACEMENT=1e-7` 还证不出就按挡处理（它的 PATH_UNDECIDED）。我们 `pieces._arc_clears` 同法，`lip` 故意取大（`2ρ+σ+2·half`，比推出的界松），所以偏保守。
- **路线族只有一个**：`rotationgeometry.h:248-252` 列了 PATH_PURE / PATH_WIGGLE / PATH_SLIDE / PATH_PLANNED / PATH_RAMP，只有纯轴向平移被排除；上游给 `AAA_most_rotations` 用的正是带 planner 的 ROTATION_BALANCED，外加倒角 bevel。我们只有 PATH_PURE 且不建模倒角 → **放行的一定能转，拒了的不一定真不能转**，绝不声称与 `burrTxt -R` 等价。

实测出来的几条（`tests/test_pieces.py::TestQuarterTurnGeometry`、`tests/test_disasm.py::TestRotation` 钉着）：

- 单格扫掠格数：绕自家格心 play 0 / 0.03 / 0.2 → **9 / 5 / 1** 格；绕格角 → **12 / 4 / 2** 格。读法：play≈0.03 的打印件在满填的格阵里根本转不动，必须有空腔。
- 满填小盒子确实零转动：2×2×2 奇偶分块死锁例，play 0 / 0.03 / 0.2 / 0.5 下 root 状态合法转动都是 **0 步**；随机搜到的三副"单件口径彻底动不了"的 4 件例在 play=0.2 下是 1 / 2 / 0 步。
- 手搓场景（一根 3 格杆被 14 格笼子六向封死）root 合法转动数随 play 的阶梯：**0.05→0、0.08→2、0.18→4、0.21→8、0.29→10、0.34→12、0.41→14、0.43→17**。机关在 z=1 那层：挡 ±y 用的是 `(0,-1,0)` 和 `(0,1,2)`，而转动需要的是 `(0,±1,1)`、`(0,1,0)`、`(0,-1,2)`——平移要一整条直廊，转动只要一个拐角。
- 审计的代价：该场景 BFS 到 400 个状态会产出 **60646 步转动**，按相对位形去重仍有 56866 种（杆每挪一格都算一种），逐步连续采样复核 25 ms 一步 ≈ 8 分钟；测试因此把预算压到 120 状态（410 步、6.4 秒），机关在前几十个状态里就走完了。

`AAA_most_rotations`（BurrTools 自带样例，3 件 56 格）上的 play 阶梯：0.03 → `7.5`（12 步含 4 次转动，4.5s）、0.1 → `6.4`（4/10）、0.2 → `2.3`（2/5，1.0s）、0.3 → `2.3`（2/5）；关掉 rotate 则 strict / group / group+merge 三种口径都判拆不开，与 `burrTxt -d -q` 报的 `0 solutions` 一致。上游在同一副锁上用 `model={play 0.081, bevel 0.032}` + ROTATION_BALANCED 得到 `2.3` + 2 次转动——**数字相同、口径不同**（它多了 planner 路线族和倒角），别拿这条当等价证明。

**这套交叉校验救回过一次真 bug**：`pieces._arc_distance`（照抄 `quarterArcDistance`）把负转向的弧终点写成了 `-mv` 而非 `-mu`，于是负转向里靠近落点的候选格被"太远"提前剔除，扫掠集不再覆盖真实侵入格（实测反例：单格 axis=0 轴过 `y=2.5 z=1.5`、sense=−1、play=0.5 漏 `(0,1,3)`）——引擎会放行一步真会撞的转动。抓它的办法就是让两套完全不相干的算法对拍：`tests/ref_geometry.py` 用多边形裁剪 + 角度采样算真实侵入格，断言"采样得到的必须被声明的覆盖"。参考实现自己也曾错：`turn_is_clear` 起初不按沿轴坐标分层，把不同层的格对判成碰撞。

### 10.7 转动步怎么画进拼装动画

BurrTools 只算「能不能拆」，不出动画；动画是我们自己的产物，所以转动步的画法要自己定，但**必须与内核的语义同解**：

- **位形是 `(r, off)`，不是「一块网格 + 一个平移」**。`_assembly_steps` 沿拆解序列记账每件的朝向编号 `r` 与偏移 `off`，倒放时转动步写成 `r_from = 拆解后的朝向`、`r_to = 拆解前的朝向`、`sense` 取反。网格一律按「该朝向的格集合」重建（`disasm._orientations` → `printability.eroded_grid`），不是把装配态的网格硬转——`eroded_grid` 对同一形状的三个朝向给出同样的 60 三角 / 32 唯一顶点，所以两条路在端点等价，但重建这条路不需要证明这一点。
- **中途帧是绕固定轴的纯转**：`_turn_matrix(axis, e·sense·π/2)` 在 `e=1` 与 `pieces.QUARTER_TURNS[axis][sense]` 逐元素相等（`TestTurnMatrix`），轴线上任一点取 `pivot2·unit/2`，沿轴分量恒等。转动时**平移量不变**——`drel` 只是「换朝向后锚点约定变了」的记账，不是真的有一段平移，所以动画里件不会边转边飘。
- **转轴要加件当时的偏移**：`_turns_for` 的 `pivot2` 写在**未平移的 base 帧**上（源码注释原话「`pivot2`、`end_mask`、`swept_mask` 都写在 base 帧（未平移），运行时按 state 的偏移 shift」），所以动画里的真实转轴是 `pivot2·unit/2 + 转动那一刻的偏移`。漏加这一项，「先滑后转」的件在转动结束那一帧会整体偏掉；沿转轴方向滑还看不出来（转轴沿自身平移不改变旋转结果），实测必须用垂直方向：TURN_SCENE 的转轴是 x，先 +x 滑一格再转两种公式都闭合，先 +z（或 +y）滑一格再转，旧公式 32 个顶点全不闭合、新公式闭合（`TestTurnReversal.test_pivot_follows_prior_slide`）。
- **闭合是逐顶点验的，而且验三层**：格集合一层（`turn_cells` 正转再逆转复原，`test_cell_closure_back_and_forth`）、刚体网格一层（把起点网格转到 `e=1`，唯一顶点集合与「目标朝向网格 + 目标偏移」逐点相等，`test_vertex_closure`，60 三角 / 32 顶点）、渲染器组合一层（照 `export_gif` 的「归零网格 + `from+origin` 摆位 + 绕 pivot 纯转」原样复算，`test_renderer_frame_closure`）。不闭合就会在转动结束那一帧跳一下。
- **`eroded_grid` 只在非负坐标上有定义**（切点轴从 0 起算）：同一根 y 向 3 格杆锚在原点是 60 三角 / 32 顶点，锚到 `(0,-1,1)` 变成 36 三角 / 20 顶点——静默少画格子。现在直接抛 `ValueError`（`TestErodedGridDomain`）。渲染路径的对策是**需要时才归零**（`exporter._anchor_at_origin`）：已经非负的件原样返回 `origin = 0`，只有负坐标件才平移到最小角、再把 `origin = 最小角·unit` 加进摆放偏移，`pivot2` 与网格走同一个 `origin`。
- **为什么不能无条件归零**：`grid_to_tris` 迭代的是 `filled` 这个 set，格子索引一变三角形顺序就变，而旧版 `print_pose` 用浮点求和的 `(bed, −bridge, k)` 精确比 `max`——物理上完全等分的滚转只差 ~1e-12 的累加噪声，会随格子顺序翻档（实测 `generated_burr12_seed0/pe09007da` 2×2×2 立方件四个滚转 bed 全是 288.09、bridge 全是 97.0，归零后 `roll_deg` 90→270；抽 26 件 4 件翻档；实心 2×2×3 杆平移三次得 270/90/180）。#51 已从根上修掉：床面 / 桥接按 `_POSE_AREA_EPS = 1e-6` mm² 容差比较（实测相邻两档真实姿态最小面积差 0.09 mm²，`generated_burr12_seed0/p06d7e6d9` 的 576.18 vs 576.27），先筛床面在容差内最大、再筛桥接在容差内最小、并列取最小滚转 k（参考件 824 的 0°/90° 等分落到 0°，旧根报告挑到 90°；975 的 180°/270° 落到 180°），`TestPrintPoseTieBreaking` 钉住。所以现在「需要时才归零」的理由只剩入库 STL / 整锁 STL 逐字节稳定（非负件原样返回、三角顺序与坐标不动）——负坐标件与平移后的同形件姿态已经一致。
- **归零这条路是逐件验过的**：入库 11 把锁 102 件里 99 件最小角非零，「直接建网格」与「归零建网格 + 加回 origin」的唯一顶点集合 0 处不一致；整场景平移一格后 GIF 逐字节不变（`TestTurnGif.test_scene_translation_renders_identically`，同时钉住「负坐标能画」和「转轴跟着件走」）。
- **取景框仍按装配包围盒算**（沿用 v1.0 的 `bounds`），转动扫出盒外的那部分被裁在画面外。这是刻意的：改包围盒会动到所有入库 GIF 的像素，而「不破坏现有产物」是这次重构的硬条件（`TestTurnGif.test_shipped_gif_reproduces_byte_for_byte` 逐字节比对 `generated_burr6_multi_seed0/assembly.gif`）。
- **转动通道不静默通过**：`export_stl` 先 `count_turn_steps(puzzle)` 数一遍序列里的转动步（`provenance.plan_moves` 优先，否则 `solution.general.steps`），非零才在 `report.json` 顶层写 `assembly_turn_steps` / `assembly_warning`，CLI 在逐件表格后补一行告警。理由是口径不覆盖：`piece_report` 给的是尺寸 / 体积 / 桥接 / 床面，全部只描述**件自身的几何和它跟打印床的关系**，压根没有「这件能在笼子里转起来」这一项——转动可行性是内核按 `turn_play` 认证的**装配态扫掠**，侵蚀掉 0.15 mm 之后还剩多少转动余量没人验过，所以宁可出声，不默认它没事。没有转动步时两个键一个都不写，入库的 `report.json` 因此逐字节不变（`TestTurnPrintabilityWarning`）。
- **产物零改动是实测出来的，不是推出来的**：11 个示例 × 5 张预览图逐字节比对，49 张相同、6 张不同，6 张全在 `03_parts_overview.png` 的页脚一行（「阈值 0，无支撑可打印」vs 入库的「可直接切片打印」）；用 `git archive HEAD` 取出重构前的代码重渲，复现情况一模一样（5/11 相同），说明这 6 张是 `0d38ebb` 改了文案没重渲留下的陈旧图，与本次改动无关。#51 重导时 9 张 03 预览随姿态更新重渲，剩下 2 张（`generated_seed0`、`generated_burr11_seed0`）也顺手重渲补上页脚——这两张只差页脚一行（像素差包围盒 18 px 高），同目录其余 4 张预览逐字节不变；11/11 页脚已统一。


