`timescale 1ns/1ps
`include "control.sv"
module tb;
    bit clk, aresetn, irq_ack;
    always #2 clk = ~clk;
    bit ddr_ready, link_up = 1, msi_enable = 1;
    wire resetn, idle, irq_req;
    wire [31:0] awaddr, araddr, wdata, rdata;
    wire [2:0] awprot, arprot;
    wire [3:0] wstrb;
    wire [1:0] bresp, rresp;
    wire awvalid, wvalid, arvalid, bvalid, rvalid;
    wire awready, wready, arready, bready, rready;
    bit [31:0] s_awaddr, s_araddr, s_wdata;
    bit [2:0] s_awprot, s_arprot;
    bit [3:0] s_wstrb;
    bit s_awvalid, s_wvalid, s_arvalid, s_bready, s_rready;
    wire s_awready, s_wready, s_arready, s_bvalid, s_rvalid;
    wire [1:0] s_bresp, s_rresp;
    wire [31:0] s_rdata;
    wire [31:0] mem_araddr, mem_awaddr;
    wire [7:0] mem_arlen, mem_awlen;
    wire [2:0] mem_arsize, mem_awsize;
    wire mem_arvalid, mem_awvalid, mem_wvalid, mem_rready, mem_bready, mem_wlast;
    wire [127:0] mem_wdata;
    wire [15:0] mem_wstrb;
    bit mem_arready, mem_awready, mem_wready, mem_rvalid, mem_bvalid, mem_rlast;
    bit [1:0] mem_rresp, mem_bresp;
    bit [127:0] mem_rdata;
    control shell_control (.*);
    user_top dut (.*);

    task automatic wr(input int a, input int v, input bit reject=0, input bit [3:0] mask=15);
        @(negedge clk);
        s_awaddr=a; s_wdata=v; s_wstrb=mask;
        fork
            begin
                if (a[2]) repeat (3) @(negedge clk);
                s_awvalid=1;
                do @(posedge clk); while(!s_awready);
                @(negedge clk); s_awvalid=0;
            end
            begin
                if (!a[2]) repeat (2) @(negedge clk);
                s_wvalid=1;
                do @(posedge clk); while(!s_wready);
                @(negedge clk); s_wvalid=0;
            end
        join
        wait(s_bvalid);
        repeat(2) @(negedge clk);
        if (!s_bvalid || s_bresp !== (reject ? 2 : 0)) $fatal(1,"write %h resp=%b",a,s_bresp);
        s_bready=1; @(negedge clk); s_bready=0;
    endtask
    task automatic check(input int a, input int expected, input bit reject=0);
        @(negedge clk); s_araddr=a; s_arvalid=1;
        do @(posedge clk); while(!s_arready);
        @(negedge clk); s_arvalid=0;
        wait(s_rvalid);
        repeat(3) @(negedge clk);
        if (!s_rvalid || s_rdata !== expected || s_rresp !== (reject ? 2 : 0))
            $fatal(1,"read %h resp=%b data=%h expected=%h",a,s_rresp,s_rdata,expected);
        s_rready=1; @(negedge clk); s_rready=0;
    endtask

    localparam SRC='hf00, DST='h6d00;
    bit [127:0] tx[0:1023], rx[0:1023], golden[0:1023];
    int beats, fault, frames, events, reads, issues, committed;
    int rc, wc, rleft, wleft, delay_b, cycles, stalls;
    bit active_w, hold;
    bit [128:0] held;
    always @(posedge clk) begin
        cycles <= cycles + 1;
        if (cycles > 200000) $fatal(1,"timeout state=%d R=%d W=%d B=%d",dut.state,rc,wc,committed);
        if (!resetn) begin
            mem_arready<=0; mem_awready<=0; mem_wready<=0;
            mem_rvalid<=0; mem_bvalid<=0; hold<=0;
            rc<=0; wc<=0; rleft<=0; wleft<=0; active_w<=0; delay_b<=0;
        end else begin
            if (dut.start) begin
                rc<=0; wc<=0;
            end
            // Deterministic independent stalls. Delay B well past WLAST.
            mem_arready <= rleft==0 && !mem_arvalid && cycles%3!=0;
            if (rleft==0 && mem_arvalid && !mem_arready) mem_arready<=cycles%3!=0;
            if (mem_arvalid && mem_arready) begin
                if (mem_araddr !== SRC+rc*16 || mem_arsize!==4 || rc+mem_arlen >= beats ||
                    mem_araddr[11:0]+(mem_arlen+1)*16 > 4096 || rleft) $fatal(1,"AR %h %d",mem_araddr,mem_arlen);
                rleft<=mem_arlen+1; reads<=reads+1; mem_arready<=0;
            end
            if (mem_rvalid && mem_rready) begin
                mem_rvalid<=0; rleft<=rleft-1; rc<=rc+1;
            end else if (!mem_rvalid && rleft && cycles%5!=0) begin
                mem_rvalid<=1; mem_rdata<=tx[rc]; mem_rlast<=rleft==1;
                mem_rresp<=(fault==1 && rc==0) ? 2 : 0;
            end
            mem_awready<=!active_w && !mem_bvalid && delay_b==0 && cycles%4!=0;
            if (mem_awvalid && mem_awready) begin
                if (mem_awaddr !== DST+wc*16 || mem_awsize!==4 || wc+mem_awlen >= beats ||
                    mem_awaddr[11:0]+(mem_awlen+1)*16 > 4096 || active_w) $fatal(1,"AW %h %d",mem_awaddr,mem_awlen);
                active_w<=1; wleft<=mem_awlen+1; mem_awready<=0; issues<=issues+1;
            end
            mem_wready<=active_w && cycles%7>2;
            if (hold && (!mem_wvalid || {mem_wlast,mem_wdata} !== held)) $fatal(1,"unstable W");
            hold<=mem_wvalid && !mem_wready;
            held<={mem_wlast,mem_wdata};
            if (hold) stalls<=stalls+1;
            if (mem_wvalid && mem_wready) begin
                if (!active_w || mem_wlast !== (wleft==1) || mem_wstrb !== 'hffff) $fatal(1,"W protocol");
                rx[wc]<=mem_wdata; wc<=wc+1; wleft<=wleft-1;
                if (mem_wlast) begin
                    active_w<=0; mem_wready<=0; delay_b<=23;
                end
            end
            if (delay_b>0) delay_b<=delay_b-1;
            if (delay_b==1) begin
                mem_bvalid<=1; mem_bresp<=fault==2 ? 2 : 0;
            end
            if (mem_bvalid && mem_bready) begin
                mem_bvalid<=0; committed<=committed+1;
            end
            if (irq_req && (committed!=issues || rleft!=0 || active_w)) $fatal(1,"premature MSI");
        end
    end

    task automatic service(input bit failed);
        wait(irq_req);
        repeat(5) @(negedge clk);
        check(4, 'h72 | (failed<<2));
        wr(8,1,1);
        wr('hff004,1,1);
        if (events%2==0) wr(8,2);
        repeat (3) @(negedge clk);
        if (!irq_req) $fatal(1,"request dropped before ACK");
        irq_ack=1; repeat(2) @(negedge clk); irq_ack=0;
        if (events%2) begin
            if (!irq_req) $fatal(1,"request dropped before software service");
            wr(8,2);
        end
        wait(idle);
        events=events+1;
        check('h20,events);
        check('h0c,frames);
    endtask
    task automatic frame(input int n, input int err);
        int i, x, y, p, q;
        beats=n; fault=err; p=0; q=0;
        for(i=0;i<n*8;i=i+1) begin
            x=$signed(16'((i*17117) ^ (i<<4) ^ 'h8000));
            tx[i/8][16*(i%8)+:16]=x;
`ifdef THRESHOLD
            y=((x&255)>=97 ? 255:0) + ((x&65280)>=97*256 ? 65280:0);
`elsif DIFFERENCE
            y=(x-p)>>>1;
`elsif MAGNITUDE
            y=x==-32768 ? 32767 : (x<0 ? -x : x);
`else
            y=(x+2*p+q)>>>2;
`endif
            golden[i/8][16*(i%8)+:16]=y;
            q=p; p=x;
        end
        wr('h10,SRC); wr('h14,DST); wr('h18,16*n);
        wr('h08,1); wr('h14,0,1); wr('hff004,1,1);
        if (!err) frames=frames+1;
        service(err!=0);
        if (rc!=beats || wc!=beats) $fatal(1,"short frame");
        for(i=0;i<n;i=i+1) if (rx[i]!==golden[i])
            $fatal(1,"beat %0d got=%h expected=%h",i,rx[i],golden[i]);
    endtask
    task automatic invalid(input int src, input int dst, input int len);
        int before_reads;
        before_reads=reads;
        wr('h10,src); wr('h14,dst); wr('h18,len); wr(8,1);
        service(1);
        if (reads!=before_reads) $fatal(1,"invalid descriptor issued");
    endtask
    initial begin
        repeat(10) @(negedge clk); aresetn=1;
        repeat(10) @(negedge clk);
        check('hff000,'h44445230);
        wr(8,1,1); ddr_ready=1;
        wr('hff004,1); check('hff004,'h39); check(0,0,1);
        wr('hff004,0); repeat(6) @(negedge clk); check('hff004,'h3e);
`ifdef THRESHOLD
        check(0,'h42494e38);
`elsif DIFFERENCE
        check(0,'h44494631);
`elsif MAGNITUDE
        check(0,'h41425331);
`else
        check(0,'h46495233);
`endif
        wr('h1c,32'hdead0061,0,1); check('h1c,97);
        invalid(SRC,DST,0); invalid(SRC,DST,15); invalid(SRC+16,DST,16);
        invalid(SRC,SRC+256,512); invalid('hffffff00,DST,272); invalid(SRC,DST,'h1000010);
        frame(1,0); frame(15,0); frame(16,0); frame(17,0); frame(553,0);
        frame(33,1); frame(64,2); frame(65,0);
        if (stalls<10 || reads!=committed || frames!=6 || events!=14) $fatal(1,"coverage");
        $display("PASS frames=%0d irq=%0d bursts=%0d stalled=%0d",frames,events,reads,stalls);
        $finish;
    end
endmodule
