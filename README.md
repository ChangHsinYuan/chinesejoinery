<p align="center">
  <img src="assets/hero_banner.jpg" alt="六根鲁班锁 · 封面概念图" width="100%">
</p>

<h1 align="center">六根鲁班锁 · Six-Piece Burr（Chinese Cross）</h1>

<p align="center">
一份送给朋友的 3D 打印礼物：<b>6 根互锁方条</b>，从体素提取、互锁验证、参数化建模、一次切片成功，到实物上手把玩。<br>
6 件 · 20 × 20 × 60 mm · PETG 黄 · 免支撑 · 52 g / 约 1 小时 45 分<br>
<font color="#FF0000"><b>输入一个杆数，它自己设计一把锁</b></font> —— <a href="generator/README.md">参数化鲁班锁生成器</a>：<code>gen --rods N</code>（N≥4，盒子、杆位、缺口全部现场搜，每根至少 4 格；4–11 杆默认 60 秒内出锁，13 / 14 / 15 杆同样出锁——13 杆起默认不再要求唯一装配）
</p>

<p align="center">
<b>特别致谢</b> <a href="https://chinesejoinery.com/zh/luban-lock/">Chinese Joinery 榫卯图志 · 鲁班锁</a>（https://chinesejoinery.com/zh/luban-lock/）<br>
本作的几何模型、六步装配顺序与编号体系（J. von Känel）均源自该站的免费六根鲁班锁资料，没有它就做不出这把锁。
</p>

---

## 实物实拍

<p align="center">
  <img src="assets/photo_assembled.jpg" width="380" alt="实物实拍 · 拼装完成">
</p>

<p align="center">
  <img src="assets/photo_pieces.jpg" width="860" alt="实物实拍 · 六根零件">
</p>

> 上：拼装完成的六根鲁班锁（`assets/gathered.jpg` 裁切）；下：散开的 6 个打印件（`assets/exploded.jpg` 裁切）。
> 照片里的黄色 PETG 实物，就是本仓库的 STL 按本仓库的切片参数打出来的。

## 拼装动画

<p align="center">
  <img src="preview/assembly.gif" width="620" alt="拼装动画">
</p>

按站点给定顺序 **256 → 928 → 824 → 975 → 1024 → 钥匙 1 号** 依次落位；拆解倒序，先抽钥匙。
动画由 `render_assembly_gif.py` 用真实几何逐帧渲染（每根零件的进给方向都经过无碰撞验证）。

## 成品一览

| 项目 | 数值 |
|---|---|
| 结构 | 六根鲁班锁 / Six-piece burr / Chinese Cross，共 6 件 |
| 编号组合 | J. von Känel 编号体系：256、928、824、975、1024、1（钥匙） |
| 单根毛料 | 20 × 20 × 60 mm（2 × 2 × 6 格，单格 10 mm），槽深 1 格 |
| 打印件尺寸 | 19.7 × 19.7 × 59.7 mm（每个面内缩 0.15 mm，配合间隙 0.3 mm） |
| 拼装后 | 约 60 × 60 × 60 mm 的六向十字互锁体 |
| 耗材 | Generic PETG @BBL H2D 黄色 #FFE000，**52.15 g / 17.07 m** |
| 切片 | Bambu Lab H2D · 0.4 mm 喷嘴 · 0.16 mm 层高 · 123 层 · 无支撑 · 2 × 3 排盘一次打完 |
| 时间 | 模型 1h 40m 2s，总预估 1h 45m 29s |
| 互锁性 | 全装好后**只有钥匙能沿长度方向（±X）抽动**，其余 5 根纹丝不动 |

### 生成器作品（10 把，点击看拼装 GIF）

<sub>下面 10 把锁全部由仓库内 <code>generator/</code> 从零生成（不搬运任何外部模型），每张动图就是拼装动画，点击可打开原 GIF；对应目录里还有 <code>puzzle.json</code>、分件 STL、3mf 与打印报告。算法、实测数据与复现命令见 <a href="generator/README.md">generator/README.md</a>。</sub>

<table>
  <tr>
    <td align="center">
      <a href="generator/examples/generated_seed0/assembly.gif"><img src="generator/examples/generated_seed0/assembly.gif" width="230" alt="六杆 seed 0 拼装动画"></a><br>
      <b>六杆 · seed 0</b><br><sub>6 件 · 6×6×6 盒 · 61 帧</sub>
    </td>
    <td align="center">
      <a href="generator/examples/generated_burr9_seed0/assembly.gif"><img src="generator/examples/generated_burr9_seed0/assembly.gif" width="230" alt="九杆 3+4+2 拼装动画"></a><br>
      <b>九杆 · 3+4+2</b><br><sub>9 件 · 10×10×10 盒 · 91 帧</sub>
    </td>
    <td align="center">
      <a href="generator/examples/generated_burr10_seed0/assembly.gif"><img src="generator/examples/generated_burr10_seed0/assembly.gif" width="230" alt="十杆 3+4+3 拼装动画"></a><br>
      <b>十杆 · 3+4+3</b><br><sub>10 件 · 10×10×10 盒 · 101 帧</sub>
    </td>
  </tr>
  <tr>
    <td align="center">
      <a href="generator/examples/generated_burr11_seed0/assembly.gif"><img src="generator/examples/generated_burr11_seed0/assembly.gif" width="230" alt="十一杆 4+4+3 拼装动画"></a><br>
      <b>十一杆 · 4+4+3</b><br><sub>11 件 · 10×10×10 盒 · 111 帧</sub>
    </td>
    <td align="center">
      <a href="generator/examples/generated_burr8_route1_seed0/assembly.gif"><img src="generator/examples/generated_burr8_route1_seed0/assembly.gif" width="230" alt="八杆 · 路线 1 拼装动画"></a><br>
      <b>八杆 · 路线 1（2+3+3 定向搜索）</b><br><sub>8 件 · 6×6×6 盒 · 11 步拆解 · 111 帧</sub>
    </td>
    <td align="center">
      <a href="generator/examples/generated_burr8_route2_seed0/assembly.gif"><img src="generator/examples/generated_burr8_route2_seed0/assembly.gif" width="230" alt="八杆 · 路线 2 拼装动画"></a><br>
      <b>八杆 · 路线 2（自由探索）</b><br><sub>8 件 · 7×7×7 盒 · 8 步直抽 · 79 帧</sub>
    </td>
  </tr>
  <tr>
    <td align="center">
      <a href="generator/examples/generated_burr6_multi_seed0/assembly.gif"><img src="generator/examples/generated_burr6_multi_seed0/assembly.gif" width="230" alt="六杆 · 多件同移拼装动画"></a><br>
      <b>六杆 · 多件同移</b><br><sub>6 件 · 3 步拆解（3 件同移）· 31 帧</sub>
    </td>
    <td align="center">
      <a href="generator/examples/generated_burr6_empty_seed0/assembly.gif"><img src="generator/examples/generated_burr6_empty_seed0/assembly.gif" width="230" alt="六杆 · 空争议格拼装动画"></a><br>
      <b>六杆 · 空争议格</b><br><sub>6 件 · 97/104 格（7 格空）· 60 帧</sub>
    </td>
    <td align="center">
      <a href="generator/examples/generated_burr12_seed0/assembly.gif"><img src="generator/examples/generated_burr12_seed0/assembly.gif" width="230" alt="十二杆拼装动画"></a><br>
      <b>十二杆 · <code>gen --rods 12 --no-unique</code></b><br><sub>12 件 · 5×5×5 盒 · 12 步直抽 · 118 帧</sub>
    </td>
  </tr>
  <tr>
    <td align="center">
      <a href="generator/examples/generated_burr13_seed2/assembly.gif"><img src="generator/examples/generated_burr13_seed2/assembly.gif" width="230" alt="十三杆拼装动画"></a><br>
      <b>十三杆 · <code>gen --rods 13</code></b><br><sub>13 件 · 6×6×6 盒 · 13 步直抽 · 126 帧</sub>
    </td>
    <td align="center" colspan="2" valign="middle">
      <a href="generator/README.md"><b>更多 → generator/README.md</b></a><br>
      <sub>生成算法、实测数据、复现命令<br>与每把锁的 01–05 预览图<br>14 / 15 杆同样命中（见「任意杆数」实测表）</sub>
    </td>
  </tr>
</table>

## 零件一览

![零件一览](preview/parts_overview.png)

| 步骤 | 编号 | 体素格数 | STL 文件 | 体积 | 贴床面积 | 朝下悬空（桥接） |
|---|---|---|---|---|---|---|
| 1 | 256 | 16 | `stl/luban_lock_step1_256.stl` | 15.23 cm³ | 11.76 cm² | 0 |
| 2 | 928 | 16 | `stl/luban_lock_step2_928.stl` | 15.17 cm³ | 9.73 cm² | 0 |
| 3 | 824 | 17 | `stl/luban_lock_step3_824.stl` | 16.20 cm³ | 9.73 cm² | 0 |
| 4 | 975 | 17 | `stl/luban_lock_step4_975.stl` | 16.20 cm³ | 9.73 cm² | 0 |
| 5 | 1024 | 14 | `stl/luban_lock_step5_1024.stl` | 13.26 cm³ | 9.73 cm² | 0 |
| 6 | key（1 号） | 24 | `stl/luban_lock_step6_key1.stl` | 23.17 cm³ | 11.76 cm² | 0 |

每件都做了**打印姿态优化**：长轴沿 X 平放，在 4 种滚转姿态中选「贴床面积最大、朝下悬空（桥接）最小」的一种——结果 6 件桥接全为 0，**完全免支撑**（右列色块为渲染用区分色，实物全为黄色）。

## 拼装步骤

![拼装步骤](preview/assembly_steps.png)

| 步骤 | 动作 | 进给方向（程序验证无碰撞） |
|---|---|---|
| 1 | 立放 256 号 | 任意（首件） |
| 2 | 沿长度推入 928 号 | ±X 或 −Y |
| 3 | 向下落入 824 号 | −Z |
| 4 | 从侧面推入 975 号 | −Y |
| 5 | 向下落入 1024 号 | −Z |
| 6 | 推入钥匙 1 号 → 锁住 | ±X |

## 切片结果

<p align="center">
  <img src="preview/sliced_plate.png" width="420" alt="盘面预览"> &nbsp;
  <img src="preview/sliced_top.png" width="420" alt="顶视预览">
</p>

切片参数全部取自一次成功打印的工程（`Bambu Lab H2D` 默认配置），未做手工改动：

| 分组 | 参数 |
|---|---|
| 打印机 | Bambu Lab H2D，0.4 mm 喷嘴，Textured PEI Plate，可打印区 350 × 320 mm |
| 工艺预设 | `0.16mm Standard @BBL H2D`：层高 0.16（首层 0.2）、线宽 0.42（首层 0.5） |
| 壳与填充 | 3 层墙、顶 6 层、底 4 层、15% Grid 填充、内部实心 zig-zag、classic 墙生成、seam aligned |
| 附着与补偿 | 无支撑、自动 brim 5 mm、象脚补偿 0.15、XY 尺寸补偿 0 |
| 耗材 | Generic PETG @BBL H2D（密度 1.27，直径 1.75），喷嘴 255 °C，热床 70 °C |
| 速度/风扇 | 外墙 200、内墙 300、稀疏填充 350–600、首层 50、回转 1000 mm/s；风扇 40–90%，slow down 12 s；回抽 0.8 mm @ 30 mm/s，Z hop 0.4 Auto Lift |

切片输出（`bambu-studio.exe --slice 0 --export-3mf`）：6 个对象全部识别正确（面数 456 / 432 / 444 / 444 / 372 / 576，各自挤出量独立），`error_string=Success`，无支撑。

## 文件说明

| 路径 | 说明 |
|---|---|
| `slicer_out/luban_lock_yellow.gcode.3mf` | **切片完成的打印文件**（含 304 万字节 gcode，可直接发给 Bambu Studio / H2D 打印） |
| `slicer_out/luban_lock_project.3mf` | 未切片的工程文件（可在 Bambu Studio 里改参数重新切） |
| `stl/luban_lock_step{1..6}_*.stl` | 6 个打印件 STL（mm 单位，二进制 STL，已含 0.15 mm 间隙，直接导进任意切片软件） |
| `stl/report.json` | 每个 STL 的体积、面数、贴床面积、桥接面积、所选姿态 |
| `assets/` | 实物照片（`gathered.jpg` 拼装完成、`exploded.jpg` 六根散件）、封面概念图 `hero_banner.jpg` 及裁切版 `photo_assembled.jpg` / `photo_pieces.jpg` |
| `preview/parts_overview.png` | 6 个零件渲染一览（打印姿态、尺寸标注） |
| `preview/assembly_steps.png` | 六步拼装示意图（彩色区分零件） |
| `preview/assembly.gif` | 拼装动画 GIF |
| `preview/assembled_wood.png` / `assembled_colored.png` | 拼装完成效果图（木质色 / 分色） |
| `preview/assembled_reference.stl` | 6 件在装配坐标系下的合并预览模型（含 0.15 mm 间隙，仅作预览；打印请用 `stl/` 里的 6 个文件） |
| `preview/sliced_plate.png` / `sliced_top.png` | 从切片 3mf 中提取的盘面缩略图与顶视图 |
| `reference_voxels.json` | 从参考 STL 提取出的 6 × 6 × 6 体素坐标（共 104 格） |
| `generate_luban_lock.py` | **主生成器**：体素 → 带间隙的压缩网格网格 → 6 个打印姿态 STL |
| `extract_voxels.py` | 从参考 STL 射线投射提取体素（需先下载参考 STL，见「复现流程」） |
| `verify_lock.py` | 装配顺序 / 互锁性 / 拆解顺序仿真验证 |
| `verify_eroded.py` | 侵蚀后网格独立复查：无重叠、最小间隙 0.3000 mm、包络 0.15–59.85 mm |
| `render_preview.py` | 正交投影扁平着色渲染器（numpy + Pillow） |
| `render_assembly_gif.py` | 拼装动画 GIF 生成器 |
| `make_project_3mf.py` | 生成 Bambu Studio 多对象工程 3mf（模板取自用户成功切片的工程设置） |
| `analyze_stl.py` | 简易 STL 分析工具（bbox、体积） |

## 想自己打 / 改？

**直接打印**：下载 `slicer_out/luban_lock_yellow.gcode.3mf` → 在 Bambu Studio 中打开 → 发送到 H2D 即可（不需要任何额外设置；其他机型请用 6 个 STL 自行切片，PETG 参数参考上表）。

**换颜色 / 换耗材**：`slicer_out/luban_lock_project.3mf` 或 6 个 STL 都可以直接在切片软件里改。

**改尺寸或松紧**（只用 Python 标准库，无需第三方依赖）：

```bash
# 默认：单格 10 mm，每面内缩 0.15 mm（配合间隙 0.3 mm）
python generate_luban_lock.py

# 更松一点：每面内缩 0.2 mm（间隙 0.4 mm）
python generate_luban_lock.py --clearance 0.2

# 换个尺寸：单格 8 mm → 单根 16×16×48 mm
python generate_luban_lock.py --unit 8 --clearance 0.15 --outdir stl_48mm
```

> 间隙 0.3 mm 是面向 FDM 打印的常用值；如果打出来偏紧/偏松，调 `--clearance` 重新生成 STL 再切片即可。

## 复现流程

```bash
# 1) 下载 6 个参考 STL（见「致谢与参考」）到 reference_stl/，然后：
python extract_voxels.py        # 射线投射提取 6×6×6 体素 → reference_voxels.json（104 格）
python verify_lock.py           # 装配顺序无碰撞、全装后仅钥匙可动、贪心拆解
# 2) 生成打印件
python generate_luban_lock.py --unit 10 --clearance 0.15 --outdir stl
python verify_eroded.py         # 独立复查：702 个侵蚀单元两两不重叠、最小间距 0.3000 mm
# 3) 渲染 / 动画（需要 numpy + Pillow）
python render_preview.py
python render_assembly_gif.py
# 4) 组装切片工程并切片（需要 Bambu Studio 与自己的模板工程）
python make_project_3mf.py
bambu-studio.exe --slice 0 --export-3mf luban_lock_export.3mf \
  --outputdir slicer_out/test_export slicer_out/luban_lock_project.3mf
```

> `verify_eroded.py` 的结果：6 个零件共用 19 分片/轴的压缩网格；侵蚀后 702 个单元两两不重叠，最小盒间距 **0.3000 mm**，
> 整体包络 x/y/z ∈ [0.15, 59.85]；每个 STL 独立检查：封闭流形、法向朝外、体积为正。

## 延伸：鲁班锁生成器（`generator/`）

除了这一把锁，`generator/` 里还有一个**参数化鲁班锁生成器**（三步开源计划的第 1 步，核心已完成）：输入约束，输出一把带完整证明的互锁体素拼装谜题。

- **能生成什么**：<font color="#FF0000"><b>输入一个杆数，它自己设计一把锁</b></font>——`gen --rods N` 支持**任意杆数输入**（N≥4，不查内置骨架表，盒子尺寸 / 杆位 / 缺口归属全部现场搜，两条路线：对称定向搜索 / 自由探索）；命中率随杆数衰减但没断崖——4–11 杆在默认 60 秒预算内可出；唯一装配现在**按杆数自动**（≤12 杆要求，**13 杆起默认关闭**，`--unique` 可强制打开），复评最前面还有一道**单件最少 4 格**的门槛（`--min-piece-cells`，防的是被局部搜索削成 9.7 mm 立方的手指捏不住的碎件），所以 `gen --rods 13` 空手就能出锁：实测 13 / 14 / 15 杆 12 个 seed 命中 11 个（13 杆 16.9–41.3 秒、14 杆 7.4–29.5 秒、15 杆 27.5–92.1 秒，全部 6×6×6，最小件 4–9 格）；卡点是「完整拆解」这一关的复评而非骨架数量。另有四套内置骨架族——六杆 6×6×6 / 九杆 / 十杆 / 十一杆 10×10×10，和八杆两条路线的示例产物；示例目录里已入库 `--rods 12` 十二杆锁（5×5×5、12 件、12 步拆解）与 `--rods 13` 十三杆锁（6×6×6、13 件、13 步全为直抽）；支持 `--completion search`、`--multi`（多件同移拆解）、`--allow-empty`（非实心锁）、`--planner llm`（OpenAI 兼容协议规划器，仅对本地 fake 服务测过）。另有**盒内切块路线** `gen --shape free --box 3x3x3 --pieces 3`（`--mode proper --level 2/3`、`--rotate`、`--sampler cut|climb|rotor`）：在盒子里随机切块，任意形状、proper level 2 / level 3、需要旋转才能拆的锁都能直接生成，六套生成示例在 `generator/designs/boxcut_*`（keyed、proper level 2 ×2、proper level 3 ×2、旋转锁 3×3×5，各带 STL / 3mf / GIF / 预览；详见 `generator/README2.md`）。
- **能产出什么**：每把锁一个目录——`puzzle.json`（开放格式：零件、装配证明、自由度档案、唯一性）+ 每件 STL 与 `report.json` + 整锁 `assembled.stl` + 3mf 工程 + 拼装 GIF + 01–05 预览 PNG；`verify --oracle` 8 项检查全 PASS（含与 BurrTools 对拍），236 个测试通过。
- **哪些是外部工作**：六杆参考几何、六步装配顺序与九杆 3+4+2 排布取自 chinesejoinery，编号体系遵循 J. von Känel；BurrTools（GPL-3.0）只作外部对拍、不参与生成；Bill Cutler 枚举与相关论文只作理论背景。
- **哪些是自己做的**：骨架采样与拆法反推、自研求解器与精确覆盖装配器、可打印性过滤、3mf 工程生成、预览与动画渲染（numpy + Pillow），全部在 `generator/` 内。
- **已知边界**：`gen --rods N` 与内置杆族只生成「keyed、level 1」的 2×2×N 杆锁；任意形状、proper 与 level ≥ 2 由盒内切块路线 `gen --shape free` 生成（已有 proper level 2 ×2、level 3 ×2 与旋转锁示例），但只适合小盒少量件（3×3×3 ～ 3×3×5、2–3 件），level ≥ 4 还没试过；旋转锁走 `--shape free --rotate`（rotor 采样器只构造 1×1×L 杆绕格棱 90° 转），`--moves` 仍只有 strict / group；求解内核有两套口径——v1.0 的严格单件平移（入库杆锁记录的 level 就是它）与照 BurrTools 重建的 v2 内核（一步带多件、合并移动、分裂递归、绕轴 90° 换朝向），v2 的转动步已经能解、能画进拼装 GIF，也已接进 `--shape free --rotate` 的生成链；LLM 规划器未接真实 API 实测；数据集（第 2 步）目前只有规划文档 `assembly/README.md`。
- **图片与动画均为本仓库代码生成**：本页与 `generator/examples/*/preview/` 的所有渲染图和 GIF 都由仓库内脚本逐帧渲染——根目录 `render_preview.py`（零件一览 / 拼装步骤 / 装配效果图）和 `render_assembly_gif.py`（拼装动画，重跑后 `preview/assembly.gif` 逐字节一致：99 帧 600 KB），生成器侧为 `lubanlock/exporter.py::export_gif` 与 `scripts/render_preview.py`；没有任何图片或 GIF 是从 chinesejoinery 搬运的。

详见 [`generator/README.md`](generator/README.md)（使用指南 [`USAGE.md`](generator/USAGE.md)、设计文档 [`DESIGN.md`](generator/DESIGN.md)）；v2 拆解内核、盒内切块生成路线与六套生成示例见 [`generator/README2.md`](generator/README2.md)。

## 致谢与参考

- **特别致谢**：[Chinese Joinery 榫卯图志 · 鲁班锁](https://chinesejoinery.com/zh/luban-lock/)（<https://chinesejoinery.com/zh/luban-lock/>，作者：兰木）。
  感谢原站免费公开六根鲁班锁的 STL 与装配说明：本作的 6×6×6 体素几何提取自原站 STL，六步装配顺序、进给方向验证与拆解顺序也以原站说明为基准，编号体系遵循 J. von Känel 的六根鲁班锁编号（本作选用 `{1, 256, 824, 928, 975, 1024}`）。
  原站参考 STL 未随本仓库分发，如需复现第 1 步请前往原站下载；原站几何与编号归原作者所有，本仓库仅供个人学习与送礼制作，如需商用或转载请先取得原站许可并注明出处。
- **切片参数**：来自一次已验证成功的 Bambu Lab H2D PETG 打印工程。
- **封面图**：由 AI 生成的概念示意图（图中已标注），仅作宣传用途；下方实物照片、3D 渲染图与拼装动画均为真实模型 / 实物。
