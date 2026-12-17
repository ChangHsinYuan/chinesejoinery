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

`--no-unique` 约 0.5 秒；不加则每个候选要多花约 3 秒做唯一装配检查，seed 0 默认参数约 90 秒。产物是 9 件 99.7×19.7×19.7 mm 的零件，`solve` / `verify` / `export` 用法与六杆完全一样。`--no-unique` 下 seed 0–9 全部成功（0.4–2.9 秒/个），10 个 seed 出 9 把不同的锁（seed 4/5 相同）。

常用选项：

| 选项 | 意思 |
|---|---|
| `--seed N` | 换随机种子 = 换一把锁（默认 0） |
| `--family burr6/burr9` | 零件族：六杆 6×6×6（默认）或九杆 10×10×10 |
| `--out 路径` | puzzle.json 写到哪里（默认 `<id>.json`） |
| `--mode keyed/proper/any` | 有 key / 无 key / 都行（默认 keyed） |
| `--level N` | 要求最小 level（六杆实心骨架只有 level 1，填 2 会生成失败返回 1） |
| `--no-printable` | 跳过可打印性过滤（桥接、床面） |
| `--no-unique` | 不要求装配唯一 |
| `--pre-moves N` | 拆解计划里的有界预步数（默认 0） |
| `--max-attempts N` | 最多试多少个拆解计划（默认 2000） |
| `--unit 10 --clearance 0.15` | 体素边长 mm、单面向内侵蚀 mm |
| `--name 名字` | 给锁起名 |

## 2. solve：求解看一眼性质

```powershell
D:\miniconda\python.exe -m lubanlock solve examples/generated_seed0/puzzle.json
```

不写任何文件，只打印：装配态每件零件能往哪走、走几格（`脱出` = 能滑出去）、`level`、`n_optimal`、最优步、逃逸拆解数量（序列数 / 零件顺序数）和一个示例序列。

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

约 40 秒，最后一行 `Ran 75 tests ... OK (skipped=1)`——跳过的是 `test_gif_small`（base 没 numpy）。连 GIF 用例一起测：

```powershell
D:\miniconda\envs\rc-py312\python.exe -m unittest discover -s tests -v
```

也是 75 个，这次跳过的是反向用例 `test_gif_requires_deps`。

## 6. 预览图脚本

示例目录里的 5 张预览 PNG 由 `scripts\render_preview.py` 从 `puzzle.json`（+ `assembly.gif`）渲染，需要 rc-py312 的 numpy + Pillow：

```powershell
D:\miniconda\envs\rc-py312\python.exe scripts\render_preview.py examples\generated_burr9_seed0
D:\miniconda\envs\rc-py312\python.exe scripts\render_preview.py examples\generated_seed0
```

输出到 `<示例目录>\preview\`：`01_assembled_colored.png`（装配态彩色）、`02_assembled_view2.png`（另一视角）、`03_parts_overview.png`（零件一览）、`04_assembly_steps.png`（拼装步骤）、`05_gif_frames.png`（GIF 抽帧，没有 `assembly.gif` 时跳过）。不写参数默认 `examples/generated_seed0`。

## 7. 示例产物一览

`examples/generated_seed0/`（seed 0 生成并导出的完整一套）：

| 文件 | 内容 |
|---|---|
| `puzzle.json` | 谜题本体（schema v0.1，含 provenance、拆解计划、可打印性报告） |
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

`examples/six_piece_lock.json` 是参考六根锁（chinesejoinery 编号 `{1, 256, 824, 928, 975, 1024}`）的 puzzle.json，作为基准。

## 8. 常见问题

- **`No module named lubanlock`**：没在 `generator` 目录里敲命令（cd 没成功）。
- **中文乱码**：先 `$env:PYTHONIOENCODING="utf-8"`。
- **`export --gif` 报缺依赖**：用了 base 的 python，换 rc-py312。
- **`verify --oracle` 显示 `[SKIP]`**：没找到 burrTxt——放到 `generator\.tools\burrtools\burrTxt.exe` 或设环境变量 `BURRTOOLS_EXE`。

更多：能力边界与生成算法见 [DESIGN.md](DESIGN.md)；工作文档见 [README.md](README.md)。
