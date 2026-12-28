# Connect only to the named target. No Flash operations.
lassign $argv action serial bit
if {$action ni {probe sram} || ![regexp {^[[:alnum:]_-]+$} $serial]} {
    error "Use -tclargs probe CABLE or -tclargs sram CABLE /path/to/loop/vu13p_tandem1.bit"
}
if {$action eq "sram"} {
    set bit [file normalize $bit]
    if {![file isfile $bit] || [file tail $bit] ne "vu13p_tandem1.bit" ||
        [file tail [file dirname $bit]] ne "loop"} {error "Expected the verified base Stage 1"}
}
proc inspect_vu13p {dev programmed} {
    refresh_hw_device -update_hw_probes false $dev
    set id [get_property IDCODE_HEX $dev]
    if {![regexp -nocase {^[0-9a-f]4b51093$} $id]} {error "Expected XCVU13P IDCODE"}
    foreach slr {SLR0 SLR1 SLR2 SLR3} {
        set state [get_property REGISTER.CONFIG_STATUS.$slr $dev]
        set mode [expr {($state >> 8) & 7}]
        puts "VU13P id=$id $slr config=$state mode=$mode done=[expr {($state >> 14) & 1}] eos=[expr {($state >> 4) & 1}] boot=[get_property REGISTER.BOOT_STATUS.$slr $dev]"
        if {$mode ni {0 1 7}} {error "JTAG Stage 1 followed by MCAP requires M=000,001 or 111"}
        if {$programmed && ($state & 0x1e011) != 0x6010} {error "Check CRC, IDCODE, security, DONE and EOS on $slr"}
    }
}
open_hw_manager
connect_hw_server
set target [get_hw_targets -quiet */$serial]
if {[llength $target] != 1} {error "No unique JTAG cable for $serial"}
current_hw_target $target
open_hw_target
set dev [get_hw_devices -quiet xcvu13p_0]
if {[llength $dev] != 1 || [llength [get_hw_devices]] != 1} {error "Expected a single xcvu13p_0"}
current_hw_device $dev
inspect_vu13p $dev 0
if {$action eq "sram"} {
    set_property PROGRAM.FILE $bit $dev
    program_hw_devices $dev
    inspect_vu13p $dev 1
    puts "SRAM_STAGE1_PASS $bit"
}
close_hw_target
disconnect_hw_server
close_hw_manager
