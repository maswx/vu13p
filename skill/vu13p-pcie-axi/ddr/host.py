"""XDMA memory-mapped example. One synchronous H2C, one IRQ0, one C2H per frame."""
from contextlib import contextmanager, ExitStack
import fcntl
import mmap
import os
from pathlib import Path
import select
import struct
import time

from field.host import status, load
from field.host.check import rd, wr, mapped_node, msi_vector, irq_count
from . import kit
from .kit import require

IDS = dict(fir=0x46495233, difference=0x44494631, magnitude=0x41425331, threshold=0x42494e38)
SHELL = 0xff000
ISOLATE = SHELL + 4


def validate(src, dst, size):
    require(0 < size <= 1 << 24 and size % 16 == 0, 'need 16 B to 16 MiB, multiple of 16 B')
    for addr in (src, dst):
        require(0 <= addr <= (1 << 32)-size and addr % 256 == 0, 'DDR0 range or 256 B alignment error')
    require(abs(src-dst) >= size, 'overlapping input/output buffers')


def reference(name, data, threshold):
    if name == 'threshold':
        return data.translate(bytes(0 if x < threshold else 255 for x in range(256)))
    result = bytearray(len(data))
    prev = older = 0
    for i, (x,) in enumerate(struct.iter_unpack('<h', data)):
        if name == 'fir':
            y = (x + 2*prev + older) >> 2
        elif name == 'difference':
            y = (x - prev) >> 1
        elif name == 'magnitude':
            y = min(32767, abs(x))
        else:
            raise ValueError('unknown kernel')
        struct.pack_into('<h', result, 2*i, y)
        older, prev = prev, x
    return bytes(result)


@contextmanager
def board(root, bdf, expected):
    tag = kit.verify_boot(root, expected) if expected else kit.verify(root)
    pci = status.PCI/bdf
    status.inspect(pci, 'ddr', tag)
    pci = pci.resolve()
    driver = (pci/'driver').resolve().name
    require(driver in ('xdma', 'vuxdma'), 'bind targeted XDMA first')
    entries = [d for d in (Path('/sys/class')/driver).glob(driver+'*_user')
               if pci in d.resolve().parents or (d/'device').resolve() == pci]
    require(len(entries) == 1, 'no unique XDMA device for ' + bdf)
    prefix = '/dev/' + entries[0].name[:-5]
    with ExitStack() as stack:
        def node(suffix, flags=os.O_RDONLY):
            return mapped_node(stack, pci, prefix, suffix, flags)
        user = node('user', os.O_RDWR)
        fcntl.flock(user, fcntl.LOCK_EX | fcntl.LOCK_NB)
        ctrl = node('control')
        require(rd(ctrl, 0x2000) >> 16 == 0x1fc2 and rd(ctrl, 0x3000) >> 16 == 0x1fc3
                and rd(ctrl, 0) & 0xffff8000 == 0x1fc00000 and rd(ctrl, 0x1000) & 0xffff8000 == 0x1fc10000,
                'expected XDMA AXI-MM engines')
        require(rd(user, SHELL) == 0x44445230, 'DDR0 shell ID mismatch')
        flags = rd(user, ISOLATE)
        print('{} shell={:#x} idle={} calibrated={} link={} MSI={}'.format(
            prefix, flags, *[bool(flags & bit) for bit in (4, 8, 16, 32)]), flush=True)
        require(flags == 0x3e, 'need calibrated, connected, MSI-enabled, released and idle shell')
        yield pci, user, ctrl, node


def program(root, name, bdf, xvsecctl, expected, commit):
    tag = kit.verify(root, name, expected)
    with board(root, bdf, expected) as (_, user, ctrl, node):
        print('Active application {:08X}'.format(rd(user, 0)))
        if not commit:
            print('Preflight only. No isolation or MCAP write.')
            return

        def isolate(enable):
            require(rd(user, ISOLATE) == (0x3e if enable else 0x39), 'unexpected isolation state')
            wr(user, ISOLATE, int(enable))
            require(rd(user, ISOLATE) == (0x39 if enable else 0x3e), 'isolation handshake failed')

        load.send(root, name, bdf, xvsecctl, expected, tag, kit, isolate)
        image = rd(user, 0)
        print('New application {:08X}'.format(image))
        if name in IDS:
            require(image == IDS[name], 'unexpected Stage 2 ID')


def frame(user, event, writer, reader, irq, src, dst, tx, rx, threshold):
    size = len(tx)
    validate(src, dst, size)
    poll = select.poll()
    poll.register(event, select.POLLIN)
    require(rd(user, 4) & 0x7b == 0x70 and not poll.poll(0), 'busy or stale IRQ')
    count, ack = rd(user, 12), rd(user, 32)
    require(os.pwrite(writer, tx, src) == size, 'short H2C')
    for off, value in ((16, src), (20, dst), (24, size), (28, threshold)):
        wr(user, off, value)
        require(rd(user, off) == value, 'descriptor readback error')
    first = irq_count(irq)
    wr(user, 8, 1)
    events = poll.poll(5000)
    require(events and events[0][1] & select.POLLIN and os.read(event, 4) == struct.pack('<I', 1),
            'missing IRQ0, status={:#x}'.format(rd(user, 4)))
    flags, last = rd(user, 4), irq_count(irq)
    require(flags & 11 == 10 and rd(user, 32) == (ack+1) & 0xffffffff and last > first,
            'missing ACK, spurious IRQ or unfinished frame')
    wr(user, 8, 2)
    deadline = time.monotonic()+0.2
    while rd(user, 4) & 2:
        require(time.monotonic() < deadline, 'IRQ0 did not deassert')
    require(not flags & 4 and rd(user, 12) == (count+1) & 0xffffffff, 'DMA response or frame counter error')
    require(reader.seek(dst) == dst and reader.readinto(rx) == size, 'short C2H')
    print('IRQ {} {} -> {} ACK {} -> {} frame {} -> {}'.format(
        irq, first, last, ack, rd(user, 32), count, rd(user, 12)), flush=True)


def run(args):
    require(args.frames > 0 and 0 <= args.threshold <= 255, 'invalid frames or threshold')
    size = args.input.stat().st_size if args.input else args.size
    validate(args.src, args.dst, size)
    data = args.input.read_bytes() if args.input else None
    require(data is None or len(data) == size, 'input changed')
    require(not args.output or args.frames == 1 and not args.output.exists(), 'output requires one frame and a new path')
    with board(args.out, args.bdf, args.base_sha256) as (pci, user, ctrl, node):
        require(rd(user, 0) == IDS[args.example], 'wrong application ID, no writes')
        irq = msi_vector(pci)
        require(rd(ctrl, 0x2004) & 1 and not rd(ctrl, 0x2040) & 1, 'masked or active IRQ0')
        event = node('events_0')
        writer = node('h2c_0', os.O_WRONLY)
        with mmap.mmap(-1, size) as tx, mmap.mmap(-1, size) as rx, \
                os.fdopen(node('c2h_0'), 'rb', buffering=0, closefd=False) as reader:
            for i in range(args.frames):
                tx[:] = data if data is not None else os.urandom(size)
                frame(user, event, writer, reader, irq, args.src, args.dst, tx, rx, args.threshold)
                gold = reference(args.example, tx[:], args.threshold)
                if rx[:] != gold:
                    offset = next(j for j, (a,b) in enumerate(zip(rx[:], gold)) if a != b)
                    raise ValueError('frame {} differs at byte {}: got {:02x}, expected {:02x}'.format(
                        i, offset, rx[offset], gold[offset]))
                if args.output:
                    with args.output.open('xb') as f:
                        f.write(rx)
        print('PASS {} {} x {} bytes H2C -> DDR0 -> ADI DMAC -> IRQ0 -> C2H'.format(
            args.example, args.frames, size))
