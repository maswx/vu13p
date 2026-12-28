`timescale 1ns/1ps
(* black_box *) module user_top (
    `include "ports.svh"
);
endmodule

module vu13p_top (
    input wire [0:0] pcie_ref_clk_p, pcie_ref_clk_n,
    input wire pcie_perst_n,
    input wire [15:0] pcie_lane_rxp, pcie_lane_rxn,
    output wire [15:0] pcie_lane_txp, pcie_lane_txn
);
    wire refclk, refclk_gt, perstn, clk, resetn, link_up, msi_enable, irq_req, irq_ack;
    IBUFDS_GTE4 #(.REFCLK_HROW_CK_SEL(2'b00)) refclk_ibuf (
        .I(pcie_ref_clk_p), .IB(pcie_ref_clk_n), .CEB(1'b0),
        .O(refclk_gt), .ODIV2(refclk));
    IBUF sys_reset_n_ibuf (.I(pcie_perst_n), .O(perstn));
    wire [511:0] h2c_data, c2h_data;
    wire [63:0] h2c_keep, c2h_keep;
    wire [31:0] awaddr, wdata, araddr, rdata;
    wire h2c_last, h2c_valid, h2c_ready, c2h_last, c2h_valid, c2h_ready;
    wire [3:0] wstrb;
    wire [2:0] awprot, arprot;
    wire [1:0] bresp, rresp;
    wire awvalid, awready, wvalid, wready, bvalid, bready;
    wire arvalid, arready, rvalid, rready;
    pcie_bridge bridge (
        .sys_clk(refclk), .sys_clk_gt(refclk_gt), .sys_rst_n(perstn),
        .pci_exp_rxp(pcie_lane_rxp), .pci_exp_rxn(pcie_lane_rxn),
        .pci_exp_txp(pcie_lane_txp), .pci_exp_txn(pcie_lane_txn),
        .axi_aclk(clk), .axi_aresetn(resetn), .user_lnk_up(link_up),
        .cap_req(), .cap_gnt(1'b1), .cap_rel(1'b0), .mcap_design_switch(),
        .usr_irq_req(irq_req), .usr_irq_ack(irq_ack), .msi_enable, .msi_vector_width(),
        .cfg_mgmt_addr(19'b0), .cfg_mgmt_write(1'b0), .cfg_mgmt_write_data(32'b0),
        .cfg_mgmt_byte_enable(4'b0), .cfg_mgmt_read(1'b0),
        .cfg_mgmt_read_data(), .cfg_mgmt_read_write_done(),
        .m_axis_h2c_tdata_0(h2c_data), .m_axis_h2c_tkeep_0(h2c_keep),
        .m_axis_h2c_tlast_0(h2c_last), .m_axis_h2c_tvalid_0(h2c_valid),
        .m_axis_h2c_tready_0(h2c_ready),
        .s_axis_c2h_tdata_0(c2h_data), .s_axis_c2h_tkeep_0(c2h_keep),
        .s_axis_c2h_tlast_0(c2h_last), .s_axis_c2h_tvalid_0(c2h_valid),
        .s_axis_c2h_tready_0(c2h_ready),
        .m_axil_awaddr(awaddr), .m_axil_awprot(awprot), .m_axil_awvalid(awvalid), .m_axil_awready(awready),
        .m_axil_wdata(wdata), .m_axil_wstrb(wstrb), .m_axil_wvalid(wvalid), .m_axil_wready(wready),
        .m_axil_bresp(bresp), .m_axil_bvalid(bvalid), .m_axil_bready(bready),
        .m_axil_araddr(araddr), .m_axil_arprot(arprot), .m_axil_arvalid(arvalid), .m_axil_arready(arready),
        .m_axil_rdata(rdata), .m_axil_rresp(rresp), .m_axil_rvalid(rvalid), .m_axil_rready(rready));
    user_top xdma_app_i (.*);
endmodule
