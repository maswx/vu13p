# VU13P Stage 2 开发指南

本指南适用于 `xcvu13p-fhgb2104-2L-e` 和旧版 Tandem PCIe with Field Updates。安装目录下的命令加上 `--stream` 可选用该流程。进入旧版独立工作区后直接用 `python3 lab.py`。DDR0 平台 `56D4F108` 请使用安装目录中的 `python3 lab.py guide quickstart`。

上电时 Stage 1 建立 PCIe 链路并提供 MCAP。首次加载与它配套的 Stage 2 后才能使用 XDMA 和用户逻辑。正常开发只需修改用户分区。

| 目标 | 按顺序查阅 `python3 lab.py guide 主题` |
|---|---|
| 第一次使用，运行 XOR1 | `stage2` → `stage2-sim` |
| 替换算法，生成自己的镜像 | `stage2-rtl` → `stage2-sim` → `stage2-build` |
| 上板或接手一张已运行的板卡 | `drivers` → 按状态选择 `stage2-load` 或 `stage2-test` |
| 查找故障 | `stage2-debug` |
| 识别旧基线、重建静态区或维护启动方式 | `projects`、`platform`、`stage1`、`stage1-flash` |

示例使用 Linux 和 Bash。`python3 lab.py guide` 列出主题，`python3 lab.py guide stage2` 只显示入门步骤。发布文件的摘要、签核结果和 MSI 计数见[实板记录](validation.md)。

## stage2  建立工作区，选择配套基线

### 先确认环境

| 操作 | 需要的工具 | 是否访问板卡 |
|---|---|---|
| 初始化、校验、看指南 | Python 3.6+ 标准库，完整技能目录 | 否 |
| 仿真 | XSim 的 `xvlog`、`xelab`、`xsim`，或 VCS 的 `vcs` | 否 |
| 编译 Stage 2 | Vivado 2025.2、器件支持与许可、匹配的锁定基线 | 否 |
| 主机验收 | Linux、pciutils、可访问目标的权限、对应内核的驱动 | 是 |

### 新建一个默认工作区

在仓库根目录运行。若已安装到 Codex，可在开发目录中将前两行分别改为 `SKILL="${CODEX_HOME:-$HOME/.codex}/skills/vu13p-pcie-axi"` 和 `LAB="$PWD/vu13p-stream"`。`LAB` 须指向技能目录外尚不存在的路径。已有工作区直接进入该目录。

```bash
SKILL="$PWD/skill/vu13p-pcie-axi"
LAB="$(dirname "$PWD")/vu13p-stream"
python3 "$SKILL/lab.py" --stream verify &&
python3 "$SKILL/lab.py" --stream init "$LAB" &&
cd "$LAB" &&
python3 lab.py verify --name xor_demo --rtl myip/rtl
```

依次看到 `PASS base.sha256`、`Ready` 和 `PASS current RTL and macro match xor_demo`，说明初始源码与随包 XOR1 一致。后续命令都从工作区根目录执行。无需初始化仓库子模块，也无需先装驱动。

| 路径 | 用途 |
|---|---|
| `myip/rtl/user_top.sv` | 用户模块，从 XOR1 开始修改 |
| `myip/tb.sv` | 对应测试台，按字节计算预期结果 |
| `field/host/check.py` | 示例主机程序，包含应用 ID、寄存器预期值和数据模型 |
| `field/rtl/ports.svh`、`build/field/locked.dcp` | 固定接口和已锁定的静态区，复用基线时保持原样 |
| `build/field/loop/`、`build/field/xor_demo/` | 随包的回环和异或示例。修改源码不会改变这两个目录 |
| `build/sim/`、`build/field/自定义名称/` | 新仿真日志和本次构建生成的文件 |

直接运行 `python3 lab.py sim` 开始仿真。若要试用已编译的 XOR1，无需再次实现，先看 `guide drivers`。`init` 会复制工作区脚本，更新技能后不会覆盖已有工作区的修改。

### 使用其他部署包或暂时没有基线

以下方案替代默认初始化。先设置上面的 `SKILL` 和 `LAB`，不要先建默认工作区。`KIT` 指向含 `base.sha256` 的目录，`BASE` 来自该次部署保存的可信清单摘要。自有开发包需与本技能的器件、Vivado 版本和接口一致。

- 已有部署包。执行 `python3 "$SKILL/lab.py" --stream init "$LAB" --kit "$KIT" --base-sha256 "$BASE"`，然后进入 `"$LAB"`。仅导入基线文件，随后自行编译用户模块。
- 仅有源码。执行 `python3 "$SKILL/lab.py" --stream init "$LAB" --no-base`，进入工作区即可仿真。拿到开发包后运行 `python3 lab.py import-base --kit "$KIT" --base-sha256 "$BASE"`。目标 `build/field` 须尚不存在。
- 只有一份来源不明的 bit 文件。先离线开发，按 `guide projects` 确认平台来源。生成配套 Stage 2 需要原有锁定检查点和参考实现。

## stage2-rtl  编写 user_top

修改 `myip/rtl/user_top.sv`。保留顶层名 `user_top` 和对 [ports.svh](rtl/ports.svh) 的 include。测试台放在 `myip/tb.sv`。静态顶层 [static.sv](rtl/static.sv) 将用户分区实例化为 `xdma_app_i`。端口、时钟、复位和引脚随基线锁定。

| 接口 | 使用方法 |
|---|---|
| `clk`、`resetn` | 单时钟 250 MHz，周期 4 ns。复位低有效，清除输出有效位、未配对的写请求、响应和 IRQ 状态。等 XDMA 复位释放后才收发 |
| `h2c_*` | 主机发往 FPGA。`valid && ready` 时接收，512 位数据，每拍 64 字节。`keep[0]` 对应 `data[7:0]`。包尾由 `last` 指示 |
| `c2h_*` | FPGA 回送主机。`valid && !ready` 时保持数据、keep、last 和 valid。非尾拍 keep 全 1，尾拍从低位连续使能实际字节。只在握手时推进 |
| AXI4-Lite | BAR0 为 1 MiB，字节地址低 20 位，32 位数据按 4 字节对齐。AW 和 W 必须可独立接受，按 WSTRB 写入。B 和 R 响应保持到握手。BAR1 的 64 KiB 留给 XDMA |
| `link_up`、`msi_enable`、`irq_req/irq_ack` | 用户 IRQ0。示例仅在链路和 MSI 已使能时触发，保持请求直到收到硬件 ACK 且软件已服务。连续事件请排队或计数 |

### 修改示例

默认 XOR1 把每拍拆成 16 个小端 32 位字，各自与 BAR0+0x10 的掩码异或。`0x11223344 ^ 0x01220344 = 0x10003000`。先写掩码，在一包传输完成前不要修改。`LOOPBACK` 宏改为原样返回。两者都保留 keep 和 last。

从 [user_top.sv](examples/user_top.sv) 的 `transformed` 开始，保留后面的两项缓存就可更换单拍算法。例如逐字加一可按下列形式实现，字间不会进位。

```systemverilog
wire [511:0] transformed;
for (genvar lane=0; lane<16; lane++) begin : add_lane
    assign transformed[lane*32+:32] = h2c_data[lane*32+:32] + 32'd1;
end
```

若手动修改，在默认分支替换 `transformed`，将 `MODULE_ID` 改为 `32'h41444431`（ADD1），`preview` 改为 `operand + 32'd1`。同步调整测试台 `golden()`、读回检查和主机模型。按小端解释，尾字仅低 k 个字节有效时，结果等于 `(x+1) mod 2^(8k)`，keep 和 last 不变。测试台包含相邻两字 `[0xffffffff, 0] → [0, 1]` 和全 FF 的短尾，只比较 keep 选中的字节。

可直接检查 [ADD1 补丁](examples/add1.patch) 的三处改动。在**刚初始化、还没手改**的工作区根目录用 GNU patch 试做。补丁会改动当前工作区的用户 RTL、测试台和主机测试，保留随包基线及原版镜像。

```bash
(
    set -eu
    patch --batch --forward --fuzz=0 --dry-run -p1 -i field/examples/add1.patch
    patch --batch --forward --fuzz=0 -p1 -i field/examples/add1.patch
    python3 lab.py sim add_v1
    python3 lab.py build add_v1
    python3 lab.py report build/field/add_v1
    python3 lab.py verify --name add_v1 --rtl myip/rtl
)
```

仅仿真时执行到 `sim add_v1` 即可。要生成镜像还需要 Vivado 和基线。上板时在 `guide stage2-load` 中设 `NAME=add_v1`，在 `guide stage2-test` 中用补丁更新后的 `check.py` 和 `IMAGE=add1`。原版 `xor_demo` 始终是 XOR1，修改源码不会更新它。

不能停顿的流水线先预留输出 FIFO 容量，长度变化时重算输出 keep 和 last，主机提前提交匹配长度的 C2H。只做寄存器时保留 AXI-Lite 应答，将未实现的 H2C ready、C2H valid 和 IRQ 拉低，主机跳过相应测试。

### LOOP 与 XOR1 的 BAR0

| 字节偏移 | 访问 | 定义 |
|---|---|---|
| 0x00 | R | `0x56553133`，ASCII VU13。应用标识，接管前不可读 |
| 0x04 | R | bit 0 至 3 分别为 link_up、msi_enable、irq_req、上次请求已获 ACK |
| 0x08 | W | 写 1 触发一次，写 2 表示软件已服务。请求未完成时忽略第二次触发 |
| 0x0c | R | 已确认的用户请求数，32 位回绕 |
| 0x10 | RW | 操作数或掩码，支持字节写 |
| 0x14 | R | LOOP 读原操作数，XOR1 读按位取反值 |
| 0x18 | R | `0x4c4f4f50` 为 LOOP，`0x584f5231` 为 XOR1 |
| 0x1c | R | C2H 尾拍完成握手的次数，32 位回绕。主机仍须等待 DMA 完成 |

其他偏移读零，写入忽略。示例地址约定可在自有模块中修改。原版 `check.py` 只支持 LOOP 和 XOR1，应用补丁后也支持 ADD1。

## stage2-sim  仿真用户 RTL

不需要板卡、DCP、驱动或 root。新项目已复制好示例。以下选一个入口，仿真顶层为 `tb`。

```bash
python3 lab.py sim dev                   # 自动选择，优先 XSim
python3 lab.py sim dev --sim vcs
make -C field sim-user NAME=dev SIM=xsim # 当前 myip
make -C field sim SIM=vcs               # 仅回归 field/examples 中的 LOOP 与 XOR
```

每次独立输出至 `build/sim/名字-随机后缀/`，终端打印实际源码、宏和日志路径。检查 `compile.log`、XSim 的 `elaborate.log`、`sim.log`。随包测试台正常结束时输出 `PASS AXI-Lite, 512-bit stream, 64 tail lengths, reset and IRQ`。替换测试台时保留顶层 `tb`，失败用 `$fatal`，成功时输出以 `PASS ` 开头的一行。

[参照测试台](sim/tb.sv) 检查 AW/W 三种先后次序、连续请求和 B/R 背压、字节写、跨 64 KiB 不别名、256 拍满速、所有 1 至 64 字节尾拍、随机停顿、复位打断、中断禁用与两种应答次序。它直接激励分区边界。PCIe 链路、Linux 驱动和真实中断须另行实测。修改流水线后相应改变测试台的延迟和吞吐假设。

仿真和综合都按文件名排序读取 RTL 目录第一层的 `*.sv` 和 `*.v`，头文件从 `field/rtl` 和用户 RTL 目录查找。自定义目录可同时给 `sim` 和 `build` 传 `--rtl "$PWD/app/rtl" --define LOOPBACK`，仿真另传 `--tb "$PWD/app/tb.sv"`。有包依赖、IP 核或额外约束时，同步更新 [仿真入口](flow.py) 和 [综合入口](tcl/user.tcl)，确认依赖可在新的工作区解析。

## stage2-build  编译和签核用户分区

工作区须已有匹配的 `build/field`。仿真通过后执行下列命令。示例名 `xor_v1` 可替换为自己的构建名。使用新名字，首字符为字母，其余字符可为字母、数字、下划线。`loop` 是平台初始实现，随包 `xor_demo` 是已编译模块。

```bash
python3 lab.py build xor_v1
python3 lab.py report build/field/xor_v1
python3 lab.py verify --name xor_v1 --rtl myip/rtl
```

单独运行 `verify` 校验基线和存在的随包 `xor_demo`，不判断当前源码是否已编译。`--name` 指定实际镜像，`--rtl` 还比对本层 RTL、头文件和宏。使用自定义宏时一并传 `--define`。测试台和另行接入的外部 IP 不在这项比对范围内。

Make 的编译入口为 `make -C field module NAME=xor_v1`，只核对已生成镜像时使用 `make -C field verify-module NAME=xor_v1`。两组命令选一组编译。`make -C field` 会改变工作目录，自定义 RTL、TB、OUT 和 KIT 时传绝对路径。用户实现时无需重建 XDMA IP 或 Stage 1。

[实现脚本](tcl/implement.tcl) 把 OOC 的 `user.dcp` 严格插入 `locked.dcp` 的 `xdma_app_i`，实现后与 `loop/routed.dcp` 执行 `pr_verify -full_check`。[镜像脚本](tcl/images.tcl) 复核 X0Y1、MCAP 版本、BAR 和 MSI 能力。检查下列结果再上板。

| 文件 | 通过条件 |
|---|---|
| `user.log`、`impl.log` | 确认 USER_RTL、宏、器件和实际源文件。找 ROUTE_PASS、PR_VERIFY_PASS、CAP_CHECK、IMAGES_PASS。遇 Error、Critical Warning 或意外裁剪先处理 |
| `timing.rpt` | WNS、WHS、脉宽裕量均非负，未约束内部端点为 0。核查例外，参考平台唯一无 input delay 的异步输入为 PERST# |
| `route.rpt`、`drc.rpt`、`utilization.rpt` | 全部可布线网络均完成，路由错误 0，无 DRC Error。审查其余告警位置及新增项，参照[验证记录](validation.md) |
| `signoff.json`、`module.sha256` | 记录模块名、RTL 摘要、宏、时序和 PR 验证。清单绑定基线摘要、签核记录与这一版 Stage 2。`report` 提取线索，`verify` 复算清单 |

本例用于首次接管的文件是 `build/field/xor_v1/vu13p_tandem2.bit`，上板时将 `NAME` 设为 `xor_v1`。保留基线、源码、测试、完整日志和摘要。不要把用户目录产生的 tandem1 副产物当作平台基线。构建失败时保留目录和第一条报错，新一轮换名。

## drivers  识别目标并准备 Linux 驱动

### 只读定位

从工作区根目录执行 `lspci -Dnn -d 10ee:903f`。用机箱插槽、设备清单或虚拟机直通映射核实目标。将第一列的完整 PCI 地址赋给 Bash 变量 `BDF`。例如，只有确认为 `0000:1b:00.0` 时才设 `BDF=0000:1b:00.0`。后续在同一个 Bash 会话使用该变量。

```bash
lspci -Dnnk -s "${BDF:?请先指定实物对应的完整 PCI 地址}"
readlink -f "/sys/bus/pci/devices/$BDF"
sudo python3 -B lab.py status --bdf "$BDF"
lsmod | grep -E '^(xvsec|xdma) ' || true
```

核对[平台身份](validation.md)、MCAP 标记和本次启动来源。没有 `--expect` 的 `status` 只报告设备状态，尚未比较基线。遇到以下情况先选择对应路径。

| 现场情况 | 下一步 |
|---|---|
| Design Switch=0，确认正在等待配套 Stage 2 | 准备 XVSEC 和 XDMA，再看 `guide stage2-load`。此时不访问 BAR，不绑定 XDMA |
| Design Switch=1，已确认运行的应用 | 跳过 MCAP。若 XDMA 已绑定，直接按 `guide stage2-test` 查节点和参数 |
| 版本不明、错误、配置中断或设备占用 | 暂停配置，查 `guide stage2-debug`。不要试发镜像或卸载共用驱动 |

### 需要驱动时再编译

已有匹配的工具可直接复用。否则准备 Git、GCC、make 和与运行内核匹配的开发文件。下例将[固定提交的驱动](https://github.com/Xilinx/dma_ip_drivers/tree/a918c5196a09f95756af244a607d543d9dce5bfb)编译到新目录。若已有源码，将 `SRC` 改为其路径并跳过 clone。

```bash
SRC="$PWD/build/dma_ip_drivers"
DRV="$PWD/build/drivers"
git clone https://github.com/Xilinx/dma_ip_drivers.git "$SRC"
```

```bash
(
    set -eu
    test -d "/lib/modules/$(uname -r)/build"
    git -C "$SRC" cat-file -e 'a918c5196a09f95756af244a607d543d9dce5bfb^{commit}'
    python3 -B field/host/drivers.py --source "$SRC" --out "$DRV" --bdf "$BDF"
    cat "$DRV/target.bdf"
    modinfo -F vermagic "$DRV/xvsec.ko"
    modinfo -F vermagic "$DRV/xdma.ko"
    modinfo -F alias "$DRV/xdma.ko"
)
```

[drivers.py](host/drivers.py) 在副本中将 XVSEC 枚举和 XDMA probe 限定到 `10ee:903f` 及目标 BDF，输出 `xvsec.ko`、`xvsecctl`、`xdma.ko` 和 `target.bdf`。脚本仅编译。核对 vermagic 与 `uname -r`，并遵循本机内核模块签名要求。内核或 BDF 改变时换目录重建。

定向工具仅支持 PCI 域 0000、功能 0。`xvsecctl` 无法区分跨域重号或同一总线与设备号下的多个功能。通用 XDMA 可能绑定其他设备，同名模块不能靠重复插入来分开管理。

## stage2-load  通过 MCAP 首次加载 Stage 2

从已初始化的工作区操作。先按 `guide drivers` 确定目标地址 `BDF` 和定向工具目录 `DRV`。以下流程只适用于本次启动后仍在等待的 Stage 1。确认已获上板授权、板卡空闲且独占、启动记录清楚、本次启动没有尝试过 Stage 2 配置。任何一步失败先保留状态。

### 1. 选定一份镜像，先做只读预检

以下两行仅适用于[本版发布基线](validation.md)的随包 XOR1。加载自编译模块时用实际构建名替换 `xor_demo`。其他部署的 `BASE` 必须取自对应的可信部署记录。

```bash
BASE=9b16cd38c2c5583385c2c8210cf5571659ad3cd16b6b22bf32f30ef27e83c685
NAME=xor_demo
```

```bash
(
    set -eu
    lspci -Dnnk -s "$BDF"
    python3 lab.py verify --name "$NAME" --base-sha256 "$BASE"
    sudo python3 -B lab.py status --bdf "$BDF" --expect waiting
    sudo python3 -B lab.py load "$NAME" --bdf "$BDF" --base-sha256 "$BASE"
)
```

预期出现 `PASS waiting`、`PREFLIGHT ONLY` 和选定的 `build/field/$NAME/vu13p_tandem2.bit`。核对模块摘要、部署的 Stage 1 和本轮构建签核。若显示 Design Switch=1，直接查明当前应用，跳过后续步骤。

### 2. 启用定向 XVSEC

只在系统尚未加载 XVSEC 时执行下段。已加载的模块必须能核实来源、目标和占用情况。检查节点对应实际总线号和设备号。

```bash
(
    set -eu
    test "$(cat "$DRV/target.bdf")" = "$BDF"
    test ! -e /sys/module/xvsec
    sudo python3 -B lab.py status --bdf "$BDF" --expect waiting
    sudo insmod "$DRV/xvsec.ko"
    sudo udevadm settle
    ls -l /dev/xvsec*
)
```

### 3. 只发送一次

在同一 Bash 会话运行。`--program` 会改变板卡配置。记录本次发送，等待命令结束，不中断、不重试。

```bash
(
    set -eu
    test "$(cat "$DRV/target.bdf")" = "$BDF"
    sudo python3 -B lab.py load "$NAME" --bdf "$BDF" --base-sha256 "$BASE" \
        --xvsecctl "$DRV/xvsecctl" --program
    sudo python3 -B lab.py status --bdf "$BDF" --expect running
)
```

[load.py](host/load.py) 用 BDF 选定目标，复核 MCAP v1、版本和镜像私有副本。成功时应看到 `FPGA configuration successful`、Design Switch 从 0 变为 1 和 `PASS running`。保留 `build/field/$NAME/mcap-*.log`。

- 成功后关闭 XVSEC 访问。仅当模块是本次临时加载且无人占用时执行 `sudo rmmod xvsec`。接着按 `guide stage2-test` 检查 XDMA。
- 结果不明确、MCAP 报错或 FIFO 溢出时，保存日志并用 `status` 只读诊断。此工具只实现[首次加载](https://docs.amd.com/r/en-US/pg213-pcie4-ultrascale-plus/Loading-Stage-2-Through-PCI-Express)。换一个应用需要重新进入配套的 Stage 1 等待状态。

## stage2-test  验收寄存器、用户 MSI 和 DMA

只对 Design Switch=1 且已知应用、已确认独占的设备执行。使用工作区根目录和 `guide drivers` 中的 `BDF`。检查前先停止其他 DMA、事件消费者和配置访问。接手已运行的应用时无需再次发送镜像。

### 1. 确认驱动模式

若已绑定 XDMA，跳过加载代码，直接核对参数。仅当系统未加载 XDMA 且目标未绑定驱动时，才能使用本次编译的定向模块。下面选用已通过实板验收的中断模式。只做轮询 DMA 时将 `poll_mode=0` 改为 `poll_mode=1`。

```bash
(
    set -eu
    test "$(cat "$DRV/target.bdf")" = "$BDF"
    test ! -e /sys/module/xdma
    test ! -e "/sys/bus/pci/devices/$BDF/driver"
    sudo python3 -B lab.py status --bdf "$BDF" --expect running
    sudo insmod "$DRV/xdma.ko" interrupt_mode=1 poll_mode=0
    sudo udevadm settle
)
```

```bash
sudo python3 -B lab.py status --bdf "${BDF:?请先核对目标 PCI 地址}" --expect running
lspci -Dnnk -s "$BDF"
cat /sys/module/xdma/parameters/{interrupt_mode,poll_mode}
ls -l /sys/class/xdma/
grep xdma /proc/interrupts
```

- `interrupt_mode=1` 选择 MSI。核对 `driver=xdma`、`MSI@48=True` 和对应的 `/sys/bus/pci/devices/$BDF/msi_irqs/`。本平台只有一个 MSI 向量。
- `poll_mode=0` 表示用中断判断 DMA 完成。`poll_mode=1` 只验证轮询 DMA，不能用它的成功推断 DMA 完成中断正常。
- [check.py](host/check.py) 按 BDF 查找 `/dev/xdmaN` 前缀，对每个已打开节点核对设备号和 sysfs 归属。不要假设目标总是 `xdma0`。

### 2. 确认应用并读写寄存器

下面的 `TAG`、`IMAGE` 仅用于已核实的随包 XOR1。其他部署填自己的 Stage 1 标记。LOOP 用 `IMAGE=loop`，ADD1 需要已应用补丁并实际加载 ADD1 后才用 `IMAGE=add1`。自定义应用要先更新 ID、寄存器约定和参考模型。

```bash
TAG=5673EE6A
IMAGE=xor
args=(--bdf "${BDF:?请先核对目标 PCI 地址}" --tag "$TAG" --confirm-image "$IMAGE")
check=(sudo python3 -B field/host/check.py)
"${check[@]}" registers "${args[@]}"
```

先核对 XDMA 控制区、VU13、应用 ID、链路和无待处理请求。看到 `PASS BAR0 AXI-Lite` 表示操作数写入、读回、预览和恢复通过。以下命令沿用同一 Bash 会话。任一项失败即停止，保存首次失败的状态。

### 3. 单独验证用户中断

```bash
"${check[@]}" msi "${args[@]}" --count 1 &&
"${check[@]}" msi "${args[@]}" --count 100
```

脚本逐次核验硬件 ACK 加一、Linux IRQ 递增、`events_0` 返回 1，以及软件服务后请求撤销。仅验证轮询数据通路时可跳过此节。

例如，`IRQ 85 Linux 0 -> 1, ACK 0 -> 1, status=0xf, event=True` 是首个事件的读数。`PASS 100 MSI events on IRQ 85 (1 -> 101)` 是下一组的汇总。用户中断与 DMA 共用向量。脚本只要求每次 Linux IRQ 增加，独占且无 DMA 时还应核对整组增量恰好等于请求数，本例为 `101 - 1 = 100`。

### 4. 验证双向 DMA

```bash
"${check[@]}" dma "${args[@]}" --size 4096 --count 10 &&
"${check[@]}" dma "${args[@]}" --size 64 --count 4 &&
"${check[@]}" dma "${args[@]}" --size 65536 --count 4
```

正常输出三组 `PASS DMA`，每方向共 303,360 B。程序使用页对齐的缓冲区，并发提交 C2H 与 H2C，逐帧比对长度、内容和一次 TLAST。单帧限 64 B 的整数倍，最大 1 MiB。非整拍尾包由仿真覆盖。

要对照[实板记录](validation.md)，可在 DMA 完成并空闲后再独立验收 100 次和 10,000 次用户 MSI。交接时记录应用、驱动参数、测试输出和待处理请求。卸载 XDMA 不会复位 Design Switch。

### 5. 可选记录累计计数

上面的命令会逐次核验 ACK 和 TLAST。若需要记录表格中的累计值，在各组前后、无人访问设备时，从同一工作区运行以下只读命令。它仅适用于已核实的示例应用。

```bash
sudo python3 -B - "$BDF" "$TAG" "$IMAGE" <<'PY'
import sys
from contextlib import ExitStack
from field.host import check, status

bdf, tag, image = sys.argv[1:]
pci = (status.PCI / status.bdf(bdf)).resolve()
status.inspect(pci, 'running', status.tag_number(tag))
status.require((pci / 'driver').resolve().name == 'xdma', 'expected XDMA')
irq = check.msi_vector(pci)
with ExitStack() as stack:
    user = check.mapped_node(stack, pci, check.device_for(pci), 'user')
    status.require(check.rd(user, 0) == 0x56553133 and
                   check.rd(user, 0x18) == check.IMAGES[image], 'unexpected application')
    print('IRQ', irq, 'Linux', check.irq_count(irq), 'ACK', check.rd(user, 0x0c),
          'TLAST', check.rd(user, 0x1c), 'status', hex(check.rd(user, 4)))
PY
```

## stage2-debug  按现象排查

| 现象 | 首先处理 |
|---|---|
| 校验不通过、缺失 ZIP 或 DCP | 从可信发布取得包含 `assets/field-kit.zip` 的完整技能。缺少基线先用 `init 目录 --no-base` 仿真。外部包须包含 `base.sha256` 列出的文件，平台记录的端口摘要须与本地 `ports.svh` 一致 |
| 仿真通过，应用未变 | 对照终端源码清单、宏和 `user.log`。`make -C field sim` 只跑参考样例。自己的 RTL 用 `sim-user` 或 `lab.py sim`。核对模块 ID |
| 无法链接或 PR 检查失败 | 比较器件、Vivado 完整版本、静态区、分区端口和基线清单。查首条错误，不剪裁端口或绕开 `-strict`、`pr_verify` |
| 时序余量不足 | 定位最差路径、SLR 和分区边界。优先在用户侧寄存数据、切断 ready 组合链，降低控制信号扇出，检查可暂停缓存。不要用伪路径掩盖数据通路 |
| PCI 配置读不全、MCAP 不可见 | 普通用户可能只能读 64 字节。用只读 status 加足权限，检查直通、扩展能力链、当前身份与资源分配。来宾报告的速率和宽度不能证明物理链路状态 |
| tag 为 0、设备 ID 正确但版本不符 | 停止加载，核实本次物理启动来源。掉电会清除 SRAM 配置。若仅 IDCODE 为 0，先看 JTAG 记录，MCAP 初次取得访问前 IDCODE 可能尚未锁存 |
| Design Switch=1、配置中止、MCAP Error 或 FIFO Overflow | 不再发包，保存配置读数和 MCAP 日志。已有确定应用走验收。状态不明时先恢复已知 Stage 1，不能靠重启脚本或重扫代替 |
| 无 XDMA 节点、设备名变化 | 核对当前 BDF 与 `target.bdf`、内核 vermagic、签名策略、驱动绑定和 `/sys/class/xdma`。不要使用旧的设备序号或全局卸载 |
| DMA 堵塞或包长错误 | 检查 `poll_mode`。先分清中断或轮询模式。对照 [PG195 的 C2H 协议](https://docs.amd.com/r/en-US/pg195-pcie-dma/C2H-Channel-0-3-AXI4-Stream-Interface-Signals)，查接收是否已提交、长度、缓存、背压、keep 和 last。超时后先查驱动状态，避免重发造成错帧 |
| IRQ 未送达 | 对比 BAR0+0x04、ACK 计数、XDMA 中断使能、`msi_irqs`、`/proc/interrupts` 和 `events_0`。有硬件 ACK 无 Linux IRQ 时查 MSI 使能和中断路由，直通环境还要核对虚拟化映射。有 IRQ 无事件时排除 DMA 并发与第二个消费者 |

### 为什么 ACK 已增加却收不到事件

BAR0+0x04 的 bit 2 表示请求仍在等待，bit 3 表示上次请求已获硬件 ACK。`0x0f` 表示请求仍有效且硬件已确认，`0x0b` 表示请求已撤销。硬件 ACK、Linux 收到 MSI、用户进程读到事件是三个独立观察点。保存同一时间段的 ACK、IRQ 计数和事件读数。失败后不要通过重复敲门铃或重发 Stage 2 来清状态。

## projects  判断旧工程能否复用

旧的 Golden、MultiBoot、普通 DFX、DDR4 或其他板卡的镜像与本基线不可互换。遇到一份旧 bit 文件时，先找同次部署的 `platform.json`、`base.sha256`、`locked.dcp`、`loop/routed.dcp`、`loop/signoff.json` 和 `loop/vu13p_tandem1.bit`。校验命令如下，`KIT` 是这套文件的根目录，`BASE` 是部署时留存的清单摘要。

```bash
python3 lab.py verify --out "${KIT:?请指定部署包目录}" --base-sha256 "${BASE:?请指定清单摘要}"
```

校验通过且板卡启动记录匹配时按 `guide stage2` 导入。只有器件型号、PCI ID 或一个相同的 tag 时，无法确认静态布线兼容。没有原平台时可先仿真，在有维护条件后再评估 `guide platform`。

本技能改编自 `as02mc04-pcie-axi` 的 Field Updates 流程，保留原 [MIT 许可](../LICENSE)。两种板卡的引脚、接口和镜像不同，使用本技能无需安装另一份技能。

## platform  何时另建整个平台

仅改用户运算、寄存器和流协议时用 `stage2-build`。修改 PCIe IP、通道数、BAR 布局、静态时钟、引脚、分区接口或 Pblock 时需一套新平台。先考虑板卡现有部署和兼容性成本。

在新工作区中运行，输出目录必须不存在。下列命令只构建文件。安装目录和已有基线不会被替换。

```bash
OUT="$PWD/build/new-platform"
python3 lab.py base --out "$OUT"
python3 lab.py report "$OUT/loop"
python3 lab.py verify --out "$OUT" --name loop
python3 lab.py build xor_trial --out "$OUT"
python3 lab.py verify --out "$OUT" --name xor_trial
```

- [ip.tcl](tcl/ip.tcl) 选择 Gen3 ×16、X0Y1、GTY 227 至 224、512 位 AXI-Stream、250 MHz、一路双向数据、IRQ0。BAR0/1 均为 32 位地址窗口。板级约束来自 [PCIe XDC](xdc/vu13p_pcie.xdc)，AK11/AK10 是 100 MHz 差分参考时钟，AR26 是异步 PERST#。
- Vivado 在独立示例工程中生成同版本 Field Updates XDC。保留 PERST# 的 Stage1_Config_IO 和 refclk 的 Stage1_Main，将 Stage 1 主区域按可编程单元对齐。用户区域为 `update_region`。布线后将 `xdma_app_i` 置为黑盒并在 routing 级锁定静态区，生成 `locked.dcp`。初始 LOOP 是后续 PR 比较的参考。
- 每次新建基线随机产生 `56xxxxxx` 的 32 位版本标记，写入 PCIe 硬核 `MCAP_FPGA_BITSTREAM_VERSION`。只有 24 位随机空间，标记只作现场交叉核对，不能替代完整摘要、设备和部署记录。用可信渠道保存 `base.sha256` 的 SHA-256 及对应的 Stage 1、初始实现、锁定 DCP 和源码。
- 自定义平台改变接口时同步更新 `kit.py`、状态检查和主机程序。使用新平台须给 `verify/status/load` 显式指定同一个 `--out`。另建工作区用 `init --kit` 只复制基线，需重新构建用户模块。本节不生成启动 Flash 布局。

## stage1  仅在需要时用 JTAG 临时启动

重新加载 Stage 1 会清空用户逻辑并使目标 PCIe 链路暂时中断。先确认本次有权停止目标卡，已核实 JTAG 与物理卡的对应关系、有可恢复的启动来源，并确认无人使用。已经处于匹配的等待状态时，直接查 `stage2-load`。本节不写 Flash。

### 先检查

准备可信的开发包，使用 Bash，从工作区根目录执行。先按 `guide drivers` 设置 `BDF`。将 `BASE` 设为已确认匹配的基线清单摘要，随包值见[发布基线](validation.md)。`SERIAL` 是 Digilent FT2232 的 USB 序列号，不含 Vivado 目标末尾的通道字母 A。先核实自己的线缆，切勿仅按 USB 枚举顺序选卡。

```bash
read -rp '已核实的 FT2232 USB 序列号 ' SERIAL
python3 lab.py verify --base-sha256 "${BASE:?请先核对部署清单}" &&
lspci -Dnnk -s "${BDF:?请先核对目标 PCI 地址}" &&
readlink -f "/sys/bus/pci/devices/$BDF" &&
lsusb &&
sudo -v &&
bash field/host/digilent.sh probe "$SERIAL"
```

[可选 Digilent 辅助脚本](host/digilent.sh) 适用于 `0403:6010` 且 A 接口被 ftdi_sio 占用的本地 Linux 工作站。它检查串口占用，临时调整该 USB 节点的 ACL、释放 A 接口并启动仅监听本地的 hw_server，退出时恢复原 ACL 和驱动。若使用已有 hw_server 或手动管理线缆，则直接运行 `vivado -mode batch -nojournal -source field/tcl/jtag.tcl -tclargs probe "$JTAG_SERIAL"`，这里的 `JTAG_SERIAL` 必须是 Vivado 显示的完整目标名末段。

[jtag.tcl](tcl/jtag.tcl) 检查单个 `xcvu13p_0`、IDCODE 和四个 SLR 的配置状态。按 [AMD PG213 的 JTAG 与 MCAP 条件](https://docs.amd.com/r/en-US/pg213-pcie4-ultrascale-plus/Programming-the-Device)，模式脚应为 000、001 或 111。参考板复位 AR26 位于配置 Bank 65，禁止照用其他板的复位约束。

### 移除目标，下载，再重扫原总线

先停流、关闭节点并确认无占用。只有本次加载且无人共用的模块可以卸载。下例的 [slot.py](host/slot.py) 适用于未绑定驱动、没有总线主控的空闲原生端点，要求目标是父桥下唯一设备，且系统没有加载 XDMA 或 XVSEC。共享驱动、已有硬件服务器或拓扑不同的场景，应采用平台经核实的隔离流程。不要全局 rescan 或重置上游桥。

```bash
mkdir -p build
SNAP=$(mktemp -d "$PWD/build/slot-XXXXXXXX")/before.json
slot=(sudo python3 -B field/host/slot.py --bdf "$BDF" --snapshot "$SNAP")
"${slot[@]}" inspect
```

确认快照和线缆完全一致、目标可停机，再执行下段。标准 hw_server 环境将 sram 行替换为 `vivado -mode batch -nojournal -source field/tcl/jtag.tcl -tclargs sram "$JTAG_SERIAL" "$PWD/build/field/loop/vu13p_tandem1.bit"`。只使用初始平台的 Stage 1。

```bash
(
    set -eu
    "${slot[@]}" remove
    bash field/host/digilent.sh sram "$SERIAL" "$BDF" "$BASE"
    "${slot[@]}" rescan
    sudo python3 -B lab.py status --bdf "$BDF" --expect waiting
)
```

核对 `SRAM_STAGE1_PASS`、四个 SLR 的 DONE/EOS、实际 ID 和新读回的 tag。重扫后 BDF 若有变化，重新核实映射和驱动条件。若 JTAG 失败，保存快照和错误，先用 Hardware Manager 检查链路与已知镜像，确认启动完成再重扫保存的父总线。不要向状态不明的设备发送 Stage 2。

## stage1-flash  离线核对本版 Stage 1 启动文件

应用开发可跳过本节。[boot.py](host/boot.py) 只处理本地文件，适用于本版 `5673EE6A`、单片 256 MiB SPIx4、64 KiB 扇区、从地址 0 直接启动的布局。参考板使用 MT25QU02G，M[2:0] 为 001。其他容量、多启动布局和自建基线需重新核实。读取或写入实物 Flash 时 SPI 桥会中断 PCIe，需另行授权和恢复方案。

### 已有原始数据时如何准备

只用已校验的 `build/field/loop/vu13p_tandem1.bit`。在工作区根目录的 Vivado Tcl 控制台生成 MCS，环境变量 `DIR` 应预先指向仓库外的私有目录。

```tcl
set bit [file normalize build/field/loop/vu13p_tandem1.bit]
write_cfgmem -format mcs -interface SPIx4 -size 256 \
    -loadbit [list up 0x00000000 $bit] -file [file join $::env(DIR) stage1.mcs]
```

本版有效数据为 `0x00000000–0x002b15e7`。最后一个扇区从 `0x002b0000` 开始，须保留同一块板原有的 59,928 字节尾部。将原始末扇区或 `0x002b15e8–0x002bffff` 的连续尾部保存为 `tail.bin`。不能用示例数据、空白填充或其他板卡读回代替。

```bash
umask 077
check=(python3 -B field/host/boot.py --mcs "${DIR:?请指定私有目录}/stage1.mcs"
       --tail "$DIR/tail.bin" --aligned "$DIR/stage1-aligned.mcs")
"${check[@]}" --prepare
```

- `--prepare` 只创建新文件。再运行 `"${check[@]}"` 复核现有文件。若持有两份独立完整读回，可将 `--tail` 及参数换成 `--before "$DIR/original.bin" "$DIR/original2.bin"`。
- 本版对齐后的区域共 44 个扇区，范围 `0x00000000–0x002bffff`。如有独立读回的 2,883,584 字节区域，运行 `"${check[@]}" --after "$DIR/programmed-region.bin"` 校验有效数据和保留尾部。仅比较该区域不能证明其余内容相同。
- 参考板曾完成上述区域的写入校验和独立读回比对。开发包不包含原 Flash 内容。实际维护参考 [AMD UG908](https://docs.amd.com/r/2025.2-English/ug908-vivado-programming-debugging/Configuration-and-Boot-Memory-Verify-and-Readback-for-FPGAs-or-MPSoCs) 和板卡布局。启动后重新识别 BDF，再核对 `status --expect waiting`。
