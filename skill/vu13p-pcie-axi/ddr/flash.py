"""Offline guards for the board's direct SPIx4 layout. Executed in a private JTAG directory."""
import argparse
import hashlib
from pathlib import Path

from field.host import boot
from . import kit
from .kit import require


def payload(bit, mcs):
    size = kit.bit_header(bit, 1, tandem=False)
    require(0 < size <= boot.TOTAL, 'invalid flash image size')
    raw = bit.read_bytes()[-size:]
    require(boot.direct_header(raw), 'unexpected SPI mode, IDCODE or multiboot layout')
    require(boot.decode(mcs, size) == raw, 'write_cfgmem differs from stage1.bit')
    return raw


def aligned(raw, previous, second):
    stop = (len(raw)+boot.SECTOR-1)//boot.SECTOR * boot.SECTOR
    require(len(previous) == stop and previous == second, 'need identical reads of all affected sectors')
    require(boot.direct_header(previous), 'review nonstandard boot layout before programming')
    return raw + previous[len(raw):]


def capture(folder, label, size):
    result = bytearray()
    for offset in range(0, size, 2 << 20):
        path = folder/'{}-{:08x}.bin'.format(label, offset)
        require(not path.is_symlink() and path.is_file() and path.stat().st_size == min(2 << 20, size-offset),
                'missing or truncated readback ' + str(path))
        result.extend(path.read_bytes())
    return bytes(result)


def verify(action, folder, root, digest):
    kit.verify_boot(root, digest)
    raw = payload(root/kit.STAGE1, folder/'stage1.mcs')
    stop = (len(raw)+boot.SECTOR-1)//boot.SECTOR * boot.SECTOR
    if action == 'size':
        print(stop)
        return
    original = capture(folder, 'original', stop)
    expected = aligned(raw, original, capture(folder, 'confirm', stop))
    if action == 'backup':
        # Export an offline restore image. Never erase or program automatically on failure.
        backup = folder/'original.mcs'
        boot.encode(backup, original)
        backup.chmod(0o400)
        require(boot.decode(backup, stop) == original, 'backup verification failed')
        print('PASS private backup {} bytes SHA256={}'.format(stop, kit.sha(backup)))
        return
    path = folder/'aligned.mcs'
    if action == 'prepare':
        boot.encode(path, expected)
        path.chmod(0o400)
    require(boot.decode(path, stop) == expected, 'invalid aligned Flash data')
    if action == 'after':
        require(capture(folder, 'readback', stop) == expected, 'post-program byte mismatch')
    print('DDR0_{} raw={} tail={} end={:#x} sha256={}'.format(
        action.upper(), len(raw), stop-len(raw), stop-1, hashlib.sha256(expected).hexdigest()))


if __name__ == '__main__':
    p = argparse.ArgumentParser(description=__doc__)
    p.add_argument('action', choices=['size', 'prepare', 'check', 'after', 'backup'])
    p.add_argument('folder', type=Path)
    p.add_argument('digest')
    args = p.parse_args()
    verify(args.action, args.folder, kit.ROOT/'build/ddr', args.digest)
