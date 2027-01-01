source [file join [file dirname [info script]] common.tcl]
lassign $argv input define
set files [lsort [glob -nocomplain -directory $input *.sv *.v]]
if {![llength $files]} {error "No RTL in $input"}
puts "USER_RTL $files define=$define"
read_verilog [lsort [glob -directory $src/adi *.v]]
read_verilog -sv $files
set opts {}
if {$define ne ""} {lappend opts -verilog_define $define}
synth_design -mode out_of_context -part $part -top user_top -include_dirs [list $src/rtl $src/adi $input] {*}$opts
write_checkpoint user.dcp
