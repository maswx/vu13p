---
name: vu13p-pcie-axi
description: 在 XCVU13P-FHGB2104 上使用固定的 XDMA AXI-MM、DDR0 和双入口 SmartConnect 开发 Stage 2 信号与图像加速器。支持 ADI AXI DMAC、AXI-Stream 算法、AXI-Lite 配置、帧中断、仿真、Vivado DFX、SPI Flash 部署和 Linux 上板验收。兼容旧版 Tandem 流工作区。
---

# VU13P DDR0 帧加速
第一次写算法先看[快速设计自己的 Stage 2](ddr/quickstart.md)，从 FIR 改成灰度反相，附可直接应用的补丁。

先检查工作区。存在 `lab.py`、`ddr/`、`myip/` 时直接继续。新工程从 FIR 开始。Linux 和 Python 3.6+ 即可校验、初始化和读取指南。

```bash
SKILL="${CODEX_HOME:-$HOME/.codex}/skills/vu13p-pcie-axi"
LAB="$PWD/vu13p-lab"
python3 "$SKILL/lab.py" verify &&
python3 "$SKILL/lab.py" init "$LAB" &&
cd "$LAB"
```

仅部署启动包时读 [boot 一节](ddr/README.md)，核对平台标记 `56D4F108` 和受信摘要。仅有源码时用 `init "$LAB" --no-base`。默认 Stage 1 是从 SPIx4 Flash 启动的完整 DFX 镜像，内含固定平台和首个 FIR 用户分区。后续替换 Stage 2 只发送通过 PR 校验的 `stage2.bit`。接口从平台视角为 AXI-Lite master、128 位 AXI4 slave 和 IRQ0。用户分区提供 AXI-Lite slave 和访问 DDR0 的 AXI4 master。

| 任务 | 入口 |
|---|---|
| 看架构、地址和寄存器 | 在工作区运行 `python3 lab.py guide`，按主题读取[指南](ddr/README.md)。分区边界见 [ports.svh](ddr/rtl/ports.svh) |
| 写算法 | 改 `myip/rtl/kernel.sv`、`myip/tb.sv` 和 `ddr/host.py` 参考模型。保留两路 ADI DMAC、帧握手和中断，修改算法时分配新 ID |
| 仿真、实现 | `python3 lab.py sim --all`，再用 Vivado 2025.2 运行 `python3 lab.py build app_v1`。检查布线、时序、DRC、PR 和源码摘要。开发命令离线执行 |
| 首次部署 | 先查[发布记录](ddr/validation.md)和 `guide stage1`。确认独占、BDF、线缆、Flash 器件和启动布局。获准部署后 `bash ddr/deploy.sh "$SERIAL" "$BDF" "$BASE"` 默认备份、写入、校验 Flash 并启动。仅临时加载时显式附加 `sram` |
| 运行 | 看 `guide drivers` 和 `guide run`，按 BDF 匹配驱动，`sudo python3 -B lab.py run --bdf "$BDF" --frames 4` 验收 FIR |
| 更换 Stage 2 | 看 `guide load`。确认空闲、平台标记和部署摘要。使用 `lab.py load` 隔离后通过 MCAP 更新。结果不明时停止写入，保留日志并检查隔离状态 |

## 兼容旧工程

旧工作区只有 `field/` 和 `myip/` 时使用该工作区原来的 `lab.py`。裸卡身份不明先只读检查 `lspci -Dnn -d 10ee:903f` 和 `sudo python3 -B lab.py status --bdf "$BDF"`。对明确使用 `5673EE6A`、LOOP、XOR1 或旧 TV3 的任务，在安装目录用 `python3 "$SKILL/lab.py" --stream init "$LAB"`，按[旧版指南](field/README.md)和[旧验收记录](field/validation.md)操作。两套静态区、接口和 bit 禁止混用。

汇报本次使用的 tag、BDF、应用 ID、帧数、中断和回读结果。区分仿真、实现、PR、Flash 回读、实际启动和上位机验收。只有明确授权维护时才能停卡、写 Flash 或重启主机。
