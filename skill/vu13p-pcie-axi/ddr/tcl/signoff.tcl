report_route_status -file route.rpt
report_drc -file drc.rpt
report_timing_summary -report_unconstrained -file timing.rpt
report_bus_skew -file bus_skew.rpt
set f [open bus_skew.rpt r]
set skew [read $f]
close $f
if {![string match {*Slack (MET)*} $skew] || [string match {*VIOLATED*} $skew]} {
    error "Check bus_skew.rpt"
}
report_utilization -hierarchical -file utilization.rpt
report_io -file io.rpt
set setup [get_property SLACK [get_timing_paths -delay_type max -max_paths 1]]
set hold [get_property SLACK [get_timing_paths -delay_type min -max_paths 1]]
if {![string is double -strict $setup] || ![string is double -strict $hold] || $setup < 0 || $hold < 0} {
    error "Timing failed: setup=$setup hold=$hold"
}
if {[llength [get_drc_violations -quiet -filter {SEVERITY == Error}]]} {error "DRC errors"}
set f [open route.rpt r]
set routing [read $f]
close $f
if {![regexp {of routable nets[. ]+:[ ]*([0-9]+)} $routing -> total] ||
    ![regexp {of fully routed nets[. ]+:[ ]*([0-9]+)} $routing -> routed] ||
    ![regexp {of nets with routing errors[. ]+:[ ]*([0-9]+)} $routing -> errors] ||
    !$total || $total != $routed || $errors != 0} {error "Incomplete route, check route.rpt"}
set f [open timing.rpt r]
set timing [read $f]
close $f
if {![regexp {All user specified timing constraints are met} $timing] ||
    ![regexp {checking unconstrained_internal_endpoints \(0\)} $timing]} {error "Check timing.rpt"}
puts "ROUTE_PASS setup_ns=$setup hold_ns=$hold nets=$routed"
