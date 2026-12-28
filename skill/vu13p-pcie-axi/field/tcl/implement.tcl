# Working directory is the kit, not the user's RTL directory.
source [file join [file dirname [info script]] common.tcl]
lassign $argv name tag
if {![regexp {^[a-zA-Z][a-zA-Z0-9_]*$} $name]} {error "Invalid module name"}
if {![regexp {^56[0-9A-F]{6}$} $tag]} {error "Invalid VU13P platform tag"}
set base [expr {$name eq "loop"}]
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
    # AR26 is PERSTN0 in bank 65. Keep the generated reset/refclk mapping.
    read_xdc example/pcie_bridge_ex/imports/pcie_bridge_tandem.xdc
    # Snap Laguna programmable units at SLR boundaries (HDTC-18).
    # Keep RAMB36_X12Y72:95 available for the static XDMA datapath.
    set main [get_pblocks -filter {NAME =~ *_pcie_bridge_pcie4_ip_Stage1_main}]
    if {[llength $main] != 1} {error "Missing Stage1_main"}
    set_property SNAPPING_MODE ON $main
    read_xdc $src/xdc/bitstream.xdc
}
cd $name
write_checkpoint linked.dcp
opt_design
place_design
phys_opt_design
route_design
write_checkpoint routed.dcp
source $src/tcl/signoff.tcl
if {$base} {
    update_design -cell xdma_app_i -black_box
    lock_design -level routing
    write_checkpoint ../locked.dcp
}
close_design
if {!$base} {
    pr_verify -full_check ../loop/routed.dcp routed.dcp
    puts "PR_VERIFY_PASS"
}
source $src/tcl/images.tcl
