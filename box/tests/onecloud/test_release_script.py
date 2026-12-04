"""release.sh --publish-built: the publish job signs only a build it has checked, and builds nothing itself.

Since the review of 2026-12-04 the release key is in a job of its own (.github/workflows/release.yml): the build job,
which runs Gradle, npm, pip and the OpenWrt SDK container, never sees it. These tests run the real script on a copy of
the files it reads, with a throwaway key whose public half stands in for update-key.pem and a `gh` that only writes
down what it was asked.
"""
import json
import os
from pathlib import Path
import shutil
import subprocess
import tempfile
import unittest

REPO = Path(__file__).resolve().parents[3]
VERSION = "9.9.9"
PACKAGES = [f"autoplay-{VERSION}-r1.apk", f"luci-app-autoplay-{VERSION}-r1.apk",
            f"luci-i18n-autoplay-zh-cn-{VERSION}-r1.apk", "autoplay-jre-21.0.9-r1_aarch64.apk",
            "autoplay-jre-21.0.9-r1_arm_cortex-a7_neon-vfpv4.apk"]


def run(*argv, **kwargs):
    return subprocess.run(argv, check=True, capture_output=True, **kwargs)


@unittest.skipUnless(shutil.which("openssl") and shutil.which("sha256sum"), "needs openssl and sha256sum")
class PublishBuilt(unittest.TestCase):
    def setUp(self):
        self.tmp = Path(tempfile.mkdtemp())
        self.addCleanup(shutil.rmtree, self.tmp)
        self.root = root = self.tmp / "repo"
        (root / "box/scripts/onecloud").mkdir(parents=True)
        for name in ("release.sh", "make-update-manifest.py"):
            shutil.copy(REPO / "box/scripts" / name, root / "box/scripts" / name)
        self.key = self.tmp / "release.key"
        run("openssl", "genpkey", "-algorithm", "ed25519", "-out", str(self.key))
        run("openssl", "pkey", "-in", str(self.key), "-pubout", "-out", str(root / "box/scripts/onecloud/update-key.pem"))
        files = {
            "receiver/build.gradle.kts": f'allprojects {{\n    version = "{VERSION}"\n}}\n',
            "receiver/server/src/main/kotlin/com/playport/server/Main.kt":
                f'val version = javaClass.`package`.implementationVersion ?: "{VERSION}"\n',
            "receiver/web/package.json": f'{{\n  "name": "viewer",\n  "version": "{VERSION}",\n  "private": true\n}}\n',
            "openwrt/autoplay/Makefile": f"PKG_NAME:=autoplay\nPKG_VERSION:={VERSION}\n",
            "openwrt/luci-app-autoplay/Makefile": f"LUCI_EXTRA_DEPENDS:=autoplay (>={VERSION})\n",
            "CHANGELOG.md": f"# 更新记录\n\n## [{VERSION}] — 2026-12-04 — 测试\n\n- 这一版的改动\n\n"
                            "## [9.9.8] — 2026-12-01 — 上一版\n\n- 上一版的改动\n",
        }
        for name, text in files.items():
            (root / name).parent.mkdir(parents=True, exist_ok=True)
            (root / name).write_text(text)
        # What the build job leaves: the bundle and its checksum, the packages and SHA256SUMS, and a manifest and
        # notes that the publish job is not to trust.
        self.out = out = self.tmp / "out"
        (out / "autoplay").mkdir(parents=True)
        (out / "openwrt").mkdir()
        bundle = out / "autoplay" / f"autoplay-bundle-{VERSION}.tar"
        bundle.write_bytes(b"the program bundle")
        (out / "autoplay" / f"{bundle.name}.sha256").write_bytes(run("sha256sum", bundle.name, cwd=bundle.parent).stdout)
        for name in PACKAGES:
            (out / "openwrt" / name).write_bytes(name.encode() * 3)
        (out / "openwrt/SHA256SUMS").write_bytes(run("sha256sum", *PACKAGES, cwd=out / "openwrt").stdout)
        (out / "autoplay/autoplay-update.json").write_text('{"version": "9.9.9", "notes": "not from the tree"}\n')
        (out / "notes.md").write_text("not from the tree\n")
        # A `gh` that writes down its arguments, and build tools that must not run.
        self.bin = self.tmp / "bin"
        self.bin.mkdir()
        self.calls = self.tmp / "calls"
        for tool in ("gh", "npm", "node", "docker", "java", "javac"):
            script = self.bin / tool
            script.write_text(f'#!/bin/sh\nprintf "{tool}" >> "$CALLS"; printf " %s" "$@" >> "$CALLS"; echo >> "$CALLS"\n')
            script.chmod(0o755)

    def publish(self, *extra, key=None):
        env = dict(os.environ, PATH=f"{self.bin}{os.pathsep}{os.environ['PATH']}", CALLS=str(self.calls),
                   AUTOPLAY_RELEASE_KEY_FILE=str(key or self.key))
        return subprocess.run(["sh", str(self.root / "box/scripts/release.sh"), VERSION, str(self.out), *extra],
                              env=env, capture_output=True, text=True)

    def calls_made(self):
        return self.calls.read_text().splitlines() if self.calls.exists() else []

    def verifies(self, path):
        result = subprocess.run(["openssl", "pkeyutl", "-verify", "-pubin", "-inkey",
                                 str(self.root / "box/scripts/onecloud/update-key.pem"), "-rawin", "-in", str(path),
                                 "-sigfile", f"{path}.sig"], capture_output=True, text=True)
        return "Signature Verified Successfully" in result.stdout

    def assert_refused(self, result, why):
        self.assertNotEqual(result.returncode, 0, result.stdout)
        self.assertIn(why, result.stdout + result.stderr)
        self.assertEqual(self.calls_made(), [], "something ran that should not have")
        self.assertFalse((self.out / "autoplay/autoplay-update.json.sig").exists())

    def test_signs_and_publishes_the_checked_build(self):
        result = self.publish("--publish-built")
        self.assertEqual(result.returncode, 0, result.stdout + result.stderr)
        calls = self.calls_made()
        self.assertEqual(len(calls), 1, calls)
        argv = calls[0].split()
        self.assertEqual(argv[:4], ["gh", "release", "create", f"v{VERSION}"])
        self.assertIn("--verify-tag", argv)
        published = sorted(Path(arg).name for arg in argv if arg.startswith(str(self.out)) and not arg.endswith("notes.md"))
        self.assertEqual(published, sorted(PACKAGES + ["SHA256SUMS", "SHA256SUMS.sig", "autoplay-update.json",
                                                       "autoplay-update.json.sig", f"autoplay-bundle-{VERSION}.tar",
                                                       f"autoplay-bundle-{VERSION}.tar.sha256"]))
        self.assertTrue(self.verifies(self.out / "autoplay/autoplay-update.json"))
        self.assertTrue(self.verifies(self.out / "openwrt/SHA256SUMS"))
        # The notes and the manifest come from this tree, not from the build.
        self.assertEqual((self.out / "notes.md").read_text().strip(), "- 这一版的改动")
        manifest = json.loads((self.out / "autoplay/autoplay-update.json").read_text())
        self.assertEqual((manifest["version"], manifest["notes"]), (VERSION, "- 这一版的改动"))
        self.assertEqual(sorted(manifest["openwrt"]["jre"]["files"]), ["aarch64", "arm_cortex-a7_neon-vfpv4"])

    def test_a_package_changed_after_the_build_is_refused(self):
        (self.out / "openwrt" / PACKAGES[0]).write_bytes(b"something else")
        self.assert_refused(self.publish("--publish-built"), "FAILED")

    def test_a_package_the_checksums_do_not_name_is_refused(self):
        (self.out / "openwrt/extra-1.0-r1.apk").write_bytes(b"extra")
        self.assert_refused(self.publish("--publish-built"), "extra-1.0-r1.apk is not in SHA256SUMS")

    def test_a_changed_bundle_is_refused(self):
        (self.out / "autoplay" / f"autoplay-bundle-{VERSION}.tar").write_bytes(b"another bundle")
        self.assert_refused(self.publish("--publish-built"), "FAILED")

    def test_no_build_is_refused(self):
        shutil.rmtree(self.out / "openwrt")
        self.assert_refused(self.publish("--publish-built"), f"no build of {VERSION}")

    def test_a_tree_of_another_version_is_refused(self):
        (self.root / "openwrt/autoplay/Makefile").write_text("PKG_VERSION:=9.9.8\n")
        self.assert_refused(self.publish("--publish-built"), "openwrt/autoplay/Makefile says '9.9.8'")

    def test_a_key_the_boxes_do_not_trust_is_refused(self):
        other = self.tmp / "other.key"
        run("openssl", "genpkey", "-algorithm", "ed25519", "-out", str(other))
        result = self.publish("--publish-built", key=other)
        self.assertNotEqual(result.returncode, 0)
        self.assertIn("wrong key", result.stderr)
        self.assertEqual(self.calls_made(), [])

    def test_an_unknown_option_is_refused(self):
        result = self.publish("--publish-bulit")
        self.assertEqual(result.returncode, 2)
        self.assertIn("unknown option --publish-bulit", result.stderr)
        self.assertEqual(self.calls_made(), [])


class Workflow(unittest.TestCase):
    """The key is named in the publish job alone, and that job builds nothing."""

    def test_only_the_publish_job_sees_the_key(self):
        text = (REPO / ".github/workflows/release.yml").read_text()
        jobs = text[text.index("\njobs:\n"):]
        build = jobs[jobs.index("\n  build:\n"):jobs.index("\n  publish:\n")]
        publish = jobs[jobs.index("\n  publish:\n"):]
        self.assertNotIn("AUTOPLAY_RELEASE_KEY", jobs[:jobs.index("\n  publish:\n")])
        self.assertNotIn("contents: write", build)
        self.assertIn("AUTOPLAY_RELEASE_KEY: ${{ secrets.AUTOPLAY_RELEASE_KEY }}", publish)
        self.assertIn("--publish-built", publish)
        for tool in ("setup-java", "setup-node", "npm", "gradlew", "docker"):
            self.assertNotIn(tool, publish)


if __name__ == "__main__":
    unittest.main()
