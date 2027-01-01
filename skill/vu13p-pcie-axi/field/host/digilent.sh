#!/usr/bin/env bash
# Optional helper for Digilent FT2232 (0403:6010), JTAG on interface A.
# Run as the developer, with sudo credentials for the scoped USB operations.
set -euo pipefail
umask 077
root=$(cd "$(dirname "$0")/../.." && pwd -P)
cd "$root"
action=${1:?use probe USB_SERIAL or sram USB_SERIAL BDF BASE_SHA256}
serial=${2:?supply the FT2232 USB serial without the Vivado channel suffix}
[[ $serial =~ ^[A-Za-z0-9_-]+$ && $EUID != 0 ]]
bit=
script="$root/field/tcl/jtag.tcl"
extra=()
case "$action" in
    probe) [[ $# == 2 ]] ;;
    ddr-flash|ddr-sram)
        [[ $# == 4 && $3 =~ ^0000:[0-9a-f]{2}:[01][0-9a-f]\.0$ && $4 =~ ^[0-9a-f]{64}$ ]]
        test -d myip
        test ! -e "/sys/bus/pci/devices/$3"
        python3 -B lab.py verify --stage1-only --base-sha256 "$4"
        bit="$root/build/ddr/fir/stage1.bit"
        script="$root/ddr/tcl/deploy.tcl"
        extra=("$3" "$4")
        ;;
    sram)
        test ! -d ddr || { echo "Use ddr/deploy.sh in a DDR0 workspace" >&2; exit 1; }
        [[ $# == 4 && $3 =~ ^0000:[0-9a-f]{2}:[01][0-9a-f]\.0$ && $4 =~ ^[0-9a-f]{64}$ ]]
        test -d myip
        if [[ -e /sys/bus/pci/devices/$3 ]]; then
            echo "Remove the confirmed, idle target with slot.py before JTAG Stage 1" >&2
            exit 1
        fi
        python3 -B lab.py verify --base-sha256 "$4"
        bit="$root/build/field/loop/vu13p_tandem1.bit"
        ;;
    *) echo "Expected probe, sram, ddr-flash or ddr-sram" >&2; exit 2 ;;
esac
for utility in getfacl setfacl fuser ss setsid hw_server vivado; do
    command -v "$utility" >/dev/null
done
matches=()
for dev in /sys/bus/usb/devices/*; do
    [[ -r "$dev/serial" ]] || continue
    if [[ $(cat "$dev/serial") == "$serial" && $(cat "$dev/idVendor") == 0403 && $(cat "$dev/idProduct") == 6010 ]]; then
        matches+=("$dev")
    fi
done
[[ ${#matches[@]} == 1 ]] || { echo "Need a unique FT2232 with this serial" >&2; exit 1; }
usb=${matches[0]}
intf=${usb##*/}:1.0
driver=/sys/bus/usb/drivers/ftdi_sio
bind=/sys/bus/usb/devices/$intf/driver
[[ $(realpath -e "$bind") == "$driver" ]] || { echo "Expected ftdi_sio on channel A" >&2; exit 1; }
index=$(cat "$usb/devnum")
printf -v node '/dev/bus/usb/%03d/%03d' "$(cat "$usb/busnum")" "$index"
test -c "$node"
shopt -s nullglob
users=("$node")
for tty in "$usb":1.*/ttyUSB*; do users+=("/dev/${tty##*/}"); done
sudo -n true
if sudo -n fuser "${users[@]}"; then echo "Cable busy" >&2; exit 1; fi
listeners=$(ss -ltn)
if grep -q ':3121 ' <<<"$listeners"; then echo "Port 3121 in use, check hw_server" >&2; exit 1; fi
mkdir -p build
dir=$(mktemp -d "$root/build/jtag-XXXXXXXX")
echo "JTAG log directory $dir"
if [[ $action == ddr-flash ]]; then
    echo "Two backup reads, Flash erase/program/verify and independent readback can take several minutes."
    echo "Follow progress in $dir/jtag.out. Keep power and USB connected."
fi
cd "$dir"
getfacl -p "$node" >usb.acl
same_cable() {
    [[ -r "$usb/serial" && $(cat "$usb/serial") == "$serial" && $(cat "$usb/devnum") == "$index" ]]
}
restore() {
    local attempt
    if [[ -n ${pid:-} ]]; then
        kill -TERM -- "-$pid" 2>/dev/null || true
        wait "$pid" 2>/dev/null || true
    fi
    same_cable || { echo "USB mapping changed, inspect ACL and driver" >&2; exit 1; }
    sudo -n setfacl --restore usb.acl
    getfacl -p "$node" | cmp - usb.acl
    # usbfs may still own the interface just after hw_server exits.
    for attempt in {1..15}; do
        same_cable || break
        if [[ $(realpath -e "$bind" 2>/dev/null || true) == "$driver" ]]; then
            echo "USB_RESTORED $intf"
            return
        fi
        if [[ ! -e "$bind" ]]; then
            printf '%s' "$intf" | sudo -n tee "$driver/bind" >/dev/null || true
        fi
        sleep 1
    done
    echo "Check $intf driver binding before continuing" >&2
    exit 1
}
trap restore EXIT
trap 'exit 130' INT TERM
same_cable
sudo -n setfacl -m "u:$(id -un):rw" "$node"
printf '%s' "$intf" | sudo -n tee "$driver/unbind" >/dev/null
# Disable unused GDB ports. Limit cable discovery as well as the Tcl target.
setsid hw_server -s tcp:127.0.0.1:3121 -p0 -e "set jtag-port-filter $serial" >server.log 2>&1 &
pid=$!
sleep 2
kill -0 "$pid" || { tail -20 server.log; exit 1; }
vivado -mode batch -nojournal -log jtag.log -source "$script" \
    -tclargs "$action" "${serial}A" "$bit" "${extra[@]}" >jtag.out 2>&1 || { tail -25 jtag.out; exit 1; }
if [[ $action == ddr-* ]]; then
    grep -E '^DDR0_|^Mfg ID' jtag.out
    grep -q '^DDR0_DEPLOY_PASS ' jtag.out
fi
grep -E '^VU13P |^SRAM_STAGE1_PASS |Opening hw_target' jtag.out
if [[ $action == sram ]]; then grep -q '^SRAM_STAGE1_PASS ' jtag.out; fi
