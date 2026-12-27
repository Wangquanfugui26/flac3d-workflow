# flac3d-workflow

用 YAML 定义边坡几何和材料参数，批量运行 FLAC3D 7.0，并从坡顶竖向位移记录生成可离线查看的报告。

[AtomGit 主仓库](https://atomgit.com/wangfugui26/flac3d-workflow) · [示例报告](docs/crest.md) · [参与开发](CONTRIBUTING.md) · [Apache-2.0](LICENSE)

![45 度教学算例的坡顶竖向位移随计算步变化](docs/crest.png)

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

**使用边界**　这是 12 × 2 × 8 个单元的教学模型。改变坡角同时改变平台宽度与监测点位置，表中数据不能用来给边坡安全性排序。没有进行网格无关性验证、现场标定或强度折减计算。示例参数为演示值，不能作为工程设计依据。隧道、基坑、三轴模板为实验草稿，尚未验证与 FLAC3D 7 的兼容性。

## Python API

```python
from flac3d_workflow.core import ModelGenerator

model = ModelGenerator(template="slope")
model.set_params(angle=45, height=30, width=60, cohesion=150000, young=1e8)
model.generate().save("slope.dat")
```

## English quick start

Run the first three commands above to recreate the crest displacement chart from a bundled FLAC3D 7 history. No solver is needed for reporting. A separately licensed console is required to run the models. The slope example demonstrates gravity loading on a coarse mesh. It does not estimate a safety factor. Other templates are experimental.
