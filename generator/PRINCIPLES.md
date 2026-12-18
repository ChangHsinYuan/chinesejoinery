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

`examples/generated_seed0/puzzle.json` 顶层八个键：

```
schema_version, id, name, provenance, box, pieces, assembled, solution, labels
```

`pieces` 和 `assembled` 是刻意分开的：

```json
pieces[0]    = {"id": "1", "cells": [[0,0,0],[0,0,1],[0,1,0], ... 共 24 个]}
assembled[0] = {"piece": "1", "rotation": "identity", "translation": [3, 0, 2]}
```

- `pieces[i]['cells']`：**零件自己的局部坐标**，从 (0,0,0) 起数它占了哪几格。这就是打印出来的那根东西。
- `assembled[i]`：这根怎么摆回盒子里——先转（本族全是 `identity`，即不转）再平移。

`assembled_cells(puzzle)`（`puzzle.py:104`）把两者合起来：**全局格 = 局部格 + translation**。六杆实测：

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

| case | 行 | 注释原文 | 我们有没有 |
|---|---|---|---|
| 0 | 775-776 | "check, if a single piece can be removed" | 有，这就是我们的全部 |
| 1 | 790-791 | "check, if a group of pieces can be removed" | **没有** |
| 2 | 806-808 | "check, if pieces can be moved"（`nextstep` 递增） | 有（§4 的 k 格滑） |
| 99 | 849-860 | "this is a special state that takes the last found node and creates mergers"——把两个已找到的移动合并成一步，条件是两者同方向、同格数 | **没有** |
| 3 | 881-882 | "rotation moves, only when rotation tables were given" | **没有**（我们只有 6 个轴向平移） |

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
