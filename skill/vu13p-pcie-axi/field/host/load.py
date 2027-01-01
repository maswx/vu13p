"""Deliver a single verified Stage 2 through the UltraScale+ XVSEC tool."""
import fcntl
import os
from pathlib import Path
import re
import shutil
import subprocess
import tempfile

from .. import kit
from . import status
from .status import require


def target_args(pci):
    domain, bus, slot = pci.name.split(':')
    require(domain == '0000' and slot.endswith('.0'), 'xvsecctl needs domain 0000 and function 0')
    matches = list(pci.parent.glob('????:{}:{}.?'.format(bus, slot[:2])))
    require(matches == [pci], 'ambiguous xvsecctl bus/device across domains or functions')
    return ['-b', '0x'+bus, '-F', '0x'+slot[:2]]


def load(root, name, bdf, xvsecctl, program=False, expected=None):
    tag = kit.verify(root, name, expected=expected)
    pci = status.PCI / bdf
    target_args(pci)
    status.inspect(pci, 'waiting', tag)
    image = root / name / kit.STAGE2
    if not program:
        print('PREFLIGHT ONLY, no write. Confirm the physical board, boot record, deployment digest and exclusive use.')
        print(image)
        return
    send(root, name, bdf, xvsecctl, expected, tag, kit)


def send(root, name, bdf, xvsecctl, expected, tag, artifacts, isolation=None):
    pci = status.PCI / bdf
    options = target_args(pci)
    image = root / name / artifacts.STAGE2
    require(expected is not None, 'supply --base-sha256 from the deployment record')
    require(xvsecctl and xvsecctl.is_absolute() and xvsecctl.is_file() and os.access(str(xvsecctl), os.X_OK),
            'supply an absolute --xvsecctl executable')
    with (pci/'config').open('rb', buffering=0) as cfg, tempfile.TemporaryDirectory(prefix='vu13p-') as tmp:
        fcntl.flock(cfg, fcntl.LOCK_EX | fcntl.LOCK_NB)
        # The kernel opens by filename. Use a short private copy and recheck the
        # original manifest against the exact bytes presented for programming.
        copy = Path(tmp).resolve() / artifacts.STAGE2
        shutil.copyfile(str(image), str(copy))
        require(len(os.fsencode(str(copy))) < 300, 'path exceeds XVSEC limit')
        expected_copy = kit.sha(copy)
        artifacts.verify(root, name, expected=expected)
        require(kit.sha(image) == expected_copy, 'image changed during preflight')
        with tempfile.NamedTemporaryFile(mode='w', prefix='mcap-', suffix='.log',
                                         dir=str(root/name), delete=False) as log:
            print('MCAP log: ' + log.name, flush=True)
            log.write('{} {} {} {}\n'.format(bdf, name, expected, expected_copy))

            def command(*args):
                result = subprocess.run([str(xvsecctl)]+options+list(args),
                                        stdout=subprocess.PIPE, stderr=subprocess.STDOUT)
                text = result.stdout.decode(errors='replace')
                print(text, flush=True)
                log.write(text)
                log.flush()
                require(result.returncode == 0, 'XVSEC failed, inspect the log, do not retry')
                return text

            caps = command('-l')
            require(re.search(r'0x0001\s+0x0001\s+PCIe_MCAP_VSEC\s+Yes', caps), 'missing MCAP v1 driver support')
            dump = command('-c', '0x1', '-d')
            require('MCAP version: 1' in dump and re.search(
                r'FPGA BitStream Ver\s+0x{:08X}\b'.format(tag), dump, re.I), 'XVSEC target tag mismatch')
            status.inspect(pci, 'ddr' if isolation else 'waiting', tag)
            require(target_args(pci) == options, 'target changed')
            if isolation:
                isolation(True)
            print('Sending Stage 2 once. Do not interrupt or retry.', flush=True)
            result = command('-c', '0x1', '-p', str(copy))
            require('FPGA configuration successful' in result, 'unconfirmed programming result, do not resend')
            status.inspect(pci, 'ddr' if isolation else 'running', tag)
            if isolation:
                isolation(False)
            log.write('DDR0 DFX completed\n' if isolation else 'Design Switch 0 -> 1\n')
            print('PASS Stage 2 {} on {}'.format(name, bdf))
