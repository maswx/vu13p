#!/usr/bin/env bash
# Maintenance only. Default action is SPIx4 flash. The chosen endpoint must be unbound.
set -euo pipefail
umask 077
cd "$(dirname "$0")/.."
serial=${1:?supply Digilent FT2232 serial without channel suffix}
bdf=${2:?supply full BDF}
digest=${3:?supply trusted base.sha256 digest}
mode=${4:-flash}
[[ $# -le 4 && $EUID != 0 && $mode =~ ^(flash|sram)$ && $serial =~ ^[[:alnum:]_-]+$ ]]
[[ $bdf =~ ^0000:[a-f0-9]{2}:[01][a-f0-9]\.0$ && $digest =~ ^[a-f0-9]{64}$ ]]
test -d myip
lock=/tmp/vu13p-$(id -u)
mkdir -p "$lock"
test ! -L "$lock" && test -O "$lock" || exit 1
exec 9>>"$lock/board.lock"
flock -n 9 || { echo "Board reserved by another task ($lock/board.lock)" >&2; exit 1; }
python3 -B lab.py verify --stage1-only --base-sha256 "$digest"
pci="/sys/bus/pci/devices/$bdf"
test -d "$pci" || { echo "Missing PCI endpoint $bdf" >&2; exit 1; }
test ! -L "$pci/driver" || { echo "Endpoint $bdf is still bound to $(readlink "$pci/driver")" >&2; exit 1; }
test ! -e /sys/module/vuxdma || { echo "Check ownership of the VU13P driver first" >&2; exit 1; }
sudo -n true
snapshot="$(mktemp -d "$PWD/build/slot-XXXXXXXX")/target.json"
slot() {
    sudo -n python3 -B field/host/slot.py "$1" --bdf "$bdf" --snapshot "$snapshot"
}
slot inspect
bash field/host/digilent.sh probe "$serial"
slot remove
bash field/host/digilent.sh "ddr-$mode" "$serial" "$bdf" "$digest"
slot rescan
sudo -n python3 -B lab.py status --bdf "$bdf" --base-sha256 "$digest" --expect
