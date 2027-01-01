#!/usr/bin/env python3
"""Targeted PCIe removal and parent-bus rescan during SRAM or Flash deployment."""
import argparse
import json
from pathlib import Path
import re
import subprocess
import sys
import time

if __package__:
    from . import status
else:
    import status

require = status.require


def identity(pci):
    require(pci.is_dir() and not (pci / 'driver').is_symlink() and not (pci / 'net').exists(),
            'expected an unbound endpoint, no network interface')
    require(not any((Path('/sys/module') / mod).exists() for mod in ('xvsec', 'xdma')),
            'check XVSEC/XDMA ownership before changing enumeration')
    require(int((pci / 'enable').read_text()) == 0, 'endpoint still enabled')
    status.inspect(pci)
    with (pci/'config').open('rb', buffering=0) as f:
        header = f.read(64)
        require(len(header) == 64 and not header[4] & 4, 'check bus mastering')
    # Wait for all users to release both BARs. fuser reports 1 for no users.
    users = subprocess.run(['fuser', str(pci/'resource0'), str(pci/'resource1')])
    require(users.returncode == 1, 'BAR owner or fuser problem')
    parent = pci.resolve().parent
    require(re.fullmatch(r'[0-9a-f]{4}:[0-9a-f]{2}:[01][0-9a-f]\.[0-7]', parent.name),
            'expected a dedicated upstream PCI bridge')
    bus = parent / 'pci_bus' / pci.name[:7]
    require((bus / 'rescan').exists() and list(parent.glob('????:??:??.?')) == [pci.resolve()],
            'expected one endpoint on the target bus')
    return dict(bdf=pci.name, parent=parent.name, resource=(pci/'resource').read_text(), header=header.hex())


def action(command, pci, snapshot):
    if command == 'inspect':
        data = identity(pci)
        with snapshot.open('x') as out:
            json.dump(data, out, indent=2)
            out.write('\n')
        print('Saved {} parent={} in {}'.format(pci.name, data['parent'], snapshot))
        return
    saved = json.loads(snapshot.read_text())
    require(saved['bdf'] == pci.name, 'snapshot BDF mismatch')
    if command == 'remove':
        require(identity(pci) == saved, 'device identity or resources changed since inspection')
        (pci/'remove').write_text('1\n')
        require(not pci.exists(), 'device removal incomplete')
        print('Removed {}. Check JTAG Stage 1 before rescan.'.format(pci.name))
        return
    require(not pci.exists() and re.fullmatch(r'[0-9a-f]{4}:[0-9a-f]{2}:[01][0-9a-f]\.[0-7]', saved['parent']),
            'endpoint already present or invalid parent')
    parent = (pci.parent / saved['parent']).resolve(strict=True)
    bus = parent / 'pci_bus' / pci.name[:7]
    require(not list(parent.glob('????:??:??.?')) and (bus/'rescan').exists(),
            'parent bus already occupied or changed')
    (bus/'rescan').write_text('1\n')
    end = time.monotonic()+5
    while not pci.exists() and time.monotonic() < end:
        time.sleep(0.1)
    require(pci.exists() and pci.resolve().parent == parent, 'BDF changed or missing, inspect PCI enumeration')
    status.inspect(pci)
    print('Rescanned {}. Verify the deployment tag and configuration mode before using the card.'.format(bus.name))


if __name__ == '__main__':
    ap = argparse.ArgumentParser(description=__doc__)
    ap.add_argument('action', choices=('inspect', 'remove', 'rescan'))
    ap.add_argument('--bdf', required=True, type=status.bdf)
    ap.add_argument('--snapshot', type=Path, required=True)
    args = ap.parse_args()
    try:
        action(args.action, status.PCI / args.bdf, args.snapshot)
    except (OSError, ValueError, KeyError) as error:
        sys.exit('STOP ' + str(error))
