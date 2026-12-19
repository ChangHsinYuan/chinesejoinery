# 使用指南

鲁班锁生成器命令行用法：**生成 → 求解 → 校验 → 导出**，外加跑测试。

## 0. 前提

- **不需要 `pip install`**：`gen` / `solve` / `verify` / `export` 的 STL、3mf 只用 Python 标准库；只有导出 GIF 需要 numpy + Pillow。
- **先在 `generator` 目录里敲命令**（PowerShell），这样 Python 才找得到 `lubanlock` 包：

```powershell
cd "C:\Users\13419\Desktop\3D打印尝试\generator"
```

- **两个 Python 分工**：

| 用哪个 python | 能干什么 |
|---|---|
| `D:\miniconda\python.exe`（base） | gen / solve / verify / export 的 STL、3mf，以及除 GIF 外的全部测试 |
| `D:\miniconda\envs\rc-py312\python.exe` | 多了 numpy + Pillow，`--gif` / `--all` 和完整测试用这个 |

直接写全路径就不用 `conda activate`；习惯 conda 的话 `conda activate rc-py312` 后敲 `python` 效果相同。

- 中文乱码：PowerShell 先敲 `$env:PYTHONIOENCODING="utf-8"` 再跑。
- 忘了参数就加 `-h`，例如 `python -m lubanlock gen -h`。

## 1. gen：生成一把锁（约 1 秒）

```powershell
D:\miniconda\python.exe -m lubanlock gen --seed 0 --out examples/generated_seed0/puzzle.json
```

会打印：6 件零件（格数 / 尺寸 / 体积 / 床面 / 桥接）、装配态自由度、`level` / `n_optimal` / 最优步、逃逸拆解统计、生成统计。

想生成一把新锁就换 `--seed` 和输出路径（别把示例覆盖掉）：

```powershell
D:\miniconda\python.exe -m lubanlock gen --seed 1 --out out/seed1.json
```

`out\` 不存在会自动创建。seed 0–9 实测全部成功（0.4–3.5 秒/个，10 把互不相同）。同 seed 结果完全确定（逐字节相同）。约束搜不到时打印原因并返回退出码 1。

九杆锁（10×10×10 盒、9 根 2×2×10 杆、3+4+2 错位骨架）加 `--family burr9`：

```powershell
D:\miniconda\python.exe -m lubanlock gen --family burr9 --seed 0 --out out/burr9_seed0.json --no-unique
```

`--no-unique` 约 0.5 秒；不加则每个候选要多做一轮唯一装配穷尽，seed 0 默认参数旧装配器约 90 秒、位掩码重写后 **15.4 秒**（命中的锁逐字段相同）。产物是 9 件 99.7×19.7×19.7 mm 的零件，`solve` / `verify` / `export` 用法与六杆完全一样。`--no-unique` 下 seed 0–9 全部成功（0.4–2.9 秒/个），10 个 seed 出 9 把不同的锁（seed 4/5 相同）。

十杆 / 十一杆（同样 10×10×10 盒，在九杆骨架上多插 1 / 2 根 x 向平行杆）：

```powershell
D:\miniconda\python.exe -m lubanlock gen --family burr10 --seed 0 --completion search --no-unique --out out/burr10_seed0.json
D:\miniconda\python.exe -m lubanlock gen --family burr11 --seed 0 --completion search --no-unique --out out/burr11_seed0.json
```

`--completion search` 换用「回溯 + 逐件连通剪枝」补全（旧默认 `random` 是均匀枚举/抽样）：杆数多了以后自由格变多，随机补全几乎全是 `disconnected`，search 约 1 秒就能出十杆 / 十一杆锁（seed 0、`--no-unique`：burr10 约 0.9 秒 10 件 312 格、burr11 约 0.9 秒 11 件 336 格）。不加 `--no-unique`（唯一装配）会慢一些：装配器位掩码重写后 seed 0 实测 burr9 `random` 15.4 秒 / `search` 4.7 秒，burr10 `random` 6.7 秒 / `search` 2.5 秒，burr11 `random` 17.5 秒 / `search` 175.7 秒（`search` + 唯一装配是 burr11 最慢的一条，旧实现在这里 8 分钟没跑完；赶时间就加 `--no-unique`）。

想让拆解计划里出现「多根杆同方向一起平移」加 `--multi`（默认一步最多 3 根，可用 `--max-group N` 调）：

```powershell
D:\miniconda\python.exe -m lubanlock gen --family burr6 --seed 0 --completion search --multi --out out/burr6_multi_seed0.json
```

`puzzle.json` 里这类步骤的 `plan_moves` 记作 `{"pieces": ["1008", "1935", "888"], "direction": "-y", "steps": "escape"}`（普通单件步还是 `{"piece": "..."}`）。

允许争议格谁都不归（非实心锁、出现空格）加 `--allow-empty`：

```powershell
D:\miniconda\python.exe -m lubanlock gen --family burr6 --seed 0 --allow-empty --no-unique --out out/burr6_empty_seed0.json
```

实测 burr6 seed 0（默认 `random` 补全）约 11 秒出了 6 件共 97 格（骨架 104 格，7 格空着）；burr9 加 `--completion search --allow-empty --no-unique` 约 97 秒出 9 件共 274 格（骨架 288 格，14 格空着）。

### 任意杆数（`--rods N`，两条现编骨架的路线）

内置家族只有 6 / 9 / 10 / 11 杆（骨架是手挑的）。其他杆数用 `--rods N` 让程序自己现编骨架，走的就是上面八杆示例那两条路线：

```powershell
D:\miniconda\python.exe -m lubanlock gen --rods 7 --seed 0 --out out/rod7.json
D:\miniconda\python.exe -m lubanlock gen --rods 8 --seed 3 --route structured --verbose --out out/rod8.json
D:\miniconda\python.exe -m lubanlock gen --rods 8 --seed 0 --route free --out out/rod8f.json
```

- `--route structured`（`auto` 里先试这条）：只在 **L×L×L 盒 + 绕 x 轴 90° 对称** 的错位骨架里找，`nx + 2k = N`（x 向 `nx` 根、y/z 向各 `k` 根）。候选骨架先用解析评分排序（并集小、跨轴交叉度小、干净杆多），再在争议格归属上做局部搜索。几何规整，命中率高原在 7–11 杆。
- `--route free`：随机长方体盒（最小边 ≥5）+ 随机摆放，不做对称约束。形状更野、更慢，专门补 structured 覆盖不到的杆数分配（8 杆命中少、11 杆反而有用）。
- `--route auto`（默认）：structured 用掉 60% 预算，没中再拿剩下的给 free。
- `--rods` 和 `--family` 互斥（同一个参数组）。N=6/9/10/11 直接转调内置家族，这时给 `--route` 会报「built-in family」；N<4 报「rods must be >= 4」。
- 通用路线固定 **keyed + level≥1**，并且要求**完整拆解计划**（一件件真能拆到底，不是只有一根能动）。所以内置家族专用的 `--level / --mode / --pre-moves / --allow-empty / --multi / --completion / --planner / --max-attempts / --max-depth / --max-states / --search-nodes` 对它无效，和 `--rods` 一起给会以退出码 2 停下并列出冲突项；搜索预算改用 `--time-limit`（默认 60 秒）。
- `--verbose` 逐层打印：每个 L 有多少个干净布局、当前布局的 `split / union / contested / terms`、每个候选复评的结果和耗时（`not_disassemblable` / `deadline` / `通过`）。搜不到时退出码 1，报错信息带 `layouts / skeletons / searched / rejected` 统计，方便判断该加预算还是换 seed。
- 桥接不再是内置家族那样的 0。生成完成时会提示 `提示：最大桥接 X.XX cm²，verify 请加 --max-bridge-cm2 X.XX`，`puzzle.json` 的 `provenance.print.max_bridge_cm2` 也记着这个值，照抄给 `verify` 即可（`--max-bridge-cm2` 手动传会覆盖默认阈值）。
- **唯一装配按杆数自动**：≤12 杆默认要求，**13 杆起默认不要求**（实测唯一装配穷尽一次：12 杆 8–48 秒 / 候选，13 杆整把 115–141 秒，14 杆 seed 0 在 300 秒内穷不尽）。`--unique` 强制要求，`--no-unique` 强制不要求，两者互斥；实际生效值写进 `provenance.generation.require_unique`，生成完成时额外打印一行「唯一装配：已要求 / 未要求」。内置家族不受影响（一直是「默认要求，`--no-unique` 关」）。
- **最小零件门槛**：局部搜索把争议格抢来抢去，一根杆能被削到只剩 1 格（实测 12 杆 seed 1、13 杆 seed 0 各有一件就是一个 9.7 mm 立方——六面确实都有别人挡着、锁得住，但手指捏不住）。复评现在先过这一关：单件格数 < `min_piece_cells`（默认 `_MIN_PIECE_CELLS = 4` = 一整个 2×2 断面）直接记 `tiny_piece` 拒收，`--min-piece-cells 0` 关闭。生效值写进 `provenance.generation.min_piece_cells`，完成时打印「最小零件：X 格（门槛 4 格）」。这道门槛排在求解器之前，只会多刷掉候选、不会让同一 seed 的命中变早，所以同一 seed 加了门槛可能换成另一把锁（命中率的实测代价见下表）。内置家族不适用（`--family` 或 `--rods 6/9/10/11` 配 `--min-piece-cells` 以退出码 2 停下）。
- `puzzle.json` 的 provenance 多这些字段：`route`、`dims`、`slots`、`split`、`union`、`contested`、`disassembly_moves`、`generation.require_unique`、`generation.min_piece_cells`。STL / 3mf / GIF 照旧：`export --all`。

实测（`D:\miniconda\python.exe`，base 环境，单线程；下表全部是**当前默认**：唯一装配按杆数自动 + `min_piece_cells=4`）：

| 杆数 | 命令要点 | 结果 | 用时 |
|---|---|---|---|
| 4 | `--rods 4 --seed 0` | 命中，5×5×5 / split 2+1+1，拆 4 步，最小件 10 格 | 2.1 s |
| 5 | `--rods 5 --seed 1` | 命中，6×6×6 / 1+2+2，拆 5 步，桥接 0，最小件 13 格 | 1.1 s |
| 7 | `--rods 7 --seed 0` | 命中，6×6×6 / 3+2+2，拆 8 步，最小件 12 格 | 2.0 s |
| 8 | `--rods 8 --seed 0` | 命中，5×5×5 / 2+3+3，8 件 9–14 格，拆 9 步 | 1.2 s |
| 4–8 | seed 0–3 全跑（16 把） | **16/16 命中**，最小件 5–15 格，门槛一个候选都没刷掉（8 杆 seed 3 那把最小 5 格是全场最小） | 0.2–6.3 s |
| 12 | `--rods 12 --seed 0`（默认要唯一装配，`--time-limit 120`） | **失败**，拒收 4 `tiny_piece` + 21 `not_disassemblable` + 2 `deadline`；seed 1 同样失败（5 tiny + 26 拆不完 + 1 不唯一）；seed 2 / 3 由 free 路线命中 | 120.1 s |
| 12 | `--rods 12 --seed 0 --no-unique --time-limit 240` | 命中，5×5×5 / 4+4+4，12 件 4–14 格，拆 12 步，桥接 2.91，最小件 4 格（与入库示例逐字段相同） | 14.7 s |
| 12 | `--rods 12 --seed 1 --no-unique` / `--seed 2 --no-unique` / `--seed 3 --no-unique` | **4/4 里剩下的三个都命中**；seed 1 原来那件 1 格的碎件被门槛刷掉，换成最小件 6 格的另一把 | 9.0 s / 11.2 s / 12.3 s |
| 12 | `--rods 12 --route free --seed 0 --no-unique` | 命中，6×7×7 / 4+4+4，12 件 10–23 格；这把最小件 10 格，门槛不影响，加门槛前后同一把 | 0.6 s |
| 13 | `--rods 13 --seed 0 --time-limit 120`（**新默认**：13 杆起自动关唯一装配） | 命中，6×6×6，13 件，拆 13 步，桥接 1.94，最小件 4 格——门槛前这一把含一件仅 1 格（拆 14 步带 1 个中间滑步、桥接 2.94、28.8 秒），现在换成另一把 | 41.3 s |
| 13 | `--rods 13 --seed 3`（新默认） | 命中，6×6×6，13 件 7–15 格，拆 14 步，桥接 1.97 | 16.9 s |
| 13 | 旧默认（13 杆也要求唯一装配，且没有格数门槛）在 60 秒内 | **失败**，候选几乎全被判 `not_disassemblable`：seed 0 前 4 个骨架复评 38 个候选，拆解深度直方图 `{1: 26, 2: 10, 3: 1, 4: 1}`（四分之三抽出第一根就死）——卡点是拆解而非唯一性，所以默认改成不要求唯一 | 60.1 s |
| 13 | `--rods 13 --seed 0/1/2/3 --time-limit 120` | **4/4 命中**，全部 6×6×6，13 件，拆 13–14 步，最小件 4 / 5 / 5 / 7 格 | 16.9–41.3 s |
| 13 | `--rods 13 --seed 0/1 --unique --time-limit 300`（手动加回唯一装配，门槛之前实测） | 都命中；seed 0 与当时默认跑出的零件集合与 id 完全相同（拒收统计也一致：39 复评 / 38 拆不完），只是慢 | 115.0 s / 140.9 s |
| 14 | `--rods 14 --seed 0/1/2/3 --time-limit 120` | **4/4 命中**，全部 6×6×6，14 件，拆 14–15 步，最小件 9 / 5 / 7 / 5 格（本来就没碎件，与门槛前完全相同的四把） | 7.4–29.5 s |
| 14 | `--rods 14 --seed 0/1 --unique --time-limit 300`（手动加回唯一装配，门槛之前实测） | seed 1 命中；seed 0 未命中（拒收 105 个：93 拆不完 + 9 不唯一 + 3 超时） | 73.2 s / 300 s |
| 15 | `--rods 15 --seed 0/1/2/3 --time-limit 120` | **3/4 命中**（seed 2 未命中，502 个计划刷掉 136 拆不完 + 27 碎件 + 7 超时），拆 15 步，最小件 4 / 4 / — / 8 格（门槛前 seed 0 与 seed 3 是 3 格） | 27.5–92.1 s |

一句话经验：**4–11 杆直接用默认预算；12 杆加 `--no-unique` 并把 `--time-limit` 放大；13 杆起这一条已经是默认**——`gen --rods 13` 空手就能命中（seed 3 16.9 秒），14 杆同样，15 杆建议 `--time-limit 120`。要唯一装配证明就显式 `--unique`（12 杆及以下仍是默认要求）。搜索侧本来就是命中即停（`_probe_terms` 首个通过严格复评就返回、structured 命中就不再跑 free），所以慢只慢在「完整拆解」这一关的复评上。**极碎零件现在由 `min_piece_cells=4` 兜住**：以前 12 杆 seed 1、13 杆 seed 0 会各出一件只有 1 格的（一个 9.7 mm 立方，六面都有人挡着所以锁得住，但手指捏不住），加了门槛后上表所有 seed 的最小件都在 4 格以上、命中率一档没掉，代价只是个别 seed 多种几个骨架（13 杆 seed 0 32.3 → 41.3 秒、15 杆 seed 3 47.9 → 92.1 秒）。想更讲究就 `--min-piece-cells 6`（8 杆 seed 0 抬到 12 格时 25 秒内 189 个计划刷掉 46 个碎件仍出不了锁，别抬太狠）。完整数据与原因见 [DESIGN.md](DESIGN.md) 第三节。

表里 12 杆 seed 0 与 13 杆 seed 2 这两把已经导出完整产物在 `examples\generated_burr12_seed0\`、`examples\generated_burr13_seed2\`（各含分件 STL + 整锁 `assembled.stl` + 3mf + `assembly.gif` + 5 张预览），复现命令：

> 命名坑：分件 STL 的 `stepN_<id>.stl` 里那个 N 是**按 id 升序的件序号**（`report.json` 的 `step` 字段同值），不是「拆解第 N 步」。拆解顺序看 `solution.escape_orders.example`，或直接看 `assembly.gif` 的字幕（GIF 放的是拼装，顺序正好是拆解的倒序）。

```powershell
D:\miniconda\python.exe -m lubanlock gen --rods 12 --seed 0 --no-unique --time-limit 240 --out examples\generated_burr12_seed0\puzzle.json
D:\miniconda\envs\rc-py312\python.exe -m lubanlock export examples\generated_burr12_seed0\puzzle.json --outdir examples\generated_burr12_seed0 --all
D:\miniconda\python.exe -m lubanlock verify examples\generated_burr12_seed0\puzzle.json --max-bridge-cm2 2.91

D:\miniconda\python.exe -m lubanlock gen --rods 13 --seed 2 --time-limit 180 --out examples\generated_burr13_seed2\puzzle.json
D:\miniconda\envs\rc-py312\python.exe -m lubanlock export examples\generated_burr13_seed2\puzzle.json --outdir examples\generated_burr13_seed2 --all
D:\miniconda\python.exe -m lubanlock verify examples\generated_burr13_seed2\puzzle.json --max-bridge-cm2 1.97
```

同一 seed 命中即逐字节可复现（预算只按搜索步数算，墙上时间仅用于候选之间止损），`provenance.generation.time_s` 除外。

常用选项：

| 选项 | 意思 |
|---|---|
| `--seed N` | 换随机种子 = 换一把锁（默认 0） |
| `--family burr6/burr9/burr10/burr11` | 零件族：六杆 6×6×6（不给 `--rods` 时的默认）；九/十/十一杆 10×10×10 |
| `--rods N` | 任意杆数（N≥4），现编骨架；与 `--family` 互斥，见上 |
| `--route structured/free/auto` | 现编骨架的路线（默认 `auto` = 先 structured 后 free） |
| `--time-limit 秒` | `--rods` 的搜索预算（默认 60） |
| `--verbose` | `--rods` 逐层打印布局数 / 候选复评结果与耗时 |
| `--max-bridge-cm2 X` | 桥接阈值；`--rods` 不传时自动取该锁实际最大桥接 |
| `--out 路径` | puzzle.json 写到哪里（默认 `<id>.json`；`--multi` / `--allow-empty` 时 `id` 带 `-multi` / `-empty` 后缀，如 `gen-burr6-seed0-multi`） |
| `--mode keyed/proper/any` | 有 key / 无 key / 都行（默认 keyed） |
| `--level N` | 要求最小 level（实心骨架目前只出 level 1，填 2 会生成失败返回 1） |
| `--no-printable` | 跳过可打印性过滤（桥接、床面） |
| `--no-unique` | 不要求装配唯一（`--rods` 时 13 杆起已是默认） |
| `--unique` | 强制要求装配唯一，覆盖 `--rods` 13 杆起的默认关闭（与 `--no-unique` 互斥） |
| `--min-piece-cells N` | 单件最少格数门槛，低于 N 的候选记 `tiny_piece` 拒收（默认 4 = 一整个 2×2 断面，`0` 关闭；仅 `--rods` 通用路线） |
| `--pre-moves N` | 拆解计划里的有界预步数（默认 0） |
| `--moves strict/group` | `--rods` 通用路线的拆解口径：`strict` = v1.0 单件口径（每步只动一件、要求第一件单独脱出，默认）；`group` = BurrTools 口径（一步可带多件、目标是分裂后两半各自递归）。只对 `--rods` 且杆数不在 6/9/10/11 时生效，与内置家族一起给会停下 |
| `--max-attempts N` | 最多试多少个拆解计划（默认 2000） |
| `--allow-empty` | 允许争议格谁都不归（非实心、有空格） |
| `--multi` / `--max-group N` | 允许同向多件同时平移；一步最多几根（默认 3） |
| `--completion random/search` | 补全方式：随机枚举（默认）/ 回溯+连通剪枝（杆多时用） |
| `--search-nodes N` | `search` 补全每个计划节点的搜索上限（默认 5000） |
| `--planner random/llm` | 拆解计划来源：随机采样（默认）/ 大模型给出（见下） |
| `--llm-base-url / --llm-api-key / --llm-model / --llm-timeout / --llm-temperature` | 大模型配置（也可用环境变量，见下） |
| `--unit 10 --clearance 0.15` | 体素边长 mm、单面向内侵蚀 mm |
| `--name 名字` | 给锁起名 |

### 让大模型给拆解计划（`--planner llm`，可选）

生成器支持让任意 **OpenAI 兼容** 的 `/chat/completions` 接口（官方 OpenAI、国产模型网关、本地 vLLM/Ollama 等都行，不写死厂商）给出拆解计划：模型只输出 `{"moves":[{"pieces":[i,...],"direction":"+x","steps":1 或 "escape"}, ...]}`，本地用和随机计划完全一样的弧一致性传播 + 连通剪枝校验；计划不合法或补全后被求解器拒绝时，把原因作为 feedback 回传给模型重试，最多 `--max-attempts` 次。模型只负责「拆法」，零件形状仍由生成器的补全 + 求解器 + 可打印性把关。

配置走环境变量（PowerShell）：

```powershell
$env:LUBANLOCK_LLM_BASE_URL="https://api.example.com/v1"   # 需包含到 /v1 这一层，会自动拼 /chat/completions
$env:LUBANLOCK_LLM_API_KEY="sk-..."                        # 也可以不写，兜底读 OPENAI_API_KEY
$env:LUBANLOCK_LLM_MODEL="your-model-name"
D:\miniconda\python.exe -m lubanlock gen --family burr9 --seed 0 --no-unique --planner llm --out out/burr9_llm_seed0.json
```

或者直接用命令行参数（优先级高于环境变量）：`--llm-base-url https://api.example.com/v1 --llm-api-key sk-... --llm-model your-model-name`。可选 `LUBANLOCK_LLM_TIMEOUT`（默认 60 秒）、`LUBANLOCK_LLM_TEMPERATURE`（默认 0.2）；没设 `LUBANLOCK_LLM_BASE_URL` / `LUBANLOCK_LLM_API_KEY` 时会兜底读 `OPENAI_BASE_URL` / `OPENAI_API_KEY`。缺 base_url 或 model 会直接报 `ValueError` 说明缺哪个变量。生成的 `puzzle.json` 的 provenance 里会记 `planner: "llm"`、`llm_model` 和生成统计（`llm_plan` 被拒次数 = 模型计划没通过校验的次数）。没有 API key 也能离线验证这条链路：`tests/test_extended.py` 用本地假 HTTP 服务器跑完整流程（见第 5 节）。

## 2. solve：求解看一眼性质

```powershell
D:\miniconda\python.exe -m lubanlock solve examples/generated_seed0/puzzle.json
```

不写任何文件，只打印：装配态每件零件能往哪走、走几格（`脱出` = 能滑出去）、`level`、`n_optimal`、最优步、逃逸拆解数量（序列数 / 零件顺序数）和一个示例序列。

### 换口径求解、允许转动（Python 内核，暂无 CLI 开关）

`lubanlock/disasm.py` 是照 BurrTools 拆解模型重建的内核：一步可以带多件（`groups`）、可以把两个互不依赖的同向同距移动并成一步（`merge`）、目标可以是「分裂后两半各自递归」（`goal='separate'`），也可以允许绕坐标轴平行直线转 90°（`rotate`）。CLI 只暴露前两档（`gen --rods --moves strict/group`），转动只在 Python 里可用：

```python
from lubanlock import assembled_cells, load_puzzle, read_xmpuzzle
from lubanlock.disasm import Rules, solve

cells = assembled_cells(load_puzzle('examples/generated_burr9_seed0/puzzle.json'))
solve(cells, Rules.strict())[1]                       # v1.0 单件口径：等价于 solve_level
solve(cells, Rules())[1]                              # BurrTools 口径
tree = solve(read_xmpuzzle('.tools/bt_repo/examples/AAA_most_rotations.xmpuzzle')[0],
             Rules(rotate=True, turn_play=0.2))[1]    # 再加换朝向
tree.moves_text(), tree.sum_moves()                   # ('2.3.0.0.0', 5)
print('\n'.join(m.label() for m in tree.all_steps()))
# 2 绕 x 顺90°（0→4，轴过 y=0.5 z=1.5）
# 2 抽出（-y）
# 0 +x 1
# 0 绕 x 顺90°（0→4，轴过 y=0.5 z=2.5）
# 0 抽出（-y）
```

- `turn_play` 是转动判据里方格的内缩量（1 = 格边长），实测打印件约 0.03。间隙越小越难转：上面这副锁 play=0.03 要 12 步（`7.5`）、0.1 要 10 步（`6.4`）、0.2 起才降到 5 步。
- 转动默认关，且我们只实现 BurrTools 五个路线族里的 PATH_PURE（纯绕轴转、中途不夹带平移），也不建模倒角。所以开了 `rotate` 只会**多拒**不会**造假**，但不能拿我们的结论去断言 `burrTxt -R` 的答案。逐条依据见 [PRINCIPLES.md](PRINCIPLES.md) §10.6。
- `puzzle.json` 的 `solution.general` 是这套口径的记录（`rules` / `moves_text` / `steps` / `tree`），由 `puzzle.py` 写入。现有 11 把入库锁是加这个字段之前导出的，还没有 `general`（`schema_version` 已随 v0.2 升到 0.2）；重新 `export --all` 之后才有。
- **GIF 会画转动**：`export_gif` 按位形渲染，拆解序列的来源依次是「单件脱出序 → `provenance.plan_moves` → `solution.general.steps`」，只有走到第三档才可能出现转动步。转动步在 JSON 里长这样（`puzzle.py:_move_dict` 写）：

  ```json
  {"pieces": ["rod"], "direction": "turn", "steps": 0,
   "turn": [{"piece": "rod", "r_from": 0, "r_to": 1, "axis": "x", "axis_index": 0,
             "sense": 1, "pivot2": [0, 1, 3], "drel": [0, -1, 1]}]}
  ```

  `pivot2` 是轴线上一点的二倍格坐标（偶=过格角、奇=过格心，见 [PRINCIPLES.md](PRINCIPLES.md) §10.6），写在**未平移的 base 帧**上——件在转动之前若已经滑开过一段，真实转轴是 `pivot2 + 该件当时的偏移`（`drel` 只是换朝向后锚点约定的记账，不是平移）。`sense` 是拆解方向，倒放拼装时取反。渲染时每件的中途画面是「起点网格绕这条线转 e·90°」，`e=1` 时与目标朝向的网格逐顶点相等（`tests/test_export_pose.py::TestTurnReversal`，其中 `test_pivot_follows_prior_slide` 专门用「先沿垂直于转轴的方向滑一格再转」钉住那条偏移加法）。镜头取景仍按装配包围盒算，所以转动扫出去的那部分会被裁在画面外——要全看见就加大 `--unit` 之外的画布或改 `width/height`。
- **转动通道不会静默通过**：`export --stl` 先数一遍拆解序列里的转动步（`count_turn_steps`，优先读 `provenance.plan_moves`，没有才读 `solution.general.steps`），有则在 `report.json` 顶层写 `assembly_turn_steps` + `assembly_warning`，并在逐件表格后补一行「告警：…」；`--gif` 那行的括号里也会带上「转动步 N 个」。没有转动步时两个键一个都不写，所以入库 11 份 `report.json` 逐字节不变（`tests/test_export_pose.py::TestTurnPrintabilityWarning`）。为什么要单独说：逐件的尺寸 / 桥接 / 床面指标只描述件自身的几何和它跟打印床的关系，**不含「这件能在笼子里转起来」**——那一条是 `disasm` 用 `turn_play` 扫掠认证过的装配事实，侵蚀到多少间隙才转得动得自己把关。

## 3. verify：校验并重算对账

```powershell
D:\miniconda\python.exe -m lubanlock verify examples/generated_seed0/puzzle.json
```

逐项打印 `[PASS]` / `[FAIL]`，最后一行 `结果：全部通过（7 项）`。检查项：schema / 几何、零件连通、自由度对账、level / 最优步对账、逃逸拆解对账、可打印性网格、可打印性过滤。

加 `--oracle` 额外和 BurrTools 对拍（从 `generator\.tools\burrtools\burrTxt.exe` 找，找不到则 `[SKIP]`），多一项共 8 项；通过条件是 `level` 一致且 `assemblies ≥ 1`（计数口径差异见 [DESIGN.md](DESIGN.md)）。

## 4. export：导出 STL / 3mf / GIF

STL + 3mf（base 的 python 即可）：

```powershell
D:\miniconda\python.exe -m lubanlock export examples/generated_seed0/puzzle.json --outdir examples/generated_seed0 --stl --3mf
```

- STL：`step1_1.stl` … `step6_1024-3.stl` 共 6 个 + `report.json`（每件尺寸 / 体积 / 桥接 / 床面）
- 3mf：`gen-burr6-seed0.3mf`，默认会把仓库根目录 `slicer_ref\V2_yellow\Metadata\project_settings.config` 的切片参数打包进去（输出里显示「切片模板：已复用」）；加 `--template none` 只写几何
- 不带格式开关时默认就是 STL + 3mf；`--outdir` 里同名文件会被覆盖

GIF（换 rc-py312 的 python）：

```powershell
D:\miniconda\envs\rc-py312\python.exe -m lubanlock export examples/generated_seed0/puzzle.json --outdir examples/generated_seed0 --gif
```

`--all` = STL + 3mf + GIF 一起出（同样要用 rc-py312 的 python）。用 base 的 python 加 `--gif` 会提示缺依赖并返回 1（已写出的 STL / 3mf 不受影响）。

导出选项：`--outdir`（默认 `export`）、`--prefix`（STL 文件名前缀，默认 `step`）、`--cols`（3mf 摆盘列数，默认 3）、`--template`、`--gif-title`、`--unit`、`--clearance`。

## 5. 跑测试

```powershell
D:\miniconda\python.exe -m unittest discover -s tests -v
```

`Ran 202 tests in 83.8 s OK (skipped=5)`——跳过的 5 个都是 GIF 渲染用例（`TestTurnGif` 3 个、`TestRotatedStorageExport.test_gif_byte_identical` 1 个、`test_gif_small` 1 个，base 没 numpy / Pillow）。连 GIF 用例一起测：

```powershell
D:\miniconda\envs\rc-py312\python.exe -m unittest discover -s tests -v
```

也是 202 个（135.1 秒），`OK (skipped=1)`，这次跳过的是反向用例 `test_gif_requires_deps`。其中 `tests/test_extended.py` 的 16 个测试覆盖：多件平移规则、`--allow-empty`、`completion='search'`、burr9/burr10/burr11 生成、以及用本地假 HTTP 服务器离线跑通的 LLM 规划链路（请求、feedback 重试、CLI、HTTP 报错）；`tests/test_nrod.py` 的 29 个覆盖通用 N 杆：内置杆数分发等价、两条路线的骨架几何（杆数/连通/并集）、`--rods` 实际产锁并通过 `validate_puzzle`、CLI 参数互斥与不支持的旗标；`tests/test_puzzle_schema.py` 的 12 个覆盖 schema v0.2（含 6 个 rotation 用例）；`tests/test_export_pose.py` 的 26 个覆盖导出侧位形渲染、转动插值、转动告警、rotation 换存法的逐字节透明性，以及打印姿态的滚转并列（`TestPrintPoseTieBreaking`：面积容差 1e-6 mm²、并列取最小 k）。

## 6. 预览图脚本

示例目录里的 5 张预览 PNG 由 `scripts\render_preview.py` 从 `puzzle.json`（+ `assembly.gif`）渲染，需要 rc-py312 的 numpy + Pillow：

```powershell
D:\miniconda\envs\rc-py312\python.exe scripts\render_preview.py examples\generated_burr9_seed0
D:\miniconda\envs\rc-py312\python.exe scripts\render_preview.py examples\generated_seed0
```

输出到 `<示例目录>\preview\`：`01_assembled_colored.png`（装配态彩色）、`02_assembled_view2.png`（另一视角）、`03_parts_overview.png`（零件一览）、`04_assembly_steps.png`（拼装步骤：由逃逸拆解倒序，或拆解计划倒序，多件组步同格同时滑入）、`05_gif_frames.png`（GIF 抽帧，没有 `assembly.gif` 时跳过）。不写参数默认 `examples/generated_seed0`。

## 7. 示例产物一览

`examples/generated_seed0/`（seed 0 生成并导出的完整一套）：

| 文件 | 内容 |
|---|---|
| `puzzle.json` | 谜题本体（schema v0.2，含 provenance、拆解计划、可打印性报告；`assembled[i].rotation` 支持 `"identity"` / 3×3 真旋转矩阵 / 0..23 朝向 id） |
| `report.json` + `step1_1.stl` … `step6_1024-3.stl` | 6 个打印件 STL 与打印报告 |
| `gen-burr6-seed0.3mf` | Bambu Studio 工程（`--template none` 的纯几何版） |
| `assembly.gif` | 61 帧拼装动画 |
| `preview/01…05_*.png` | 5 张预览图 |

`examples/generated_burr9_seed0/`（九杆 seed 0，默认参数 = 唯一装配 + 可打印）：

| 文件 | 内容 |
|---|---|
| `puzzle.json` | 九杆谜题本体（`gen-burr9-seed0`，9 件 288 格，level 1，逃逸拆解 51840 序列 / 324 零件顺序） |
| `report.json` + `step1_p00be204f.stl` … `step9_pf1d60887.stl` | 9 个打印件 STL 与打印报告 |
| `gen-burr9-seed0.3mf` | Bambu Studio 工程（`--template none` 的纯几何版） |
| `assembly.gif` | 91 帧拼装动画 |
| `preview/01…05_*.png` | 5 张预览图 |

`examples/generated_burr10_seed0/`（十杆 seed 0，`--family burr10 --completion search --no-unique`，keyed、非唯一装配）：

| 文件 | 内容 |
|---|---|
| `puzzle.json` | 十杆谜题本体（`gen-burr10-seed0`，10 件 312 格，level 1，最优步 `p54b65df0 ±z`，逃逸拆解 1363680 序列 / 1890 零件顺序） |
| `report.json` + `step1_p0e638baa.stl` … `step10_pff4d8fa5.stl` | 10 个打印件 STL 与打印报告（99.7×19.7×19.7 mm，桥接 0） |
| `gen-burr10-seed0.3mf` | Bambu Studio 工程（带切片模板） |
| `assembly.gif` | 101 帧拼装动画 |
| `preview/01…05_*.png` | 5 张预览图 |

`examples/six_piece_lock.json` 是参考六根锁（chinesejoinery 编号 `{1, 256, 824, 928, 975, 1024}`）的 puzzle.json，作为基准。

`examples/generated_burr11_seed0/`（十一杆 seed 0，默认 `--family burr11 --seed 0` = `random` 补全 + 唯一装配，生成 65.3 秒）：

| 文件 | 内容 |
|---|---|
| `puzzle.json` | 十一杆谜题本体（`gen-burr11-seed0`，11 件 336 格，level 1，最优步 `p54b65df0 ±y`，逃逸拆解 322560 序列 / 120 零件顺序，唯一装配） |
| `report.json` + `step1_p0d3959ca.stl` … `step11_pb7183aaf-3.stl` | 11 个打印件 STL 与打印报告（99.7×19.7×19.7 mm，桥接 0） |
| `gen-burr11-seed0.3mf` | Bambu Studio 工程（带切片模板） |
| `assembly.gif` | 111 帧拼装动画 |
| `preview/01…05_*.png` | 5 张预览图 |

`examples/generated_burr6_multi_seed0/`（六杆多件同移 seed 0，`--family burr6 --seed 0 --completion search --multi`；`id = gen-burr6-seed0-multi`）：

| 文件 | 内容 |
|---|---|
| `puzzle.json` | 多件同移谜题本体（6 件 104 格，level 1，拆解计划 3 步：`1 +x` → `1008、1935、888` 三件一起 `-y` → `960 +z`；单件逃逸序列 0） |
| `report.json` + `step1_1.stl` … `step6_1935.stl` | 6 个打印件 STL 与打印报告（59.7×19.7×19.7 mm，桥接 0） |
| `gen-burr6-seed0-multi.3mf` | Bambu Studio 工程（带切片模板） |
| `assembly.gif` | 31 帧拼装动画（由 `plan_moves` 倒序，第 2 步三件同时滑入） |
| `preview/01…05_*.png` | 5 张预览图（`04` 为「起始 + 3 步」4 格） |

`examples/generated_burr6_empty_seed0/`（六杆空争议格 seed 0，`--family burr6 --seed 0 --allow-empty`；`id = gen-burr6-seed0-empty`，生成 11.3 秒）：

| 文件 | 内容 |
|---|---|
| `puzzle.json` | 空争议格谜题本体（6 件 97 格 = 骨架 104 格 − 7 个空格，level 1，最优步 `292 ±y`，逃逸拆解 2400 序列 / 30 零件顺序，唯一装配） |
| `report.json` + `step1_292.stl` … `step6_1024-3.stl` | 6 个打印件 STL 与打印报告（59.7×19.7×19.7 mm，桥接 0） |
| `gen-burr6-seed0-empty.3mf` | Bambu Studio 工程（带切片模板） |
| `assembly.gif` | 60 帧拼装动画 |
| `preview/01…05_*.png` | 5 张预览图 |

## 8. 常见问题

- **`No module named lubanlock`**：没在 `generator` 目录里敲命令（cd 没成功）。
- **中文乱码**：先 `$env:PYTHONIOENCODING="utf-8"`。
- **`export --gif` 报缺依赖**：用了 base 的 python，换 rc-py312。
- **`verify --oracle` 显示 `[SKIP]`**：没找到 burrTxt——放到 `generator\.tools\burrtools\burrTxt.exe` 或设环境变量 `BURRTOOLS_EXE`。
- **`--planner llm` 报 `LLM planner needs base_url and model`**：环境变量 `LUBANLOCK_LLM_BASE_URL` / `LUBANLOCK_LLM_MODEL`（或 `--llm-base-url` / `--llm-model`）没设。
- **`--planner llm` 报 `LLM API HTTP 401/404/500`**：key 不对、路径不对（base_url 要包含到 `/v1` 这类前缀，程序会自己拼 `/chat/completions`）或服务端错误；`LLM API connection failed` 是网络/地址不通。
- **`--family burr10/burr11` 搜不到 / 很慢**：加 `--completion search`（并把唯一装配检查 `--no-unique` 关掉先验证，唯一装配检查每个候选要几秒）。

更多：能力边界与生成算法见 [DESIGN.md](DESIGN.md)；工作文档见 [README.md](README.md)。
