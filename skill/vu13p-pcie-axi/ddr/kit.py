"""Build and verify the DDR0 shell and reproducible application kits."""
from contextlib import contextmanager
from pathlib import Path
import re
import secrets
import shutil
import tempfile
import zipfile

from field import flow
from field.kit import (require, name_check, sha, manifest, check_list, save, read,
                       checkpoint, bit_header, check_record, VERSION, PART)

SRC = Path(__file__).resolve().parent
ROOT = SRC.parent
RELEASE = SRC / 'release.json'
ASSETS = ROOT / 'assets'
EXAMPLES = {'fir': '', 'difference': 'DIFFERENCE', 'magnitude': 'MAGNITUDE', 'threshold': 'THRESHOLD'}
STAGE1 = 'fir/stage1.bit'
STAGE2 = 'stage2.bit'
BASE = ('platform.json', 'locked.dcp', 'fir/routed.dcp', STAGE1, 'fir/signoff.json')
BOOT_FILES = ('README.txt', STAGE1, 'platform.json', 'fir/signoff.json', 'base.sha256', 'sources.zip')


def platform(tag):
    require(re.fullmatch(r'56[0-9A-F]{6}', tag) and tag != '5673EE6A', 'invalid DDR0 tag')
    return dict(part=PART, vivado=VERSION, top='vu13p_top', cell='xdma_app_i',
                pci='10ee:903f', mcap_tag=tag, boot='DFX_over_PCIe', clock_mhz=250,
                memory='DDR0', bytes=1 << 32, host_bits=512, app_bits=128,
                ports_sha256=sha(SRC/'rtl/ports.svh'))


def sources(rtl):
    return dict(user=flow.source_hashes(rtl), adi=flow.source_hashes(SRC/'adi'),
                gray=sha(SRC/'rtl/inc_id.vh'))


def boot_identity(root):
    info = read(root/'platform.json')
    tag = info['mcap_tag']
    require(info == platform(tag), 'DDR0 kit interface mismatch')
    bit_header(root/STAGE1, 1, tandem=False)
    check_record(root/'fir/signoff.json', 'fir', tag, 'fir')
    return tag


def verify_boot(root, expected):
    """Check the standalone ZIP against the deployed base, without requiring either DCP."""
    require(expected and sha(root/'base.sha256') == expected, 'need a matching trusted --base-sha256')
    rows = (root/'base.sha256').read_bytes().splitlines(keepends=True)
    require(len(rows) == len(BASE), 'bad base manifest')
    for name, row in zip(BASE, rows):
        if name.endswith('.dcp'):
            require(re.fullmatch(rb'[0-9a-f]{64}  ' + re.escape(name.encode('ascii')) + b'\n', row),
                    'unexpected DCP record')
        else:
            require(row == manifest(root, (name,)), 'startup image mismatch: ' + name)
    return int(boot_identity(root), 16)


def verify_base(root, expected=None):
    digest = check_list(root, 'base.sha256', BASE, expected)
    for name in ('locked.dcp', 'fir/routed.dcp'):
        checkpoint(root/name)
    return boot_identity(root), digest


def module_files(name):
    name_check(name)
    return ('base.sha256', name+'/signoff.json', name+'/'+STAGE2)


def verify(root, name=None, expected=None, rtl=None, define=''):
    tag, digest = verify_base(root, expected)
    print('PASS DDR0 tag={} base.sha256={}'.format(tag, digest))
    if name:
        files = module_files(name)
        pins = read(RELEASE) if RELEASE.is_file() else {}
        pin = pins['modules'].get(name) if pins.get('base') == digest else None
        fingerprint = check_list(root, name+'/module.sha256', files, pin)
        check_record(root/files[1], name, tag, 'fir')
        bit_header(root/files[2], 2, tandem=False)
        if rtl:
            flow.inputs(rtl, define)
            rec = read(root/files[1])
            require(rec['sources'] == sources(rtl) and rec['define'] == define, 'RTL, ADI sources or macro differs')
        print('PASS {} module.sha256={} stage2.bit={}'.format(name, fingerprint, sha(root/files[2])))
    return int(tag, 16)


def finish(root, name, tag, hashes, define):
    work = root/name
    base = name == 'fir'
    log = (work/'impl.log').read_text(errors='replace')
    routed = re.search(r'^ROUTE_PASS setup_ns=(\S+) hold_ns=(\S+) nets=(\d+)$', log, re.M)
    pr = '\nPR_VERIFY_PASS\n' in log
    require(routed and (base or pr) and '\nIMAGES_PASS name={} tag={}\n'.format(name, tag) in log
            and "\nCAP_CHECK MCAP_FPGA_BITSTREAM_VERSION=32'h"+tag in log, 'missing signoff')
    for path in [work/'impl.log', work/'user.log'] + ([root/(s+'.log') for s in ('ip','memory','static')] if base else []):
        require(not re.search(r'^(ERROR|CRITICAL WARNING):', path.read_text(errors='replace'), re.M),
                'resolve errors or critical warnings in ' + str(path))
    bit_header(work/STAGE2, 2, tandem=False)
    record = dict(name=name, mcap_tag=tag, setup_ns=float(routed[1]), hold_ns=float(routed[2]),
                  routed_nets=int(routed[3]), pr_verify=pr, define=define, sources=hashes)
    save(work/'signoff.json', record)
    if base:
        save(root/'platform.json', platform(tag))
        (root/'base.sha256').write_bytes(manifest(root, BASE))
    (work/'module.sha256').write_bytes(manifest(root, module_files(name)))
    verify(root, name)


def build(root, name, rtl, define, base=False):
    name_check(name)
    require(base == (name == 'fir'), 'fir is reserved for the boot configuration')
    flow.inputs(rtl, define)
    if base:
        tag = '56' + secrets.token_hex(3).upper()
        platform(tag)
        root.mkdir(parents=True)
        for script in ('ip', 'memory', 'static'):
            flow.vivado(root, script, SRC/'tcl'/(script+'.tcl'))
    else:
        tag, digest = verify_base(root)
    work = root/name
    work.mkdir()
    hashes = sources(rtl)
    flow.vivado(work, 'user', SRC/'tcl/user.tcl', str(rtl), define)
    require(sources(rtl) == hashes, 'sources changed during synthesis')
    flow.vivado(work, 'impl', SRC/'tcl/implement.tcl', name, tag, 'module_dir')
    if not base:
        verify_base(root, digest)
    finish(root, name, tag, hashes, define)


def archives():
    return {
        'stage1.zip': BOOT_FILES + ('stage1.sha256',),
        'ddr0-static.zip': ('locked.dcp',),
        'ddr0-reference.zip': ('fir/routed.dcp',),
        'ddr0-stage2.zip': tuple(name+'/'+path for name in EXAMPLES
                                 for path in ('signoff.json', STAGE2, 'module.sha256')
                                 if name != 'fir' or path != 'signoff.json'),
    }


def source_archive(path):
    # Whitelist the build inputs. Never publish a working directory or board dump.
    files = ['LICENSE', 'lab.py', '.gitignore', 'ddr/README.md', 'ddr/quickstart.md', 'ddr/adi.md', 'ddr/validation.md',
             'ddr/startup.txt.in', 'ddr/examples/invert.patch', 'ddr/sim/tb.sv', 'ddr/deploy.sh',
             'field/host/digilent.sh', 'field/tcl/jtag.tcl']
    for folder, patterns in {
        'ddr': ['*.py'], 'ddr/rtl': ['*.sv','*.vh','*.svh'], 'ddr/adi': ['*.v','*.vh','LICENSE*'],
        'ddr/examples': ['*.sv','*.v','*.svh','*.vh'], 'ddr/tcl': ['*.tcl'], 'ddr/xdc': ['*.xdc'],
        'field': ['*.py'], 'field/host': ['*.py'], 'field/xdc': ['*.xdc']
    }.items():
        for pattern in patterns:
            files.extend(str(p.relative_to(ROOT)) for p in (ROOT/folder).glob(pattern))
    with zipfile.ZipFile(str(path), 'x', zipfile.ZIP_DEFLATED) as archive:
        for name in sorted(files):
            require((ROOT/name).is_file() and not (ROOT/name).is_symlink(), 'bad source: ' + name)
            archive.write(str(ROOT/name), name)
            if name.startswith('ddr/examples/') and name.endswith(('.sv','.v','.vh','.svh')):
                archive.write(str(ROOT/name), 'myip/rtl/'+Path(name).name)
        archive.write(str(SRC/'sim/tb.sv'), 'myip/tb.sv')


def package(root, dest):
    """Publish only signed-off modules bound to the same locked design."""
    tag, base = verify_base(root)
    for name, define in EXAMPLES.items():
        verify(root, name, base, SRC/'examples', define)
    dest.mkdir(parents=True)
    with tempfile.TemporaryDirectory(dir=str(root)) as tmp:
        snapshot = Path(tmp)/'sources.zip'
        source_archive(snapshot)
        snapshot.replace(root/'sources.zip')
        intro = (SRC/'startup.txt.in').read_text(encoding='utf-8')
        readme = Path(tmp)/'README.txt'
        readme.write_text(intro.format(part=PART, tag=tag, bit=sha(root/STAGE1), base=base), encoding='utf-8')
        readme.replace(root/'README.txt')
    (root/'stage1.sha256').write_bytes(manifest(root, BOOT_FILES))
    hashes = {}
    for filename, names in archives().items():
        path = dest/filename
        with zipfile.ZipFile(str(path), 'x', zipfile.ZIP_DEFLATED) as archive:
            for name in names:
                archive.write(str(root/name), name)
        hashes[filename] = sha(path)
        print(filename, path.stat().st_size, hashes[filename])
    save(dest/'release.json', dict(base=base, tag=tag, archives=hashes, bit=sha(root/STAGE1),
                                  modules={n:sha(root/n/'module.sha256') for n in EXAMPLES}))


def unpack(dest, assets=ASSETS, release=RELEASE):
    pins = read(release)
    for filename in archives():
        require(sha(assets/filename) == pins['archives'][filename], 'damaged release ' + filename)
    dest.mkdir(parents=True)
    for filename, names in archives().items():
        with zipfile.ZipFile(str(assets/filename)) as archive:
            require(sorted(archive.namelist()) == sorted(names), 'unexpected contents in ' + filename)
            for name in names:
                path = dest/name
                path.parent.mkdir(exist_ok=True)
                with archive.open(name) as src, path.open('xb') as out:
                    shutil.copyfileobj(src, out)
    require(sha(dest/STAGE1) == pins['bit'], 'Stage 1 mismatch')
    check_list(dest, 'stage1.sha256', BOOT_FILES)
    for name in EXAMPLES:
        verify(dest, name, pins['base'])


@contextmanager
def directory(root):
    if root is not None:
        yield root
    else:
        with tempfile.TemporaryDirectory(prefix='ddr0-') as tmp:
            dest = Path(tmp)/'ddr'
            unpack(dest)
            yield dest
