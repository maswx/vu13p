#!/usr/bin/env python3
"""Offline checks for the released VU13P Stage 1, one 256 MiB SPIx4 at address 0.

Never connects to a board. The aligned MCS includes the original sector tail.
Keep the MCS and raw data outside repositories shared with other developers.
"""
import argparse
import hashlib
import os
from pathlib import Path
import re
import sys

if __package__:
    from .. import kit
else:
    sys.path.insert(0, str(Path(__file__).resolve().parents[2]))
    from field import kit

require = kit.require
TOTAL = 256 << 20
SECTOR = 1 << 16
PAYLOAD = 0x2b15e8
DIGEST = 'd1f696f17d74d2f64f7daef50d9ee42488d9449e3c433229563b0dd62077368a'
SYNC = bytes.fromhex('000000bb 11220044 ffffffff ffffffff aa995566')
SPI = bytes.fromhex('3003e001 0000066c')
IDCODE = bytes.fromhex('30018001 04b51093')
DIRECT = bytes.fromhex('30022001 00000000 30020001 00000000 30008001 00000000')


def direct_header(data):
    """Recognize the direct-boot prefix used on this specific lab board."""
    return (data[:64] == b'\xff'*64 and data[64:84] == SYNC and data[88:96] == SPI
            and data[112:136] == DIRECT and data[188:196] == IDCODE)


def decode(path, length):
    """Require contiguous Intel HEX from byte zero. Never fill a gap with 0xFF."""
    base, image, eof = 0, bytearray(), False
    with path.open('r', encoding='ascii') as stream:
        for lineno, line in enumerate(stream, 1):
            err = 'invalid MCS {} line {}'.format(path, lineno)
            line = line.rstrip('\r\n')
            require(not eof and re.fullmatch(':[0-9A-Fa-f]{10,520}', line), err)
            packet = bytes.fromhex(line[1:])
            require(len(packet) == packet[0]+5 and sum(packet) % 256 == 0, err)
            addr, kind = int.from_bytes(packet[1:3], 'big'), packet[3]
            data = packet[4:-1]
            if kind == 4:
                require(addr == 0 and len(data) == 2, err)
                base = int.from_bytes(data, 'big') << 16
                require(base == len(image) and base < length, err)
            elif kind == 0:
                require(data and addr+len(data) <= 65536 and base+addr == len(image)
                        and len(image)+len(data) <= length, err)
                image.extend(data)
            elif kind == 1:
                require(addr == 0 and not data, err)
                eof = True
            else:
                raise ValueError(err)
    require(eof and len(image) == length, 'incomplete MCS: ' + str(path))
    return bytes(image)


def record(addr, kind, data):
    head = bytes([len(data)]) + addr.to_bytes(2, 'big') + bytes([kind]) + data
    return ':' + (head + bytes([-sum(head) & 255])).hex().upper() + '\n'


def encode(path, data):
    # Retained sector bytes may include private data, regardless of umask.
    fd = os.open(str(path), os.O_WRONLY | os.O_CREAT | os.O_EXCL, 0o600)
    with os.fdopen(fd, 'w', encoding='ascii') as output:
        for i in range(0, len(data), 16):
            if not i % 65536:
                output.write(record(0, 4, (i >> 16).to_bytes(2, 'big')))
            output.write(record(i % 65536, 0, data[i:i+16]))
        output.write(record(0, 1, b''))


def compare(reference, actual, replacement=b''):
    """Validate independent full-chip reads. Only replacement may differ."""
    for path in (reference, actual):
        require(not path.is_symlink() and path.is_file() and path.stat().st_size == TOTAL,
                'expected a complete raw Flash read: ' + str(path))
    require(not reference.samefile(actual), 'two different captures required')
    digest = hashlib.sha256()
    with reference.open('rb') as src, actual.open('rb') as dst:
        for offset in range(0, TOTAL, 1 << 20):
            before, observed = src.read(1 << 20), dst.read(1 << 20)
            require(len(before) == len(observed) == min(1 << 20, TOTAL-offset), 'short read')
            prefix = replacement[offset:offset+len(before)]
            expected = prefix + before[len(prefix):]
            if expected != observed:
                i = next(i for i, (a, b) in enumerate(zip(expected, observed)) if a != b)
                raise ValueError('Flash mismatch at byte {:#x}'.format(offset+i))
            digest.update(observed)
    return digest.hexdigest()


def validate(root, mcs, before, aligned, prepare=False, after=None, tail=None):
    kit.verify_base(root, kit.RELEASE_BASE)
    bit = (root/kit.STAGE1).read_bytes()
    raw = bit[-PAYLOAD:]
    require(len(raw) == PAYLOAD and hashlib.sha256(raw).hexdigest() == DIGEST and direct_header(raw),
            'unexpected release, IDCODE, SPI mode or boot address')
    require(decode(mcs, PAYLOAD) == raw, 'MCS payload differs from Stage 1')
    stop = (PAYLOAD + SECTOR-1)//SECTOR*SECTOR
    if tail is not None:
        require(before is None and tail.is_file() and not tail.is_symlink() and
                tail.stat().st_size in (stop-PAYLOAD, SECTOR), 'expected the final sector or its retained bytes')
        image = raw + tail.read_bytes()[-(stop-PAYLOAD):]
    else:
        digest = compare(*before)
        with before[0].open('rb') as src:
            previous = src.read(stop)
        require(direct_header(previous), 'different boot layout, review original image first')
        image = raw + previous[PAYLOAD:]
        print('PASS matching original reads SHA-256 ' + digest)
    if prepare:
        require(after is None, 'verify --after separately from --prepare')
        encode(aligned, image)
    require(decode(aligned, stop) == image, 'unaligned or mismatched sector image')
    print('PASS Stage 1 {} bytes. Retained {} bytes through {:#010x}.'.format(
        PAYLOAD, stop-PAYLOAD, stop-1))
    print('Aligned MCS SHA-256 ' + kit.sha(aligned))
    if after and after.stat().st_size == stop:
        require(not after.is_symlink() and after.read_bytes() == image, 'programmed region mismatch')
        print('PASS programmed region only, {} bytes. SHA-256 {}'.format(stop, kit.sha(after)))
    elif after:
        require(before is not None, 'use a readback of the programmed range with --tail')
        require(not after.samefile(before[1]), 'supply an independent post-write capture')
        result = compare(before[0], after, raw)
        print('PASS complete readback. All bytes after Stage 1 unchanged. SHA-256 ' + result)


if __name__ == '__main__':
    p = argparse.ArgumentParser(description=__doc__)
    p.add_argument('--root', type=Path, default=Path('build/field'))
    p.add_argument('--mcs', type=Path, required=True, help='unmodified MCS from Vivado write_cfgmem')
    original = p.add_mutually_exclusive_group(required=True)
    original.add_argument('--tail', type=Path, help='old bytes [0x2b15e8,0x2c0000) or the final 64 KiB sector')
    original.add_argument('--before', type=Path, nargs=2, help='optional pair of complete raw Flash reads')
    p.add_argument('--aligned', type=Path, required=True, help='sector-aligned MCS to check or create')
    mode = p.add_mutually_exclusive_group()
    mode.add_argument('--prepare', action='store_true', help='create --aligned as a new private file')
    mode.add_argument('--after', type=Path, help='raw programmed range, or full chip when using --before')
    try:
        validate(**vars(p.parse_args()))
    except (OSError, ValueError, KeyError) as exc:
        p.exit(1, 'STOP {}\n'.format(exc))
