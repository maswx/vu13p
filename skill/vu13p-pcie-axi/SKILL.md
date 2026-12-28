---
name: vu13p-pcie-axi
description: 在 XCVU13P-FHGB2104 上复用 Tandem PCIe with Field Updates 基线开发 Stage 2。适用于 RTL 和测试台修改、512 位 XDMA 流与 AXI-Lite 仿真、Vivado 实现与 PR 校验、MCAP 首次加载以及 Linux MSI 和 DMA 调试。
---

# VU13P PCIe Stage 2

先确定工作目录。已有 `lab.py`、`field/` 和 `myip/` 时，直接在该工作区继续。新项目在用户选定的开发目录下创建，用 `SKILL` 指向本文件所在的目录。以下采用 Codex 安装路径，仓库用户可改为仓库根目录下的 `skill/vu13p-pcie-axi` 绝对路径。

```bash
SKILL="${CODEX_HOME:-$HOME/.codex}/skills/vu13p-pcie-axi"
LAB="$PWD/vu13p-lab"
python3 "$SKILL/lab.py" verify &&
python3 "$SKILL/lab.py" init "$LAB" &&
cd "$LAB"
```

初始化和校验只需 Linux、Python 3.6+ 标准库。目标目录须在技能目录外且尚不存在。默认解包锁定基线、LOOP 和 XOR1 镜像，用户源码从 XOR1 起步。只有源码时跳过校验，直接用 `python3 "$SKILL/lab.py" init "$LAB" --no-base`。使用其他已部署基线先看 `python3 "$SKILL/lab.py" guide stage2`。

## 根据任务选入口

在工作区运行 `python3 lab.py guide` 列出主题，`python3 lab.py guide 主题` 只读所需一节。也可直接查阅[开发指南](field/README.md)。

| 任务 | 主题和操作 |
|---|---|
| 写应用或改寄存器 | `stage2-rtl`。改 `myip/rtl/user_top.sv` 和 `myip/tb.sv`，同步主机参考模型。参考 [ADD1 补丁](field/examples/add1.patch) |
| 仿真 | `stage2-sim`。运行 `python3 lab.py sim`，自动选择 XSim 或 VCS |
| 编译并检查镜像 | `stage2-build`。用 Vivado 2025.2 执行 `python3 lab.py build app_v1`，每次换新名字。核对时序、布线、DRC、PR 和源码摘要 |
| 在板卡上加载应用 | `drivers` → `stage2-load`。先核对[发布基线](field/validation.md)和现场部署记录 |
| 验收已运行的应用 | `stage2-test`。按实际 BDF 定位节点，先核对应用 ID。中断模式用 `interrupt_mode=1 poll_mode=0`，分别测用户 IRQ0 和 DMA |
| 诊断异常 | `stage2-debug`。保留首条错误、运行状态和对应构建日志 |
| 维护平台 | 改 PCIe 硬核或分区接口看 `platform`。仅在确需停卡时看 `stage1`，离线核对启动镜像看 `stage1-flash` |

## 关键边界

- 复用静态区时保留 [ports.svh](field/rtl/ports.svh)、顶层 `user_top`、250 MHz 时钟、双向 512 位流、32 位 AXI-Lite 和 IRQ0。只做开发、仿真或实现时保持硬件原状。
- 上板先运行 `lspci -Dnn -d 10ee:903f`，按实物、插槽及直通映射选定 `BDF`。用 `sudo python3 -B lab.py status --bdf "$BDF"` 只读检查。PCI ID 和版本标记还需与部署清单、当次启动记录相互印证。
- 仅在已确认独占、匹配的 Stage 1 处于等待状态且本次启动尚未尝试发送时，发送一次对应的 `vu13p_tandem2.bit`。Design Switch=1 时保留运行中的应用。版本未知、配置中断或结果不明时只读诊断，勿重发。重配 Stage 1、写 Flash 和重启主机都需要对应的明确授权。
- 汇报实际完成的步骤和未验证项。操作过板卡时注明 BDF、应用、驱动参数、Design Switch、事件或 DMA 计数及最终状态。
