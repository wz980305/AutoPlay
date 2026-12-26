"""CarPlay ended from the box's own page (release.py)."""
import json
from pathlib import Path
import sys
import tempfile
import time
import unittest

SCRIPTS = Path(__file__).resolve().parents[2] / "scripts/onecloud"
sys.path.insert(0, str(SCRIPTS))
import release


class ReleaseTests(unittest.TestCase):
    def setUp(self):
        tmp = tempfile.TemporaryDirectory(); self.addCleanup(tmp.cleanup)
        self.run_dir = Path(tmp.name)
        self.file = self.run_dir / release.FILE

    def test_the_receiver_is_told_of_the_same_file(self):
        self.assertIn(f'"{release.FILE}"', (SCRIPTS / "run-receiver.py").read_text())

    def test_each_request_is_another_one(self):
        release.ask(self.run_dir, 30)
        first = json.loads(self.file.read_text())
        self.assertAlmostEqual(first["until"], time.monotonic() + 30, delta=2)
        release.ask(self.run_dir)
        second = json.loads(self.file.read_text())
        self.assertIsNone(second["until"])
        self.assertNotEqual(first["id"], second["id"])
        release.over(self.run_dir)
        release.over(self.run_dir)
        self.assertFalse(self.file.exists())

    def test_waits_until_carplay_has_ended(self):
        looks = iter([True, True, False])
        self.assertTrue(release.end(self.run_dir, lambda: next(looks), 60, sleep=lambda _: None))
        self.assertTrue(self.file.exists(), "it holds until what it was for is done")

    def test_gives_up_and_withdraws_the_request(self):
        now = [0.0]
        self.assertFalse(release.end(self.run_dir, lambda: True, 60, clock=lambda: now[0], sleep=lambda s: now.__setitem__(0, now[0] + s)))
        self.assertGreaterEqual(now[0], release.ENDING)
        self.assertFalse(self.file.exists())


if __name__ == "__main__":
    unittest.main()
