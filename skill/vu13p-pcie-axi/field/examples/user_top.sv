`timescale 1ns/1ps
// Editable Stage 2. Default XOR1, or define LOOPBACK for the reference LOOP.
// Keep the mask stable from the first input handshake through the packet.
module user_top (
    `include "ports.svh"
);
    reg [31:0] operand, packets;
`ifdef LOOPBACK
    localparam [31:0] MODULE_ID = 32'h4c4f4f50; // LOOP
    wire [511:0] transformed = h2c_data;
    wire [31:0] preview = operand;
`else
    localparam [31:0] MODULE_ID = 32'h584f5231; // XOR1
    wire [511:0] transformed = h2c_data ^ {16{operand}};
    wire [31:0] preview = ~operand;
`endif

    // One output register and one skid entry. Neither READY nor payload
    // has a combinational path across the reconfigurable partition.
    reg [576:0] head, spare;
    reg valid, full;
    wire [576:0] incoming = {h2c_last, h2c_keep, transformed};
    assign h2c_ready = resetn && !full;
    assign {c2h_last, c2h_keep, c2h_data} = head;
    assign c2h_valid = valid;
    wire push = h2c_valid && h2c_ready;
    wire pop = valid && c2h_ready;
    always @(posedge clk) begin
        if (!resetn) begin
            valid <= 0;
            full <= 0;
            packets <= 0;
        end else begin
            if (pop && c2h_last) packets <= packets + 1;
            if (push && valid && !pop) begin
                spare <= incoming;
                full <= 1;
            end else if (push) begin
                head <= incoming;
                valid <= 1;
            end else if (pop) begin
                head <= spare;
                valid <= full;
                full <= 0;
            end
        end
    end

    // AXI4-Lite permits AW and W in either order. One outstanding write
    // and one independent read. Only decode the complete 1 MiB BAR offset.
    reg have_aw, have_w, bv, rv;
    reg [19:0] addr;
    reg [31:0] payload, result;
    reg [3:0] strobe;
    reg request, sent, serviced;
    reg [31:0] ack_count;
    assign irq_req = request;
    assign awready = resetn && !have_aw && !bv;
    assign wready = resetn && !have_w && !bv;
    assign arready = resetn && !rv;
    assign bresp = 0;
    assign rresp = 0;
    assign bvalid = bv;
    assign rvalid = rv;
    assign rdata = result;
    integer i;
    always @(posedge clk) begin
        if (!resetn) begin
            have_aw <= 0;
            have_w <= 0;
            bv <= 0;
            rv <= 0;
            operand <= 0;
            request <= 0;
            sent <= 0;
            serviced <= 0;
            ack_count <= 0;
        end else begin
            if (awready && awvalid) begin
                addr <= awaddr[19:0];
                have_aw <= 1;
            end
            if (wready && wvalid) begin
                payload <= wdata;
                strobe <= wstrb;
                have_w <= 1;
            end
            // One doorbell at a time. Count the first ACK, allow the
            // software service and hardware ACK in either order.
            if (request && irq_ack && !sent) begin
                ack_count <= ack_count + 1;
                sent <= 1;
            end
            if (request && sent && serviced) request <= 0;
            if (bv && bready) bv <= 0;
            if (have_aw && have_w) begin
                have_aw <= 0;
                have_w <= 0;
                bv <= 1;
                if (addr == 'h08 && strobe[0]) begin
                    if (payload[0] && !request && msi_enable && link_up) begin
                        request <= 1;
                        sent <= 0;
                        serviced <= 0;
                    end
                    if (payload[1] && request) serviced <= 1;
                end
                if (addr == 'h10) for (i=0; i<4; i=i+1)
                    if (strobe[i]) operand[i*8+:8] <= payload[i*8+:8];
            end
            if (rv && rready) rv <= 0;
            if (arready && arvalid) begin
                rv <= 1;
                case (araddr[19:0])
                    'h00: result <= 32'h56553133; // VU13
                    'h04: result <= {28'd0, sent, request, msi_enable, link_up};
                    'h0c: result <= ack_count;
                    'h10: result <= operand;
                    'h14: result <= preview;
                    'h18: result <= MODULE_ID;
                    'h1c: result <= packets;
                    default: result <= 0;
                endcase
            end
        end
    end
endmodule
