`timescale 1ns/1ps
(* black_box *) module user_top (
    `include "ports.svh"
);
endmodule

module vu13p_top (
  output           c0_ddr4_act_n   ,
  output   [16:0]  c0_ddr4_adr     ,
  output   [ 1:0]  c0_ddr4_ba      ,
  output   [ 0:0]  c0_ddr4_bg      ,
  output   [ 0:0]  c0_ddr4_ck_c    ,
  output   [ 0:0]  c0_ddr4_ck_t    ,
  output   [ 0:0]  c0_ddr4_cke     ,
  input            c0_ddr4_clk_n   ,
  input            c0_ddr4_clk_p   ,
  output   [ 0:0]  c0_ddr4_cs_n    ,
  inout    [ 7:0]  c0_ddr4_dm_n    ,
  inout    [63:0]  c0_ddr4_dq      ,
  inout    [ 7:0]  c0_ddr4_dqs_c   ,
  inout    [ 7:0]  c0_ddr4_dqs_t   ,
  output   [ 0:0]  c0_ddr4_odt     ,
  output           c0_ddr4_reset_n ,


    input wire [0:0] pcie_ref_clk_p, pcie_ref_clk_n,
    input wire pcie_perst_n,
    input wire [15:0] pcie_lane_rxp, pcie_lane_rxn,
    output wire [15:0] pcie_lane_txp, pcie_lane_txn
);
    wire refclk, refclk_gt, perstn, aresetn, calibrated;
    IBUFDS_GTE4 #(.REFCLK_HROW_CK_SEL(2'b00)) refclk_ibuf (
        .I(pcie_ref_clk_p), .IB(pcie_ref_clk_n), .CEB(1'b0),
        .O(refclk_gt), .ODIV2(refclk));
    IBUF sys_reset_n_ibuf (.I(pcie_perst_n), .O(perstn));

    wire clk, resetn, link_up, msi_enable, ddr_ready, irq_ack;
    wire irq_req, idle;
    wire [31:0] awaddr, wdata, araddr;
    wire [2:0] awprot, arprot;
    wire [3:0] wstrb;
    wire awvalid, wvalid, bready, arvalid, rready;
    wire awready, wready, bvalid, arready, rvalid;
    wire [31:0] rdata;
    wire [1:0] bresp, rresp;
    wire [31:0] mem_awaddr, mem_araddr;
    wire [7:0] mem_awlen, mem_arlen;
    wire [2:0] mem_awsize, mem_arsize;
    wire mem_awvalid, mem_wvalid, mem_wlast, mem_bready, mem_arvalid, mem_rready;
    wire [127:0] mem_wdata;
    wire [15:0] mem_wstrb;
    wire mem_awready, mem_wready, mem_bvalid, mem_arready, mem_rvalid, mem_rlast;
    wire [1:0] mem_bresp, mem_rresp;
    wire [127:0] mem_rdata;
    wire host_awready;
    wire host_wready;
    wire [3:0] host_bid;
    wire [1:0] host_bresp;
    wire host_bvalid;
    wire host_arready;
    wire [3:0] host_rid;
    wire [511:0] host_rdata;
    wire [1:0] host_rresp;
    wire host_rlast;
    wire host_rvalid;
    wire [3:0] host_awid;
    wire [63:0] host_awaddr;
    wire [7:0] host_awlen;
    wire [2:0] host_awsize;
    wire [1:0] host_awburst;
    wire [2:0] host_awprot;
    wire host_awvalid;
    wire host_awlock;
    wire [3:0] host_awcache;
    wire [511:0] host_wdata;
    wire [63:0] host_wstrb;
    wire host_wlast;
    wire host_wvalid;
    wire host_bready;
    wire [3:0] host_arid;
    wire [63:0] host_araddr;
    wire [7:0] host_arlen;
    wire [2:0] host_arsize;
    wire [1:0] host_arburst;
    wire [2:0] host_arprot;
    wire host_arvalid;
    wire host_arlock;
    wire [3:0] host_arcache;
    wire host_rready;
    wire [31:0] s_awaddr;
    wire [2:0] s_awprot;
    wire s_awvalid;
    wire s_awready;
    wire [31:0] s_wdata;
    wire [3:0] s_wstrb;
    wire s_wvalid;
    wire s_wready;
    wire s_bvalid;
    wire [1:0] s_bresp;
    wire s_bready;
    wire [31:0] s_araddr;
    wire [2:0] s_arprot;
    wire s_arvalid;
    wire s_arready;
    wire [31:0] s_rdata;
    wire [1:0] s_rresp;
    wire s_rvalid;
    wire s_rready;

    (* ASYNC_REG = "TRUE" *) reg [2:0] calib_sync;
    always @(posedge clk)
        calib_sync <= aresetn ? {calib_sync[1:0], calibrated} : 3'b0;
    assign ddr_ready = calib_sync[2];

    control shell_control (.*);
    user_top xdma_app_i (.*);

    pcie_bridge bridge (
        .sys_clk(refclk), .sys_clk_gt(refclk_gt), .sys_rst_n(perstn),
        .pci_exp_rxp(pcie_lane_rxp), .pci_exp_rxn(pcie_lane_rxn),
        .pci_exp_txp(pcie_lane_txp), .pci_exp_txn(pcie_lane_txn),
        .axi_aclk(clk), .axi_aresetn(aresetn), .user_lnk_up(link_up),
        .cap_req(), .cap_gnt(1'b1), .cap_rel(1'b0), .mcap_design_switch(),
        .usr_irq_req(irq_req && resetn), .usr_irq_ack(irq_ack), .msi_enable, .msi_vector_width(),
        .cfg_mgmt_addr(19'b0), .cfg_mgmt_write(1'b0), .cfg_mgmt_write_data(32'b0),
        .cfg_mgmt_byte_enable(4'b0), .cfg_mgmt_read(1'b0),
        .cfg_mgmt_read_data(), .cfg_mgmt_read_write_done(),
        .m_axi_awready(host_awready),
        .m_axi_wready(host_wready),
        .m_axi_bid(host_bid),
        .m_axi_bresp(host_bresp),
        .m_axi_bvalid(host_bvalid),
        .m_axi_arready(host_arready),
        .m_axi_rid(host_rid),
        .m_axi_rdata(host_rdata),
        .m_axi_rresp(host_rresp),
        .m_axi_rlast(host_rlast),
        .m_axi_rvalid(host_rvalid),
        .m_axi_awid(host_awid),
        .m_axi_awaddr(host_awaddr),
        .m_axi_awlen(host_awlen),
        .m_axi_awsize(host_awsize),
        .m_axi_awburst(host_awburst),
        .m_axi_awprot(host_awprot),
        .m_axi_awvalid(host_awvalid),
        .m_axi_awlock(host_awlock),
        .m_axi_awcache(host_awcache),
        .m_axi_wdata(host_wdata),
        .m_axi_wstrb(host_wstrb),
        .m_axi_wlast(host_wlast),
        .m_axi_wvalid(host_wvalid),
        .m_axi_bready(host_bready),
        .m_axi_arid(host_arid),
        .m_axi_araddr(host_araddr),
        .m_axi_arlen(host_arlen),
        .m_axi_arsize(host_arsize),
        .m_axi_arburst(host_arburst),
        .m_axi_arprot(host_arprot),
        .m_axi_arvalid(host_arvalid),
        .m_axi_arlock(host_arlock),
        .m_axi_arcache(host_arcache),
        .m_axi_rready(host_rready),
        .m_axil_awaddr(s_awaddr),
        .m_axil_awprot(s_awprot),
        .m_axil_awvalid(s_awvalid),
        .m_axil_awready(s_awready),
        .m_axil_wdata(s_wdata),
        .m_axil_wstrb(s_wstrb),
        .m_axil_wvalid(s_wvalid),
        .m_axil_wready(s_wready),
        .m_axil_bvalid(s_bvalid),
        .m_axil_bresp(s_bresp),
        .m_axil_bready(s_bready),
        .m_axil_araddr(s_araddr),
        .m_axil_arprot(s_arprot),
        .m_axil_arvalid(s_arvalid),
        .m_axil_arready(s_arready),
        .m_axil_rdata(s_rdata),
        .m_axil_rresp(s_rresp),
        .m_axil_rvalid(s_rvalid),
        .m_axil_rready(s_rready));

    // Clamp every outgoing AXI handshake while the partition is isolated.
    // SmartConnect handles host address decoding, ID routing, upsizing and CDC.
    memory ddr0_noc (
        .sys_rst(!perstn),
        .c0_ddr4_clk_clk_p(c0_ddr4_clk_p), .c0_ddr4_clk_clk_n(c0_ddr4_clk_n),
        .host_awqos(4'b0), .host_arqos(4'b0), .host_awregion(4'b0), .host_arregion(4'b0),
        .app_awqos(4'b0), .app_arqos(4'b0), .app_awregion(4'b0), .app_arregion(4'b0),
        .app_awburst(2'b01), .app_arburst(2'b01),
        .app_awcache(4'b0011), .app_arcache(4'b0011),
        .app_awlock(1'b0), .app_arlock(1'b0),
        .app_awprot(3'b0), .app_arprot(3'b0),
        .app_awaddr(mem_awaddr),
        .app_araddr(mem_araddr),
        .app_awlen(mem_awlen),
        .app_arlen(mem_arlen),
        .app_awsize(mem_awsize),
        .app_arsize(mem_arsize),
        .app_awvalid(mem_awvalid && resetn),
        .app_wvalid(mem_wvalid && resetn),
        .app_wlast(mem_wlast),
        .app_bready(mem_bready && resetn),
        .app_arvalid(mem_arvalid && resetn),
        .app_rready(mem_rready && resetn),
        .app_wdata(mem_wdata),
        .app_wstrb(mem_wstrb),
        .app_awready(mem_awready),
        .app_wready(mem_wready),
        .app_bvalid(mem_bvalid),
        .app_arready(mem_arready),
        .app_rvalid(mem_rvalid),
        .app_rlast(mem_rlast),
        .app_bresp(mem_bresp),
        .app_rresp(mem_rresp),
        .app_rdata(mem_rdata),
        .*);
endmodule
