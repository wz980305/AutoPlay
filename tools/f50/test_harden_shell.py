"""The boot tuning service harden.sh writes (/etc/init.d/autoplay-tune), run piece by piece without a box."""
import os
from pathlib import Path
import subprocess
import tempfile
import unittest

SCRIPT = Path(__file__).with_name('harden.sh')


def init_script():
    """The service as harden.sh writes it: the quoted here-document after `write_file "$INIT"`."""
    text = SCRIPT.read_text()
    return text.split('write_file "$INIT" <<\'EOF\'\n', 1)[1].split('\nEOF\n', 1)[0]


class RunTmpfsTests(unittest.TestCase):
    """harden.sh restarts the service on a live box; a tmpfs mounted then over /var/run/autoplay hid the running
    AutoPlay's Bluetooth bus socket, status and logs until the next boot (review 2026-11-29)."""

    def setUp(self):
        self.tmp = tempfile.TemporaryDirectory()
        self.addCleanup(self.tmp.cleanup)
        root = Path(self.tmp.name)
        self.init, self.run_dir, self.calls = root / 'autoplay-tune', root / 'run', root / 'mount.calls'
        self.init.write_text(init_script())
        (root / 'tune.conf').write_text('RUN_TMPFS_SIZE=32m\n')
        bin_dir = root / 'bin'
        bin_dir.mkdir()
        (bin_dir / 'mount').write_text(f'#!/bin/sh\necho "$*" >> "{self.calls}"\n')
        (bin_dir / 'logger').write_text('#!/bin/sh\nexit 0\n')
        for stub in bin_dir.iterdir():
            stub.chmod(0o755)
        self.env = dict(os.environ, PATH=f'{bin_dir}:{os.environ["PATH"]}')
        self.conf = root / 'tune.conf'

    def run_tmpfs(self):
        return subprocess.run(['sh', '-c', '. "$1"; RUN=$2; CONF=$3; run_tmpfs', 'sh', str(self.init), str(self.run_dir), str(self.conf)],
                              env=self.env, capture_output=True, text=True, timeout=10)

    def mounts(self):
        return self.calls.read_text().splitlines() if self.calls.exists() else []

    def test_at_boot_the_new_directory_gets_its_tmpfs(self):
        result = self.run_tmpfs()
        self.assertEqual(result.returncode, 0, result.stderr)
        self.assertTrue(self.run_dir.is_dir())
        self.assertEqual(self.mounts(), [f'-t tmpfs -o size=32m,mode=0755,nosuid,nodev,noexec tmpfs {self.run_dir}'])

    def test_an_empty_directory_gets_its_tmpfs(self):
        self.run_dir.mkdir()
        self.run_tmpfs()
        self.assertEqual(len(self.mounts()), 1)

    def test_a_running_autoplay_is_never_mounted_over(self):
        (self.run_dir / 'bluetooth').mkdir(parents=True)
        (self.run_dir / 'status.json').write_text('{}')
        result = self.run_tmpfs()
        self.assertEqual(result.returncode, 0, result.stderr)
        self.assertEqual(self.mounts(), [])
        self.assertIn('in use: its tmpfs comes with the next boot', result.stdout)
        self.assertTrue((self.run_dir / 'status.json').exists())


if __name__ == '__main__':
    unittest.main()
