# flac3d-workflow

**[开发分支 · Qt/VTK 岩土工作台](ui_engineering/README.md)**　从现有工作区选择工况，按 F5 调用本机 FLAC3D，在同一窗口查看三维云图、剖切、单元读数和测点曲线。Windows 源码预览独立运行，正式桌面入口仍为 0.20.0。

**[岩土工作台 0.20.0 使用指南](docs/desktop.md)** · 安装后运行 `flac3d-desktop`，导入地表剖面或使用台阶式边坡、矩形和圆形巷道示例。每个台阶的高度、坡面角和平台宽度可分别编辑，界面自动计算整体边坡角。支持三维单元查询、节点变形回放、多测点对比和科研出图。用 `python -m pip install ".[video]"` 可选装 MP4 编码依赖。

**[保存分析工作区](docs/desktop.md#保存与重开分析工作区)** · 在云图或回放中按 Ctrl+Shift+S，保存单工况或 A、B 两份结果。按 Ctrl+O 打开 `.fwz`，就能接着上次的切面、色阶、回放步和测点分析，无需重新求解。[剖面示例](examples/terrace_profile.csv) · [实机记录](docs/verification-0.20.md)

**[双工况对比报告](docs/desktop.md#对比报告与复算包)** · 配对后按 F9，核对几何、材料、荷载和网格差异，检查同一测点在两侧的实际取样层。可以导出带曲线的离线报告，或保存含两个可重开工程和逐步 CSV 的复算包。[实算与复算记录](docs/verification-0.19.md)。

**[同坐标测点曲线](docs/desktop.md#同坐标测点曲线)** · 配对后点“测点”，在中剖面选一个位置，同时查看两份回放的位移、剪应变增量或竖向应力。可以导出双工况图和 CSV。若一侧已开挖，该侧标为缺测。[实算与数值核对](docs/verification-0.18.md)。

**[工况对比](docs/desktop.md#工况对比)** · 打开结果 A，按 F8 选择 B，再按 F8 在同一视角下切换。保留切面、计算步和色阶，查看安全系数或顶底板终态移近量的变化。[两组 FLAC3D 实算对照](docs/verification-0.17.md)。

**[保存剖切视角](docs/desktop.md#保存和恢复剖切视角)** · 在三维剖切中按 Ctrl+B，保存朝向、缩放、平移、剖切位置和保留侧。可在局部坐标范围一致的计算结果间调回同一切面。单元和读数从当前结果重新获取。

**[三维剖切](docs/desktop.md#三维剖切)** · 在新算例的云图或回放中按 F7。沿 X、Y 或 Z 移动剖面、切换保留侧，点“正对切面”查看巷道开口或地层断面。单击查询单元编号、材料与当前帧读数。提供[体积与单元复核](examples/verify_planes.py)和[性能记录](docs/verification-0.16.md)。

**[密集网格浏览](docs/desktop.md#密集网格浏览)** · 开启“单元边线”后，较密的剖面和三维视图在旋转、平移时仍保留所有投影单元边线。可独立设置边线颜色，单击云图查询单元值。

**[地层浏览](docs/desktop.md#地层浏览)** · 在工程树、剖面或三维模型上选择地层。点选颜色方块切换显隐，右键可单独查看、定位或恢复全部地层。几何预览中的隐藏操作不会改变求解模型。

**[联合网格对照](docs/study.md#联合网格对照)** · 按 F6 选择“联合网格”，点击九宫格查看安全系数、敏感系数和相邻加密的变化范围。提供 [45 个实算工况](examples/joint_grid.csv)和[复核脚本](examples/verify_joint.py)。在剖面或三维视图按 Ctrl+B 保存视角，从“视图 → 已保存的视角”调回。

**[参数敏感性与网格收敛](docs/study.md)** · 按 F6，选择地层和材料参数，交叉计算三档网格。查看安全系数搜索区间、敏感系数排序及逐工况网格判据。提供[数值试验数据](examples/mesh_sensitivity.csv)与[离线复核脚本](examples/verify_study.py)。

**[分层建模与网格对照](docs/strata.md)** · 绘制或从 DXF 批量导入地层分界线，逐层赋参，复用本地材料库。内置风化分层边坡、倾斜软弱夹层和层状围岩巷道。含可复算的同材料对照和夹层加密试验。

[English guide](README.en.md) · [GitHub](https://github.com/Wangquanfugui26/flac3d-workflow)

用 YAML 定义边坡几何和材料参数，批量运行 FLAC3D 7.0，并从坡顶竖向位移记录生成可离线查看的报告。

[AtomGit 主仓库](https://atomgit.com/wangfugui26/flac3d-workflow) · [示例报告](docs/crest.md) · [参与开发](CONTRIBUTING.md) · [Apache-2.0](LICENSE)

![45 度教学算例的坡顶竖向位移随计算步变化](docs/crest.png)

## 求解器接口

当前仅接入 FLAC3D。边坡参数校验、几何计算和已有历史数据报告可独立运行。求解与读取原生存档需要本机授权的 FLAC3D。旧命令仍可用，也可显式指定求解器。详见[架构与扩展接口](docs/architecture.md)。

~~~powershell
flac3d-workflow generate slope --solver flac3d -c examples/slope_config.yaml -o slope.dat
flac3d-workflow solve slope.dat --solver flac3d --executable "$env:FLAC3D_CONSOLE" --output-dir run01
~~~

## 两分钟复现图表

只需要 Python 3.9+。在仓库根目录执行以下命令，打开 report.html。原始记录来自下方 45° 示例，报告内嵌图片，无需联网。

```console
python -m pip install .
flac3d-workflow report examples/crest.his -o report.html
flac3d-workflow report examples/crest.his --format markdown -o report.md
```

[原始文件](examples/crest.his) 有两行表头，随后两列分别为计算步和竖向位移（m）。共 68 个样本，最后采样步为 680，位移约 −0.158 m。负号代表向下。横轴是迭代步数，不代表物理时间。CSV 输入请提供 displacement_total 列（m），此时横轴为样本序号。

## 从建模到求解

生成脚本无需求解器。运行 solve 和 batch 需自行安装并获得使用 FLAC3D 的授权。本仓库不分发求解器。以下 PowerShell 示例请替换控制台程序路径。

```powershell
$solver = "C:\Itasca\FLAC3D700\exe64\flac3d700_console.exe"
flac3d-workflow generate slope -c examples/slope_config.yaml -o slope.dat
flac3d-workflow solve slope.dat --flac3d-path $solver --output-dir runs/single
flac3d-workflow batch -t slope -p examples/angles.yaml --flac3d-path $solver --output-dir runs/angles
flac3d-workflow report runs/angles/model_001/crest.his -o runs/45.html
```

每个算例目录包含输入脚本、solver.log、crest.his 和 slope.sav。请使用新的输出目录，重跑同名文件可能覆盖结果。脚本会新建模型并退出控制台，只在独立进程中运行可信脚本。请检查日志中的 ratio-average 是否达到目标，达到步数上限时不要据此判断收敛。

### 改一个参数，观察它怎样影响网格

[单算例](examples/slope_config.yaml) 采用 SI 单位，坡高 30 m，宽 60 m，厚 20 m。坡面水平投影为坡高除以坡角正切，剩余宽度平分给坡脚和坡顶平台。例子中 45° 对应 30 m 水平投影和两侧各 15 m 平台。基底厚度为坡高的一半，底面固定，侧面约束法向速度。采用 Mohr-Coulomb 模型和重力加载，监测坡顶折点厚度中线处的竖向位移。

[批量配置](examples/angles.yaml) 将 angle 改为列表。Windows、Python 3.9、FLAC3D 7.0 控制台的一次实测如下，目标平均力比为 1e-5。

| 目录 | 坡角 | 停止时平均力比 | 最后采样步 | 该步竖向位移 (m) |
| --- | ---: | ---: | ---: | ---: |
| model_000 | 35° | 9.9164e-6 | 500 | -0.177217 |
| model_001 | 45° | 9.8549e-6 | 680 | -0.157806 |
| model_002 | 55° | 9.9357e-6 | 910 | -0.142793 |

**使用边界**　这是 12 × 2 × 8 个单元的教学模型。改变坡角同时改变平台宽度与监测点位置，表中数据不能用来给边坡安全性排序。尚未证明网格无关性，也未做现场标定。位移分析和下方的强度折减是独立命令。示例参数为演示值，不能作为工程设计依据。隧道、基坑、三轴模板为实验草稿，尚未验证与 FLAC3D 7 的兼容性。

## 强度折减法计算安全系数

使用已授权的 FLAC3D 7.0 控制台，将上文的 `$solver` 指向可执行文件。每次指定一个尚不存在的输出目录。

```powershell
flac3d-workflow fos -c examples/slope_config.yaml --flac3d-path $solver --output-dir runs/fos45 --resolution 0.01 --timeout 600
Get-Content runs/fos45/fos.json
```

程序先验证自重平衡和单元数，然后恢复存档，调用 FLAC3D 原生强度折减命令。程序分别恢复稳定与失稳存档，读取各自的折减系数。45° 教学算例得到约 **2.46**，稳定端为 2.45313，失稳端为 2.46094。区间宽度反映本次搜索的分辨率，不能描述工程不确定性。

- `gravity/solver.log` 保存自重阶段日志，`solver.log` 保存折减日志。超时按每个阶段单独计算。
- `sr-Init.sav`、`sr-Stable.sav` 和 `sr-Unstable.sav` 可分别用于复查初始、稳定和失稳状态。
- `--resolution` 支持 0.001 至 0.05，默认 0.01。自重阶段达到步数上限、文件缺失或区间校验失败时，程序返回非零退出码，不生成本次结果。
- 本节命令行示例使用均质边坡。分层计算请使用[桌面工作台](docs/strata.md)。详见[实测数据和适用范围](docs/fos.md)。

## 三维场与候选剪切带

运行 `flac3d-workflow fields runs/fos45 --flac3d-path $solver --output-dir runs/upper`，打开输出目录中的 model.html 旋转查看三维模型。也可以直接使用剖面图、节点和单元 CSV。下图为单独加密至 1,536 单元的示例，[查看复现命令和边界敏感性分析](docs/fields.md)。

![失稳端中剖面](docs/slope-fields.png)

## Python API

```python
from flac3d_workflow.core import ModelGenerator

model = ModelGenerator(template="slope")
model.set_params(angle=45, height=30, width=60, cohesion=150000, young=1e8)
model.generate().save("slope.dat")
```

## English quick start

Run the first three commands above to recreate the crest displacement chart from a bundled FLAC3D 7 history. No solver is needed for reporting. A separately licensed console is required to run the models. The slope example demonstrates gravity loading on a coarse mesh. Use the separate `fos` command for strength reduction. Other templates are experimental.
## 网格加密与批量验收

将下列命令放在仓库根目录的 PowerShell 中运行。先将 $solver 设为本机 FLAC3D 7.0 控制台程序的完整路径。命令使用工作区源码，安装依赖后即可运行。

```powershell
python -m flac3d_workflow.cli.main batch -t slope -p examples/refinement.yaml --flac3d-path $solver --output-dir runs/refinement --timeout 90
Import-Csv runs/refinement/summary.csv | Format-Table case,status,zones,ratio_average,stop_cycle,crest_z_m
```

mesh_scale 可取整数 1、2、3。三个方向同时加密，单元数为 192 × mesh_scale³。基准几何和监测点保持不变。批量命令拒绝覆盖已有的 model_* 或 summary.csv，请为每次试验使用新目录。--timeout 按单个算例计秒，超时会终止该进程并保留已捕获的日志。

summary.csv 的 input_ 列对应 YAML 输入，log 列相对于批次目录。stop_cycle 和 crest_z_m 来自求解停止时的 FISH 输出，历史曲线按间隔采样，两者可能不同。失败行的空值表示没有可报告的数据。只将 converged 行用于本示例的位移比较。

| 状态 | 含义 |
| --- | --- |
| converged | 最后一次标准 ratio-average 求解达到目标，且控制台执行退出 |
| cycle_limit | 达到迭代上限，虽可有位移记录，仍按失败处理 |
| solver_error | 执行失败、控制台报错或找不到程序 |
| timeout | 超时且未捕获明确的求解错误 |
| incomplete | 已发现标准求解命令，缺少完整收敛或退出记录 |
| completed | 通用脚本正常退出，未判定力比收敛 |

分类器针对本项目生成的 FLAC3D 7 英文控制台日志。自定义脚本需结合原始日志核对。[查看实测记录](docs/validation.md)。

## 命令行对照样板（台阶式边坡与矩形巷道）

此处保留 106 m 宽的旧几何供复核。桌面工作台自 0.7 起默认使用 140 m 宽的模型，见[右边界对照结果](docs/desktop.md)。

以下为自编教学算例。材料与边界仅作演示，未做网格及边界敏感性评估。使用新的运行目录，先设置 FLAC3D_CONSOLE 为本机授权控制台路径。

~~~powershell
$exe = $env:FLAC3D_CONSOLE
flac3d-workflow fos -c examples/four_benches.yaml --executable $exe --output-dir runs/bench --timeout 600
if ($LASTEXITCODE -eq 0) {
    flac3d-workflow fields runs/bench --state unstable --executable $exe --output-dir runs/upper
}
~~~

platforms 按从坡脚到坡顶的顺序给出每个坡面之后的平台宽度，单位 m。总高按平台数量等分，角度指单个坡面。省略该项时保持原单坡面。样板含 4 个台阶，各高 10 m，坡角 45°，三个台阶间平台宽 8、6、6 m，最后的 6 m 与坡顶后方延伸区同高。水平投影合计 66 m，两侧各留 20 m，基底厚 20 m，沿 Y 方向拉伸 4 m。材料采用均质 Mohr-Coulomb 模型。检查输出中的边界接触提示和网格质量。

~~~powershell
flac3d-workflow solve examples/roadway_initial.dat --executable $exe --output-dir runs/road
if ($LASTEXITCODE -eq 0) {
    Copy-Item runs/road/solver.log runs/road/initial.log
    flac3d-workflow solve examples/roadway_excavate.dat --executable $exe --output-dir runs/road
}
~~~

巷道是独立的两阶段 DAT 示例。先平衡 40 × 2 × 40 m 岩体，顶部压应力 2 MPa，初始侧压系数 0.6。再恢复 intact 存档，清零位移与速度，贯通开挖 6 × 4 m 无支护矩形断面。开挖日志中 roof_z_m 与 floor_z_m 为顶底中点竖向增量，向上为正。NODE 行依次为中剖面 X、Z、水平和竖向位移，单位 m。
