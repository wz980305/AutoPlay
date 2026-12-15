import importlib.util
import os
import tempfile
import unittest
from pathlib import Path

HERE = Path(__file__).resolve().parents[2] / "scripts/scan-sensitive.py"


def load():
    # Without the owner's private list (git-ignored, absent in CI): the same rules everywhere.
    before = os.environ.get("SCAN_PRIVATE_TERMS")
    os.environ["SCAN_PRIVATE_TERMS"] = os.devnull
    try:
        spec = importlib.util.spec_from_file_location("scan_sensitive", HERE)
        module = importlib.util.module_from_spec(spec)
        spec.loader.exec_module(module)
        return module
    finally:
        if before is None:
            del os.environ["SCAN_PRIVATE_TERMS"]
        else:
            os.environ["SCAN_PRIVATE_TERMS"] = before


class ScanTests(unittest.TestCase):
    """The scan that keeps personal and secret material out of the repository (the CI runs it since 2026-12-15)."""

    def found(self, text):
        scan = load()
        with tempfile.TemporaryDirectory() as tmp:
            path = Path(tmp) / "sample.txt"
            path.write_text(text, encoding="utf-8")
            return [(name, name not in scan.REVIEW_ONLY) for name, _, _ in scan.scan(path)]

    def test_what_stops_the_scan(self):
        mac = ":".join(["3c", "22", "fb", "10", "20", "30"])
        mail = "someone" + "@" + "example.org"
        phone = "1" + "38" + "0013" + "8000"
        for text, kind in ((f"iPhone={mac}", "mac-address"), (f"write to {mail}", "email"), (f"call {phone}", "phone-number"),
                           ("/Users/" + "somebody/Desktop", "personal-path")):
            self.assertIn((kind, True), self.found(text), kind)

    def test_identity_material_is_found_by_its_name_without_being_read(self):
        scan = load()
        with tempfile.TemporaryDirectory() as tmp:
            for name in ("copy" + ".pk8", "chain" + ".p7b"):
                path = Path(tmp) / name
                path.write_bytes(b"\0\1\2 not a key, only a name")
                self.assertEqual([(kind, kind not in scan.REVIEW_ONLY) for kind, _, _ in scan.scan(path)], [("identity-file", True)], name)
        ignored = (HERE.parents[2] / ".gitignore").read_text()
        for pattern in ("*.pk8", "*.p7b", "box/artifacts/"):
            self.assertIn("\n" + pattern + "\n", ignored, f"{pattern} must stay in .gitignore")

    def test_what_does_not(self):
        # Sample addresses for tests, and Kotlin's qualified this (a false e-mail hit on main until 2026-12-15).
        self.assertEqual(self.found("iPhone=02:00:00:00:00:11 hostBt=02:00:00:00:00:22"), [])
        self.assertEqual(self.found("override fun onClosed(cause: Throwable?) { this@Connection.cause.set(cause) }"), [])
        self.assertEqual(self.found("items.forEach { if (it.done) return@forEach.also { } }"), [])
        # Worth a look, never a failure: an address on a private network.
        self.assertEqual(self.found("http://" + ".".join(["192", "168", "1", "1"]) + "/"), [("lan-ip", False)])


if __name__ == "__main__":
    unittest.main()
