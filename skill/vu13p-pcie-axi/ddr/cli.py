"""VU13P DDR0 acceleration. Only status, load, run and explicit deployment access hardware."""
import argparse
from pathlib import Path
import shutil

from field import flow
from field.host import status
from . import kit, host
from .kit import SRC, ROOT, require

INSTALLED = (ROOT/'SKILL.md').is_file()
WORK = ROOT/'build/ddr'
USER = ROOT/'myip'
EXAMPLES = tuple(kit.EXAMPLES)


def path(text):
    return Path(text).expanduser().absolute()


def number(text):
    return int(text, 0)


def init(dest, no_base):
    require(INSTALLED, 'run init from the installed skill')
    require(not dest.exists() and not dest.is_symlink(), 'choose an unused directory')
    dest = dest.resolve()
    require(dest != ROOT and ROOT not in dest.parents, 'choose a directory outside the skill')
    if not no_base:
        kit.unpack(dest/'build/ddr')
    else:
        dest.mkdir(parents=True)
    ignore = shutil.ignore_patterns('build', '__pycache__', '.Xil', '*.log', '*.jou', '*.pyc')
    shutil.copytree(str(SRC), str(dest/'ddr'), ignore=ignore)
    # Share the host utilities, Vivado runner and board constraints only.
    for filename in ('__init__.py','flow.py','kit.py','tcl/jtag.tcl','xdc/vu13p_pcie.xdc','xdc/bitstream.xdc'):
        target = dest/'field'/filename
        target.parent.mkdir(parents=True, exist_ok=True)
        shutil.copy2(str(ROOT/'field'/filename), str(target))
    shutil.copytree(str(ROOT/'field/host'), str(dest/'field/host'), ignore=ignore)
    for name in ('lab.py', 'LICENSE', '.gitignore'):
        shutil.copy2(str(ROOT/name), str(dest/name))
    shutil.copytree(str(SRC/'examples'), str(dest/'myip/rtl'), ignore=shutil.ignore_patterns('*.patch'))
    shutil.copy2(str(SRC/'sim/tb.sv'), str(dest/'myip/tb.sv'))
    print('Ready: {}\nEdit myip/rtl/kernel.sv and myip/tb.sv. Run python3 lab.py sim'.format(dest))


def main():
    parser = argparse.ArgumentParser(description=__doc__, epilog='Use lab.py --stream ... for legacy Tandem streaming.')
    commands = parser.add_subparsers(dest='cmd')

    def action(name, help_text):
        return commands.add_parser(name, help=help_text)

    def output(p, default=WORK):
        p.add_argument('--out', type=path, default=default)

    def hardware(p):
        p.add_argument('--bdf', required=True, type=status.bdf)
        p.add_argument('--base-sha256', help='trusted digest of base.sha256 from deployment')
        output(p)

    def rtl(p):
        p.add_argument('--rtl', type=path, default=SRC/'examples' if INSTALLED else USER/'rtl')
        opt = p.add_mutually_exclusive_group()
        opt.add_argument('--example', choices=EXAMPLES, default='fir')
        opt.add_argument('--define', help='custom RTL macro, also passed to the testbench')

    action('guide', 'show an offline guide or list of topics').add_argument('topic', nargs='?')
    p = action('init', 'initialize a standalone lab using the DDR0 release and FIR')
    p.add_argument('directory', type=path)
    p.add_argument('--no-base', action='store_true')
    p = action('verify', 'verify the release or a specified module')
    p.add_argument('--base-sha256')
    p.add_argument('--name')
    p.add_argument('--stage1-only', action='store_true', help='check boot files against a trusted base digest, without DCPs')
    p.add_argument('--rtl', type=path)
    p.add_argument('--define', default='')
    output(p, None if INSTALLED else WORK)
    p = action('sim', 'simulate both ADI DMACs, the control bridge and kernel')
    p.add_argument('--sim', choices=('auto','xsim','vcs'), default='auto')
    p.add_argument('--tb', type=path, default=SRC/'sim/tb.sv' if INSTALLED else USER/'tb.sv')
    rtl(p)
    p.add_argument('--all', action='store_true')
    output(p, ROOT/'build/sim')
    p = action('build', 'implement a new Stage 2 with pr_verify against the FIR reference')
    p.add_argument('name')
    rtl(p)
    output(p)
    output(action('base', 'create a new DDR0 shell and bootable FIR in a fresh directory'))
    p = action('package', 'package a signed-off base and the four modules into a fresh directory')
    p.add_argument('directory', type=path)
    output(p)
    action('report', 'summarize a local Vivado run').add_argument('directory', type=path)
    p = action('status', 'read-only PCI config check, add --expect to verify DDR0 tag')
    hardware(p)
    p.add_argument('--expect', action='store_true')
    p.set_defaults(out=None if INSTALLED else WORK)
    p = action('load', 'preflight or program a verified partial bit with isolation')
    hardware(p)
    p.add_argument('name')
    p.add_argument('--program', action='store_true')
    p.add_argument('--xvsecctl', type=path)
    p = action('run', 'transfer and verify frames on a matching active example')
    hardware(p)
    p.add_argument('--example', choices=tuple(host.IDS), default='fir')
    p.add_argument('--src', type=number, default=0x100000, help='DDR0 byte offset, 256-byte aligned (default 0x100000)')
    p.add_argument('--dst', type=number, default=0x2000000, help='DDR0 byte offset, 256-byte aligned (default 0x2000000)')
    p.add_argument('--frames', type=int, default=1, help='number of sequential frames, one interrupt per frame')
    p.add_argument('--threshold', type=int, default=128, help='BIN8 pixel threshold (0..255)')
    source = p.add_mutually_exclusive_group()
    source.add_argument('--size', type=number, default=4096, help='random bytes per frame, multiple of 16, at most 16 MiB')
    source.add_argument('--input', type=path, help='raw file containing one complete frame')
    p.add_argument('--output', type=path, help='save verified result to a new raw file (one frame only)')
    args = parser.parse_args()
    cmd = args.cmd
    if not cmd:
        parser.print_help()
    elif cmd == 'guide':
        pages = {'quickstart': '从 FIR 到自己的 Stage 2', 'validation': '发布摘要和实板验收', 'adi': 'ADI DMAC 源码和许可'}
        if args.topic in pages:
            print((SRC/(args.topic+'.md')).read_text(encoding='utf-8'))
        else:
            if not args.topic:
                for topic, title in pages.items():
                    print(topic+'  '+title)
            print(flow.guide(args.topic, SRC))
    elif cmd == 'init':
        init(args.directory, args.no_base)
    elif cmd == 'verify':
        require(not args.rtl or args.name, '--rtl needs --name')
        require(not args.define or args.rtl, '--define needs --rtl')
        with kit.directory(args.out) as root:
            if args.stage1_only:
                require(not args.name, '--stage1-only cannot check a Stage 2 module')
                tag = kit.verify_boot(root, args.base_sha256)
                print('PASS DDR0 startup tag={:08X} bit={}'.format(tag, kit.sha(root/kit.STAGE1)))
            else:
                kit.verify(root, args.name or 'fir', args.base_sha256, args.rtl, args.define)
    elif cmd == 'sim':
        require(not args.all or not args.define, '--all is incompatible with --define')
        for example in EXAMPLES if args.all else (args.example,):
            define = args.define or kit.EXAMPLES[example]
            name = 'custom_'+define.replace('=', '_').lower() if args.define else example
            flow.simulate(args.out, name, args.rtl, args.tb, define, args.sim, SRC, SRC/'adi')
    elif cmd == 'report':
        flow.report(args.directory, SRC)
    elif cmd == 'status':
        tag = None
        if args.expect or args.base_sha256:
            with kit.directory(args.out) as root:
                tag = (kit.verify_boot(root, args.base_sha256) if args.base_sha256
                       else kit.verify(root))
        status.inspect(status.PCI/args.bdf, 'ddr' if tag is not None else None, tag)
    else:
        require(not INSTALLED, 'initialize a lab first')
        if cmd == 'base':
            kit.build(args.out, 'fir', SRC/'examples', '', base=True)
        elif cmd == 'build':
            kit.build(args.out, args.name, args.rtl, args.define or kit.EXAMPLES[args.example])
        elif cmd == 'package':
            kit.package(args.out, args.directory)
        elif cmd == 'run':
            host.run(args)
        elif cmd == 'load':
            host.program(args.out, args.name, args.bdf, args.xvsecctl, args.base_sha256, args.program)
