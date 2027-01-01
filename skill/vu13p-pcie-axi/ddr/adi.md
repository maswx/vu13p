# Analog Devices HDL 依赖

来源为 [analogdevicesinc/hdl](https://github.com/analogdevicesinc/hdl/tree/f8e85fbc9310cf1ba69cb3a8398666cd57dbacd2/library/axi_dmac)，使用原工程 `submodule/adihdl/hdl_2023r2_2156ac7.zip` 内的快照。ZIP 注释中的提交为 `f8e85fbc9310cf1ba69cb3a8398666cd57dbacd2`。已从 GitHub 按该提交下载并逐文件比对。压缩包文件名里的短标识与实际提交不一致。

`adi/` 平铺保留以下原始文件，无需在线拉子模块或升级 IP 工程。构建直接读取 Verilog 源码，读写两路使用同一时钟。

- `library/axi_dmac`、`library/util_axis_fifo`、`library/util_cdc` 目录顶层的 Verilog 文件以及 `resp.vh`
- `library/common` 中的 `ad_mem.v`、`ad_mem_asym.v`、`up_axi.v`
- [上游许可说明](adi/LICENSE)、[GPLv2](adi/LICENSE_GPL2)、[ADI BSD](adi/LICENSE_ADIBSD)

上游 `inc_id.vh` 有独立的器件连接限制，本包没有引入该文件。使用[本地实现](rtl/inc_id.vh)计算格雷码前缀奇偶校验及下一个 FIFO 序号。

保留上游文件各自的版权和许可。本项目含 ADI DMAC 的组合镜像使用 GPLv2 选项，配套提供 HDL 源码和生成脚本。技能原有代码的 [MIT 许可](../LICENSE) 继续保留。复用镜像时一并保留这些文件。生成厂商 IP 需要 Vivado 2025.2。

[ADI AXI DMAC 文档](https://analogdevicesinc.github.io/hdl/library/axi_dmac/index.html)说明了配置寄存器和 4 KiB 边界限制。实际集成参数、写寄存器顺序见 [dmac_channel.sv](examples/dmac_channel.sv)。
