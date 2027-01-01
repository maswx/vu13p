#!/usr/bin/env python3
"""VU13P PCIe Stage 2 lab. init, verify, guide, sim and build never touch a board."""
import argparse
from pathlib import Path
import shutil
import sys
import zipfile

sys.dont_write_bytecode = True
from field import flow, kit
from field.host import status, load

ROOT = flow.ROOT
BUNDLE = kit.BUNDLE
WORK = ROOT / 'build/field'
INSTALLED = (ROOT / 'SKILL.md').is_file()
USER = ROOT / 'myip'
DEFAULT = BUNDLE if INSTALLED else WORK


def path(value):
    return Path(value).expanduser().absolute()


def init(args):
    dest = args.directory
    kit.require(INSTALLED, 'initialize from the installed skill')
    kit.require(not dest.exists() and not dest.is_symlink(), 'use a new directory: ' + str(dest))
    dest = dest.resolve()
    kit.require(dest != ROOT and ROOT not in dest.parents, 'choose a directory outside the skill')
    if args.kit:
        kit.verify_base(args.kit, args.base_sha256)
    elif not args.no_base:
        kit.require(kit.sha(BUNDLE) == kit.BUNDLE_SHA256, 'damaged VU13P field-kit.zip')
    dest.mkdir(parents=True)
    ignore = shutil.ignore_patterns('build', '__pycache__', '.Xil', '*.log', '*.jou', '*.pyc')
    shutil.copytree(str(ROOT/'field'), str(dest/'field'), ignore=ignore)
    for fn in ('lab.py', 'LICENSE', '.gitignore'):
        shutil.copy2(str(ROOT/fn), str(dest/fn))
    (dest/'myip/rtl').mkdir(parents=True)
    for src, target in (('examples/user_top.sv', 'rtl/user_top.sv'), ('sim/tb.sv', 'tb.sv')):
        shutil.copy2(str(dest/'field'/src), str(dest/'myip'/target))
    if args.kit:
        kit.copy_kit(args.kit, dest/'build/field', args.base_sha256)
    elif not args.no_base:
        kit.unpack(dest/'build/field')
        kit.verify(dest/'build/field', kit.DEMO)
    print('Ready: {}\nEdit myip/rtl/user_top.sv and myip/tb.sv. Run python3 lab.py sim'.format(dest))


def main():
    parser = argparse.ArgumentParser(description=__doc__)
    commands = parser.add_subparsers(dest='cmd')

    def action(name, desc):
        return commands.add_parser(name, help=desc, description=desc)

    def out(p, default=WORK):
        p.add_argument('--out', type=path, default=default, help='build directory (default: %(default)s)')

    def modules(p):
        p.add_argument('--rtl', type=path, default=USER/'rtl')
        p.add_argument('--define', default='', help='optional Verilog macro, e.g. LOOPBACK')

    def address(p):
        p.add_argument('--bdf', required=True, type=status.bdf, help='explicit target such as 0000:1b:00.0')

    def digest(p):
        p.add_argument('--base-sha256', help='trusted SHA-256 of base.sha256 from deployment record')

    p = action('guide', 'list offline topics or show one section')
    p.add_argument('topic', nargs='?')
    p = action('init', 'create a new standalone workspace and editable XOR example')
    p.add_argument('directory', type=path)
    choice = p.add_mutually_exclusive_group()
    choice.add_argument('--kit', type=path, help='import another compatible VU13P kit')
    choice.add_argument('--no-base', action='store_true', help='copy sources only')
    digest(p)
    p = action('verify', 'check artifacts (default: base and packaged xor_demo when present). Add --name and --rtl to compare your sources.')
    p.add_argument('--name', help='module name in this kit')
    p.add_argument('--rtl', type=path, help='also match current RTL and headers against the build record')
    p.add_argument('--define', help='macro used for --rtl (default: none)')
    out(p, DEFAULT)
    digest(p)
    p = action('import-base', 'verify and import the files needed to build new modules')
    p.add_argument('--kit', required=True, type=path)
    out(p)
    digest(p)
    p = action('report', 'summarize local Vivado reports without accessing hardware')
    p.add_argument('directory', type=path)
    p = action('sim', 'run the workspace user RTL and testbench')
    p.add_argument('name', nargs='?', default='dev')
    modules(p)
    p.add_argument('--tb', type=path, default=USER/'tb.sv')
    p.add_argument('--sim', choices=('auto', 'xsim', 'vcs'), default='auto')
    out(p, ROOT/'build/sim')
    p = action('build', 'implement one Stage 2 user module using a locked VU13P base')
    p.add_argument('name')
    modules(p)
    out(p)
    p = action('base', 'create a NEW Stage 1 and reference LOOP in an unused directory')
    out(p)
    p = action('status', 'read only PCI config/sysfs. State assertions require a matching kit')
    address(p)
    p.add_argument('--expect', choices=('waiting', 'running'))
    out(p, DEFAULT)
    p = action('load', 'check Stage 2 readiness. Sending requires --program and a trusted deployment digest')
    p.add_argument('name')
    address(p)
    out(p)
    digest(p)
    p.add_argument('--program', action='store_true', help='send exactly once via an already available XVSEC device')
    p.add_argument('--xvsecctl', type=path, help='path to trusted xvsecctl')
    args = parser.parse_args()
    cmd = args.cmd
    if not cmd:
        parser.print_help()
    elif cmd == 'guide':
        print(flow.guide(args.topic))
    elif cmd == 'init':
        kit.require(not args.base_sha256 or args.kit, 'init --base-sha256 requires --kit')
        init(args)
    elif cmd == 'report':
        flow.report(args.directory)
    elif cmd == 'verify':
        kit.require(not args.rtl or args.name, '--rtl needs the name of an existing module via --name')
        kit.require(args.define is None or args.rtl, '--define needs --rtl')
        with kit.directory(args.out) as root:
            name = args.name or (kit.DEMO if (root/kit.DEMO).is_dir() else None)
            kit.verify(root, name, args.base_sha256)
            if args.rtl:
                define = args.define or ''
                flow.inputs(args.rtl, define)
                record = kit.read(root/name/'signoff.json')
                kit.require(record['define'] == define and record['sources'] == flow.source_hashes(args.rtl),
                            'RTL or macro differs from the verified image. Simulate and build a new revision.')
                print('PASS current RTL and macro match ' + name)
            else:
                print('Artifacts only. To compare edited RTL add --name NAME --rtl myip/rtl.')
    elif cmd == 'status':
        tag = None
        if args.expect:
            with kit.directory(args.out) as root:
                tag = kit.verify(root)
        status.inspect(status.PCI / args.bdf, args.expect, tag)
    elif cmd == 'sim':
        flow.simulate(args.out, args.name, args.rtl, args.tb, args.define, args.sim)
    else:
        kit.require(not INSTALLED, 'use lab.py init first, then run this command from the new lab')
        if cmd == 'import-base':
            kit.copy_kit(args.kit, args.out, expected=args.base_sha256)
        elif cmd == 'build':
            flow.build(args.out, args.name, args.rtl, args.define)
        elif cmd == 'base':
            flow.build(args.out, 'loop', flow.SRC/'examples', 'LOOPBACK', new_base=True)
        elif cmd == 'load':
            load.load(args.out, args.name, args.bdf, args.xvsecctl, args.program, args.base_sha256)


if __name__ == '__main__':
    try:
        if (ROOT / 'ddr').is_dir() and '--stream' not in sys.argv:
            from ddr.cli import main as ddr_main
            ddr_main()
        else:
            if '--stream' in sys.argv:
                kit.require(INSTALLED or not (ROOT/'ddr').is_dir(), 'create a separate --stream lab for Tandem')
                sys.argv.remove('--stream')
            main()
    except (ValueError, KeyError, OSError, zipfile.BadZipFile) as error:
        sys.exit('STOP: ' + str(error))
