`timescale 1ns/1ps
module tb;
    reg clk=0, resetn=0, link_up=1, msi_enable=0, irq_ack=0;
    reg [511:0] h2c_data=0;
    reg [63:0] h2c_keep='1;
    reg h2c_last=0, h2c_valid=0, c2h_ready=0;
    reg [31:0] awaddr=0, wdata=0, araddr=0;
    reg [2:0] awprot=0, arprot=0;
    reg [3:0] wstrb=15;
    reg awvalid=0, wvalid=0, bready=0, arvalid=0, rready=0;
    wire irq_req, h2c_ready, c2h_last, c2h_valid;
    wire [511:0] c2h_data;
    wire [63:0] c2h_keep;
    wire [31:0] rdata;
    wire [1:0] bresp, rresp;
    wire awready, wready, bvalid, arready, rvalid;
    localparam [31:0] MASK=32'h01220344;
    always #2 clk=~clk;
    user_top dut(.*);

    // All stimuli change on falling edges. Sample the handshakes on rising edges.
    task automatic wr(input int a, v, input int order);
        @(negedge clk);
        awaddr=a; wdata=v; awvalid=order!=1; wvalid=order!=0;
        @(posedge clk);
        if ((awvalid && awready!==1) || (wvalid && wready!==1)) $fatal(1,"write ready");
        @(negedge clk); awvalid=0; wvalid=0;
        if (order!=2) begin
            repeat (2) begin
                if (bvalid!==0) $fatal(1,"early write response");
                @(negedge clk);
            end
            awvalid=order==1; wvalid=order==0;
            @(posedge clk); if (order==1 ? awready!==1 : wready!==1) $fatal(1,"split write");
            @(negedge clk); awvalid=0; wvalid=0;
        end
        while (bvalid!==1) @(negedge clk);
        repeat(3) begin
            if (bvalid!==1 || bresp!==0) $fatal(1,"write response");
            @(negedge clk);
        end
        bready=1; @(negedge clk); bready=0;
        if (bvalid!==0) $fatal(1,"duplicate write response");
    endtask

    task automatic rd(input int a, v);
        @(negedge clk); araddr=a; arvalid=1;
        @(posedge clk); if (arready!==1) $fatal(1,"read ready");
        @(negedge clk); arvalid=0;
        while (rvalid!==1) @(negedge clk);
        repeat(4) begin
            if (rvalid!==1 || rresp!==0 || rdata!==v)
                $fatal(1,"addr=%h data=%h expected=%h",a,rdata,v);
            @(negedge clk);
        end
        rready=1; @(negedge clk); rready=0;
        if (rvalid!==0) $fatal(1,"duplicate read response");
    endtask

    // Hold a second request on each channel while the first B/R is stalled.
    // The captured read response must stay stable across a register write.
    task automatic queued_access;
        @(negedge clk);
        awaddr=16; wdata='1; araddr=16;
        awvalid=1; wvalid=1; arvalid=1;
        @(posedge clk);
        if ({awready,wready,arready}!==3'b111) $fatal(1,"first access");
        @(negedge clk);
        awaddr=16; wdata=0; araddr=16;
        repeat(4) begin
            @(posedge clk);
            if ({awready,wready,arready}!==3'b000 || rvalid!==1 || rdata!==0)
                $fatal(1,"unexpected acceptance or changed response");
        end
        @(negedge clk);
        if (bvalid!==1 || bresp!==0 || rresp!==0) $fatal(1,"first response");
        bready=1; rready=1;
        @(negedge clk); bready=0; rready=0;
        @(posedge clk);
        if ({awready,wready,arready}!==3'b111) $fatal(1,"second access");
        @(negedge clk); awvalid=0; wvalid=0; arvalid=0;
        repeat(3) @(negedge clk);
        if (bvalid!==1 || rvalid!==1 || rdata!==32'hffff_ffff) $fatal(1,"second response");
        bready=1; rready=1; @(negedge clk); bready=0; rready=0;
        rd(16,0);
    endtask

    function automatic [511:0] sample(input int beat);
        for (int lane=0;lane<16;lane++)
            sample[lane*32+:32] = 32'h12345678 + 32'h9e3779b9 * (beat*17 + lane);
        // Overflow at the lane boundary, plus all-ones tails of every length.
        if (beat==0)
            sample[63:0] = 64'h00000000_ffffffff;
        if (beat<192 && beat%3==2)
            sample[(15-beat/12)*32+:32] = 32'hffffffff;
    endfunction

    function automatic [511:0] golden(input int beat);
        reg [511:0] vector;
        vector=sample(beat);
`ifndef LOOPBACK
        // Software-style byte order. Replace this with the user's own model.
        for (int b=0;b<64;b++)
            vector[8*b+:8]=vector[8*b+:8]^MASK[(b%4)*8+:8];
`endif
        golden=vector;
    endfunction

    // Invalid lanes are don't-care. KEEP and LAST are compared independently.
    function automatic bit matches_bytes(input logic [511:0] data, model, input logic [63:0] keep);
        matches_bytes=1;
        for (int b=0;b<64;b++)
            if (keep[b] && data[b*8+:8]!==model[b*8+:8]) matches_bytes=0;
    endfunction

    // Scoreboard covers a full-rate transfer and packets with every tail size.
    task automatic burst(input int count, input bit stalls);
        int sent, received, cycles, blocked;
        reg [31:0] seed;
        reg holding, last, accepted;
        reg [63:0] keep;
        reg [576:0] held;
        sent=0; received=0; cycles=0; blocked=0;
        seed=32'h73da1503; holding=0; accepted=0;
        while (received<count) begin
            @(negedge clk);
            if (accepted) h2c_valid=0;
            seed={seed[30:0],seed[31]^seed[21]^seed[1]^seed[0]};
            c2h_ready=!stalls || seed[0] || seed[4];
            if (!h2c_valid && sent<count && (!stalls || seed[2] || seed[6])) begin
                h2c_valid=1;
                h2c_data=sample(sent);
                h2c_last=stalls ? sent%3==2 : sent==count-1;
                h2c_keep=(stalls && h2c_last) ? (64'hffff_ffff_ffff_ffff >> (sent/3)) : '1;
            end
            @(posedge clk); cycles++;
            if (holding && (c2h_valid!==1 || {c2h_last,c2h_keep,c2h_data}!==held))
                $fatal(1,"output changed under backpressure");
            holding=c2h_valid && !c2h_ready;
            if (holding) begin
                held={c2h_last,c2h_keep,c2h_data};
                blocked++;
            end
            if (c2h_valid && c2h_ready) begin
                last=stalls ? received%3==2 : received==count-1;
                keep=(stalls && last) ? (64'hffff_ffff_ffff_ffff >> (received/3)) : '1;
                if (received>=sent || c2h_keep!==keep || c2h_last!==last ||
                    !matches_bytes(c2h_data, golden(received), keep))
                    $fatal(1,"C2H mismatch at beat %0d",received);
                received++;
            end
            accepted=h2c_valid && h2c_ready;
            if (accepted) sent++;
        end
        @(negedge clk);
        if (sent!=count || c2h_valid!==0 || (!stalls && cycles!=count+1) || (stalls && blocked==0))
            $fatal(1,"burst sent=%0d received=%0d cycles=%0d stalls=%0d",sent,received,cycles,blocked);
        c2h_ready=0;
        $display("stream beats=%0d cycles=%0d backpressure=%0d",count,cycles,blocked);
    endtask

    initial begin
        repeat(5) @(negedge clk);
        resetn=1;
        rd(0,32'h56553133);
        queued_access();
        wr(8,1,0); rd(4,1);
        msi_enable=1; link_up=0; wr(8,1,1); rd(4,2);
        link_up=1; wr(8,1,2); rd(4,7);
        if (irq_req!==1) $fatal(1,"missing IRQ");
        irq_ack=1; repeat(3) @(negedge clk); irq_ack=0;
        wr(8,1,1); rd(4,15); rd(12,1);
        wr(8,2,0); rd(4,11);
        if (irq_req!==0) $fatal(1,"IRQ still asserted");
        wr(8,1,1); wr(8,2,0); rd(4,7);
        irq_ack=1; @(negedge clk); irq_ack=0;
        rd(12,2); rd(4,11);

        wr(16,32'h01020304,1); wstrb=5; wr(16,32'h11223344,0);
        wstrb=0; wr(16,-1,2); wstrb=15; rd(16,MASK);
        wr('h10010,0,2); rd('h10010,0); rd(16,MASK); // no 64 KiB alias
`ifdef LOOPBACK
        rd(20,MASK); rd(24,32'h4c4f4f50);
`else
        rd(20,32'hfedd_fcbb); rd(24,32'h584f5231);
`endif
        burst(256,0); rd(28,1);
        burst(192,1); rd(28,65);

        // Reset while blocked, with an orphan address and pending IRQ.
        wr(8,1,2);
        awvalid=1; awaddr=16; h2c_valid=1;
        @(negedge clk); awvalid=0;
        @(negedge clk); h2c_valid=0;
        if (h2c_ready!==0 || c2h_valid!==1 || irq_req!==1) $fatal(1,"pre-reset state");
        resetn=0; repeat(2) @(negedge clk);
        if (c2h_valid!==0 || irq_req!==0 || bvalid!==0 || rvalid!==0 || h2c_ready!==0)
            $fatal(1,"reset");
        resetn=1; rd(12,0); rd(16,0); rd(28,0);
        wr(16,MASK,2); burst(1,0); rd(28,1);
        $display("PASS AXI-Lite, 512-bit stream, 64 tail lengths, reset and IRQ");
        $finish;
    end
    initial #100000 $fatal(1,"timeout");
endmodule
