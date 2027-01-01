source [file join [file dirname [info script]] common.tcl]
set_part $part
read_ip xdma/xdma.srcs/sources_1/ip/pcie_bridge/pcie_bridge.xci
read_bd mem/mem.srcs/sources_1/bd/memory/memory.bd
read_verilog -sv [list $src/rtl/control.sv $src/rtl/static.sv]
read_xdc $src/../field/xdc/vu13p_pcie.xdc
read_xdc $src/xdc/ddr4_c0.xdc
synth_design -top vu13p_top -part $part -include_dirs $src/rtl
write_checkpoint static.dcp
