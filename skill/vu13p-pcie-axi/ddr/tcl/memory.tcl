source [file join [file dirname [info script]] common.tcl]
create_project mem ./mem -part $part
create_bd_design memory
# DDR0 only. Same pins, x16 components and address ordering as 02_pcie_ddr4x4.
set mig [create_bd_cell -type ip -vlnv xilinx.com:ip:ddr4:2.2 ddr0]
set_property -dict {
    CONFIG.C0.DDR4_MemoryPart MT40A512M16HA-083E
    CONFIG.C0.DDR4_DataWidth 64
    CONFIG.C0.DDR4_DataMask DM_NO_DBI
    CONFIG.C0.DDR4_InputClockPeriod 2500
    CONFIG.C0.DDR4_TimePeriod 1250
    CONFIG.C0.DDR4_Mem_Add_Map ROW_COLUMN_BANK
    CONFIG.C0.DDR4_AxiDataWidth 512
    CONFIG.C0.DDR4_AxiAddressWidth 32
    CONFIG.C0.DDR4_AxiIDWidth 8
} $mig
set noc [create_bd_cell -type ip -vlnv xilinx.com:ip:smartconnect:1.0 noc]
set_property -dict {CONFIG.NUM_SI 2 CONFIG.NUM_MI 1 CONFIG.NUM_CLKS 2} $noc
set clk [create_bd_port -dir I -type clk -freq_hz 250000000 clk]
set rst [create_bd_port -dir I -type rst aresetn]
set_property CONFIG.POLARITY ACTIVE_LOW $rst
connect_bd_net $clk [get_bd_pins noc/aclk]
connect_bd_net $rst [get_bd_pins noc/aresetn]
connect_bd_intf_net [get_bd_intf_pins noc/M00_AXI] [get_bd_intf_pins ddr0/C0_DDR4_S_AXI]
foreach {port index width bits ids} {host 00 512 64 4 app 01 128 32 0} {
    set si [create_bd_intf_port -mode Slave -vlnv xilinx.com:interface:aximm_rtl:1.0 $port]
    set_property -dict [list CONFIG.PROTOCOL AXI4 CONFIG.ADDR_WIDTH $bits CONFIG.DATA_WIDTH $width \
        CONFIG.ID_WIDTH $ids CONFIG.HAS_QOS 0 CONFIG.HAS_REGION 0 CONFIG.NUM_READ_OUTSTANDING 16 \
        CONFIG.NUM_WRITE_OUTSTANDING 16 CONFIG.SUPPORTS_NARROW_BURST 1] $si
    set slice [create_bd_cell -type ip -vlnv xilinx.com:ip:axi_register_slice:2.1 pipe_$port]
    set_property -dict {CONFIG.REG_AW 15 CONFIG.REG_W 15 CONFIG.REG_B 15 CONFIG.REG_AR 15 CONFIG.REG_R 15 CONFIG.NUM_SLR_CROSSINGS 2} $slice
    connect_bd_net $clk [get_bd_pins pipe_$port/aclk]
    connect_bd_net $rst [get_bd_pins pipe_$port/aresetn]
    connect_bd_intf_net $si [get_bd_intf_pins pipe_$port/S_AXI]
    connect_bd_intf_net [get_bd_intf_pins pipe_$port/M_AXI] [get_bd_intf_pins noc/S${index}_AXI]
    assign_bd_address -offset 0 -range 4G -target_address_space [get_bd_addr_spaces $port] \
        [get_bd_addr_segs ddr0/C0_DDR4_MEMORY_MAP/C0_DDR4_ADDRESS_BLOCK]
}
set_property -dict {CONFIG.ASSOCIATED_BUSIF host:app CONFIG.ASSOCIATED_RESET aresetn} $clk
set ui_rst [create_bd_cell -type ip -vlnv xilinx.com:ip:proc_sys_reset:5.0 ui_rst]
connect_bd_net [get_bd_pins ddr0/c0_ddr4_ui_clk] [get_bd_pins noc/aclk1] [get_bd_pins ui_rst/slowest_sync_clk]
connect_bd_net [get_bd_pins ddr0/c0_ddr4_ui_clk_sync_rst] [get_bd_pins ui_rst/ext_reset_in]
connect_bd_net [get_bd_pins ui_rst/peripheral_aresetn] [get_bd_pins ddr0/c0_ddr4_aresetn]
connect_bd_net [create_bd_port -dir I -type rst sys_rst] [get_bd_pins ddr0/sys_rst]
set_property CONFIG.POLARITY ACTIVE_HIGH [get_bd_ports sys_rst]
connect_bd_net [create_bd_port -dir O calibrated] [get_bd_pins ddr0/c0_init_calib_complete]
connect_bd_intf_net [create_bd_intf_port -mode Master -vlnv xilinx.com:interface:ddr4_rtl:1.0 c0_ddr4] [get_bd_intf_pins ddr0/C0_DDR4]
set ref [create_bd_intf_port -mode Slave -vlnv xilinx.com:interface:diff_clock_rtl:1.0 c0_ddr4_clk]
set_property CONFIG.FREQ_HZ 400000000 $ref
connect_bd_intf_net $ref [get_bd_intf_pins ddr0/C0_SYS_CLK]
validate_bd_design
save_bd_design
set bd [get_files memory.bd]
generate_target all $bd
create_ip_run $bd
set runs [get_runs *_synth_1]
launch_runs $runs -jobs 6
foreach run $runs {
    wait_on_run $run
    if {[get_property STATUS $run] ne "synth_design Complete!"} {error "Failed synthesis of $run"}
}
