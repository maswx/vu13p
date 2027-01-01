source [file join [file dirname [info script]] common.tcl]
lassign $argv name tag
if {[lindex $argv 2] eq "module_dir"} {cd ..}
if {![regexp {^[a-zA-Z][a-zA-Z0-9_]*$} $name] || ![regexp {^56[0-9A-F]{6}$} $tag]} {error "Invalid module or tag"}
set base [expr {$name eq "fir"}]
if {$base} {
    open_checkpoint static.dcp
    set_property HD.RECONFIGURABLE true [get_cells xdma_app_i]
    set hip [get_cells -hier -filter {REF_NAME == PCIE40E4}]
    if {[llength $hip] != 1} {error "Expected one PCIe hard block"}
    set_property MCAP_FPGA_BITSTREAM_VERSION 32'h$tag $hip
} else {
    open_checkpoint locked.dcp
}
if {![string equal -nocase [get_property PART [current_design]] $part]} {error "Wrong device"}
read_checkpoint -cell xdma_app_i $name/user.dcp -strict
if {$base} {
    create_pblock pblock_app
    resize_pblock [get_pblocks pblock_app] -add CLOCKREGION_X2Y5:CLOCKREGION_X3Y6
    set_property SNAPPING_MODE ON [get_pblocks pblock_app]
    add_cells_to_pblock [get_pblocks pblock_app] [get_cells xdma_app_i]
    # Place the crossbar at the DDR end of the two register slices.
    set_property USER_SLR_ASSIGNMENT SLR3 [get_cells ddr0_noc/noc]
    # Only the first D input of the three-flop UI calibration synchronizer.
    set_false_path -to [get_pins {calib_sync_reg[0]/D}]
    read_xdc $src/../field/xdc/bitstream.xdc
}
cd $name
write_checkpoint linked.dcp
opt_design
place_design
phys_opt_design
write_checkpoint placed.dcp
route_design
if {[get_property SLACK [get_timing_paths -delay_type max -max_paths 1]] < 0} {
    phys_opt_design -directive Explore
}
write_checkpoint routed.dcp
source $src/tcl/signoff.tcl
if {$base} {
    update_design -cell xdma_app_i -black_box
    lock_design -level routing
    write_checkpoint ../locked.dcp
} else {
    close_design
    pr_verify -full_check ../fir/routed.dcp routed.dcp
    puts "PR_VERIFY_PASS"
}
if {$base} {close_design}
open_checkpoint routed.dcp
source $src/tcl/images.tcl
