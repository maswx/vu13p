`timescale 1ns/1ps
// Drive the real ADI register interface. One descriptor each time start pulses.
// Both channels share clk. IRQ is masked for SOT and enabled only for EOT.
module dmac_channel #(parameter WRITE=0) (
    input wire clk, resetn, start,
    input wire [31:0] address, bytes,
    output wire done,
    output wire [31:0] axaddr,
    output wire [7:0] axlen,
    output wire [2:0] axsize,
    output wire axvalid,
    input wire axready,
    input wire [127:0] rdata,
    input wire rlast, rvalid,
    output wire rready,
    output wire [127:0] wdata,
    output wire [15:0] wstrb,
    output wire wvalid, wlast,
    input wire wready, bvalid,
    output wire bready,
    input wire [1:0] resp,
    input wire [127:0] s_data,
    input wire s_valid, s_last, m_ready,
    output wire s_ready, m_valid, m_last,
    output wire [127:0] m_data
);
    wire irq, cfg_awready, cfg_wready, cfg_bvalid;
    reg cfg_awvalid, cfg_wvalid, armed;
    reg [2:0] step;
    reg [10:0] reg_addr;
    reg [31:0] reg_data;
    assign done = armed && irq;
    always @* begin
        case (step)
            0: begin reg_addr = 'h084; reg_data = 3; end // W1C old IRQs
            1: begin reg_addr = 'h080; reg_data = 1; end // enable EOT
            2: begin reg_addr = 'h400; reg_data = 1; end // enable core
            3: begin reg_addr = 'h40c; reg_data = 2; end // TLAST, non-cyclic
            4: begin reg_addr = WRITE ? 'h410 : 'h414; reg_data = address; end
            5: begin reg_addr = 'h418; reg_data = bytes - 1; end
            default: begin reg_addr = 'h408; reg_data = 1; end // submit
        endcase
    end
    always @(posedge clk) begin
        if (!resetn || start) begin
            armed <= 0;
            step <= 0;
            cfg_awvalid <= resetn && start;
            cfg_wvalid <= resetn && start;
        end else begin
            if (cfg_awready) cfg_awvalid <= 0;
            if (cfg_wready) cfg_wvalid <= 0;
            if (cfg_bvalid) begin
                if (step == 6) armed <= 1;
                else begin
                    step <= step + 1;
                    cfg_awvalid <= 1;
                    cfg_wvalid <= 1;
                end
            end
        end
    end

    wire [31:0] read_addr, write_addr;
    wire [7:0] read_len, write_len;
    wire [2:0] read_size, write_size;
    wire read_valid, write_valid;
    assign axaddr = WRITE ? write_addr : read_addr;
    assign axlen = WRITE ? write_len : read_len;
    assign axsize = WRITE ? write_size : read_size;
    assign axvalid = WRITE ? write_valid : read_valid;

    axi_dmac #(
        .DMA_TYPE_SRC(WRITE ? 1 : 0), .DMA_TYPE_DEST(WRITE ? 0 : 1),
        .DMA_DATA_WIDTH_SRC(128), .DMA_DATA_WIDTH_DEST(128), .DMA_LENGTH_WIDTH(24),
        .MAX_BYTES_PER_BURST(256), .FIFO_SIZE(8), .CYCLIC(0),
        .ASYNC_CLK_REQ_SRC(0), .ASYNC_CLK_SRC_DEST(0), .ASYNC_CLK_DEST_REQ(0),
        .AXI_SLICE_SRC(1), .AXI_SLICE_DEST(1), .AXIS_TUSER_SYNC(0)
    ) dma (
        .s_axi_aclk(clk), .s_axi_aresetn(resetn), .irq(irq), .sync(1'b0),
        .s_axi_awaddr(reg_addr), .s_axi_awprot(3'b0),
        .s_axi_awvalid(cfg_awvalid), .s_axi_awready(cfg_awready),
        .s_axi_wdata(reg_data), .s_axi_wstrb(4'hf),
        .s_axi_wvalid(cfg_wvalid), .s_axi_wready(cfg_wready),
        .s_axi_bvalid(cfg_bvalid), .s_axi_bready(1'b1),
        .s_axi_arvalid(1'b0), .s_axi_araddr(11'b0), .s_axi_arprot(3'b0), .s_axi_rready(1'b1),
        .m_src_axi_aclk(clk), .m_src_axi_aresetn(resetn),
        .m_src_axi_araddr(read_addr), .m_src_axi_arlen(read_len), .m_src_axi_arsize(read_size),
        .m_src_axi_arvalid(read_valid), .m_src_axi_arready(axready),
        .m_src_axi_rdata(rdata), .m_src_axi_rvalid(rvalid), .m_src_axi_rready(rready),
        .m_src_axi_rlast(rlast), .m_src_axi_rresp(resp), .m_src_axi_rid(1'b0),
        .m_dest_axi_aclk(clk), .m_dest_axi_aresetn(resetn),
        .m_dest_axi_awaddr(write_addr), .m_dest_axi_awlen(write_len), .m_dest_axi_awsize(write_size),
        .m_dest_axi_awvalid(write_valid), .m_dest_axi_awready(axready),
        .m_dest_axi_wdata(wdata), .m_dest_axi_wstrb(wstrb), .m_dest_axi_wlast(wlast),
        .m_dest_axi_wvalid(wvalid), .m_dest_axi_wready(wready),
        .m_dest_axi_bvalid(bvalid), .m_dest_axi_bready(bready), .m_dest_axi_bresp(resp), .m_dest_axi_bid(1'b0),
        .s_axis_aclk(clk), .s_axis_data(s_data), .s_axis_valid(s_valid), .s_axis_ready(s_ready),
        .s_axis_keep(16'hffff), .s_axis_strb(16'hffff), .s_axis_last(s_last),
        .s_axis_user(1'b0), .s_axis_id(8'b0), .s_axis_dest(4'b0),
        .m_axis_aclk(clk), .m_axis_data(m_data), .m_axis_valid(m_valid),
        .m_axis_ready(m_ready), .m_axis_last(m_last),
        // Unused AXI directions, scatter/gather, framelock and FIFO inputs.
        .m_src_axi_awready(1'b0), .m_src_axi_wready(1'b0),
        .m_src_axi_bvalid(1'b0), .m_src_axi_bresp(2'b0), .m_src_axi_bid(1'b0),
        .m_dest_axi_arready(1'b0), .m_dest_axi_rvalid(1'b0), .m_dest_axi_rdata(128'b0),
        .m_dest_axi_rresp(2'b0), .m_dest_axi_rlast(1'b0), .m_dest_axi_rid(1'b0),
        .m_sg_axi_aclk(clk), .m_sg_axi_aresetn(resetn), .m_sg_axi_arready(1'b0),
        .m_sg_axi_rvalid(1'b0), .m_sg_axi_rdata(64'b0), .m_sg_axi_rresp(2'b0),
        .m_sg_axi_rlast(1'b0), .m_sg_axi_rid(1'b0), .m_sg_axi_awready(1'b0),
        .m_sg_axi_wready(1'b0), .m_sg_axi_bvalid(1'b0), .m_sg_axi_bid(1'b0), .m_sg_axi_bresp(2'b0),
        .fifo_rd_clk(clk), .fifo_wr_clk(clk), .fifo_wr_en(1'b0), .fifo_wr_din(128'b0), .fifo_rd_en(1'b0),
        .m_frame_in(3'b0), .s_frame_in(3'b0), .m_frame_in_valid(1'b0), .s_frame_in_valid(1'b0),
        .src_ext_sync(1'b0), .dest_ext_sync(1'b0));
endmodule
