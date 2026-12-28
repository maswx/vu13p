# 发布基线与实板验收

本页记录随包 `assets/field-kit.zip` 的身份和验收范围。它可用于核对由**本版 Stage 1** 启动的板卡。其他部署应使用各自的基线、摘要和启动记录。命令和故障处理见[开发指南](README.md)。

## 上板前核对什么

| 项目 | 本版值 |
|---|---|
| FPGA | `xcvu13p-fhgb2104-2L-e`，参考板 IDCODE `04B51093` |
| 构建环境 | Vivado 2025.2 Build 6299465，XDMA 4.2，Tandem PCIe with Field Updates |
| PCI 功能 | `10ee:903f`，子系统 `10ee:0007`，类码 `070001`。Linux 可显示 `Serial controller` |
| PCIe 设计 | Gen3 ×16，64 位单向量 MSI，无 MSI-X。BAR0 1 MiB、BAR1 64 KiB，均为 32 位非预取窗口 |
| 版本 | MCAP v1，`tag=5673EE6A`。示例板 MCAP 在 `0x350`，脚本沿扩展能力链查找 |
| 用户分区 | `xdma_app_i`，250 MHz，单路 H2C、C2H，512 位流，32 位 AXI-Lite，IRQ0 |

### 文件摘要

`--base-sha256` 接受下表第一行，即清单文件本身的 SHA-256。工作区中的清单位于 `build/field/`。只有在确认部署的是这套文件时才使用该值。`python3 lab.py verify` 校验本地文件，板卡当前运行的版本还需通过 `status` 和部署记录核实。

| 文件 | SHA-256 |
|---|---|
| `base.sha256` | `9b16cd38c2c5583385c2c8210cf5571659ad3cd16b6b22bf32f30ef27e83c685` |
| `loop/vu13p_tandem1.bit` | `6d4a36fc47e1bb3b8f4c49f8b1d3b74d0f4bc39bba49a4d4e5e111591e836252` |
| `loop/vu13p_tandem2.bit` | `c86422f6ca30bd27ab91a10a8c787965e278492e6c6947fbbd764432330bfae8` |
| `xor_demo/vu13p_tandem2.bit` | `e3bb285bc147e0ab5f894338af05e80cc8e7a1a15a076f4687d008be8dae21ab` |
| `xor_demo/module.sha256` | `17ec198f4019be3d9771ae92d340c0756d1f4391780d34416a3c43a6e9cd7232` |
| `assets/field-kit.zip` | `9850512edde59d45a405262e55d15c2ea44b063b1051baa616fe4d358714f736` |

### 如何判断能否加载

| 读到的状态 | 操作 |
|---|---|
| `PASS waiting tag=5673EE6A` | 确认本次启动来源、清单和独占权，检查未发生过 Stage 2 发送。初次获取 MCAP 前 IDCODE 可为 0 |
| `PASS running tag=5673EE6A` | Design Switch=1。核对已加载的应用和驱动，跳过发送。该标记标识平台，无法区分 LOOP 和 XOR1 |
| 标记不符、MCAP 有错、启动历史不清或发送结果不明 | 保留状态和日志，停止配置。换用匹配的开发包或在授权维护窗口恢复已知 Stage 1 |

## 实板结果

2026-12-29，参考板在系统重启后从已固化的 Stage 1 进入等待状态。通过 MCAP 一次加载 `xor_demo`，MCAP 控制从 `0` 变为 `0x1000`，状态为 `0x4`。卸下 XVSEC，加载按 BDF 限定的 XDMA，读回 VU13 和 XOR1 ID `0x584F5231`。

**本次环境**使用 Linux `4.18.0-553.78.1.el8_10.x86_64` 和 [Xilinx 驱动源](https://github.com/Xilinx/dma_ip_drivers/tree/a918c5196a09f95756af244a607d543d9dce5bfb)。来宾系统中目标为 `0000:1b:00.0`、`/dev/xdma0`、IRQ 85。另一张卡 `0000:13:00.0` 的 ID 为 `10ee:9048`，未参与。BDF、设备序号和 IRQ 都可能随机器和启动变化。

### 中断模式

XDMA 参数为 `interrupt_mode=1 poll_mode=0`。AXI-Lite 写入、读回、预览与恢复通过。以下是 [check.py](host/check.py) 各阶段的累计计数，用户中断和 DMA 分开执行。

| 测试 | Linux IRQ 85 | 硬件 ACK | 输出 TLAST |
|---|---:|---:|---:|
| 单次用户 MSI | 0 → 1 | 0 → 1 | 0 |
| 连续 100 次用户 MSI | 1 → 101 | 1 → 101 | 0 |
| DMA 10 × 4096 B | 101 → 111 | 101 | 0 → 10 |
| DMA 4 × 64 B | 111 → 115 | 101 | 10 → 14 |
| DMA 4 × 65536 B | 115 → 119 | 101 | 14 → 18 |
| DMA 后再测 100 次用户 MSI | 119 → 219 | 101 → 201 | 18 |
| 连续 10,000 次用户 MSI | 219 → 10,219 | 201 → 10,201 | 18 |

- **用户 MSI 10,201 / 10,201 通过**。逐次确认硬件 ACK 加一、Linux IRQ 增加、`events_0` 读到 1，软件服务后请求撤销。每次只挂起一个请求。未观察到漏报或重复。结束时 `unhandled=0`，无待处理事件。
- **中断模式 DMA 18 / 18 帧通过**。每方向 303,360 B，逐帧核对随机输入与掩码 `0x01220344` 的 XOR 结果、长度和 TLAST。此次 DMA 另产生 18 次 IRQ。共用向量时应分段计数，不假设每次 DMA 的 IRQ 数固定。
- **测试结束状态**为 Design Switch=1，XOR1 和定向 XDMA 保持运行，两个 DMA 引擎空闲，BAR0+0x04 为 `0x0b`，掩码已恢复。此次没有写入 Flash。后续使用前请重新读取状态。

此前同一示例在 `poll_mode=1` 下也通过上述 18 帧 DMA。重启前曾出现中断模式 DMA 超时、用户 IRQ 有硬件 ACK 但 Linux 无计数的现象。重启后的本轮未复现，原故障原因未确定。

## 仿真与实现范围

使用 XSim 2025.2 和 VCS X-2025.06-SP1 验证过 LOOP、XOR1 和 [ADD1 补丁](examples/add1.patch)。覆盖 256 拍连续传输、64 种尾拍长度、背压、复位、AXI-Lite 和 IRQ。只有 XOR1 做过上述实板验收。随包提供 LOOP 和 XOR1 的镜像，ADD1 需另行构建。

| 实现 | WNS | WHS | 已布线 / 可布线 | 用户 LUT / FF | PR 校验 |
|---|---:|---:|---:|---:|---|
| LOOP | +0.008 ns | +0.010 ns | 99,107 / 99,107 | 711 / 1,347 | 基准 |
| XOR1 | +0.008 ns | +0.003 ns | 99,118 / 99,118 | 962 / 1,351 | 通过 |
| ADD1 | +0.008 ns | +0.010 ns | 99,694 / 99,694 | 709 / 1,351 | 通过 |

三份实现的路由错误和未约束内部端点均为 0。最终 DRC 均无 Error 或 Critical Warning，已知提示包括 REQP-1858、RTSTAT-10、HDPRA-60。XOR1 和 ADD1 与 LOOP 执行了 `pr_verify -full_check`。时序裕量很小，改动后须按本次实现报告重新签核。
