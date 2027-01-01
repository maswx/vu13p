set hip [get_cells -hier -filter {REF_NAME == PCIE40E4}]
if {[llength $hip] != 1} {error "Expected one PCIe hard block"}
set version [get_property MCAP_FPGA_BITSTREAM_VERSION $hip]
if {![string equal -nocase $version 32'h$tag]} {error "Wrong MCAP version $version"}
report_property -file hip.rpt $hip
puts "CAP_CHECK MCAP_FPGA_BITSTREAM_VERSION=$version"
# Device ID is checked in ip.tcl. The hard block
# exposes the effective BAR apertures and MSI capability chain here.
foreach {key wanted} {
    LOC PCIE40E4_X0Y1
    MCAP_ENABLE TRUE
    MCAP_VSEC_ID 16'h0001
    MCAP_VSEC_REV 4'h1
    MCAP_VSEC_LEN 12'h02C
    PL_LINK_CAP_MAX_LINK_WIDTH 5'h10
    PF0_BAR0_CONTROL 3'h4
    PF0_BAR0_APERTURE_SIZE 6'h0D
    PF0_BAR1_CONTROL 3'h4
    PF0_BAR1_APERTURE_SIZE 5'h09
    PF0_BAR2_CONTROL 3'h0
    PF0_PM_CAP_NEXTPTR 8'h48
    PF0_MSI_CAP_NEXTPTR 8'h70
    PF0_MSI_CAP_MULTIMSGCAP 0
} {
    set actual [get_property $key $hip]
    if {![string equal -nocase $wanted $actual]} {error "Unexpected $key=$actual"}
    puts "CAP_CHECK $key=$actual"
}
if {$base} {
    write_bitstream stage1.bit
    file rename stage1_pblock_app_partial.bit stage2.bit
    write_cfgmem -format mcs -interface SPIx4 -size 256 -loadbit [list up 0x00000000 [file normalize stage1.bit]] -file stage1.mcs
} else {
    write_bitstream -cell xdma_app_i stage2.bit
}
puts "IMAGES_PASS name=$name tag=$tag"
