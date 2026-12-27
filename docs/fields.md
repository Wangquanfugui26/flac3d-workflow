# 从强度折减存档提取三维场

本例采用 Windows、FLAC3D 7.00.126、Python 3.9。使用项目生成的均质 Mohr–Coulomb 边坡。只读取可信的本机存档，程序在临时目录中恢复副本，不改写原始文件。

![中网格失稳端位移、剪应变增量、塑性状态及候选区](slope-fields.png)

## 复现步骤

安装当前版本和单独授权的 FLAC3D 7.0 控制台。以下 PowerShell 命令使用新的输出目录。若已有当前项目生成的 FoS 目录，可跳过求解。

```powershell
$solver = "C:\Itasca\FLAC3D700\exe64\flac3d700_console.exe"
flac3d-workflow fos -c examples/fields.yaml --flac3d-path $solver --output-dir runs/medium
flac3d-workflow fields runs/medium --state unstable --flac3d-path $solver --output-dir runs/upper
flac3d-workflow fields runs/medium --state stable --flac3d-path $solver --output-dir runs/lower
```

用支持 WebGL 的浏览器打开 model.html，拖拽旋转，滚轮缩放，顶部按钮切换图层。位移按原始节点三向位移的模显示，单位 mm。剪应变增量和塑性状态按单元着色。前三层显示模型外表面，候选带图层单独剥离出筛选区域的表面。无需在线加载绘图库。

section.png 使用厚度中面正 Y 侧相邻单元，位移取面上四个节点位移模的平均值。三维图和剖面图均使用原始几何。不同图的色标会独立调整，请按刻度读数。nodes.csv 保留坐标和位移分量（m），zones.csv 包含八节点连接、单元中心、原始状态位及候选标记，summary.json 汇总本次筛选。

## 候选带和边界

按全模型 [剪应变增量](https://docs.itascacg.com/flac3d700/flac3d/zone/doc/manual/zone_manual/zone_fish/zone_intrinsics/fish_zone.strain.shear.inc.html) 的第 85 百分位筛选正值，再保留当前或过去出现剪切屈服的单元。以共享完整四节点面定义邻接，取至少两个单元的最大连通组。孤立单元不成带。可用 `--percentile 90` 调整阈值。该方法是空间筛查，不是滑动面反演。

[塑性状态位](https://docs.itascacg.com/flac3d700/flac3d/zone/doc/manual/zone_manual/zone_fish/zone_intrinsics/fish_zone.state.html) 使用 zone.state(z,false)。任一子区出现当前剪切或拉伸即可计入，二者可同时出现。当前状态优先着色。无当前标记时区分历史屈服和无标记。边界检查仅覆盖左右 X 边界及底面，不包含前后厚度面。

## 实机观察

固定坡高 30 m、坡角 45°、厚度 20 m、黏聚力 150 kPa、摩擦角 30°。表中接触情况针对失稳端 P85 候选组。

| 模型宽度 | 单元数 | 稳定端 | 失稳端 | 边界接触 |
| ---: | ---: | ---: | ---: | --- |
| 60 m | 1,536 | 2.35938 | 2.36719 | 右侧 |
| 120 m | 1,536 | 2.50000 | 2.50781 | 未检测到 |

在 60 m 模型中，当前剪切屈服单元从稳定端 248 个增至失稳端 1,158 个。两端 P85 选出的候选组各有 231 个单元，数量接近由百分位选择造成，不能用来判断破坏程度。失稳端改用 P90 后仅剩 150 个，右边界接触消失。

加宽后平台单元也发生拉伸，无法仅凭此对比把差异归因于模型边界。强度折减试算中的位移不代表现场位移。上述参数为教学假设，结果仅用于验证流程，不能直接用于工程设计。
