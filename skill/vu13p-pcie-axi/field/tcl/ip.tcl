source [file join [file dirname [info script]] common.tcl]
set example [expr {[lindex $argv 0] eq "example"}]
set project [expr {$example ? "core" : "xdma"}]
create_project $project ./$project -part $part
create_ip -name xdma -vendor xilinx.com -library ip -version 4.2 -module_name pcie_bridge
set ip [get_ips pcie_bridge]
set options {
    CONFIG.pcie_blk_locn X0Y1
    CONFIG.pl_link_cap_max_link_width X16
    CONFIG.pl_link_cap_max_link_speed 8.0_GT/s
    CONFIG.axi_data_width 512_bit
    CONFIG.axisten_freq 250
    CONFIG.xdma_axi_intf_mm AXI_Stream
    CONFIG.xdma_rnum_chnl 1
    CONFIG.xdma_wnum_chnl 1
    CONFIG.xdma_num_usr_irq 1
    CONFIG.axilite_master_en true
    CONFIG.axilite_master_scale Megabytes
    CONFIG.axilite_master_size 1
    CONFIG.axil_master_64bit_en false
    CONFIG.xdma_pcie_64bit_en false
    CONFIG.pf0_device_id 903F
    CONFIG.pf0_msi_enabled true
    CONFIG.pf0_msix_enabled false
    CONFIG.en_gt_selection true
    CONFIG.select_quad GTY_Quad_227
    CONFIG.mcap_enablement Tandem_PCIe_with_Field_Updates
}
set_property -dict $options $ip
report_property -file $project-properties.rpt $ip
foreach {key wanted} $options {
    set actual [get_property $key $ip]
    if {![string equal -nocase $wanted $actual]} {error "XDMA $key = $actual, expected $wanted"}
}
generate_target all $ip
if {$example} {
    open_example_project -dir example $ip
} else {
    create_ip_run $ip
    launch_runs pcie_bridge_synth_1 -jobs 4
    wait_on_run pcie_bridge_synth_1
    if {[get_property STATUS [get_runs pcie_bridge_synth_1]] ne "synth_design Complete!"} {error "XDMA synthesis failed"}
}
