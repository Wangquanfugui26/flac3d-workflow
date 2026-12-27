# 边坡强度折减验证

本机实测环境为 Windows、Python 3.9 和 FLAC3D 7.00.126 Console。使用 [45° 边坡配置](../examples/slope_config.yaml)，坡高 30 m，192 个单元，摩擦角 30°，重力阶段目标平均力比 1 × 10⁻⁵。下面的试验仅改变黏聚力或搜索分辨率。

| 黏聚力 (kPa) | 搜索分辨率 | 稳定端 | 失稳端 | FLAC3D 显示值 |
| ---: | ---: | ---: | ---: | ---: |
| 120 | 0.010 | 2.17969 | 2.18750 | 2.18 |
| 150 | 0.010 | 2.45313 | 2.46094 | 2.46 |
| 150 | 0.005 | 2.45703 | 2.46094 | 2.46 |
| 180 | 0.010 | 2.71875 | 2.72656 | 2.73 |

## 结果怎么读

本例采用均质 Mohr–Coulomb 模型。FLAC3D 对试算系数 F 使用 c′ = c/F 和 tan φ′ = tan φ/F。每次试算的稳定性由求解器判断。具体算法见 [Itasca 强度折减方法](https://docs.itascacg.com/flac3d700/common/docproject/source/manual/program_guide/methodology/factorofsafety/strengthreduction.html)和[原生命令参数](https://docs.itascacg.com/flac3d700/common/kernel/doc/manual/model/commands/cmd_model.factor-of-safety.html)。

程序将原生命令结束时的 global.fos 写入 factor_of_safety，另从稳定和失稳存档中分别读取 stable 和 unstable。原生结果可落在任一端。以 150 kPa 为例，分辨率从 0.010 改成 0.005 时，global.fos 从 2.46094 变为 2.45703，控制台均显示约 2.46。请连同两端报告，避免把输出的小数位数当成有效精度。

## 独立核对

通过控制台重新读取三个存档，检查均质模型代表单元的黏聚力和内摩擦角。150 kPa、分辨率 0.01 的稳定状态为 61.1465 kPa 和 13.2437°，失稳状态为 60.9524 kPa 和 13.2031°。分别用各自的折减系数反算，原始黏聚力和摩擦角正切的相对误差均小于 2 × 10⁻⁵。另用 20 步上限验证未达到重力平衡时拒绝折减。

## 适用范围

当前流程要求原始工况先达到平衡。未收敛时无法用这条流程给出安全系数，也不能只凭未收敛就断定发生破坏。本示例未考虑地下水、支护、分层或实测材料离散性，未对安全系数进行网格无关性验证。仅用于学习和软件复验。
