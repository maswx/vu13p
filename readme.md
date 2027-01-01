
### 国产vu13p 资料

* 有任何问题，请在[issue](https://github.com/maswx/vu13p/issues)中编写，记录。
* 只使用下方 PCIe 技能时无需初始化子模块。其他工程按各自说明获取依赖。

### [VU13P PCIe 与 DDR0 帧加速](./skill/vu13p-pcie-axi/SKILL.md)

**[快速设计自己的 Stage 2](./skill/vu13p-pcie-axi/ddr/quickstart.md)** · [开发与部署指南](./skill/vu13p-pcie-axi/ddr/README.md) · [发布与验收记录](./skill/vu13p-pcie-axi/ddr/validation.md)

#### 下载 56D4F108

| 根目录发布文件 | 用途 |
|---|---|
| [完整技能包 · 215 MiB](https://media.githubusercontent.com/media/maswx/vu13p/main/vu13p-pcie-axi-56D4F108.zip) | 开发 Stage 2 首选。解压后进入 `vu13p-pcie-axi`，运行 `python3 lab.py verify` 即可校验。已含下列全部镜像、检查点和源码 |
| [stage1.zip · 4.9 MiB](https://raw.githubusercontent.com/maswx/vu13p/main/stage1.zip) | 只部署固定平台和运行内置 FIR 时下载这一份。按包内 `README.txt` 操作 |
| [ddr0-stage2.zip · 1.5 MiB](https://raw.githubusercontent.com/maswx/vu13p/main/ddr0-stage2.zip) | FIR、一阶差分、饱和绝对值、灰度二值化的局部镜像，配合同版平台和加载器使用 |
| [ddr0-static.zip · 60 MiB](https://raw.githubusercontent.com/maswx/vu13p/main/ddr0-static.zip) · [ddr0-reference.zip · 68 MiB](https://raw.githubusercontent.com/maswx/vu13p/main/ddr0-reference.zip) | 分别提供锁定的静态区和 FIR 参考设计，用于实现与 PR 兼容性验证 |

在下载目录保存 [SHA256SUMS](https://raw.githubusercontent.com/maswx/vu13p/main/SHA256SUMS)，用 `sha256sum -c --ignore-missing SHA256SUMS` 校验已下载文件。[release.json](./release.json) 记录平台标记、启动 bit、基线和各模块的摘要。仅完整技能 ZIP 使用 Git LFS，仓库内的 [skill/vu13p-pcie-axi](./skill/vu13p-pcie-axi) 目录可直接使用。

#### 平台与数据通路

默认 Stage 1 将 XDMA AXI-MM、DDR0 和双入口 SmartConnect 固定在静态区，通过 SPIx4 Flash 启动。用户分区收到一路 32 位 AXI-Lite 配置总线，可通过另一路 128 位 AXI4 总线访问与主机共享的 4 GiB DDR0。FIR 随启动镜像运行。还可加载一阶差分、饱和绝对值和灰度二值化三个局部镜像。

上位机用 XDMA 将一帧写入 DDR0，配置输入地址、输出地址和长度。Stage 2 的两个 ADI AXI DMAC 将数据读出，经 AXI-Stream 算法处理后写回。收到 IRQ0 后主机读回结果并逐字节校验。新算法从 `myip/rtl/kernel.sv` 开始，无需重做 PCIe 和 DDR 布线。

版本 `56D4F108` 已完成 Flash 写入、独立回读和从 Flash 启动。实板累计验证 229 帧和 10 次局部切换。部署使用完整 DFX 启动镜像，目标主机的断电冷启动枚举需另行验证。

#### 离线起步

Linux 和 Python 3.6+ 即可校验和初始化。仿真需要 XSim 或 VCS。已有仓库时进入仓库根目录，从 `SKILL=` 开始。

```bash
GIT_LFS_SKIP_SMUDGE=1 git clone --depth 1 https://github.com/maswx/vu13p.git
cd vu13p
SKILL="$PWD/skill/vu13p-pcie-axi"
python3 "$SKILL/lab.py" verify &&
python3 "$SKILL/lab.py" init ../vu13p-lab &&
cd ../vu13p-lab &&
python3 lab.py sim --all
```

只烧写平台和运行 FIR 时，下载 `stage1.zip` 后按[开发指南](./skill/vu13p-pcie-axi/ddr/README.md)的 `boot` 一节操作，无需下载 DCP。部署前请核对实物、Flash 型号和平台版本。部署命令默认烧写 Flash，开发和仿真不会接触硬件。需要原先的 `5673EE6A` Tandem 流式基线时，请使用 `python3 "$SKILL/lab.py" --stream init ../vu13p-stream`，按[旧版指南](./skill/vu13p-pcie-axi/field/README.md)操作。

#### 可选安装到 Codex

在仓库根目录创建链接，技能会随仓库更新。若已有同名技能，先核对其路径。也可以单独复制整个 `skill/vu13p-pcie-axi` 目录，完整保留 `assets/`、`ddr/` 和 `field/`。

```bash
SKILLS_DIR="${CODEX_HOME:-$HOME/.codex}/skills"
mkdir -p "$SKILLS_DIR"
ln -sT "$PWD/skill/vu13p-pcie-axi" "$SKILLS_DIR/vu13p-pcie-axi"
```

在新会话中可直接说「用 `$vu13p-pcie-axi` 在新工作区将 FIR 算法替换为 8 位灰度反相，更新测试台和主机模型，完成仿真和实现，先不上板」。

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
