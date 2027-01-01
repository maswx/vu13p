"""Offline checks for the DDR0 release, without PCI access or EDA tools."""
from contextlib import contextmanager, redirect_stdout
import io
from pathlib import Path
import re
import struct
import subprocess
import sys
import tempfile
import unittest
from unittest.mock import patch
import zipfile

ROOT = Path(__file__).resolve().parents[1]
sys.path.insert(0, str(ROOT))
from ddr import cli, kit, host, flash
from field import flow
from field.host import boot


def samples(*values):
    return struct.pack('<'+'h'*len(values), *values)


class FrameTests(unittest.TestCase):
    def test_kernels(self):
        impulse = samples(32767, 0, 0, 0, -32768, 0, 0, 0)
        self.assertEqual(host.reference('fir', impulse, 0), samples(8191,16383,8191,0,-8192,-16384,-8192,0))
        self.assertEqual(host.reference('difference', samples(-32768,32767,-32768), 0),
                         samples(-16384,32767,-32768))
        self.assertEqual(host.reference('magnitude', samples(-32768,0,1,-7), 0), samples(32767,0,1,7))
        self.assertEqual(host.reference('threshold', bytes([0,96,97,255]), 97), bytes([0,0,255,255]))
        self.assertEqual(host.reference('fir', samples(-1,0,0), 0), samples(-1,-1,-1))

    def test_ranges(self):
        host.validate(0, 1<<24, 1<<24)
        host.validate(0xffffff00, 0, 256)
        for args in [(0, 0, 16), (0, 256, 272), (0, 256, 0), (0, 0x1000, 123),
                     (-256, 256, 16), (0, 0xffffff00, 272), (0, 16, 16), (0, 1<<26, (1<<24)+16)]:
            with self.assertRaises(ValueError):
                host.validate(*args)

    def test_frame_order_and_errors(self):
        trace = []
        regs = {4:0x70, 12:0xffffffff, 32:7}
        def write(fd, off, value):
            if off == 8 and value == 1:
                trace.append('start')
                regs.update({4:0x7a, 12:0, 32:8})
            elif off == 8 and value == 2:
                trace.append('clear')
                regs[4] = 0x70
            else:
                regs[off] = value

        class Reader:
            def seek(self, addr):
                assert addr == 512
                return addr
            def readinto(self, target):
                trace.append('C2H')
                return len(target)

        def transfer():
            host.frame(1, 2, 3, Reader(), '85', 0, 512, bytes(16), bytearray(16), 97)
        with patch.object(host, 'wr', write), patch.object(host, 'rd', lambda _, off:regs[off]), \
                patch.object(host, 'irq_count', side_effect=[50,51,53]), \
                patch.object(host.select, 'poll') as poll, patch.object(host.os, 'pwrite') as send, \
                patch.object(host.os, 'read') as event, redirect_stdout(io.StringIO()):
            send.side_effect = lambda fd, tx, src: trace.append('H2C') or len(tx)
            event.side_effect = lambda fd, n: trace.append('IRQ') or struct.pack('<I', 1)
            poll.return_value.poll.side_effect = [[], [(2,1)], [], []]
            transfer()
            self.assertEqual(trace, ['H2C','start','IRQ','clear','C2H'])
            with self.assertRaisesRegex(ValueError, 'missing IRQ0'):
                transfer()
            self.assertEqual(trace[-2:], ['H2C','start'])

    def test_bad_response_is_acknowledged_but_never_read_back(self):
        regs = {4: 0x70, 12: 5, 32: 0xffffffff}
        commands = []

        def write(fd, off, value):
            if off != 8:
                regs[off] = value
                return
            commands.append(value)
            if value == 1:
                # A failed transfer increments the ACK counter only.
                regs.update({4: 0x7e, 32: 0})
            elif value == 2:
                regs[4] = 0x74

        with patch.object(host, 'wr', write), patch.object(host, 'rd', lambda _, off: regs[off]), \
                patch.object(host, 'irq_count', side_effect=[50, 51]), \
                patch.object(host.select, 'poll') as poll, patch.object(host.os, 'pwrite', return_value=16), \
                patch.object(host.os, 'read', return_value=struct.pack('<I', 1)):
            poll.return_value.poll.side_effect = [[], [(2, 1)]]
            with self.assertRaisesRegex(ValueError, 'DMA response'):
                host.frame(1, 2, 3, None, '85', 0, 512, bytes(16), bytearray(16), 97)
        self.assertEqual(commands, [1, 2])
        self.assertEqual(regs[12], 5)
        self.assertEqual(regs[4], 0x74)

    def test_busy_or_unconsumed_interrupt_blocks_input_write(self):
        with patch.object(host, 'rd') as reg, patch.object(host.select, 'poll') as poll, \
                patch.object(host.os, 'pwrite') as send:
            for flags, events in ((0x71, []), (0x7a, []), (0x70, [(2, 1)])):
                reg.return_value = flags
                poll.return_value.poll.return_value = events
                with self.assertRaisesRegex(ValueError, 'busy or stale IRQ'):
                    host.frame(1, 2, 3, None, '85', 0, 512, bytes(16), bytearray(16), 97)
            send.assert_not_called()


class IsolationTests(unittest.TestCase):
    def run_update(self, dry=False, fail=False, busy=False):
        """Simulate the PCI checks and MCAP utility. Keep the real isolation callback."""
        bdf = '0000:1b:00.0'
        events = []
        registers = {host.ISOLATE: 0x3a if busy else 0x3e, 0: host.IDS['fir']}

        @contextmanager
        def board(*args):
            yield (None, 1, None, None)

        def write(fd, address, value):
            self.assertEqual(address, host.ISOLATE)
            events.append('isolate' if value else 'release')
            registers[address] = 0x39 if value else 0x3e

        def invoke(args, **kwargs):
            if '-l' in args:
                data = b'0x0001  0x0001 PCIe_MCAP_VSEC  Yes'
            elif '-d' in args:
                data = b'MCAP version: 1\nFPGA BitStream Ver  0x56DDAA00'
            else:
                events.append('send')
                self.assertEqual(registers[host.ISOLATE], 0x39)
                self.assertEqual(Path(args[-1]).read_bytes(), b'fixture-partial')
                registers[0] = host.IDS['threshold']
                data = b'failed' if fail else b'FPGA configuration successful'
            return subprocess.CompletedProcess(args, 0, stdout=data)

        with tempfile.TemporaryDirectory() as tmp, redirect_stdout(io.StringIO()):
            root = Path(tmp)
            (root/bdf).mkdir()
            (root/bdf/'config').write_bytes(b'test')
            (root/'threshold').mkdir()
            (root/'threshold/stage2.bit').write_bytes(b'fixture-partial')
            with patch.object(host, 'board', board), patch.object(host, 'rd', lambda fd, off: registers[off]), \
                    patch.object(host, 'wr', write), patch.object(kit, 'verify', return_value=0x56ddaa00), \
                    patch.object(host.status, 'PCI', root), patch.object(host.status, 'inspect'), \
                    patch.object(host.load.subprocess, 'run', side_effect=invoke):
                def program():
                    host.program(root, 'threshold', bdf, Path(sys.executable), '1'*64, not dry)
                if fail or busy:
                    with self.assertRaisesRegex(ValueError, 'unconfirmed|isolation state'):
                        program()
                else:
                    program()
        return events

    def test_preflight_and_busy_never_send(self):
        self.assertEqual(self.run_update(dry=True), [])
        self.assertEqual(self.run_update(busy=True), [])

    def test_release_only_on_successful_mcap(self):
        self.assertEqual(self.run_update(fail=True), ['isolate', 'send'])
        self.assertEqual(self.run_update(), ['isolate', 'send', 'release'])


class ReleaseTests(unittest.TestCase):
    def test_sector_tail(self):
        old = bytearray(2*boot.SECTOR)
        old[:64] = b'\xff'*64
        old[64:84] = boot.SYNC
        old[88:96] = boot.SPI
        old[112:136] = boot.DIRECT
        old[188:196] = boot.IDCODE
        raw = b'x'*(boot.SECTOR+16)
        self.assertEqual(flash.aligned(raw, old, old), raw+old[len(raw):])
        with self.assertRaises(ValueError):
            flash.aligned(raw, old, old[:-1]+b'y')
        with self.assertRaises(ValueError):
            flash.aligned(raw, old[:-1], old[:-1])

    def test_chunk_boundaries_and_backup(self):
        with tempfile.TemporaryDirectory() as folder:
            path = Path(folder)
            head = path/'original-00000000.bin'
            tail = path/'original-00200000.bin'
            head.write_bytes(b'a' * (2 << 20))
            tail.write_bytes(b'b' * 16)
            self.assertEqual(flash.capture(path, 'original', (2 << 20) + 16), head.read_bytes()+tail.read_bytes())
            head.write_bytes(head.read_bytes()[:-1])
            tail.write_bytes(b'b' * 17)
            with self.assertRaises(ValueError):
                flash.capture(path, 'original', (2 << 20) + 16)

    def test_startup_does_not_require_a_static_checkpoint(self):
        with tempfile.TemporaryDirectory() as folder:
            out = Path(folder)
            with zipfile.ZipFile(str(kit.ASSETS/'stage1.zip')) as z:
                self.assertEqual(set(z.namelist()), set(kit.archives()['stage1.zip']))
                z.extractall(folder)
            pins = kit.read(kit.RELEASE)
            self.assertFalse((out/'locked.dcp').exists())
            self.assertEqual(kit.verify_boot(out, pins['base']), int(pins['tag'], 16))
            with self.assertRaises(ValueError):
                kit.verify_base(out, pins['base'])
            for wrong in (None, '0'*64):
                with self.assertRaises(ValueError):
                    kit.verify_boot(out, wrong)
            with (out/kit.STAGE1).open('ab') as f:
                f.write(b'bad')
            with self.assertRaisesRegex(ValueError, 'startup image mismatch'):
                kit.verify_boot(out, pins['base'])

    def test_startup_zip_runs_offline(self):
        with tempfile.TemporaryDirectory() as folder:
            root = Path(folder)
            out = root/'build/ddr'
            with zipfile.ZipFile(str(kit.ASSETS/'stage1.zip')) as z:
                z.extractall(str(out))
            kit.check_list(out, 'stage1.sha256', kit.BOOT_FILES)
            pins = kit.read(kit.RELEASE)
            intro = (kit.SRC/'startup.txt.in').read_text(encoding='utf-8')
            self.assertEqual((out/'README.txt').read_text(encoding='utf-8'), intro.format(part=kit.PART, **pins))
            with zipfile.ZipFile(str(out/'sources.zip')) as z:
                self.assertIsNone(z.testzip())
                self.assertFalse(any(Path(n).is_absolute() or '..' in Path(n).parts for n in z.namelist()))
                z.extractall(folder)
            for p in root.rglob('*'):
                rel = p.relative_to(root)
                if p.is_file() and rel.parts[0] not in ('build', 'myip'):
                    self.assertEqual(p.read_bytes(), (ROOT/rel).read_bytes(), str(rel))
            self.assertEqual((root/'myip/tb.sv').read_bytes(), (kit.SRC/'sim/tb.sv').read_bytes())
            self.assertTrue((root/'ddr/validation.md').exists())
            self.assertEqual(kit.sources(root/'myip/rtl'), kit.sources(kit.SRC/'examples'))
            cmd = [sys.executable, '-B', 'lab.py', 'verify', '--stage1-only', '--base-sha256', pins['base']]
            self.assertIn(pins['bit'], subprocess.check_output(cmd, cwd=folder).decode())

    def test_source_only_lab(self):
        with tempfile.TemporaryDirectory() as folder:
            path = Path(folder)/'test lab'
            subprocess.check_output([sys.executable, '-B', str(ROOT/'lab.py'), 'init', str(path), '--no-base'])
            self.assertEqual(flow.source_hashes(path/'myip/rtl'), flow.source_hashes(ROOT/'ddr/examples'))
            self.assertFalse((path/'build').exists())
            self.assertTrue((path/'ddr/adi/axi_dmac.v').is_file())
            self.assertEqual((path/'myip/tb.sv').read_bytes(), (ROOT/'ddr/sim/tb.sv').read_bytes())
            for script in ('ddr/deploy.sh','field/host/digilent.sh'):
                subprocess.run(['bash','-n',str(path/script)], check=True)

    def test_sim_uses_distinct_names_and_original_macros(self):
        for options, name, macro in [
                ([], 'fir', ''), (['--example', 'threshold'], 'threshold', 'THRESHOLD'),
                (['--define', 'INVERT'], 'custom_invert', 'INVERT'),
                (['--define', 'BITS=4'], 'custom_bits_4', 'BITS=4')]:
            with patch.object(flow, 'simulate') as sim, patch.object(sys, 'argv', ['lab.py', 'sim']+options):
                cli.main()
                args = sim.call_args[0]
                self.assertEqual((args[1], args[4]), (name, macro))

    def test_tutorial(self):
        with tempfile.TemporaryDirectory() as folder:
            path = Path(folder)/'my lab'
            subprocess.check_output([sys.executable, '-B', str(ROOT/'lab.py'), 'init', str(path), '--no-base'])
            subprocess.check_output(['patch','-p1','--batch','--fuzz=0','-i','ddr/examples/invert.patch'], cwd=str(path))
            subprocess.check_output([sys.executable, '-B','-c',
                "from ddr.host import IDS,reference; assert IDS['invert']==0x494e5638; "
                "assert reference('invert',bytes(range(256)),0)==bytes(reversed(range(256)))"],cwd=str(path))
            self.assertIn('494e5638', (path/'myip/rtl/kernel.sv').read_text())
            self.assertIn('494e5638', (path/'myip/tb.sv').read_text())

    def test_guide(self):
        for path in (ROOT/'ddr/README.md', ROOT/'ddr/validation.md', ROOT/'ddr/quickstart.md', ROOT/'ddr/adi.md'):
            text = path.read_text()
            for url in re.findall(r'\]\(([^)]+)\)', text):
                if '://' not in url:
                    self.assertTrue((path.parent/url).is_file(), url)
            for script in re.findall(r'```bash\n(.*?)\n```', text, re.S):
                subprocess.run(['bash','-n'], input=script.encode(), check=True)

    def test_offline_guide_topics(self):
        cmd = [sys.executable, '-B', str(ROOT/'lab.py'), 'guide']
        topics = {row.split()[0] for row in subprocess.check_output(cmd).decode().splitlines()}
        self.assertTrue({'quickstart', 'stage1', 'stage2', 'boot', 'load', 'run', 'adi', 'validation'} <= topics)
        for page in ('quickstart', 'validation', 'adi'):
            self.assertEqual(subprocess.check_output(cmd+[page]).strip(), (kit.SRC/(page+'.md')).read_bytes().strip())

    def test_release(self):
        with tempfile.TemporaryDirectory() as folder, redirect_stdout(io.StringIO()):
            path = Path(folder)/'ddr'
            kit.unpack(path)
            self.assertNotEqual(kit.read(kit.RELEASE)['tag'], '5673EE6A')
            for name, define in kit.EXAMPLES.items():
                kit.verify(path, name, rtl=kit.SRC/'examples', define=define)
            with self.assertRaises(ValueError):
                kit.verify(path, 'fir', rtl=kit.SRC/'examples', define='THRESHOLD')
            with self.assertRaises(ValueError):
                kit.bit_header(path/kit.STAGE1, 2, tandem=False)
            with self.assertRaises(ValueError):
                kit.bit_header(path/kit.STAGE1, 1, tandem=True)
            with (path/'difference/stage2.bit').open('ab') as f:
                f.write(b'changed')
            with self.assertRaises(ValueError):
                kit.verify(path, 'difference')

    def test_adi_matches_original(self):
        archive = ROOT.parents[1]/'submodule/adihdl/hdl_2023r2_2156ac7.zip'
        if not archive.exists():
            self.skipTest('standalone skill')
        with zipfile.ZipFile(str(archive)) as z:
            self.assertEqual(z.comment, b'f8e85fbc9310cf1ba69cb3a8398666cd57dbacd2')
            for path in (kit.SRC/'adi').iterdir():
                files = [n for n in z.namelist() if n.endswith('/'+path.name)]
                self.assertTrue(any(path.read_bytes()==z.read(n) for n in files), path.name)

    def test_pin_table_matches_board(self):
        original = ROOT.parents[1]/'xdc/ddr4_64/ddr4_c0.xdc'
        if not original.is_file():
            self.skipTest('standalone skill')
        self.assertEqual((kit.SRC/'xdc/ddr4_c0.xdc').read_bytes(), original.read_bytes())


if __name__ == '__main__':
    unittest.main()
