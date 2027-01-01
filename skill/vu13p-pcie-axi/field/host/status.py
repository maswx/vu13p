#!/usr/bin/env python3
"""Read-only VU13P PCIe/MCAP inspection. No BAR, driver or MCAP ownership changes."""
import argparse
import os
from pathlib import Path
import re
import struct

PCI = Path('/sys/bus/pci/devices')
IDCODE = 0x04b51093
BAR_SIZES = (1 << 20, 1 << 16, 0, 0, 0, 0)


def require(ok, message):
    if not ok:
        raise ValueError(message)


def bdf(value):
    value = value.lower()
    if re.fullmatch(r'[0-9a-f]{2}:[01][0-9a-f]\.0', value):
        value = '0000:' + value
    if not re.fullmatch(r'[0-9a-f]{4}:[0-9a-f]{2}:[01][0-9a-f]\.0', value):
        raise argparse.ArgumentTypeError('use a PCI function 0 address, e.g. 0000:1b:00.0')
    return value


def tag_number(value):
    if not re.fullmatch(r'(?:0x)?56[0-9a-fA-F]{6}', value):
        raise argparse.ArgumentTypeError('expected an eight-digit VU13P kit tag starting with 56')
    return int(value, 16)


def bar_sizes(pci):
    result = []
    for line in (pci / 'resource').read_text().splitlines()[:6]:
        start, end, flags = [int(v, 16) for v in line.split()]
        if start or end:
            require(start and end >= start and flags & 0x200, 'unassigned or non-memory BAR')
            result.append(end-start+1)
        else:
            result.append(0)
    return tuple(result)


def read_mcap(word):
    # Follow extended capabilities. Do not assume that 0x350 always holds MCAP.
    at, visited = 0x100, set()
    while at:
        require(0x100 <= at <= 0xffc and at % 4 == 0 and at not in visited,
                'invalid PCIe extended capability chain')
        visited.add(at)
        hdr = word(at)
        require(hdr not in (0, 0xffffffff), 'missing extended capability, check passthrough')
        if hdr & 0xffff == 0x000b and word(at+4) & 0xffff == 1:
            require(at <= 4096-0x2c and word(at+4) == 0x02c10001, 'expected UltraScale+ MCAP v1')
            return at, word(at+8), word(at+12), word(at+16), word(at+20)
        at = hdr >> 20
    raise ValueError('MCAP not found in extended capabilities')


def inspect(pci, expect=None, tag=None):
    driver = (pci / 'driver').resolve().name if (pci / 'driver').is_symlink() else None
    ids = tuple(int((pci / key).read_text(), 16) for key in
                ('vendor', 'device', 'subsystem_vendor', 'subsystem_device'))
    print('{} {:04x}:{:04x} subsystem={:04x}:{:04x} driver={}'.format(
        pci.name, *ids, driver or 'unbound'), flush=True)
    require(ids == (0x10ee, 0x903f, 0x10ee, 7), 'unexpected PCI identity, stop')
    bars = bar_sizes(pci)
    print('BAR bytes={} upstream={}'.format(bars, pci.resolve().parent.name), flush=True)
    require(bars == BAR_SIZES, 'expected BAR0=1 MiB and BAR1=64 KiB only')
    with (pci / 'config').open('rb', buffering=0) as cfg:
        def word(offset):
            raw = os.pread(cfg.fileno(), 4, offset)
            require(len(raw) == 4, 'short PCI config read at {:#x}, check privileges and passthrough'.format(offset))
            return struct.unpack('<I', raw)[0]
        require(word(0) == 0x903f10ee and word(0x2c) == 0x000710ee, 'config and sysfs identity mismatch')
        at, chip, version, status, ctrl = read_mcap(word)
        msi = word(0x48)
        command = word(4) & 0xffff
    print('MCAP v1 @{:#x} IDCODE={:08X} tag={:08X} status={:#010x} control={:#010x}'.format(
        at, chip, version, status, ctrl))
    print('Design Switch={} MSI@48={} command={:#06x}'.format(
        (ctrl >> 12) & 1, bool(msi & 0x10000) if msi & 255 == 5 else 'unknown', command), flush=True)
    require(not chip or chip & 0x0fffffff == IDCODE, 'wrong FPGA IDCODE')
    require(not status & 0x0100f101 and ctrl in (0, 0x1000),
            'MCAP error, FIFO, busy or unknown control, stop and inspect')
    if tag is not None:
        require(version == tag, 'wrong Stage 1 tag, expected {:08X}'.format(tag))
    if expect == 'ddr':
        print('DFX over PCIe. Use BAR0 shell status to check isolation.')
    elif expect in ('waiting', 'running') or version == 0x5673ee6a:
        if ctrl:
            print('Tandem application selected. Do not resend tandem2.')
        else:
            print('Tandem application isolated. Do not access BARs or bind XDMA.')
    if tag is None:
        print('Kit not checked. Match the deployment record and verify the platform before using BARs.')
    if expect:
        require(tag is not None and tag >> 24 == 0x56, 'a verified base tag is required')
        require(msi & 0xffff == 0x7005 and not msi & 0xe0000, 'unexpected MSI capability at 0x48')
        require(command & 2, 'PCI memory decoding is off')
        if expect == 'waiting':
            require(ctrl == 0 and status == 0 and not driver and not command & 4,
                    'need clean Stage 1, no driver and no bus mastering')
        elif expect == 'ddr':
            require(tag != 0x5673ee6a and driver in (None, 'xdma', 'vuxdma'), 'unexpected DDR0 platform or driver')
        elif expect == 'running':
            require(ctrl == 0x1000 and driver in (None, 'xdma'), 'expected active Stage 2 and no conflicting driver')
        else:
            raise ValueError('unknown state')
        print('PASS {} tag={:08X}'.format(expect, tag), flush=True)
    return version


if __name__ == '__main__':
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument('--bdf', type=bdf, required=True)
    parser.add_argument('--expect', choices=('waiting', 'running'))
    parser.add_argument('--tag', type=tag_number, help='hex tag from the verified Stage 1 record')
    args = parser.parse_args()
    try:
        inspect(PCI / args.bdf, args.expect, args.tag)
    except (ValueError, OSError) as exc:
        parser.exit(1, 'STOP {}\n'.format(exc))
