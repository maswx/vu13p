#!/usr/bin/env python3
"""Build BDF-limited drivers from a pinned clean Git tree. Never install or load them."""
import argparse
import io
from pathlib import Path
import re
import shutil
import subprocess
import tarfile

REV = 'a918c5196a09f95756af244a607d543d9dce5bfb'


def build(source, out, bdf):
    if not re.fullmatch(r'0000:[0-9a-f]{2}:[01][0-9a-f]\.0', bdf):
        raise ValueError('use a full domain 0000, function 0 BDF')
    # Ignore edits and stale .ko files in a checkout shared with a different board.
    archive = subprocess.check_output([
        'git', '-C', str(source), 'archive', REV, 'XDMA/linux-kernel', 'XVSEC/linux-kernel'])
    out.mkdir(parents=True)
    with tarfile.open(fileobj=io.BytesIO(archive)) as tar:
        for item in tar:
            path = Path(item.name)
            if path.is_absolute() or '..' in path.parts or not (item.isfile() or item.isdir()):
                raise ValueError('unexpected entry in driver sources')
            if item.isfile():
                target = out / path
                target.parent.mkdir(parents=True, exist_ok=True)
                with tar.extractfile(item) as reader, target.open('xb') as writer:
                    shutil.copyfileobj(reader, writer)
                target.chmod(item.mode & 0o755)

    xdma = out / 'XDMA/linux-kernel/xdma'
    xvsec = out / 'XVSEC/linux-kernel'
    mod = xdma / 'xdma_mod.c'
    src = mod.read_text()
    start = src.index('static const struct pci_device_id pci_ids[] = {')
    end = src.index('MODULE_DEVICE_TABLE(pci, pci_ids);', start)
    src = src[:start] + """static const struct pci_device_id pci_ids[] = {
    { PCI_DEVICE(0x10ee, 0x903f), },
    {0,}
};
""" + src[end:]
    marker = 'xpdev = xpdev_alloc(pdev);'
    if src.count(marker) != 1:
        raise ValueError('unexpected XDMA probe')
    mod.write_text(src.replace(marker,
        'if (strcmp(pci_name(pdev), "' + bdf + '"))\n\t\treturn -ENODEV;\n\t' + marker))

    mod = xvsec / 'drv/xvsec_drv.c'
    src = mod.read_text()
    match = 'pci_get_device(XILINX_VENDOR_ID, PCI_ANY_ID, pdev)'
    marker = 'static int __init xvsec_drv_init(void)'
    if src.count(match) != 2 or src.count(marker) != 1:
        raise ValueError('unexpected XVSEC enumeration')
    helper = """static struct pci_dev *vu13p_next(struct pci_dev *prev)
{
    while ((prev = pci_get_device(XILINX_VENDOR_ID, 0x903f, prev)))
        if (!strcmp(pci_name(prev), "%s"))
            break;
    return prev;
}

""" % bdf
    mod.write_text(src.replace(match, 'vu13p_next(pdev)').replace(marker, helper + marker))
    for directory in (xdma, xvsec):
        subprocess.run(['make', 'all'], cwd=str(directory), check=True)
    for path in (xdma / 'xdma.ko', xvsec / 'build/modules/xvsec.ko', xvsec / 'build/xvsecctl'):
        shutil.copy2(str(path), str(out / path.name))
    (out / 'target.bdf').write_text(bdf + '\n')
    print('Built xdma.ko, xvsec.ko and xvsecctl for 10ee:903f {} in {}'.format(bdf, out))


if __name__ == '__main__':
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument('--source', type=Path, required=True, help='dma_ip_drivers Git checkout containing ' + REV)
    parser.add_argument('--out', type=Path, required=True, help='new directory, no existing files')
    parser.add_argument('--bdf', required=True)
    args = parser.parse_args()
    try:
        build(args.source, args.out, args.bdf)
    except (ValueError, OSError, subprocess.CalledProcessError) as exc:
        parser.exit(1, 'Driver build failed: {}\n'.format(exc))
