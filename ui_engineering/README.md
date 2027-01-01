# 岩土工作台 · V4 工程版

这份独立 Qt/VTK 工作台继承 V4 布局，支持从 Qt 直接调用本机 FLAC3D。正式版仍为 0.20.0，原有桌面入口保持不变。

## Quick start

Windows source preview with a Chinese UI. Run these PowerShell commands from the root of a fresh `develop` checkout. The configuration was tested with 64-bit Python 3.12 and the versions in [requirements.txt](requirements.txt). Keep the checkout available when running the preview.

在 Windows 的 `develop` 分支仓库根目录执行以下 PowerShell 命令。Qt 版从源码启动，独立环境使用 Python 3.12。运行时保留源码目录。

```powershell
py -3.12 -m venv .venv
.\.venv\Scripts\python.exe -m pip install . -r ui_engineering/requirements.txt
.\.venv\Scripts\python.exe ui_engineering/preview.py
```

Open a trusted 0.20.0 `.fwz` workspace when prompted. With no workspace yet, run `.\.venv\Scripts\flac3d-desktop.exe` first, solve a slope or roadway example and save it with Ctrl+Shift+S. Viewing archived results does not require a solve. For F5, install and license FLAC3D separately and select its console under **求解 → 更多 → 选择 FLAC3D 控制台**. Select a slope layer under **材料**, edit cohesion (kPa) and friction angle (degrees), then choose **复制为新工况 → 计算并对比**. Qt solves the copy and opens a portable A/B workspace with shared field scales. F8 switches between the two results.

首次启动请选择可信的 0.20.0 工作区文件 `.fwz`。没有工作区时，可先运行 `.\.venv\Scripts\flac3d-desktop.exe`，按[桌面指南](../docs/desktop.md)计算巷道或边坡示例，用 Ctrl+Shift+S 保存。浏览已有结果不启动求解。仓库不附带工程存档、桌面快捷方式、厂商程序或许可文件。

部分菜单通过独立的 0.20.0 环境打开旧版编辑器，查找位置为 `%LOCALAPPDATA%\Flac3dWorkflow\0.20.0\Scripts\pythonw.exe`。没有该环境时，请单独运行上面的 `flac3d-desktop.exe` 编辑、导出工程输入，再从 Qt 载入。Qt 的工作区浏览与直接求解不依赖这个旧版路径。

## 复制边坡工况并比较岩层强度

1. 用 Ctrl+O 打开已有边坡 `.fwz`，也可以在「项目 → 打开」选择计算目录。如果工程已含两个工况，先选要用作基准的那一个。
2. 展开「材料」并选中岩层。也可以在「建模」阶段单击模型上的单元。右侧「强度参数」可编辑黏聚力（kPa）和内摩擦角（°）。均质边坡直接修改均质材料。一次只对一层创建副本，切换岩层、工况或工程会清除尚未复制的编辑。
3. 点「复制为新工况」核对两列输入。A 是刚选中的原工况，B 是独立副本。点「返回修改」仍可编辑，点「计算并对比」才调用 FLAC3D。原文件不变。仅支持已有的 Mohr-Coulomb 边坡强度折减工作流。
4. 校验后自动显示 B 的失稳端剪应变增量。右侧列出 A、B 的 Fs、差值和相对变化。点 A/B 或按 F8 在共用色阶、视角和剖切位置下切换。通过「报告 → 对比报告」导出 HTML。多项参数同时变化时，差值代表联合影响。
5. 每次成功对比都会在新计算目录中保存 `comparison.fwz`。可从近期计算或 Ctrl+O 重开，无需重新求解。工作区含两组结果和测点，原生求解器存档、日志另外保留在计算目录中。

## 在本机使用

1. 启动工作台，在右上选择工程。使用双工况工作区时，再选择 A 或 B。
2. 进入「求解」，点「计算工况 B」或按 F5。一次只计算当前工况。单工况按钮显示「开始计算」。使用当前结果归档中的输入，其他窗口尚未保存的改动不会自动进入计算。
3. 底部日志显示实际阶段，视口暂时显示原结果。校验通过后自动进入「结果」。巷道显示开挖终态竖向位移，边坡显示失稳端剪应变增量。可切换场量、剖切、拾取单元、查看曲线并导出 CSV。回放步数不代表真实时间。
4. 几何、其他材料属性和高级研究仍通过 0.20 处理。需要时可导出完整工程输入，选「求解 → 更多 → 从工程输入计算…」，选择 inputs.json 并确认。仅接受已有 kind 与完整 params 的工程输入。
5. 从右上工程列表重开近期计算，或经「项目 → 打开 → 打开计算目录…」选中已归档目录。单工况计算保留来源工况标记和提交时的测点坐标。原 A/B 对比工程仍在列表中。

控制台依次从 FLAC3D_CONSOLE、用户目录下 FLAC3D-Workflow/console.txt 和 PATH 查找。也可用「求解 → 更多 → 选择 FLAC3D 控制台…」指定本次会话的 flac3d700_console.exe。需本机独立安装并可用的 FLAC3D。工作台不含求解器。

每次计算在用户目录 FLAC3D-Workflow/qt-runs 下新建带时间戳的子目录。Qt 进程使用独立后台任务调用 0.20 的 FLAC3D 工作流接口，校验工程输入、结果和单元索引后载入。成功写入 qt-run.json 的最近 12 项可从列表恢复。同一用户的工程版只允许一个求解任务。重复 F5 不会重复提交。点击「停止计算」并确认，只停止本次任务。停止或失败时保留原画面和诊断文件，未完成的目录不列入最近计算，不支持断点续算。

## 字体验收

- 英文 Segoe UI，中文 Microsoft YaHei UI。工程数值、单元 ID、坐标、日志、图例刻度与曲线刻度采用 Consolas，中文回退到微软雅黑 UI。操作文字 12–13 逻辑像素，状态栏 11–12，面板标题适度加重。
- 维护者本机的实机对照页支持按 1 和 2 原位切换，按 0 并排。仓库保留生成模板和检查脚本，原始截图与生成的验收页留在本地。
- 在 Windows 原生 Qt/VTK 上对 1366×768 与 1920×1080 两档窗口分别设置 100%、125%、150% 有效缩放。以进程缩放测试，保留系统设置。1366 宽在 150% 时取整为 1367 像素。未测跨屏热切换。
- 六种场景共 36 对原图。核对实际字形、文字空间、相机、有效视口、原始 ID、网格和场量。对比 V4 的 720 次拾取、288 项数值、384 项色阶检查全部通过。有效视口面积不变。

## 求解验收

Qt 层强度对比在本机 FLAC3D 7 上验证。已有台阶边坡的中间层由 85 kPa、22° 调为 70 kPa、20°，安全系数从 2.00781 变为 1.85156。求解日志中 264 个目标单元采用新值，其余 1,144 个单元维持原材料。均质剖面另用粗网格基准，由 118 kPa、28° 调为 100 kPa、26°，Fs 从 2.64844 变为 2.33594。前者验证单层隔离，后者验证双工况中选取基准和保留测点。结果仅用于工作流回归。

本机 FLAC3D 7 通过 Qt 主按钮复算圆形巷道 B，通过 F5 复算边坡 B。原始输入、三维数组、单元 ID、关键指标和第 760 步 M1 竖向应力与原算例一致。剖面数组存在浮点末位差，最大绝对差分别为 4.44×10⁻¹⁶ 和 1.14×10⁻¹³。

| 工况 | 体单元 | 结果 | M1 竖向应力 |
| --- | ---: | --- | --- |
| 圆形巷道 B | 3,672 | 顶底板移近量 4.08294 mm | #2531，−0.957531 MPa |
| 边坡 B | 1,656 | 安全系数 2.52344，失稳端 2.53125 | #1080，−0.287674 MPa |

另从中文路径选择矩形巷道 A 的 inputs.json。自动化测试代选文件并确认，调用同一菜单动作和本机 FLAC3D。3,128 个体单元，顶底板移近量 5.42802 mm，三维数组及关键指标复核通过。

测试中发现缺失参数可能触发旧版默认值。已在 Qt 和后台两处增加输入校验。已验证空参数拦截、重复提交保护、停止后重算、重开归档和测点读数。对照结果只用于验证程序与数据传递，不构成实际工程设计结论。

## 验收脚本与数据

维护者的测试脚本依赖预先准备的真实计算结果。旧版字体对照另需本地 V4 源码和基准数据。直接克隆仓库后不会生成这些文件。确认使用专用测试目录和算例后再执行实算脚本。

- `live_accept.py --live cancel road slope` 和 `input_accept.py --live` 会实际调用 FLAC3D，并更新本地验收文件。两者使用用户目录 `FLAC3D-Workflow/原型/catalog.json`，首项为矩形与圆形巷道 A/B，第二项为边坡 A/B。
- `strength_accept.py --check 输出目录` 仅检查已有「台阶边坡 · 三层岩体」工作区的编辑流程。`--live` 和 `--profile` 分别实算分层台阶边坡和均质剖面。`--reopen` 用环境变量 CHECK_RESULT 指定已完成的分层算例目录。原始工作区和计算数据留在本地。
- `evidence.py` 核对原有实机截图、字体、拾取、场量和计算指标，使用 `review.html` 模板生成离线对照页。请勿提交生成的报告、路径记录或求解器输出。
