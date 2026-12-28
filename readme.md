
### 国产vu13p 资料

* 有任何问题，请在[issue](https://github.com/maswx/vu13p/issues)中编写，记录。
* 只使用下方 PCIe 技能时无需初始化子模块。其他工程按各自说明获取依赖。

### [VU13P PCIe Stage 2 快速开发](./skill/vu13p-pcie-axi/SKILL.md)

在 XCVU13P 上开发 PCIe 应用时，可以复用已布线的静态区，只编译自己的 `user_top`。接口为 250 MHz、512 位 XDMA 双向流、32 位 AXI-Lite 和用户中断 IRQ0。随包提供 LOOP 回环、XOR1 异或和 ADD1 教程。XOR1 已通过实板寄存器、轮询 DMA、中断模式 DMA 和 10,201 次用户 MSI 验收。

#### 从 XOR1 示例开始

在 Linux 上用 Python 3.6+ 标准库即可校验和初始化，全程不访问板卡。已有仓库时，进入仓库根目录，从 `SKILL=` 一行开始。以下命令在仓库旁新建 `vu13p-lab`，请选用尚不存在的目录。

```bash
git clone --depth 1 https://github.com/maswx/vu13p.git
cd vu13p
SKILL="$PWD/skill/vu13p-pcie-axi"
python3 "$SKILL/lab.py" verify &&
python3 "$SKILL/lab.py" init ../vu13p-lab
```

看到 `Ready` 后，进入 `../vu13p-lab`，运行 `python3 lab.py guide` 查看各阶段。编辑 `myip/rtl/user_top.sv` 和 `myip/tb.sv`，用 `python3 lab.py sim` 仿真（XSim 或 VCS），用 `python3 lab.py build xor_v1` 实现（Vivado 2025.2）。详见[开发指南](./skill/vu13p-pcie-axi/field/README.md)。上板前按[发布基线和实板记录](./skill/vu13p-pcie-axi/field/validation.md)核对已部署的 Stage 1。同型号板卡可能使用不同的启动镜像。

#### 可选安装到 Codex

在仓库根目录创建链接，技能会随仓库更新。若已有同名技能，先核对其路径。也可以单独复制整个 `skill/vu13p-pcie-axi` 目录，保留其中的 `assets/field-kit.zip`。

```bash
SKILLS_DIR="${CODEX_HOME:-$HOME/.codex}/skills"
mkdir -p "$SKILLS_DIR"
ln -sT "$PWD/skill/vu13p-pcie-axi" "$SKILLS_DIR/vu13p-pcie-axi"
```

在新会话中可直接说「用 `$vu13p-pcie-axi` 在新工作区把 XOR1 改为每个 32 位字独立加一，更新测试台和主机模型，完成仿真和实现，先不上板」。

### 如何使用

#### [00 pin uart](./prj/00_pin_uart/README.md)

* 会自己说话, 作自我介绍的引脚！
* 逆向工程，懂的都懂 DDDD
* 已验证 ✔

#### [01_basebd](./prj/01_basebd/readme.md)

* 基础的BD和工程脚本的example
  * Makefile脚本和公共的工程tcl文件
  * GPIO 驱动LED灯

#### [01_basebd_golden](./prj/01_basebd_golden/readme.md)

* 板卡的基础golden镜像，可以固化到QSPI中
  * GPIO 驱动LED
  * BRAM 测试程序
  * QSPI 驱动程序
  * AXI XVC example

#### [01_basebd_multiboot](./prj/01_basebd_mb/readme.md)

* 板卡的基础 multiboot 镜像，可以固化到QSPI的multiboot中
  * 仅仅包含QSPI 驱动程序


#### [01 mcap_goldmb](./prj/01_mcap_goldmb/docs/readme.md)

* 介绍如何通过PCIE走mcap下载固件
* 从QSPI启动Tandem PCIE main stage, 从PCIE更新其他bit
  * 使用tcl划分多个编译区(已验证 ✔)
  * pcie-mcap下载bit(已验证 ✔)

#### [02 pcie ddr4x4](./prj/02_pcie_ddr4x4/readme.md)

* 测试板载4组DDR4内存
* 介绍PCIE相关驱动
  * 支持16GB DDR4 读写/测速度[例程](./prj/02_pcie_ddr4x4/driver/ddr4test/src/main.c) (已验证 ✔)
  * 一个简单的上位机中断[example](./prj/02_pcie_ddr4x4/driver/intptest/src/xdma0_events_0_example.c) (已验证 ✔)

#### [03 10G/25G UDP](./prj/03_10g25g_udp/README.md)

* `make`编译工程!
* 基于Alex的工作,  Alex YYDS!
* UDP已通！
* 项目已验证 ✔

#### [04 100G Corundum](./prj/04_100G_corundum/readme.md)

* 起飞
* 项目已验证 ✔

#### [05 UDP + Gnuradio]

* 开发中

#### [06 PCIe + MATLAB]

* TODO

#### [07 QDMA + DPDK]

* TODO

#### [08 PCIe + DSLogic]

* 长期计划
* 不定期更新



### 致谢

* 感谢  章鱼哥  提供部分 DDR4 约束
* 感谢 冻结旋律 提供部分逆向资料
