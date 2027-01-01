// user_top. All handshake signals use clk (250 MHz). idle permits DFX isolation.
input wire clk, resetn, link_up, msi_enable, ddr_ready, irq_ack,
output wire irq_req, idle,
// Shell AXI-Lite master, 32 bit, BAR0 (last 4 KiB reserved).
input wire [31:0] awaddr, wdata, araddr,
input wire [2:0] awprot, arprot,
input wire [3:0] wstrb,
input wire awvalid, wvalid, bready, arvalid, rready,
output wire awready, wready, bvalid, arready, rvalid,
output wire [31:0] rdata,
output wire [1:0] bresp, rresp,
// Shell AXI4 slave, 4 GiB DDR0. One ID, INCR, normal non-exclusive.
output wire [31:0] mem_awaddr, mem_araddr,
output wire [7:0] mem_awlen, mem_arlen,
output wire [2:0] mem_awsize, mem_arsize,
output wire mem_awvalid, mem_wvalid, mem_wlast, mem_bready, mem_arvalid, mem_rready,
output wire [127:0] mem_wdata,
output wire [15:0] mem_wstrb,
input wire mem_awready, mem_wready, mem_bvalid, mem_arready, mem_rvalid, mem_rlast,
input wire [1:0] mem_bresp, mem_rresp,
input wire [127:0] mem_rdata
