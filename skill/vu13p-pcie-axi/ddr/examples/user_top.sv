`timescale 1ns/1ps
// One descriptor at a time. 256-byte aligned addresses, full 16-byte beats.
// The engine only raises completion after the last write response.
module user_top (
    `include "ports.svh"
);
    // Capture status at the partition edge before combining it with AXI-Lite.
    (* DONT_TOUCH = "TRUE" *) reg link_q, msi_q;
    always @(posedge clk) begin
        link_q <= link_up;
        msi_q <= msi_enable;
    end
    reg [31:0] src, dst, bytes, param0, count, acks;
    reg [2:0] state;
    localparam IDLE=0, BOUNDS=1, CHECK=2, START=3, RUN=4, FINISH=5;
    reg [32:0] src_end, dst_end;
    reg bad, pending, sent, serviced;
    assign irq_req = pending;
    assign idle = state == IDLE && !pending;

    wire start = state == START;
    wire rd_done, wr_done;
    wire [127:0] beat, processed;
    wire valid, ready, last, downstream_ready;
    reg [31:0] history;
    reg [127:0] filtered;
    reg filtered_valid, filtered_last;
    wire [31:0] app_id;

    dmac_channel #(.WRITE(0)) reader (
        .clk, .resetn, .start, .address(src), .bytes, .done(rd_done),
        .axaddr(mem_araddr), .axlen(mem_arlen), .axsize(mem_arsize),
        .axvalid(mem_arvalid), .axready(mem_arready),
        .rdata(mem_rdata), .rlast(mem_rlast), .rvalid(mem_rvalid), .rready(mem_rready),
        .resp(mem_rresp), .wready(1'b0), .bvalid(1'b0),
        .m_data(beat), .m_valid(valid), .m_last(last), .m_ready(ready),
        .s_data(128'b0), .s_valid(1'b0), .s_last(1'b0));

    // One elastic AXIS stage. Update FIR history exactly once per accepted beat.
    kernel datapath(.beat, .history, .param0, .processed, .app_id);
    assign ready = !filtered_valid || downstream_ready;
    always @(posedge clk) begin
        if (!resetn || start) begin
            history <= 0;
            filtered_valid <= 0;
        end else if (ready) begin
            filtered_valid <= valid;
            if (valid) begin
                history <= last ? 32'b0 : beat[127:96];
                filtered <= processed;
                filtered_last <= last;
            end
        end
    end

    dmac_channel #(.WRITE(1)) writer (
        .clk, .resetn, .start, .address(dst), .bytes, .done(wr_done),
        .axaddr(mem_awaddr), .axlen(mem_awlen), .axsize(mem_awsize),
        .axvalid(mem_awvalid), .axready(mem_awready),
        .wdata(mem_wdata), .wstrb(mem_wstrb), .wlast(mem_wlast),
        .wvalid(mem_wvalid), .wready(mem_wready), .resp(mem_bresp),
        .bvalid(mem_bvalid), .bready(mem_bready),
        .rdata(128'b0), .rvalid(1'b0), .rlast(1'b0), .m_ready(1'b0),
        .s_data(filtered), .s_valid(filtered_valid), .s_last(filtered_last),
        .s_ready(downstream_ready));

    reg have_aw, have_w, bv, rv, write_error, read_error;
    reg [19:0] address;
    reg [31:0] payload, result;
    reg [3:0] strobe;
    assign awready = resetn && !have_aw && !bv;
    assign wready = resetn && !have_w && !bv;
    assign arready = resetn && !rv;
    assign bvalid = bv;
    assign rvalid = rv;
    assign bresp = {write_error,1'b0};
    assign rresp = {read_error,1'b0};
    assign rdata = result;
    wire [31:0] flags = {25'b0, msi_q, link_q, ddr_ready, sent, bad, pending, state!=IDLE};
    function automatic [31:0] merge(input [31:0] old_value, input [31:0] value, input [3:0] mask);
        integer i;
        for (i=0; i<4; i=i+1)
            merge[i*8+:8] = mask[i] ? value[i*8+:8] : old_value[i*8+:8];
    endfunction

    always @(posedge clk) begin
        if (!resetn) begin
            state <= IDLE;
            count <= 0;
            acks <= 0;
            src <= 0;
            dst <= 0;
            bytes <= 0;
            param0 <= 128;
            bad <= 0;
            pending <= 0;
            sent <= 0;
            serviced <= 0;
            have_aw <= 0;
            have_w <= 0;
            bv <= 0;
            rv <= 0;
        end else begin
            if (pending && irq_ack && !sent) begin
                acks <= acks + 1;
                sent <= 1;
            end
            if (pending && sent && serviced) begin
                pending <= 0;
                sent <= 0;
            end
            if (awready && awvalid) begin
                have_aw <= 1;
                address <= awaddr[19:0];
            end
            if (wready && wvalid) begin
                have_w <= 1;
                payload <= wdata;
                strobe <= wstrb;
            end
            if (bv && bready) bv <= 0;
            if (have_aw && have_w) begin
                have_aw <= 0;
                have_w <= 0;
                bv <= 1;
                write_error <= 0;
                if (address == 'h08 && strobe[0] && payload == 2 && pending)
                    serviced <= 1;
                else if (!idle) write_error <= 1;
                else case (address)
                    'h08: if (strobe[0] && payload == 1 && ddr_ready && link_q && msi_q) begin
                        state <= BOUNDS;
                        bad <= 0;
                    end else write_error <= 1;
                    'h10: src <= merge(src, payload, strobe);
                    'h14: dst <= merge(dst, payload, strobe);
                    'h18: bytes <= merge(bytes, payload, strobe);
                    'h1c: param0 <= merge(param0, payload, strobe);
                    default: write_error <= 1;
                endcase
            end
            if (rv && rready) rv <= 0;
            if (arready && arvalid) begin
                rv <= 1;
                read_error <= 0;
                case (araddr[19:0])
                    'h00: result <= app_id;
                    'h04: result <= flags;
                    'h0c: result <= count;
                    'h10: result <= src;
                    'h14: result <= dst;
                    'h18: result <= bytes;
                    'h1c: result <= param0;
                    'h20: result <= acks;
                    default: begin read_error <= 1; result <= 0; end
                endcase
            end
            case (state)
                BOUNDS: begin
                    src_end <= {1'b0,src} + bytes;
                    dst_end <= {1'b0,dst} + bytes;
                    state <= CHECK;
                end
                CHECK: begin
                    if (!bytes || bytes > 32'h01000000 || |{src[7:0],dst[7:0],bytes[3:0]} ||
                        src_end > 33'h100000000 || dst_end > 33'h100000000 ||
                        (src_end > {1'b0,dst} && dst_end > {1'b0,src})) begin
                        bad <= 1;
                        state <= FINISH;
                    end else state <= START;
                end
                START: state <= RUN;
                RUN: begin
                    if ((mem_rvalid && mem_rready && mem_rresp != 0) ||
                        (mem_bvalid && mem_bready && mem_bresp != 0)) bad <= 1;
                    if (rd_done && wr_done) state <= FINISH;
                end
                FINISH: begin
                    if (!bad) count <= count + 1;
                    pending <= 1;
                    serviced <= 0;
                    state <= IDLE;
                end
                default: ;
            endcase
        end
    end
endmodule
