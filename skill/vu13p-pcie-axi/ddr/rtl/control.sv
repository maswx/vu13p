`timescale 1ns/1ps
// Register both sides of the DFX boundary. Accept AW and W in either order.
// Serialize reads with writes so isolation never cuts off a forwarded transfer.
module control (
    input wire clk, aresetn, idle, irq_req, link_up, msi_enable, ddr_ready,
    input wire [31:0] s_awaddr, s_wdata, s_araddr,
    input wire [2:0] s_awprot, s_arprot,
    input wire [3:0] s_wstrb,
    input wire s_awvalid, s_wvalid, s_bready, s_arvalid, s_rready,
    output wire s_awready, s_wready, s_arready,
    output reg s_bvalid, s_rvalid,
    output reg [31:0] s_rdata,
    output reg [1:0] s_bresp, s_rresp,
    output reg [31:0] awaddr, wdata, araddr,
    output reg [2:0] awprot, arprot,
    output reg [3:0] wstrb,
    output reg awvalid, wvalid, bready, arvalid, rready,
    input wire awready, wready, bvalid, arready, rvalid,
    input wire [31:0] rdata,
    input wire [1:0] bresp, rresp,
    output wire resetn
);
    reg isolated, have_aw, have_w;
    reg [3:0] release_pipe;
    assign resetn = release_pipe[3];
    wire busy = s_bvalid || s_rvalid || bready || rready || arvalid || awvalid || wvalid;
    assign s_awready = aresetn && !busy && !have_aw;
    assign s_wready = aresetn && !busy && !have_w;
    assign s_arready = aresetn && !busy && !have_aw && !have_w && !s_awvalid && !s_wvalid;
    wire safe = resetn && idle && !irq_req;
    always @(posedge clk) begin
        if (!aresetn) begin
            isolated <= 0;
            release_pipe <= 0;
            have_aw <= 0;
            have_w <= 0;
            s_bvalid <= 0;
            s_rvalid <= 0;
            awvalid <= 0;
            wvalid <= 0;
            arvalid <= 0;
            bready <= 0;
            rready <= 0;
        end else begin
            release_pipe <= isolated ? 4'b0 : {release_pipe[2:0], 1'b1};
            if (s_bready) s_bvalid <= 0;
            if (s_rready) s_rvalid <= 0;
            if (s_awvalid && s_awready) begin
                have_aw <= 1;
                awaddr <= s_awaddr;
                awprot <= s_awprot;
            end
            if (s_wvalid && s_wready) begin
                have_w <= 1;
                wdata <= s_wdata;
                wstrb <= s_wstrb;
            end
            if (have_aw && have_w) begin
                have_aw <= 0;
                have_w <= 0;
                if (awaddr[19:12] == 8'hff || !resetn) begin
                    s_bvalid <= 1;
                    s_bresp <= 2'b10;
                    if (awaddr[19:0] == 20'hff004 && wstrb == 4'hf &&
                        (wdata == 0 || (wdata == 1 && (isolated || safe)))) begin
                        isolated <= wdata[0];
                        s_bresp <= 0;
                    end
                end else begin
                    awvalid <= 1;
                    wvalid <= 1;
                    bready <= 1;
                end
            end
            if (awvalid && awready) awvalid <= 0;
            if (wvalid && wready) wvalid <= 0;
            if (bready && bvalid) begin
                s_bvalid <= 1;
                s_bresp <= bresp;
                bready <= 0;
            end
            if (s_arvalid && s_arready) begin
                if (s_araddr[19:12] == 8'hff || !resetn) begin
                    s_rvalid <= 1;
                    s_rresp <= 0;
                    case (s_araddr[19:0])
                        20'hff000: s_rdata <= 32'h44445230; // DDR0
                        20'hff004: s_rdata <= {26'b0, msi_enable, link_up, ddr_ready, safe, resetn, isolated};
                        default: begin s_rdata <= 0; s_rresp <= 2'b10; end
                    endcase
                end else begin
                    araddr <= s_araddr;
                    arprot <= s_arprot;
                    arvalid <= 1;
                    rready <= 1;
                end
            end
            if (arvalid && arready) arvalid <= 0;
            if (rready && rvalid) begin
                s_rvalid <= 1;
                s_rdata <= rdata;
                s_rresp <= rresp;
                rready <= 0;
            end
        end
    end
endmodule
