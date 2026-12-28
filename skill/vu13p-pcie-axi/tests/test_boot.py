"""No hardware. Validate captures, private sector padding and the released BIT prefix."""
from contextlib import redirect_stdout
import hashlib
import io
from pathlib import Path
import sys
import tempfile
import unittest
from unittest.mock import patch
import zipfile

ROOT = Path(__file__).resolve().parents[1]
sys.path.insert(0, str(ROOT))
from field import kit
from field.host import boot


class BootCheckTests(unittest.TestCase):
    def setUp(self):
        tmp = tempfile.TemporaryDirectory()
        self.addCleanup(tmp.cleanup)
        self.root = Path(tmp.name)
        self.mcs = self.root/'stage1.mcs'
        self.aligned = self.root/'aligned.mcs'
        self.a, self.b, self.post = [self.root/name for name in ('a', 'b', 'new')]

    def test_release_identity_and_boot_prefix(self):
        with zipfile.ZipFile(str(kit.BUNDLE)) as z:
            bit = z.read(kit.STAGE1)
        raw = bit[-boot.PAYLOAD:]
        self.assertEqual(hashlib.sha256(raw).hexdigest(), boot.DIGEST)
        self.assertTrue(boot.direct_header(raw))
        for index in (0, 64, 81, 92, 116, 125, 132, 193):
            wrong = bytearray(raw[:256])
            wrong[index] ^= 1
            self.assertFalse(boot.direct_header(wrong))

    def test_mcs_continuity_checksum_and_private_output(self):
        payload = bytes(range(256))*256 + b'odd'
        boot.encode(self.mcs, payload)
        self.assertEqual(boot.decode(self.mcs, len(payload)), payload)
        self.assertEqual(self.mcs.stat().st_mode & 0o077, 0)
        with self.assertRaises(FileExistsError):
            boot.encode(self.mcs, payload)
        records = self.mcs.read_text().splitlines(True)
        for malformed in (records[:-1], records+records[-1:], records[:4]+records[5:],
                          [boot.record(0, 4, b'\0\1')]+records[1:],
                          records[:1]+[':0100000000FE\n']+records[2:],
                          records[:1]+[boot.record(0, 3, b'')]+records[1:]):
            self.mcs.write_text(''.join(malformed))
            with self.assertRaises(ValueError):
                boot.decode(self.mcs, len(payload))

    def test_independent_complete_reads(self):
        a = bytes(range(256))*1024
        self.a.write_bytes(a)
        self.b.write_bytes(a)
        with patch.object(boot, 'TOTAL', len(a)):
            self.assertEqual(boot.compare(self.a, self.b), hashlib.sha256(a).hexdigest())
            with self.assertRaises(ValueError):
                boot.compare(self.a, self.a)
            self.b.write_bytes(a[:-1])
            with self.assertRaises(ValueError):
                boot.compare(self.a, self.b)
            self.b.write_bytes(a[:-1]+b'\0')
            with self.assertRaisesRegex(ValueError, '0x3ffff'):
                boot.compare(self.a, self.b)

    def test_roundtrip_and_rejection_outside_payload(self):
        with zipfile.ZipFile(str(kit.BUNDLE)) as z:
            header = z.read(kit.STAGE1)[-boot.PAYLOAD:][:512]
        raw = header + b'test'*17
        total = 3*boot.SECTOR
        previous = header + b'\x5a'*(total-len(header))
        self.a.write_bytes(previous)
        self.b.write_bytes(previous)
        bit = self.root/kit.STAGE1
        bit.parent.mkdir()
        bit.write_bytes(b'envelope'+raw)
        boot.encode(self.mcs, raw)
        args = self.root, self.mcs, (self.a, self.b), self.aligned
        with patch.object(boot.kit, 'verify_base'), patch.multiple(
                boot, TOTAL=total, PAYLOAD=len(raw), DIGEST=hashlib.sha256(raw).hexdigest()), \
                redirect_stdout(io.StringIO()):
            boot.validate(*args, prepare=True)
            expected = raw+previous[len(raw):]
            self.assertEqual(boot.decode(self.aligned, boot.SECTOR), expected[:boot.SECTOR])
            # A retained tail is enough to build and verify a bounded image.
            region = self.root/'region.bin'
            region.write_bytes(expected[:boot.SECTOR])
            tail = self.root/'tail.bin'
            for data in (previous[:boot.SECTOR], previous[len(raw):boot.SECTOR]):
                tail.write_bytes(data)
                path = self.root/('aligned-' + str(len(data)))
                boot.validate(self.root, self.mcs, None, path, prepare=True, tail=tail)
                boot.validate(self.root, self.mcs, None, path, tail=tail, after=region)
                self.assertEqual(path.read_bytes(), self.aligned.read_bytes())
            region.write_bytes(expected[:boot.SECTOR-1]+b'\0')
            with self.assertRaisesRegex(ValueError, 'region mismatch'):
                boot.validate(self.root, self.mcs, None, self.aligned, tail=tail, after=region)
            tail.write_bytes(tail.read_bytes()[1:])
            with self.assertRaisesRegex(ValueError, 'retained bytes'):
                boot.validate(self.root, self.mcs, None, self.aligned, tail=tail)
            self.post.write_bytes(expected)
            boot.validate(*args, after=self.post)
            for index in (0, len(raw)-1, len(raw), boot.SECTOR-1, boot.SECTOR, total-1):
                wrong = bytearray(expected)
                wrong[index] ^= 1
                self.post.write_bytes(wrong)
                with self.assertRaisesRegex(ValueError, 'Flash mismatch'):
                    boot.validate(*args, after=self.post)
            self.aligned.unlink()
            boot.encode(self.aligned, raw+b'\xff'*(boot.SECTOR-len(raw)))
            with self.assertRaisesRegex(ValueError, 'sector image'):
                boot.validate(*args)
            self.a.write_bytes(b'\0'*total)
            self.b.write_bytes(b'\0'*total)
            with self.assertRaisesRegex(ValueError, 'boot layout'):
                boot.validate(*args)


if __name__ == '__main__':
    unittest.main()
