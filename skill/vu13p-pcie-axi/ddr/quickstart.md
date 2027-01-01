# 快速设计自己的 Stage 2

如果只想加一种等长的滤波或像素运算，先改工作区的 **`myip/rtl/kernel.sv`**。两个 ADI DMAC、DDR0 读写、AXI-Lite 寄存器、IRQ0 和 PCIe 都已接好。下面从 FIR 出发，做一个能由主机调用的灰度反相模块 INV8。

本教程已在 `56D4F108` 上完成[实板验证](validation.md)。按补丁生成的 INV8 经 PCIe 加载后，主机逐字节核对了全部 256 个灰度值。练习只更新 Stage 2，Flash 里的 FIR 保持不变。

## 1. 建立独立工作区并跑通 FIR

从仓库根目录执行。安装技能后，也可将 `SKILL` 设为 `$HOME/.codex/skills/vu13p-pcie-axi`。命令需要 Python 3.6+，仿真需要 XSim 或 VCS，实现需要 Vivado 2025.2 和器件许可。

```bash
SKILL="$PWD/skill/vu13p-pcie-axi"
LAB="$PWD/../vu13p-invert"
python3 "$SKILL/lab.py" init "$LAB" &&
cd "$LAB" &&
python3 lab.py verify --name fir --rtl myip/rtl &&
python3 lab.py sim
```

如果只想仿真，可以选择下面这组命令。它不解包镜像和检查点，直接运行源码仿真，省略上面的 `verify`。后续要实现时再用完整开发包新建工作区，把改动移到新目录。

```bash
SKILL="$PWD/skill/vu13p-pcie-axi"
LAB="$PWD/../vu13p-sim"
python3 "$SKILL/lab.py" init "$LAB" --no-base &&
cd "$LAB" &&
python3 lab.py sim
```

两种方式在仿真末尾都应看到 `PASS frames=6 irq=14 bursts=52`。其中 6 帧成功，另外 8 个故障用例也产生设备通知。以上操作均不访问板卡。

| 工作区文件 | 修改时机 |
|---|---|
| `myip/rtl/kernel.sv` | 同拍组合运算、模块 ID、系数或像素映射 |
| `myip/rtl/user_top.sv` | 插入有延迟的 AXI-Stream 模块、扩展寄存器、增加行缓存 |
| `myip/rtl/dmac_channel.sv` | 需要改变 ADI DMAC 的字宽、突发或调度方式时 |
| `myip/tb.sv`、`ddr/host.py` | 与算法一起更新仿真期望、应用 ID、上位机参考模型 |
| `ddr/rtl/ports.svh`、`build/ddr/locked.dcp` | 固定分区接口和已锁定平台，开发新算法时保持原样 |

## 2. 理解一帧怎样通过算法

```text
输入区 ── 读 DMAC ──► [ beat / valid / ready / last ]
                                      │
                           kernel + 输出寄存器
                                      │
输出区 ◄── 写 DMAC ◄── [ filtered / filtered_valid / downstream_ready / filtered_last ]
```

每拍 128 位。字节 0 在最低 8 位，PCM16 的第一个有符号样本在最低 16 位。FIR 每拍算 8 个样本，灰度算法算 16 个像素。`history[31:16]` 是上一拍的最后一个 PCM16 样本，`history[15:0]` 是倒数第二个。帧首两个历史值为 0。一次 AXI 突发可能只覆盖帧的一部分，**不能见到 RLAST 就清历史**。算法用 AXI-Stream 的 TLAST 判帧尾。

读写 DMAC 分别使用 `mem_ar*/mem_r*` 和 `mem_aw*/mem_w*/mem_b*`，共享一个 AXI4 口。主机负责写输入区和读输出区。每次只提交一帧，源和目的可以移动，两个区间必须分开。地址按 256 字节对齐，帧长按 16 字节对齐，范围为 16 B 到 16 MiB。帧尾不足 16 B 时在主机补齐，回读后按原始长度裁剪。

## 3. 增加灰度反相

对灰度字节 `p`，输出为 `255 - p`。一拍内 16 个字节可以并行按位取反。新增分支位于 `kernel.sv` 原来首个 THRESHOLD 条件之前。

```systemverilog
`ifdef INVERT
    assign app_id = 32'h494e5638;  // INV8
    assign processed = ~beat;
`elsif THRESHOLD
    // 保留原有的 THRESHOLD 分支和其余逻辑
```

在全新工作区执行配套[补丁](examples/invert.patch)即可一次完成 RTL、测试台和主机模型的修改。若已手工编辑，请逐项比对补丁，避免重复应用。

```bash
patch --dry-run -p1 --fuzz=0 -i ddr/examples/invert.patch &&
patch -p1 --fuzz=0 -i ddr/examples/invert.patch &&
python3 lab.py sim --define INVERT
```

看到 `name=custom_invert define=INVERT` 后，检查 `build/sim/custom_invert-*/sim.log` 中的 PASS。测试台用算术减法验证按位取反，并检查 `0x494e5638`。主机模型按字节计算 `255-pixel`。设计其他算法时也要分配独立 ID，避免主机把错误的格式写入当前应用。用 `python3 lab.py sim --all` 复测四个标准算法，自定义宏用 `--define` 单独测试。

## 4. 编译并检查局部 bit

```bash
python3 lab.py build invert --define INVERT &&
python3 lab.py verify --name invert --rtl myip/rtl --define INVERT &&
python3 lab.py report build/ddr/invert
```

仿真、构建和源码校验必须使用相同宏。每次构建使用新目录名。实现会复用 `locked.dcp` 并以 FIR 为参考执行 `pr_verify -full_check`。核对签核记录和 `stage2.bit` 摘要。没有生成有效 `module.sha256` 时不要加载。更换 Stage 2 无需重新烧写 Flash。

## 5. 加载并核对 256 个像素

先按[平台指南](README.md)核对实际 BDF、发布摘要、DDR0 校准和目标驱动。以下假设板上已部署匹配的 DDR0 平台，XDMA 和按 BDF 限定的 XVSEC 已就绪。将 `BDF`、`BASE` 设为现场记录中的完整 BDF 和 `base.sha256` 文件本身的 SHA-256。示例中的 tag `56D4F108` 和摘要只适用于[本次发布](validation.md)，请自行替换现场 PCI 地址。

```bash
lspci -Dnn -d 10ee:903f
BDF=0000:1b:00.0
BASE=f03422c1ca46d8c3db071e2ebbe8067108a16de5d6d1b7b66f78b19ad2e24270
sudo python3 -B lab.py status --bdf "$BDF" --expect --base-sha256 "$BASE" &&
sudo python3 -B lab.py load invert --bdf "$BDF" --base-sha256 "$BASE"
```

确认独占、无传输、允许更换应用后再执行下面的加载。失败时保留状态和日志，停止发送。

```bash
sudo python3 -B lab.py load invert --bdf "$BDF" --base-sha256 "$BASE" \
    --xvsecctl "$PWD/build/drivers/xvsecctl" --program
```

在新文件上执行下面的检查。输入依次为 0 到 255，输出应依次为 255 到 0，包含两个端点。

```bash
python3 -c 'open("ramp.raw","xb").write(bytes(range(256)))' &&
sudo python3 -B lab.py run --bdf "$BDF" --example invert \
    --src 0x100000 --dst 0x2000000 --input ramp.raw --output result.raw &&
sudo python3 -c 'assert open("result.raw","rb").read() == bytes(reversed(range(256)))'
```

完成练习后，用 `lab.py load fir` 代替上面的 `lab.py load invert`，保留相同的 BDF、摘要、XVSEC 工具和 `--program` 选项，可以恢复 FIR。载入局部镜像只改变当前运行的分区，下一次从 Flash 启动也会恢复内置 FIR。

## 接入多拍 AXI-Stream 模块

把新模块放入 `myip/rtl/`，保持顶层为 `user_top`。在 `user_top.sv` 中替换 `kernel datapath`、`assign ready` 和紧随其后的输出寄存器逻辑。把 `filtered`、`filtered_valid`、`filtered_last` 从 `reg` 改为 `wire`，由新模块驱动。典型连接如下。

```systemverilog
assign app_id = 32'h4d593031;  // MY01
my_axis_filter filter_i (
    .aclk(clk), .aresetn(resetn), .param0(param0),
    .s_axis_tdata(beat), .s_axis_tvalid(valid),
    .s_axis_tready(ready), .s_axis_tlast(last),
    .m_axis_tdata(filtered), .m_axis_tvalid(filtered_valid),
    .m_axis_tready(downstream_ready), .m_axis_tlast(filtered_last)
);
```

- 只有 `TVALID && TREADY` 时才消耗样本或移动行列计数。输出暂停时保持数据、TLAST 和 TVALID 不变。
- 将 TLAST 与数据一起送过全部流水级。最后一拍输出没有被接收时不能清除有效位。复位时清空全部流水级和跨帧状态。
- 当前写 DMAC 的字节数等于输入长度。降采样、裁剪或变长压缩需要单独计算写长度，扩展缓冲区检查和主机回读长度，验证最后一个写响应与中断的先后次序。
- 二维卷积还需要图像宽度、行缓存和边缘规则。帧尾 TLAST 只表示整帧结束，行尾由已握手的像素数决定。
- 要直连 AXI4 master 时，可以替换整个用户逻辑，遵守[分区端口](rtl/ports.svh)及[空闲和隔离协议](README.md)。所有在途事务、流水数据和 IRQ 都已处理完才能置 `idle`。
