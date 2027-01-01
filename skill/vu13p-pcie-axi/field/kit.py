"""VU13P Field Updates kit integrity, import and implementation records."""
import hashlib
import json
import math
from contextlib import contextmanager
from pathlib import Path
import re
import shutil
import tempfile
import zipfile

SRC = Path(__file__).resolve().parent
PART = 'xcvu13p-fhgb2104-2L-e'
VERSION = '2025.2'
STAGE1 = 'loop/vu13p_tandem1.bit'
STAGE2 = 'vu13p_tandem2.bit'
DEMO = 'xor_demo'
BASE = ('platform.json', 'locked.dcp', 'loop/routed.dcp', STAGE1, 'loop/signoff.json')
# Pin the distribution independently of writable workspaces.
BUNDLE = SRC.parent / 'assets/field-kit.zip'
BUNDLE_SHA256 = '9850512edde59d45a405262e55d15c2ea44b063b1051baa616fe4d358714f736'
RELEASE_BASE = '9b16cd38c2c5583385c2c8210cf5571659ad3cd16b6b22bf32f30ef27e83c685'
RELEASE_LOOP = '34450ceff704d129729ce87fc96584754b20bc13ba3a1bd71abdd59ad350fdda'
RELEASE_DEMO = '17ec198f4019be3d9771ae92d340c0756d1f4391780d34416a3c43a6e9cd7232'


def require(ok, message):
    if not ok:
        raise ValueError(message)


def name_check(name):
    require(re.fullmatch(r'[A-Za-z][A-Za-z0-9_]*', name), 'use a name starting with a letter, then letters, digits or underscores')
    return name


def sha(path):
    require(path.is_file() and not path.is_symlink() and path.stat().st_size,
            'missing, symlink or empty file: ' + str(path))
    h = hashlib.sha256()
    with path.open('rb') as stream:
        for data in iter(lambda: stream.read(1024 * 1024), b''):
            h.update(data)
    return h.hexdigest()


def manifest(root, names):
    rows = []
    for name in names:
        path = root / name
        require(not path.parent.is_symlink(), 'symlink directory: ' + str(path.parent))
        rows.append('{}  {}\n'.format(sha(path), name))
    return ''.join(rows).encode('ascii')


def check_list(root, filename, names, expected=None):
    f = root / filename
    digest = sha(f)
    if expected is not None:
        require(digest == expected, 'unrecognized release or manifest: ' + str(f))
    # Never use paths from a supplied checksum file as input.
    require(f.read_bytes() == manifest(root, names), 'file list or checksum mismatch: ' + str(f))
    return digest


def platform(tag):
    require(isinstance(tag, str) and re.fullmatch(r'56[0-9A-F]{6}', tag), 'invalid MCAP tag')
    return dict(part=PART, vivado=VERSION, top='vu13p_top', cell='xdma_app_i',
                pci='10ee:903f', mcap_tag=tag, stream_bits=512, clock_mhz=250,
                ports_sha256=sha(SRC / 'rtl/ports.svh'))


def save(path, data):
    path.write_text(json.dumps(data, indent=2, sort_keys=True) + '\n', encoding='utf-8')


def read(path):
    return json.loads(path.read_text(encoding='utf-8'))


def bit_header(path, stage, tandem=True):
    """Check the Xilinx .bit envelope, including length and PARTIAL/TANDEM distinction."""
    with path.open('rb') as f:
        require(f.read(13) == bytes.fromhex('0009 0ff0 0ff0 0ff0 0ff0 00 0001'), 'not a .bit: ' + str(path))
        fields = []
        for key in b'abcd':
            require(f.read(1) == bytes([key]), 'bad .bit header: ' + str(path))
            fields.append(f.read(int.from_bytes(f.read(2), 'big')).rstrip(b'\0').decode('ascii'))
        require(f.read(1) == b'e', 'missing bit payload')
        size = int.from_bytes(f.read(4), 'big')
        require(size and size % 4 == 0 and f.tell()+size == path.stat().st_size, 'truncated or malformed .bit')
    meta = fields[0].split(';')
    require(meta[0] == 'vu13p_top' and fields[1].lower() == PART.lower()
            and 'Version='+VERSION in meta and ('TANDEM=TRUE' in meta) == tandem
            and ('PARTIAL=TRUE' in meta) == (stage == 2), 'wrong part, stage or design: ' + str(path))
    return size


def checkpoint(path):
    with zipfile.ZipFile(str(path)) as dcp:
        require('dcp.xml' in dcp.namelist() and dcp.getinfo('dcp.xml').file_size < 1024*1024,
                'unexpected DCP metadata')
        header = dcp.read('dcp.xml').decode('utf-8')
        require('<Part Name="{}"'.format(PART) in header and '<Top Name="vu13p_top"' in header
                and '<PRODUCT Name="Vivado v{} '.format(VERSION) in header, 'wrong DCP: ' + str(path))


def check_record(path, name, tag, reference='loop'):
    record = read(path)
    require(record['name'] == name and record['mcap_tag'] == tag and record['routed_nets'] > 0
            and (name == reference or record['pr_verify'] is True)
            and all(math.isfinite(record[k]) and record[k] >= 0 for k in ('setup_ns', 'hold_ns')),
            'incompatible implementation record: ' + str(path))


def verify_base(root, expected=None):
    require((root / 'base.sha256').is_file(), 'missing VU13P base in {}. Import the matching kit or simulate without a base.'.format(root))
    digest = check_list(root, 'base.sha256', BASE, expected)
    info = read(root / 'platform.json')
    tag = info['mcap_tag']
    require(info == platform(tag), 'kit interface/version mismatch')
    for path in ('locked.dcp', 'loop/routed.dcp'):
        checkpoint(root / path)
    bit_header(root / STAGE1, 1)
    check_record(root / 'loop/signoff.json', 'loop', tag)
    return tag, digest


def module_files(name):
    name_check(name)
    return ('base.sha256', name+'/signoff.json', name+'/'+STAGE2)


def verify_module(root, name, expected=None):
    files = module_files(name)
    digest = check_list(root, name+'/module.sha256', files, expected)
    tag = read(root / 'platform.json')['mcap_tag']
    check_record(root / files[1], name, tag)
    bit_header(root / files[2], 2)
    return digest


def verify(root, name=None, expected=None):
    tag, digest = verify_base(root, expected)
    print('PASS base.sha256={} tag={} {}'.format(digest, tag, root), flush=True)
    if name:
        pinned = {'loop': RELEASE_LOOP, DEMO: RELEASE_DEMO}.get(name) if digest == RELEASE_BASE else None
        fingerprint = verify_module(root, name, pinned)
        print('PASS {}/module.sha256={}'.format(name, fingerprint), flush=True)
        print('Stage 2 SHA-256 ' + sha(root/name/STAGE2), flush=True)
    return int(tag, 16)


def copy_kit(source, dest, expected=None):
    require(not dest.exists() and not dest.is_symlink(), 'destination already exists: ' + str(dest))
    _, digest = verify_base(source, expected)
    dest.mkdir(parents=True)
    for filename in BASE + ('base.sha256',):
        path = dest / filename
        path.parent.mkdir(exist_ok=True)
        shutil.copy2(str(source / filename), str(path))
    verify(dest, expected=digest)


def bundle_files():
    return BASE + ('base.sha256', 'loop/'+STAGE2, 'loop/module.sha256',
                   DEMO+'/signoff.json', DEMO+'/'+STAGE2, DEMO+'/module.sha256')


def unpack(dest):
    require(sha(BUNDLE) == BUNDLE_SHA256, 'damaged VU13P field-kit.zip')
    names = bundle_files()
    with zipfile.ZipFile(str(BUNDLE)) as archive:
        require(sorted(archive.namelist()) == sorted(names), 'unexpected VU13P kit contents')
        dest.mkdir(parents=True)
        for name in names:
            path = dest / name
            path.parent.mkdir(exist_ok=True)
            with archive.open(name) as src, path.open('xb') as out:
                shutil.copyfileobj(src, out)
    verify_base(dest, RELEASE_BASE)
    verify_module(dest, 'loop', RELEASE_LOOP)
    verify_module(dest, DEMO, RELEASE_DEMO)


@contextmanager
def directory(root):
    if root != BUNDLE:
        yield root
    else:
        with tempfile.TemporaryDirectory(prefix='vu13p-kit-') as tmp:
            dest = Path(tmp) / 'field'
            unpack(dest)
            yield dest


def finish(root, name, tag, sources, define):
    """Only called after a successful Vivado process in a fresh directory."""
    work = root / name
    log = (work / 'impl.log').read_text(errors='replace')
    routed = re.search(r'^ROUTE_PASS setup_ns=(\S+) hold_ns=(\S+) nets=(\d+)$', log, re.M)
    require(routed and '\nIMAGES_PASS name={} tag={}\n'.format(name, tag) in log, 'no route/image signoff in impl.log')
    require(not re.search(r'^(ERROR|CRITICAL WARNING):', log, re.M), 'resolve errors and critical warnings in impl.log')
    base = name == 'loop'
    pr = '\nPR_VERIFY_PASS\n' in log
    require(base or pr, 'no PR verification pass')
    bit_header(work / STAGE2, 2)
    record = dict(name=name, mcap_tag=tag, setup_ns=float(routed[1]), hold_ns=float(routed[2]),
                  routed_nets=int(routed[3]), pr_verify=pr, define=define, sources=sources)
    save(work / 'signoff.json', record)
    if base:
        save(root / 'platform.json', platform(tag))
        (root / 'base.sha256').write_bytes(manifest(root, BASE))
    verify_base(root)
    (work / 'module.sha256').write_bytes(manifest(root, module_files(name)))
    verify(root, name)
    print('Stage 2:', work / STAGE2)
