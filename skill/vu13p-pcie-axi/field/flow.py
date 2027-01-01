"""User simulation and non-project Vivado flows. No hardware access."""
import os
from pathlib import Path
import re
import secrets
import shutil
import subprocess
import tempfile

from . import kit
from .kit import require, SRC

ROOT = SRC.parent


def tool(name):
    path = shutil.which(os.environ.get(name.upper(), name))
    require(path, 'missing {} on PATH'.format(name))
    return str(Path(path).absolute())


def run(work, argv, logfile):
    print('Running {} in {} (see {})'.format(Path(argv[0]).name, work, logfile), flush=True)
    with (work / logfile).open('w') as output:
        result = subprocess.run(argv, cwd=str(work), stdout=output, stderr=subprocess.STDOUT)
    if result.returncode:
        lines = (work / logfile).read_text(errors='replace').splitlines()
        print('\n'.join(line[:300] for line in lines[-16:]))
        raise ValueError('command failed, see ' + str(work / logfile))


def inputs(rtl, define):
    require(rtl.is_dir(), 'no RTL directory: ' + str(rtl))
    require(not define or re.fullmatch(r'[A-Za-z_][A-Za-z0-9_]*(=[A-Za-z0-9_]+)?', define),
            'use one macro name or NAME=value')
    files = sorted(p for p in rtl.iterdir() if p.suffix in ('.v', '.sv') and not p.name.startswith('.'))
    require(files and all(p.is_file() for p in files), 'need .sv or .v in ' + str(rtl))
    require(not (rtl / 'ports.svh').exists(), 'use the fixed platform ports.svh, remove the local shadow copy')
    return [str(p) for p in files]


def source_hashes(rtl):
    return {p.name: kit.sha(p) for p in sorted(rtl.iterdir())
            if not p.name.startswith('.') and p.suffix in ('.sv', '.v', '.svh', '.vh')}


def simulate(out, name, rtl, tb, define, sim, platform=SRC, library=None):
    kit.name_check(name)
    files = inputs(rtl, define)
    require(tb.is_file() and str(tb) not in files, 'put a separate tb.sv outside RTL')
    dirs = [platform/'rtl']
    if library:
        dirs.append(library)
        files = [str(p) for p in sorted(library.glob('*.v'))] + files
    dirs.append(rtl)
    files.append(str(tb))
    out.mkdir(parents=True, exist_ok=True)
    work = Path(tempfile.mkdtemp(prefix=name+'-', dir=str(out)))
    if sim == 'auto':
        sim = 'xsim' if all(shutil.which(n) for n in ('xvlog', 'xelab', 'xsim')) else 'vcs'
    print('SIM={} top=tb name={} define={} files={}'.format(sim, name, define or '-', len(files)))
    (work/'sources.list').write_text(''.join(f+'\n' for f in files))
    if sim == 'vcs':
        cmd = [tool('vcs'), '-full64', '-sverilog'] + ['+incdir+'+str(p) for p in dirs]
        if define:
            cmd.append('+define+'+define)
        run(work, cmd + files + ['-top', 'tb', '-o', 'simv'], 'compile.log')
        run(work, ['./simv', '-no_save'], 'sim.log')
    else:
        cmd = [tool('xvlog'), '-sv']
        for folder in dirs:
            cmd.extend(['-i', str(folder)])
        if define:
            cmd.extend(['-d', define])
        run(work, cmd + files, 'compile.log')
        run(work, [tool('xelab'), 'tb', '-s', 'sim_tb'], 'elaborate.log')
        run(work, [tool('xsim'), 'sim_tb', '-runall'], 'sim.log')
    log = (work / 'sim.log').read_text(errors='replace')
    passed = re.search(r'^PASS .+', log, re.M)
    require(passed and not re.search(r'^\s*(?:fatal|error)\s*[:\[]', log, re.M | re.I),
            'no clean PASS in ' + str(work / 'sim.log'))
    print(passed[0])


def vivado(work, log, script, *args):
    argv = [tool('vivado'), '-mode', 'batch', '-nojournal', '-log', log+'.log',
            '-source', str(SRC/'tcl'/script)]
    if args:
        argv.extend(['-tclargs'] + list(args))
    run(work, argv, log+'.out')
    with (work / (log+'.log')).open(errors='replace') as stream:
        for index, line in enumerate(stream, 1):
            require(not line.startswith(('ERROR:', 'CRITICAL WARNING:')),
                    '{}.log:{} {}'.format(log, index, line[:250]))


def build(out, name, rtl, define, new_base=False):
    kit.name_check(name)
    require((name == 'loop') == new_base, 'loop is reserved for the initial platform')
    inputs(rtl, define)
    tool('vivado')
    if new_base:
        tag = '56' + secrets.token_hex(3).upper()
        out.mkdir(parents=True)
        print('NEW Stage 1 tag={}, no deployed kit changed'.format(tag), flush=True)
        vivado(out, 'ip', 'ip.tcl')
        vivado(out, 'floorplan', 'ip.tcl', 'example')
        vivado(out, 'static', 'static.tcl')
    else:
        tag, digest = kit.verify_base(out)
        require(not (digest == kit.RELEASE_BASE and name == kit.DEMO),
                'xor_demo is the distributed example, choose a new name for your build')
        print('Reusing locked.dcp tag={} base.sha256={}'.format(tag, digest))
    work = out / name
    work.mkdir()
    sources = source_hashes(rtl)
    vivado(work, 'user', 'user.tcl', str(rtl), define)
    require(source_hashes(rtl) == sources, 'RTL changed during synthesis, recheck this build')
    vivado(out, name+'/impl', 'implement.tcl', name, tag)
    if not new_base:
        kit.verify_base(out, digest)
    kit.finish(out, name, tag, sources, define)


def guide(topic, platform=SRC):
    text = (platform / 'README.md').read_text(encoding='utf-8')
    sections = {}
    for piece in text.split('\n## ')[1:]:
        title, _, body = piece.partition('\n')
        sections[title.split()[0]] = (title, body)
    require(sections, 'empty guide')
    if not topic:
        return '\n'.join(title for title, _ in sections.values())
    require(topic in sections, 'unknown topic, see python3 lab.py guide')
    return '## {}\n{}'.format(*sections[topic]).rstrip()


def report(work, platform=SRC):
    """Bound output, preserving report locations. Summary is not a deployment gate."""
    require(work.is_dir(), 'no build directory ' + str(work))
    print('Vivado evidence in ' + str(work))
    found = False
    reports = ('user.log', 'impl.log', 'timing.rpt', 'route.rpt', 'drc.rpt')
    if (work/'signoff.json').is_file() and not any((work/f).exists() for f in reports):
        print('Packaged signoff summary only. See '+str(platform/'validation.md'))
        print((work/'signoff.json').read_text()[:1500])
        return
    for name in reports:
        path = work / name
        if not path.is_file():
            print('MISSING ' + name)
            continue
        found = True
        remaining, extra, seen = 12, 0, set()
        with path.open(errors='replace') as stream:
            for number, line in enumerate(stream, 1):
                text = line.strip()
                if name.endswith('.log'):
                    match = text.startswith(('ERROR:', 'CRITICAL WARNING:', 'ROUTE_PASS ', 'PR_VERIFY_PASS',
                                             'IMAGES_PASS ', 'CAP_CHECK MCAP_FPGA', 'USER_RTL '))
                elif name == 'timing.rpt':
                    match = extra or text.startswith(('WNS(ns)', 'All user specified', 'Timing constraints')) or 'checking ' in text
                    if text.startswith('WNS(ns)'):
                        extra = 3
                    if extra:
                        extra -= 1
                    if 'checking ' in text and '(0)' in text and not any(
                            t in text for t in ('unconstrained_internal', 'no_clock')):
                        continue
                elif name == 'route.rpt':
                    match = any(k in text for k in ('routable nets', 'fully routed nets', 'routing errors'))
                else:
                    match = 'Checks found:' in text or re.search(r'\|\s*(Error|Critical Warning|Warning|Advisory)\s*\|', text)
                if match and text not in seen:
                    seen.add(text)
                    print('{}:{} {}'.format(name, number, text[:240]))
                    remaining -= 1
                    if not remaining:
                        break
    if (work/'signoff.json').is_file():
        found = True
        print((work/'signoff.json').read_text()[:1500])
    require(found, 'no implementation reports found')
