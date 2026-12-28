source [file join [file dirname [info script]] common.tcl]
set_part $part
read_ip xdma/xdma.srcs/sources_1/ip/pcie_bridge/pcie_bridge.xci
read_verilog -sv $src/rtl/static.sv
read_xdc $src/xdc/vu13p_pcie.xdc
synth_design -top vu13p_top -part $part -include_dirs $src/rtl
write_checkpoint static.dcp
