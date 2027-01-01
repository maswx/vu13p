`timescale 1ns/1ps
// Little endian, first sample in beat[15:0]. Carry across bursts, zero at SOF.
module kernel(
    input wire [127:0] beat,
    input wire [31:0] history, param0,
    output wire [127:0] processed,
    output wire [31:0] app_id
);
    wire [159:0] samples = {beat, history};
    genvar i;
`ifdef THRESHOLD
    assign app_id = 32'h42494e38; // BIN8
    for (i=0; i<16; i=i+1) begin : pixel
        assign processed[8*i+:8] = beat[8*i+:8] >= param0[7:0] ? 8'hff : 8'h00;
    end
`else
`ifdef DIFFERENCE
    assign app_id = 32'h44494631; // DIF1
`elsif MAGNITUDE
    assign app_id = 32'h41425331; // ABS1
`else
    assign app_id = 32'h46495233; // FIR3
`endif
    for (i=0; i<8; i=i+1) begin : lane
        wire signed [17:0] x = $signed(samples[16*i+32+:16]);
        wire signed [17:0] prev = $signed(samples[16*i+16+:16]);
        wire signed [17:0] older = $signed(samples[16*i+:16]);
`ifdef DIFFERENCE
        assign processed[16*i+:16] = (x - prev) >>> 1;
`elsif MAGNITUDE
        assign processed[16*i+:16] = x == -18'sd32768 ? 16'd32767 : (x < 0 ? -x : x);
`else
        wire signed [17:0] sum = x + (prev <<< 1) + older;
        assign processed[16*i+:16] = sum[17:2];
`endif
    end
`endif
endmodule
