"""No hardware, network or EDA. All writes target private fixtures."""
from contextlib import redirect_stdout
import io
from pathlib import Path
import re
import shutil
import struct
import subprocess
import sys
import tempfile
import unittest
from unittest.mock import patch
import zipfile

ROOT = Path(__file__).resolve().parents[1]
sys.path.insert(0, str(ROOT))
from field import flow, kit
from field.host import status, load, check

TAG = 0x56decafe
BDF = '0000:1b:00.0'


def bit(stage, part=kit.PART):
    fields = ['vu13p_top;TANDEM=TRUE;Version=2025.2' + (';PARTIAL=TRUE' if stage == 2 else ''),
              part, '2000/01/01', '00:00:00']
    raw = bytes.fromhex('0009 0ff0 0ff0 0ff0 0ff0 00 0001')
    for key, value in zip(b'abcd', fields):
        raw += struct.pack('>BH', key, len(value)+1) + value.encode() + b'\0'
    return raw + b'e' + struct.pack('>II', 4, 0xabcdef01)


def dcp(path, part=kit.PART):
    with zipfile.ZipFile(str(path), 'w') as z:
        z.writestr('dcp.xml', '<Checkpoint><Part Name="{}"/><Top Name="vu13p_top"/>'
                   '<PRODUCT Name="Vivado v2025.2 (64-bit)"/></Checkpoint>'.format(part))


class Fixture(unittest.TestCase):
    def setUp(self):
        tmp = tempfile.TemporaryDirectory()
        self.addCleanup(tmp.cleanup)
        self.path = Path(tmp.name)
        self.output = redirect_stdout(io.StringIO())
        self.output.__enter__()
        self.addCleanup(self.output.__exit__, None, None, None)
        self.devices = self.path/'devices'
        self.pci = self.devices/BDF
        self.pci.mkdir(parents=True)
        for attr, value in dict(vendor='0x10ee', device='0x903f', subsystem_vendor='0x10ee',
                                subsystem_device='0x0007').items():
            (self.pci/attr).write_text(value)
        (self.pci/'resource').write_text('100000 1fffff 40200\n200000 20ffff 40200\n' + '0 0 0\n'*4)
        self.config()
        self.root = self.path/'kit'
        (self.root/'loop').mkdir(parents=True)
        dcp(self.root/'locked.dcp')
        dcp(self.root/'loop/routed.dcp')
        (self.root/kit.STAGE1).write_bytes(bit(1))
        self.module('loop')
        self.module('trial')
        self.digest = kit.sha(self.root/'base.sha256')

    def config(self, ctrl=0, sts=0, tag=TAG, chip=0, command=3, msi=0x807005,
               head=0x24010001, vsec=0x02c10001, vendor=0x903f10ee):
        # A non-standard offset catches hardcoded 0x350 reads.
        raw = bytearray(4096)
        for index, value in [(0, vendor), (4, command), (0x2c, 0x000710ee), (0x48, msi),
                             (0x100, head), (0x240, 0x0001000b), (0x244, vsec),
                             (0x248, chip), (0x24c, tag), (0x250, sts), (0x254, ctrl)]:
            struct.pack_into('<I', raw, index, value)
        (self.pci/'config').write_bytes(raw)

    def module(self, name, passed=True):
        dest = self.root/name
        dest.mkdir(exist_ok=True)
        (dest/kit.STAGE2).write_bytes(bit(2))
        log = 'ROUTE_PASS setup_ns=0.01 hold_ns=0.02 nets=120\n'
        if name != 'loop' and passed:
            log += 'PR_VERIFY_PASS\n'
        log += 'IMAGES_PASS name={} tag={:08X}\n'.format(name, TAG)
        (dest/'impl.log').write_text(log)
        kit.finish(self.root, name, '{:08X}'.format(TAG), {}, '')


class GuardTests(Fixture):
    def test_config_read_only_and_nondefault_capability(self):
        before = (self.pci/'config').read_bytes()
        self.assertEqual(status.inspect(self.pci, 'waiting', TAG), TAG)
        self.assertEqual(before, (self.pci/'config').read_bytes())
        self.assertEqual(status.bdf('1B:00.0'), BDF)
        self.config(ctrl=0x1000, sts=4, chip=0x14b51093)
        status.inspect(self.pci, 'running', TAG)
        with self.assertRaises(ValueError):
            status.inspect(self.pci, 'waiting', TAG)

    def test_ddr_uses_platform_tag_not_tandem_switch(self):
        for switch in (0, 0x1000):
            self.config(ctrl=switch, sts=4)
            self.assertEqual(status.inspect(self.pci, 'ddr', TAG), TAG)
        self.config(ctrl=0x1000, sts=4, tag=0x5673ee6a)
        with self.assertRaises(ValueError):
            status.inspect(self.pci, 'ddr', 0x5673ee6a)
        self.config(sts=0x100)
        with self.assertRaises(ValueError):
            status.inspect(self.pci, 'ddr', TAG)

    def test_config_guard(self):
        for changes in (dict(ctrl=0x101), dict(ctrl=0x1000), dict(sts=1), dict(sts=0x100),
                        dict(sts=0x1000), dict(sts=0x1000000), dict(tag=0), dict(tag=TAG+1),
                        dict(chip=0x04a63093), dict(vendor=0x904810ee), dict(command=7),
                        dict(msi=0), dict(head=0), dict(head=0x10010001), dict(head=0xfff10001),
                        dict(vsec=0x02c20001), dict(vsec=0x02c10002)):
            self.config(**changes)
            with self.subTest(changes=changes), self.assertRaises(ValueError):
                status.inspect(self.pci, 'waiting', TAG)
        self.config()
        (self.pci/'driver').symlink_to(self.devices)
        with self.assertRaises(ValueError):
            status.inspect(self.pci, 'waiting', TAG)
        (self.pci/'driver').unlink()
        (self.pci/'config').write_bytes((self.pci/'config').read_bytes()[:64])
        with self.assertRaisesRegex(ValueError, 'short PCI config'):
            status.inspect(self.pci)
        self.config()
        (self.pci/'resource').write_text('0 0 0\n'*6)
        with self.assertRaisesRegex(ValueError, 'BAR0'):
            status.inspect(self.pci)

    def test_ambiguous_targets_and_other_functions(self):
        self.assertEqual(load.target_args(self.pci), ['-b', '0x1b', '-F', '0x00'])
        for name in ('0000:1b:00.1', '0001:1b:00.0'):
            (self.devices/name).mkdir()
            with self.assertRaises(ValueError):
                load.target_args(self.pci)
            (self.devices/name).rmdir()

    def test_mapping_and_little_endian(self):
        for n, board in ((0, self.devices/'0000:13:00.0'), (3, self.pci)):
            name = 'xdma{}_user'.format(n)
            (board/name).mkdir(parents=True)
            (self.path/name).symlink_to(board/name)
        self.assertEqual(check.device_for(self.pci, self.path), '/dev/xdma3')
        payload = bytes.fromhex('44332211 00000000 ff')
        self.assertEqual(check.expected_stream(payload, check.MASK), bytes.fromhex('00300010 44032201 bb'))

    def test_writes_require_verified_demo_id(self):
        from argparse import Namespace
        params = Namespace(bdf=BDF, device='/dev/xdma1', tag=TAG, test='registers', confirm_image='xor')
        self.config(ctrl=0x1000, sts=4)
        (self.pci/'driver').symlink_to(self.path/'xdma')
        with patch.object(status, 'PCI', self.devices), patch.object(check, 'device_for', return_value=params.device), \
                patch.object(check, 'mapped_node', return_value=91), \
                patch.object(check.fcntl, 'flock'), patch.object(check, 'wr') as write, \
                patch.object(check, 'rd', side_effect=[0x1fc20006, 0x1fc30006, 0x56553133, check.IMAGES['loop']]):
            with self.assertRaisesRegex(ValueError, 'ID mismatch'):
                check.run(params)
            write.assert_not_called()

    def test_preflight_and_single_transfer(self):
        sends = []

        def xvsec(argv, **_kwargs):
            self.assertEqual(argv[1:5], ['-b', '0x1b', '-F', '0x00'])
            if '-l' in argv:
                out = b'0x0001  0x0001 PCIe_MCAP_VSEC  Yes\n'
            elif '-d' in argv:
                out = b'MCAP version: 1\n0x000C  FPGA BitStream Ver  0x56DECAFE\n'
            else:
                self.assertEqual(argv[5:8], ['-c', '0x1', '-p'])
                sends.append(Path(argv[-1]).read_bytes())
                self.config(ctrl=0x1000, sts=4)
                out = b'FPGA configuration successful\n'
            return subprocess.CompletedProcess(argv, 0, out)

        args = (self.root, 'trial', BDF, Path(sys.executable))
        with patch.object(status, 'PCI', self.devices), patch.object(load.subprocess, 'run', side_effect=xvsec) as execute:
            load.load(*args)
            with self.assertRaises(ValueError):
                load.load(*args, program=True)
            with self.assertRaises(ValueError):
                load.load(*args, program=True, expected='0'*64)
            execute.assert_not_called()
            load.load(*args, program=True, expected=self.digest)
            with self.assertRaises(ValueError):
                load.load(*args, program=True, expected=self.digest)
        self.assertEqual(sends, [bit(2)])

    def test_driver_failure_no_retry(self):
        responses = [b'0x0001 0x0001 PCIe_MCAP_VSEC Yes',
                     b'MCAP version: 1\nFPGA BitStream Ver 0x56DECAFE',
                     b'FPGA configuration failed']
        fake = [subprocess.CompletedProcess([], 0, output) for output in responses]
        with patch.object(status, 'PCI', self.devices), patch.object(load.subprocess, 'run', side_effect=fake) as invoke:
            with self.assertRaisesRegex(ValueError, 'do not resend'):
                load.load(self.root, 'trial', BDF, Path(sys.executable), True, self.digest)
            self.assertEqual(invoke.call_count, 3)

    def test_unexpected_xvsec_target_stops_before_programming(self):
        fake = [subprocess.CompletedProcess([], 0, output) for output in
                (b'0x0001 0x0001 PCIe_MCAP_VSEC Yes',
                 b'MCAP version: 1\nFPGA BitStream Ver 0x56000000')]
        with patch.object(status, 'PCI', self.devices), patch.object(load.subprocess, 'run', side_effect=fake) as invoke:
            with self.assertRaisesRegex(ValueError, 'target tag mismatch'):
                load.load(self.root, 'trial', BDF, Path(sys.executable), True, self.digest)
            self.assertEqual(invoke.call_count, 2)


class KitTests(Fixture):
    def test_copy_only_base_and_protect_existing(self):
        new = self.path/'copy'
        kit.copy_kit(self.root, new, self.digest)
        self.assertEqual(kit.verify(new), TAG)
        self.assertFalse((new/'trial').exists())
        with self.assertRaises(ValueError):
            kit.copy_kit(self.root, new)
        with self.assertRaises(ValueError):
            kit.copy_kit(self.root, self.path/'bad', '1'*64)
        self.assertFalse((self.path/'bad').exists())

    def test_reject_manifest_truncation_and_damaged_bit(self):
        folder = self.root/'trial'
        f = folder/'module.sha256'
        original = f.read_bytes()
        f.write_bytes(original.split(b'\n', 1)[1])
        with self.assertRaises(ValueError):
            kit.verify(self.root, 'trial')
        f.write_bytes(original)
        (folder/kit.STAGE2).write_bytes(bit(2)[:-1])
        with self.assertRaises(ValueError):
            kit.verify(self.root, 'trial')
        for invalid in (bit(1), bit(2, 'xcku3p-ffvb676-2-e'), bit(2)[:-2]):
            (folder/kit.STAGE2).write_bytes(invalid)
            f.write_bytes(kit.manifest(self.root, kit.module_files('trial')))
            with self.assertRaises(ValueError):
                kit.verify(self.root, 'trial')

    def test_wrong_checkpoint_and_symlinks(self):
        dcp(self.root/'locked.dcp', 'other-device')
        (self.root/'base.sha256').write_bytes(kit.manifest(self.root, kit.BASE))
        with self.assertRaisesRegex(ValueError, 'wrong DCP'):
            kit.verify(self.root)
        original = self.root/'locked.dcp'
        original.rename(self.path/'foreign')
        original.symlink_to(self.path/'foreign')
        with self.assertRaises(ValueError):
            kit.verify(self.root)

    def test_changed_base_invalidates_module(self):
        data = self.root/'locked.dcp'
        with zipfile.ZipFile(str(data), 'a') as z:
            z.writestr('different', 'design')
        (self.root/'base.sha256').write_bytes(kit.manifest(self.root, kit.BASE))
        kit.verify(self.root)
        with self.assertRaises(ValueError):
            kit.verify(self.root, 'trial')

    def test_pr_verify_needed(self):
        with self.assertRaisesRegex(ValueError, 'no PR verification'):
            self.module('missing', False)
        self.assertFalse((self.root/'missing/module.sha256').exists())
        for name in ('../loop', '0bad', 'x/foo', 'x;', ''):
            with self.assertRaises(ValueError):
                kit.module_files(name)

    def test_offline_init_and_edited_user_rtl(self):
        dest = self.path/'new project'
        cmd = [sys.executable, '-B', str(ROOT/'lab.py'), '--stream', 'init', str(dest), '--no-base']
        subprocess.check_output(cmd, cwd=str(self.path))
        rtl = dest/'myip/rtl/user_top.sv'
        self.assertEqual(rtl.read_bytes(), (ROOT/'field/examples/user_top.sv').read_bytes())
        rtl.write_text('edited')
        self.assertNotEqual(subprocess.run(cmd, stderr=subprocess.PIPE).returncode, 0)
        self.assertEqual(rtl.read_text(), 'edited')
        self.assertFalse((dest/'build').exists())
        self.assertEqual(flow.inputs(rtl.parent, ''), [str(rtl)])
        result = subprocess.run([sys.executable, '-B', str(dest/'lab.py'), 'build', 'test'],
                                stderr=subprocess.PIPE, stdout=subprocess.PIPE)
        self.assertNotEqual(result.returncode, 0)
        self.assertFalse((dest/'build').exists())

    def test_stage_guide_standalone(self):
        topics = flow.guide(None).splitlines()
        keys = {item.split()[0] for item in topics}
        installed = re.findall(r'python3 "\$SKILL/lab.py" ([^\s]+)', flow.guide('stage2'))
        self.assertTrue(installed)
        self.assertEqual(set(installed), {'--stream'})
        self.assertTrue({'stage2', 'stage2-rtl', 'stage2-sim', 'stage2-build',
                         'stage2-load', 'stage2-test', 'stage2-debug', 'stage1'} <= keys)
        for key in keys:
            self.assertEqual(flow.guide(key).count('\n## '), 0)

    def test_local_links_and_shell_examples(self):
        for path in (ROOT / 'SKILL.md', ROOT / 'field/README.md', ROOT / 'field/validation.md'):
            text = path.read_text(encoding='utf-8')
            for url in re.findall(r'\]\(([^)]+)\)', text):
                if '://' not in url:
                    self.assertTrue((path.parent/url).is_file(), url)
            for script in re.findall(r'```bash\n(.*?)\n```', text, re.S):
                subprocess.run(['bash', '-n'], input=script.encode('utf-8'), check=True)

    def test_packed_release_pins_both_modules(self):
        self.module(kit.DEMO)
        archive = self.path/'synthetic.zip'
        with zipfile.ZipFile(str(archive), 'w') as z:
            for name in kit.bundle_files():
                z.write(str(self.root/name), name)
        with patch.multiple(kit, BUNDLE=archive, BUNDLE_SHA256=kit.sha(archive),
                            RELEASE_BASE=self.digest, RELEASE_LOOP=kit.sha(self.root/'loop/module.sha256'),
                            RELEASE_DEMO=kit.sha(self.root/kit.DEMO/'module.sha256')):
            kit.unpack(self.path/'unpacked')
            with kit.directory(archive) as unpacked:
                self.assertEqual(kit.verify(unpacked, kit.DEMO), TAG)
                self.assertEqual(kit.verify(unpacked, 'loop'), TAG)
            self.assertFalse(unpacked.exists())
            with zipfile.ZipFile(str(archive), 'a') as z:
                z.writestr('../untrusted', 'data')
            with self.assertRaisesRegex(ValueError, 'damaged'):
                kit.unpack(self.path/'unsafe')
            with patch.object(kit, 'BUNDLE_SHA256', kit.sha(archive)):
                with self.assertRaisesRegex(ValueError, 'unexpected'):
                    kit.unpack(self.path/'unsafe')
            self.assertFalse((self.path/'untrusted').exists())


class DistributionTest(unittest.TestCase):
    @unittest.skipUnless(shutil.which('patch'), 'GNU patch needed for the optional ADD1 example')
    def test_add1_patch_in_a_fresh_project(self):
        with tempfile.TemporaryDirectory() as tmp:
            dest = Path(tmp) / 'trial'
            subprocess.check_output([sys.executable, '-B', str(ROOT/'lab.py'), '--stream', 'init', str(dest), '--no-base'])
            cmd = ['patch', '--batch', '--forward', '--fuzz=0', '-p1', '-i', 'field/examples/add1.patch']
            subprocess.check_output(cmd+['--dry-run'], cwd=str(dest))
            subprocess.check_output(cmd, cwd=str(dest))
            self.assertIn('41444431', (dest/'myip/rtl/user_top.sv').read_text())
            self.assertIn('41444431', (dest/'myip/tb.sv').read_text())
            self.assertIn('584f5231', (dest/'field/examples/user_top.sv').read_text())
            check_model = """
from field.host.check import expected_stream, IMAGES, MASK
assert IMAGES['add1'] == 0x41444431
assert expected_stream(bytes.fromhex('ffffffff 00000000 ffff'), 0, 'add1') == bytes.fromhex('00000000 01000000 0000')
assert expected_stream(bytes.fromhex('44332211'), MASK, 'xor') == bytes.fromhex('00300010')
for tail in range(1, 65):
    assert expected_stream(bytes([255])*tail, 0, 'add1') == bytes(tail)
"""
            subprocess.check_output([sys.executable, '-B', '-c', check_model], cwd=str(dest))

    def test_distributed_kit_matches_workspace_sources(self):
        with tempfile.TemporaryDirectory() as tmp:
            dest = Path(tmp) / 'new lab'
            subprocess.check_output([sys.executable, '-B', str(ROOT/'lab.py'), '--stream', 'init', str(dest)], cwd=tmp)
            base = dest/'build/field'
            self.assertEqual(kit.sha(base/'base.sha256'), kit.RELEASE_BASE)
            app = flow.source_hashes(dest/'myip/rtl')
            for name, define in (('loop', 'LOOPBACK'), (kit.DEMO, '')):
                record = kit.read(base/name/'signoff.json')
                self.assertEqual(record['sources'], app)
                self.assertEqual(record['define'], define)
                subprocess.check_output([sys.executable, '-B', 'lab.py', 'verify', '--name', name,
                                         '--rtl', 'myip/rtl', '--define', define],
                                        cwd=str(dest))
            for path in dest.rglob('*'):
                self.assertFalse(path.is_symlink(), path)
            # Running offline must not depend on another project's build directory.
            self.assertFalse((dest/'assets').exists())
            self.assertTrue((dest/'field/host/check.py').is_file())
            cmd = [sys.executable, '-B', 'lab.py', 'verify', '--name', kit.DEMO, '--rtl', 'myip/rtl']
            for change in ('macro', 'source'):
                if change == 'source':
                    (dest/'myip/rtl/user_top.sv').write_text('modified')
                result = subprocess.run(cmd + (['--define', 'LOOPBACK'] if change == 'macro' else []),
                                        cwd=str(dest), stdout=subprocess.PIPE, stderr=subprocess.PIPE)
                self.assertNotEqual(result.returncode, 0)
                self.assertIn(b'RTL or macro differs', result.stderr)


if __name__ == '__main__':
    unittest.main()
