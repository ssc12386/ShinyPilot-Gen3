"""US build: only a verified dump of the selected game may be used."""
import os
import shutil
import sys
import tempfile
import unittest

ROOT = os.path.join(os.path.dirname(__file__), "..")
sys.path.insert(0, ROOT)

from rom_check import identify, problem, install, check_installed  # noqa: E402

FR = os.path.join(ROOT, "work", "firered_us.gba")
LG = os.path.join(ROOT, "work", "leafgreen_us.gba")
JP = os.path.join(ROOT, "..", "jp", "work", "firered_jp.gba")


def _patched(src, rev):
    """A copy with another revision byte (header checksum fixed)."""
    d = bytearray(open(src, "rb").read())
    d[0xBC] = rev
    d[0xBD] = (-sum(d[0xA0:0xBD]) - 0x19) & 0xFF
    fd, path = tempfile.mkstemp(suffix=".gba")
    os.write(fd, d)
    os.close(fd)
    return path


@unittest.skipUnless(os.path.exists(FR) and os.path.exists(LG), "no US ROMs")
class TestRomCheck(unittest.TestCase):
    def test_verified(self):
        for path, code in ((FR, "BPRE"), (LG, "BPGE")):
            info = identify(path)
            self.assertEqual((info["code"], info["rev"], info["header_ok"], info["verified"]), (code, 0, True, True))
            self.assertIsNone(problem(info, code))

    def test_wrong_game(self):
        self.assertIn("BPGE", problem(identify(LG), "BPRE"))
        self.assertIn("BPRE", problem(identify(FR), "BPGE"))

    @unittest.skipUnless(os.path.exists(JP), "no JP ROM")
    def test_jp_rom_refused(self):
        self.assertIn("BPRJ", problem(identify(JP), "BPRE"))

    def test_unverified_revision(self):
        path = _patched(FR, 1)
        try:
            info = identify(path)
            self.assertTrue(info["header_ok"])
            self.assertFalse(info["verified"])
            self.assertIsNotNone(problem(info, "BPRE"))
            with self.assertRaises(ValueError):
                install(path, tempfile.mkdtemp(), "BPRE")
        finally:
            os.remove(path)

    def test_bad_header(self):
        d = bytearray(open(FR, "rb").read())
        d[0xBD] ^= 0xFF
        fd, path = tempfile.mkstemp(suffix=".gba")
        os.write(fd, d)
        os.close(fd)
        try:
            self.assertIsNotNone(problem(identify(path), "BPRE"))
        finally:
            os.remove(path)

    def test_install_and_check(self):
        root = tempfile.mkdtemp()
        try:
            self.assertFalse(check_installed(root, "BPRE")[0])
            install(FR, root, "BPRE")
            self.assertTrue(check_installed(root, "BPRE")[0])
            self.assertFalse(check_installed(root, "BPGE")[0])
        finally:
            shutil.rmtree(root)


if __name__ == "__main__":
    unittest.main()
