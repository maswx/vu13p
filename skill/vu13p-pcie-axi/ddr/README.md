# VU13P DDR0 开发指南

先读[快速设计自己的 Stage 2](quickstart.md)，可直接运行 FIR，再按补丁增加灰度反相。使用 `python3 lab.py guide 主题` 单独查看下面各节。使用 `python3 lab.py guide validation` 查看[发行摘要和验收范围](validation.md)，用 `python3 lab.py guide adi` 查看[ADI 源码和许可](adi.md)。

## stage2  初始化与数据通路

在仓库根目录执行。安装到 Codex 后 `SKILL` 也可以指向安装目录。

```bash
SKILL="$PWD/skill/vu13p-pcie-axi"
python3 "$SKILL/lab.py" verify &&
python3 "$SKILL/lab.py" init ../vu13p-lab &&
cd ../vu13p-lab
```

默认目标为 `xcvu13p-fhgb2104-2L-e`。本指南将 Flash 全片启动配置称为 Stage 1，将可替换的用户分区称为 Stage 2。采用 [AMD DFX over PCIe](https://docs.amd.com/r/en-US/pg195-pcie-dma/Tandem-Configuration)，上电进入完整设计，FIR 已可运行。没有 Tandem 首次下载步骤。全片启动时间可能超过主机的快速枚举窗口，现场需验证冷启动枚举。

```mermaid
flowchart LR
    H["Linux 主机"]
    subgraph P["Stage 1 固定平台"]
        X["PCIe XDMA"]
        C["AXI-Lite 控制桥"]
        N["AXI SmartConnect<br/>两个入口，一个出口"]
        M["MIG DDR0<br/>4 GiB"]
    end
    subgraph U["Stage 2 用户逻辑"]
        A["描述符 / IRQ0"]
        R["ADI 读 DMAC"]
        K["AXI-Stream 算法"]
        W["ADI 写 DMAC"]
    end
    H <-->|"PCIe"| X
    X <-->|"S00 · AXI4 512 bit"| N
    N <-->|"M00 · AXI4 512 bit"| M
    X -->|"BAR0"| C
    C -->|"AXI-Lite 32 bit"| A
    A -->|"IRQ0"| X
    A -->|"读地址与长度"| R
    A -->|"写地址与长度"| W
    N <-->|"S01 · AR/R 128 bit"| R
    R --> K --> W
    W <-->|"S01 · AW/W/B 128 bit"| N
```

S01 的读写通道属于同一组 AXI4 信号。配置寄存器、内存传输和帧中断在 Linux 上分别对应 `_user`、`_h2c_0` / `_c2h_0` 和 `_events_0` 节点。

原工程参考 `prj/02_pcie_ddr4x4/tcl/system.tcl`、`xdc/ddr4_64/ddr4_c0.xdc` 和 `prj/07_pcie_ddr4_dma`。仅接 DDR0，4 颗 MT40A512M16HA-083E，64 位总线，400 MHz 参考时钟，1600 MT/s，UI 200 MHz。XDMA 和用户分区同为 250 MHz。这里的内存 NoC 用可编程逻辑中的 AXI SmartConnect 实现，处理 2 入 1 出仲裁、位宽转换和 UI 跨时钟域。两个入口分别经 AXI Register Slice 跨越两条 SLR 边界。详见[互连和 MIG 配置](tcl/memory.tcl)。

## rtl  编写应用与配置缓冲区

固定边界为 [user_top 端口](rtl/ports.svh)。平台提供 AXI-Lite master，用户区作为 slave。平台的 S01 是单 ID 的 AXI4 slave，用户区作为 master，可发 INCR 读写。使用 32 位字节地址、128 位数据和 16 位 WSTRB。DDR0 范围是 `0x00000000..0xffffffff`，与 XDMA 设备偏移一致。请使用设备偏移，禁止传入主机物理地址。BAR0 偏移属于独立地址空间。

| 示例 / 宏 | ID | 输入与输出 |
|---|---|---|
| fir / 默认 | `46495233` | 有符号小端 PCM16，每帧零初值，`(x[n]+2*x[n-1]+x[n-2]) >> 2`，算术右移 |
| difference / DIFFERENCE | `44494631` | PCM16 一阶差分，`(x[n]-x[n-1]) >> 1` |
| magnitude / MAGNITUDE | `41425331` | PCM16 全波整流，−32768 饱和到 32767 |
| threshold / THRESHOLD | `42494e38` | 无文件头的 8 位灰度，像素大于等于阈值时输出 255，否则为 0 |

每帧 16 B 到 16 MiB，长度为 16 B 的整数倍。地址 256 B 对齐。输入区默认 `0x00100000`，输出区默认 `0x02000000`，每个区间按当前帧长划分。两个区间不可重叠或回绕。互连不提供内存保护，主机和用户算法必须独占所分配的区间。

| BAR0 偏移 | 访问 | 定义 |
|---|---|---|
| 0x00 | R | 应用 ID |
| 0x04 | R | 位 0 至 6 依次为 busy、IRQ 请求、错误、收到 XDMA ACK、DDR 校准、链路、MSI 使能 |
| 0x08 | W | 写 1 提交，写 2 表示软件已服务 IRQ。复位后先等 0x04 为 0x70 |
| 0x0c | R | 成功帧数，32 位回绕 |
| 0x10, 0x14 | RW | 输入、输出 DDR0 字节地址 |
| 0x18, 0x1c | RW | 字节数、算法参数。二值化使用参数低 8 位，默认 128 |
| 0x20 | R | 硬件 ACK 计数，每个请求只计一次 |
| 0xff000 | R | 静态平台标识 `0x44445230` |
| 0xff004 | RW | 静态区控制。位 0 至 5 为隔离、用户复位已释放、允许隔离、DDR 校准、链路、MSI。仅由加载器写入 |

Stage 2 内的[寄存器与调度器](examples/user_top.sv)在空闲时接受一帧。两个[ADI 通道](examples/dmac_channel.sv)固定为非循环模式，均设置 X_LENGTH 为字节数减一，TLAST 使能，最大突发 256 B。输入走 AR/R，输出走 AW/W/B。读写均返回 EOT 后通知主机，最后一个 B 响应之前不会报告成功。硬件 ACK 与软件服务均完成才撤销请求。错误也发一次 IRQ，置错误位且成功帧数不变，主机应丢弃输出。下一次接受启动时清除错误。繁忙或中断未处理时禁止改写描述符。有关 ADI 版本与许可见[依赖说明](adi.md)。

## sim  仿真与验证

```bash
python3 lab.py sim
python3 lab.py sim --all --sim xsim
python3 lab.py sim --example threshold --sim vcs
```

仿真读取工作区 `myip/rtl` 和 `myip/tb.sv`，包含实际 ADI DMAC 和静态控制桥。内存使用 AXI 响应模型，PCIe、DDR PHY、跨时钟互连和 Linux 中断需要另外验证。测试覆盖跨 4 KiB 帧、短突发、背压、延迟写响应、越界或重叠、读写错误、双向中断确认和分区隔离。验收要求工具成功退出且日志有 PASS。日志位于 `build/sim`。

## build  复用静态区

```bash
python3 lab.py build edge_v1 --example difference &&
python3 lab.py verify --name edge_v1 --rtl myip/rtl --define DIFFERENCE &&
python3 lab.py report build/ddr/edge_v1
```

Vivado 2025.2 对 `myip/rtl` 做 OOC 综合，将 `user.dcp` 装入锁定的 `xdma_app_i`，经布线、时序、DRC、`pr_verify -full_check` 后生成局部 `stage2.bit`。新版本必须换名。保留 `impl.log`、`timing.rpt`、`route.rpt`、`drc.rpt`。默认 `verify` 检查镜像，附加 `--rtl` 才比较当前源码。现场部署摘要取自受信记录，不要用任意工作区的自算值作为放行依据。

## drivers  安装定向驱动

先运行 `lspci -Dnn -d 10ee:903f`，按实物和插槽确认 BDF，交叉检查部署记录和 [tag](validation.md)。构建使用原工程的固定版本 [Xilinx dma_ip_drivers](https://github.com/Xilinx/dma_ip_drivers/tree/a918c5196a09f95756af244a607d543d9dce5bfb)，需要内核开发包、编译工具以及该提交的 Git 工作树。以下 `DRIVER_SRC` 是驱动源码根目录，`BDF` 是完整 PCI 地址，`BASE` 是部署记录中的清单摘要。

```bash
python3 -B field/host/drivers.py --source "$DRIVER_SRC" --out build/drivers --bdf "$BDF"
sudo python3 -B lab.py status --bdf "$BDF" --expect --base-sha256 "$BASE"
```

只有状态匹配、设备未绑定、没有冲突驱动且获准加载时才运行以下命令。已在用匹配驱动时跳过。XDMA 使用单向量 MSI 中断模式。XVSEC 只在需要通过 MCAP 更新分区时加载。

```bash
sudo insmod build/drivers/xdma.ko interrupt_mode=1 poll_mode=0
sudo udevadm settle
```

## run  从上位机验收

确认当前应用 ID。运行会覆盖所选 DDR0 输入和输出范围。先关闭其他 DMA 和用户中断测试。主机程序按 BDF 解析设备节点，检查 BAR、引擎模式、DDR 校准和空闲状态。每帧执行 H2C 写入、寄存器配置和读回、启动、等待 IRQ0、核对 ACK 与成功帧数、C2H 读回及逐字节参考比对。

```bash
sudo python3 -B lab.py run --bdf "$BDF" --example fir --size 4096 --frames 10
sudo python3 -B lab.py run --bdf "$BDF" --src 0x200000 --dst 0x4000000 --size 8208
```

若要检查字节序和 FIR 的移位规则，用一帧包含正负脉冲的数据。每个样本以小端有符号 16 位表示。以下命令在当前目录创建两个新文件。

```bash
python3 -c 'import struct; open("impulse.raw","xb").write(struct.pack("<8h",32767,0,0,0,-32768,0,0,0))' &&
sudo python3 -B lab.py run --bdf "$BDF" --base-sha256 "$BASE" --example fir \
    --input impulse.raw --output filtered.raw &&
sudo python3 -c 'import struct; print(struct.unpack("<8h",open("filtered.raw","rb").read()))'
```

预期输出为 `(8191, 16383, 8191, 0, -8192, -16384, -8192, 0)`。正脉冲峰值比负脉冲绝对值小 1，来自算术右移取整。

加载 threshold 分区后，可以用 `--example threshold --threshold 97 --input gray.raw --output binary.raw` 处理一幅灰度图。输入文件只包含像素，输出须为新文件，长度取自输入文件。主机代码见 [host.py](host.py)。

## load  加载另一个用户分区

保持 XDMA 绑定，确认所有用户已停用目标卡。先加载本卡的 XVSEC 模块并执行只读预检。以下示例从 FIR 切换到二值化应用。

```bash
sudo insmod build/drivers/xvsec.ko
sudo udevadm settle
sudo python3 -B lab.py load threshold --bdf "$BDF" --base-sha256 "$BASE"
```

确认允许更新且预检成功后执行一次。

```bash
sudo python3 -B lab.py load threshold --bdf "$BDF" --base-sha256 "$BASE" \
    --xvsecctl "$PWD/build/drivers/xvsecctl" --program &&
sudo python3 -B lab.py run --bdf "$BDF" --example threshold --frames 4 --threshold 97
```

控制桥保留 BAR0 最后 4 KiB。加载器确认状态为 `0x3e` 后请求隔离，屏蔽用户 AXI 握手和 IRQ，拉低用户复位，核对 `0x39`，再发局部 bit。成功后解除隔离并检查应用 ID。自定义分区必须仅在流水线清空、无在途 AXI 事务且 IRQ 已服务时置 `idle=1`。本平台的隔离由 BAR0 控制。刚从 Flash 启动时 MCAP Design Switch 可以为 0，此时静态区状态 `0x3e` 表示平台就绪，内置 FIR 已可用。若中途失败，不自动解除隔离或重发，先保留日志并恢复已知平台。

## boot  只下载 Stage 1 时如何使用

只想烧写平台并测试内置 FIR 时，单独下载 `stage1.zip` 即可。包内 `README.txt` 记录了与 bit 配套的标记和清单摘要。开发新分区、通过 MCAP 切换示例或执行 PR 校验时，使用完整技能按 stage2 一节初始化。下面是解包和校验命令。请从已核对的发行渠道获取压缩包，在空目录操作。

```bash
BASE=f03422c1ca46d8c3db071e2ebbe8067108a16de5d6d1b7b66f78b19ad2e24270
mkdir boot-lab &&
mkdir -p boot-lab/build/ddr &&
unzip stage1.zip -d boot-lab/build/ddr &&
cd boot-lab &&
(cd build/ddr && sha256sum -c stage1.sha256) &&
unzip build/ddr/sources.zip &&
python3 -B lab.py verify --stage1-only --base-sha256 "$BASE"
```

确认 `PASS DDR0 startup tag=56D4F108` 后，按 stage1 一节部署，按 drivers 一节加载驱动。仅启动包中没有两个 DCP，运行时必须显式提供 `--base-sha256`。当前镜像的 FIR 输入是小端有符号 PCM16。

```bash
sudo python3 -B lab.py run --bdf "$BDF" --base-sha256 "$BASE" --example fir --frames 4
```

## stage1  部署与维护

`assets/stage1.zip` 提供完整启动 bit。开发工作区还需同一发行版的静态 DCP、FIR 参考 DCP 和 Stage 2 包。先核对 [发布记录](validation.md)、板级接线、DDR0 型号、JTAG 与 PCIe 对应关系、Flash 模式和现有启动布局。部署会停卡。仅在明确授权、独占且完成数据保存后执行。目标为单颗 MT25QU02G、Master SPIx4、地址零直接启动。其他器件和多启动布局需要另外适配。

首次部署若尚未绑定驱动，可以跳过卸载。已加载时先卸载目标专用驱动。确认目标端点已解绑、无总线主控、无 BAR 或线缆占用，检查同机其他板卡不受影响。`SERIAL` 为 Digilent FT2232 USB 序列号，省略 Vivado 通道后缀 A。以下命令从工作区由普通用户执行，需要 Vivado 2025.2、hw_server 及可用的 `sudo -n` 权限。**省略第四个参数时写 Flash**。仅做断电失效的 SRAM 测试时附加 `sram`。

```bash
bash ddr/deploy.sh "$SERIAL" "$BDF" "$BASE"
```

脚本核对镜像、目标与启动模式后移除目标端点。Flash 模式先用 `write_cfgmem` 转换，连续两次读取涉及的 64 KiB 扇区，核对 JEDEC ID 为 `20 bb 22` 并比对原始数据，保留末扇区尾部。仅对 MCS 覆盖范围执行擦除、写入和校验，再独立读回逐字节比较、从 Flash 启动并定向重扫 PCI 总线。受影响扇区的原始备份和日志位于私有 `build/jtag-*` 目录，妥善留存。看到 `DDR0_DEPLOY_PASS` 且重扫的版本匹配后再按 drivers、run 验收。本板完整备份、写入、回读和启动共用约 27 分钟。运行时保持供电和 USB 连接，进度见脚本打印的 `jtag.out` 路径。不要在资源变动或设备状态不明时自动重试。

完成两份备份后，可以在工作区运行以下命令导出旧启动区的 MCS。`CAPTURE` 指含 `original-*.bin`、`confirm-*.bin` 和 `stage1.mcs` 的私有 JTAG 目录。该命令只写本地文件 `original.mcs`，不会访问板卡。备份仅覆盖这次写入涉及的扇区，可能含原有私有数据，不应加入发行包。

```bash
python3 -B -m ddr.flash backup "$CAPTURE" "$BASE"
```

重建平台时，先用 `init LAB --no-base` 建立独立开发目录，并在该目录运行以下命令。新平台有新 tag 和路由，旧工作区的分区不再兼容。

```bash
python3 lab.py base &&
python3 lab.py build difference --example difference &&
python3 lab.py build magnitude --example magnitude &&
python3 lab.py build threshold --example threshold &&
python3 lab.py package build/release
```

重新发布时将生成的四个 zip 放入技能的 `assets/`，将配套 `release.json` 放入 `ddr/`，一起提供本版源码、许可和 Tcl。用全新工作区重新校验。

## debug  先查哪一步

| 现象 | 检查 |
|---|---|
| 找不到 BDF | 先确认上电、JTAG 四个 SLR 的 DONE/EOS、上游端口和直通映射。完整镜像配置耗时较长，核实主机枚举时刻 |
| 标记不符 | 停止发送。核实实物、Flash 来源和受信清单。旧版 `5673EE6A` 走旧版指南 |
| 校准未完成 | 检查 DDR0 的 400 MHz 时钟、复位、MIG 参数和引脚。暂停 DMA |
| IRQ 超时 | 保留 BAR0 0x04、0x0c、0x20、Linux IRQ 和事件状态。区分仍在处理、缺少硬件 ACK 或主机未收到事件 |
| 数据不一致 | 检查字节序、区间、帧长、握手、TLAST 和跨帧历史。错误帧的输出区可能已被部分更新 |
| PR 或 MCAP 失败 | 对比 tag、base、module、接口和首次错误。保留隔离状态，不使用旧镜像或未签核结果覆盖 |
