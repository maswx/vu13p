#!/usr/bin/env python3
"""Exercise only the VU13P LOOP and XOR1 sample images, after Design Switch."""
import argparse
from concurrent.futures import ThreadPoolExecutor, TimeoutError as FutureTimeout
from contextlib import ExitStack
import fcntl
import mmap
import os
from pathlib import Path
import re
import select
import stat
import struct
import sys
import time

if __package__:
    from . import status
else:
    import status

require = status.require
MASK = 0x01220344
IMAGES = {'loop': 0x4c4f4f50, 'xor': 0x584f5231}


def expected_stream(data, mask):
    key = struct.pack('<I', mask)
    return bytes(b ^ key[i % 4] for i, b in enumerate(data))


def rd(fd, off):
    buf = os.pread(fd, 4, off)
    require(len(buf) == 4, 'short MMIO read at {:#x}'.format(off))
    return struct.unpack('<I', buf)[0]


def wr(fd, off, value):
    require(os.pwrite(fd, struct.pack('<I', value), off) == 4, 'short MMIO write')


def irq_count(irq):
    lines = Path('/proc/interrupts').read_text().splitlines()
    cpus = len(lines[0].split())
    for row in lines[1:]:
        fields = row.split()
        if fields and fields[0] == irq+':' and 'xdma' in row.lower():
            return sum(map(int, fields[1:cpus+1]))
    raise ValueError('missing XDMA interrupt ' + irq)


def msi_vector(pci):
    vectors = list((pci / 'msi_irqs').iterdir())
    require(len(vectors) == 1 and vectors[0].read_text().strip() == 'msi', 'expected a single MSI')
    return vectors[0].name


def device_for(pci, sys_class=Path('/sys/class/xdma')):
    devices = []
    for entry in sys_class.glob('xdma*_user'):
        if re.fullmatch(r'xdma[0-9]+_user', entry.name) and (
                pci in entry.resolve().parents or (entry / 'device').resolve() == pci):
            devices.append('/dev/' + entry.name[:-5])
    require(len(devices) == 1, 'expected exactly one XDMA user device for ' + pci.name)
    return devices[0]


def mapped_node(stack, pci, prefix, suffix, flags=os.O_RDONLY):
    node = Path(prefix+'_'+suffix)
    fd = os.open(str(node), flags | os.O_NOFOLLOW)
    stack.callback(os.close, fd)
    info = os.fstat(fd)
    require(stat.S_ISCHR(info.st_mode), 'not a character device: ' + str(node))
    n = info.st_rdev
    dev = Path('/sys/dev/char/{}:{}'.format(os.major(n), os.minor(n)))
    require(dev.resolve().name == node.name and (pci in dev.resolve().parents or
            (dev/'device').resolve() == pci), 'XDMA node/BDF mismatch: ' + str(node))
    return fd


def registers(user, image):
    original = rd(user, 16)
    try:
        for value in (0, 1, 0xffffffff, 0xdecafbad):
            wr(user, 16, value)
            preview = value ^ 0xffffffff if image == 'xor' else value
            require(rd(user, 16) == value and rd(user, 20) == preview, 'AXI-Lite mismatch')
    finally:
        wr(user, 16, original)
    require(rd(user, 16) == original, 'mask restore failed')
    print('PASS BAR0 AXI-Lite ' + image)


def dma(user, node, image, size, count):
    # XDMA requires concurrent I/O: the two-entry stream stage cannot buffer
    # a whole packet. Page-aligned buffers keep both channel offsets at zero.
    reader = node('c2h_0')
    writer = node('h2c_0', os.O_WRONLY)
    original = rd(user, 16)
    mask = MASK if image == 'xor' else 0
    try:
        if image == 'xor':
            wr(user, 16, mask)
            require(rd(user, 16) == mask, 'mask readback mismatch')
        with mmap.mmap(-1, size) as tx, mmap.mmap(-1, size) as rx, \
                os.fdopen(reader, 'rb', buffering=0, closefd=False) as stream, \
                ThreadPoolExecutor(max_workers=1) as pool:
            for _ in range(count):
                tx[:] = os.urandom(size)
                expected = expected_stream(tx[:], mask)
                before = rd(user, 28)
                reply = pool.submit(stream.readinto, rx)
                require(os.write(writer, tx) == size, 'short H2C')
                require(reply.result(timeout=30) == size, 'short C2H')
                require(rx[:] == expected, 'C2H data mismatch')
                require(rd(user, 28) == (before+1) & 0xffffffff, 'unexpected C2H TLAST count')
    finally:
        if image == 'xor':
            wr(user, 16, original)
    print('PASS DMA {} x {} bytes {} and TLAST'.format(count, size, image))


def interrupts(pci, user, ctrl, event, count):
    irq = msi_vector(pci)
    require(rd(ctrl, 0x3014) & 3 == 1 and rd(user, 4) & 2, 'MSI disabled')
    require(rd(ctrl, 0x2004) & 1 and not rd(ctrl, 0x2040) & 1, 'IRQ0 masked or busy')
    poll = select.poll()
    poll.register(event, select.POLLIN)
    first = irq_count(irq)
    for i in range(count):
        require(not poll.poll(0) and not rd(user, 4) & 4, 'stale event')
        before, ack = irq_count(irq), rd(user, 12)
        wr(user, 8, 1)
        events = poll.poll(1500)
        state, sent, after = rd(user, 4), rd(user, 12), irq_count(irq)
        ok = bool(events and events[0][1] & select.POLLIN and os.read(event, 4) == struct.pack('<I', 1))
        if i == 0 or not ok or after <= before:
            print('IRQ {} Linux {} -> {}, ACK {} -> {}, status={:#x}, event={}'.format(
                irq, before, after, ack, sent, state, ok), flush=True)
        require(state & 12 == 12 and sent == (ack+1) & 0xffffffff, 'missing hardware ACK, inspect before retry')
        wr(user, 8, 2)
        deadline = time.monotonic()+0.1
        while rd(user, 4) & 4:
            require(time.monotonic() < deadline, 'IRQ remains asserted')
        require(ok and after > before, 'Linux MSI/event delivery failed')
    print('PASS {} MSI events on IRQ {} ({} -> {})'.format(count, irq, first, irq_count(irq)))


def run(args):
    pci = status.PCI / args.bdf
    status.inspect(pci, 'running', args.tag)
    pci = pci.resolve()
    require((pci / 'driver').resolve().name == 'xdma', 'expected XDMA driver')
    device = device_for(pci)
    require(args.device is None or args.device == device, 'requested XDMA node does not match the BDF')
    print('Checking {} against {}'.format(device, pci.name), flush=True)
    with ExitStack() as stack:
        def node(suffix, flags=os.O_RDONLY):
            return mapped_node(stack, pci, device, suffix, flags)

        user = node('user', os.O_RDWR)
        fcntl.flock(user, fcntl.LOCK_EX | fcntl.LOCK_NB)
        ctrl = node('control')
        require(rd(ctrl, 0x2000) >> 16 == 0x1fc2 and rd(ctrl, 0x3000) >> 16 == 0x1fc3,
                'BAR1 does not look like XDMA control')
        require(rd(user, 0) == 0x56553133 and rd(user, 24) == IMAGES[args.confirm_image],
                'VU13 or example ID mismatch, no writes')
        require(rd(user, 4) & 5 == 1, 'link down or IRQ already pending')
        if args.test == 'registers':
            registers(user, args.confirm_image)
        elif args.test == 'dma':
            require(rd(ctrl, 0) & 0xffff8000 == 0x1fc08000 and
                    rd(ctrl, 0x1000) & 0xffff8000 == 0x1fc18000,
                    'expected H2C0 and C2H0 streaming engines')
            dma(user, node, args.confirm_image, args.size, args.count)
        else:
            interrupts(pci, user, ctrl, node('events_0'), args.count)


if __name__ == '__main__':
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument('test', choices=('registers', 'dma', 'msi'))
    parser.add_argument('--bdf', type=status.bdf, required=True)
    parser.add_argument('--tag', type=status.tag_number, required=True, help='verified Stage 1 tag')
    parser.add_argument('--device', help='/dev/xdmaN prefix, otherwise discovered from the BDF')
    parser.add_argument('--confirm-image', choices=sorted(IMAGES), required=True)
    parser.add_argument('--size', type=int, default=4096, help='DMA bytes per frame')
    parser.add_argument('--count', type=int, default=1, help='number of DMA frames or MSI events')
    a = parser.parse_args()
    if a.count <= 0 or not 0 < a.size <= 1024*1024 or a.size % 64:
        parser.error('positive count and size in 64-byte units up to 1 MiB required')
    try:
        run(a)
    except (ValueError, OSError, RuntimeError, FutureTimeout) as exc:
        sys.exit('FAIL ' + str(exc))
