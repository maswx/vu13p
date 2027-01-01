# Invoked only for a named, offlined VU13P by field/host/digilent.sh.
lassign $argv action serial bit bdf digest
set root [file normalize [file dirname [info script]]/../..]
set folder [pwd]
if {$action ni {ddr-flash ddr-sram} || ![regexp {^[[:alnum:]_-]+A$} $serial] ||
    ![regexp {^0000:[a-f0-9]{2}:[01][a-f0-9]\.0$} $bdf] ||
    ![regexp {^[a-f0-9]{64}$} $digest] || $bit ne "$root/build/ddr/fir/stage1.bit"} {error "Bad target or image"}
proc offline {} {
    global bdf
    if {[file exists /sys/bus/pci/devices/$bdf]} {error "Endpoint $bdf must stay removed"}
}
proc validate {mode} {
    global root folder digest
    cd $root
    set result [exec python3 -B -m ddr.flash $mode $folder $digest]
    cd $folder
    return $result
}
proc inspect {dev programmed} {
    refresh_hw_device -update_hw_probes false $dev
    if {[get_property IDCODE_HEX $dev] ne "04B51093"} {error "Expected VU13P"}
    foreach slr {SLR0 SLR1 SLR2 SLR3} {
        set state [get_property REGISTER.CONFIG_STATUS.$slr $dev]
        set boot [get_property REGISTER.BOOT_STATUS.$slr $dev]
        puts "DDR0_TARGET $slr config=$state boot=$boot"
        if {(($state >> 8) & 7) != 1} {error "Expected master SPI"}
        if {$programmed && ($state & 0x1e011) != 0x6010} {error "Check DONE/EOS/CRC/ID on $slr"}
        if {$programmed == 2 && ($boot & 255) != 1} {error "Unexpected boot status on $slr"}
    }
}
proc capture {mem label stop} {
    # Short reads keep USB passthrough reliable. No automatic write retries.
    for {set pos 0} {$pos < $stop} {incr pos 2097152} {
        set size [expr {min($stop-$pos,2097152)}]
        set f [format "%s-%08x.bin" $label $pos]
        if {[file exists $f]} {error "Capture already exists"}
        for {set attempt 1} {$attempt <= 3} {incr attempt} {
            set tmp [file normalize $f.try$attempt]
            if {[file exists $tmp]} {error "Existing capture $tmp"}
            if {![catch {readback_hw_cfgmem -format bin -offset $pos -datacount $size -file $tmp $mem} why]} {
                if {[file size $tmp] != $size} {error "Short read $tmp"}
                file rename $tmp $f
                break
            }
            puts "DDR0_READ_ERROR offset=$pos attempt=$attempt $why"
            if {$attempt == 3} {error "Cannot read Flash at $pos"}
            after 1500
        }
        puts "DDR0_READ [exec sha256sum $f]"
        flush stdout
    }
}
offline
puts [exec python3 -B $root/lab.py verify --stage1-only --base-sha256 $digest]
if {$action eq "ddr-flash"} {
    write_cfgmem -format mcs -interface SPIx4 -size 256 -loadbit [list up 0x00000000 $bit] -file stage1.mcs
    set stop [validate size]
    if {![string is integer -strict $stop] || $stop <= 0 || $stop > 268435456 || $stop % 65536} {error "Bad SPI range"}
}
open_hw_manager
connect_hw_server -url localhost:3121
set target [get_hw_targets -quiet */Digilent/$serial]
if {[llength $target] != 1} {error "No unique cable for $serial"}
current_hw_target $target
open_hw_target
set dev [get_hw_devices -quiet xcvu13p_0]
if {[llength $dev] != 1 || [llength [get_hw_devices]] != 1} {error "Expected one xcvu13p_0"}
current_hw_device $dev
inspect $dev 0
offline
if {$action eq "ddr-sram"} {
    set_property PROGRAM.FILE $bit $dev
    program_hw_devices $dev
    inspect $dev 1
} else {
    set part [get_cfgmem_parts -of_objects $dev mt25qu02g-spi-x1_x2_x4]
    if {$part ne "mt25qu02g-spi-x1_x2_x4"} {error "Unexpected Flash part"}
    create_hw_cfgmem -hw_device $dev $part
    set mem [current_hw_cfgmem]
    set_property PROGRAM.UNUSED_PIN_TERMINATION pull-none $mem
    create_hw_bitstream -hw_device $dev [get_property PROGRAM.HW_CFGMEM_BITFILE $dev]
    program_hw_devices $dev
    refresh_hw_device -update_hw_probes false $dev
    capture $mem original $stop
    capture $mem confirm $stop
    # Vivado 2025.2 reports the JEDEC ID during each physical read.
    flush stdout
    set log_input [open jtag.out r]
    set lines [split [read $log_input] "\n"]
    close $log_input
    set matches 0
    foreach line $lines {
        if {![regexp {^Mfg ID} $line]} {continue}
        if {![regexp -nocase {^Mfg ID\s*:\s*20\s+Memory Type\s*:\s*bb\s+Memory Capacity\s*:\s*22\s+} $line]} {
            error "Unexpected Flash ID: $line"
        }
        incr matches
    }
    if {$matches < 2} {error "Missing JEDEC identification from backup reads"}
    puts "DDR0_FLASH_ID 20bb22 readings=$matches"
    puts [validate prepare]
    set image [file normalize aligned.mcs]
    set_property PROGRAM.FILES [list $image] $mem
    set_property PROGRAM.ADDRESS_RANGE use_file $mem
    set_property PROGRAM.PRM_FILE {} $mem
    set_property PROGRAM.BLANK_CHECK 1 $mem
    set_property PROGRAM.ERASE 1 $mem
    set_property PROGRAM.CFG_PROGRAM 1 $mem
    set_property PROGRAM.VERIFY 1 $mem
    set_property PROGRAM.CHECKSUM 0 $mem
    if {[get_property PROGRAM.ADDRESS_RANGE $mem] ne "use_file" || [get_property PROGRAM.FILES $mem] ne $image} {
        error "Refuse unbounded programming"
    }
    puts [validate check]
    offline
    set marker [open program.once {WRONLY CREAT EXCL} 0600]
    puts $marker "$bdf $serial $digest $stop"
    close $marker
    flush stdout
    program_hw_cfgmem $mem
    puts "DDR0_PROGRAM_VERIFY_COMPLETE"
    capture $mem readback $stop
    puts [validate after]
    boot_hw_device -timeout 60 $dev
    after 3500
    inspect $dev 2
}
close_hw_target
disconnect_hw_server
close_hw_manager
puts "DDR0_DEPLOY_PASS $action $serial $bdf $digest"
