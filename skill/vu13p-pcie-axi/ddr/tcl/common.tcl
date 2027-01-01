set src [file normalize [file dirname [info script]]/..]
set part xcvu13p-fhgb2104-2L-e
if {[version -short] ne "2025.2"} {error "Use Vivado 2025.2 for this platform"}
set_param general.maxThreads 8
