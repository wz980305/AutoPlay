"""Own DuckDNS name with a Let's Encrypt certificate (own_domain.py): the one route a Tesla's browser is known to open
without a warning. acme.sh is replaced by a script that hands out a synthetic certificate."""
import hashlib
import json
import os
from pathlib import Path
import shutil
import socket
import subprocess
import sys
import tempfile
import threading
import time
import unittest
from unittest.mock import Mock, patch

sys.path.insert(0, str(Path(__file__).resolve().parents[2] / "scripts/onecloud"))
import boxnet
import own_domain
from settings_page import SettingsPage
import supervisor_openwrt

TOKEN = "0a1b2c3d-1111-2222-3333-444455556666"
DNSPOD_TOKEN = "0123456789abcdef0123456789abcdef"   # synthetic, 32 alphanumerics like a DNSPod API token
FAKE_ACME = """#!/bin/sh
# Records how it was called; --install-cert copies the prepared certificate to the requested files.
echo "$*" >> "$FAKE_DIR/calls"
[ -n "$DuckDNS_Token" ] && echo "token in environment" >> "$FAKE_DIR/calls"
[ -n "$DP_Id" ] && [ -n "$DP_Key" ] && echo "dnspod credentials in environment" >> "$FAKE_DIR/calls"
case " $* " in *" --issue "*)
    [ -n "$FAKE_SLEEP" ] && sleep "$FAKE_SLEEP"
    # --force: a new certificate whatever acme.sh's own renewal time says (the one prepared in renewed/, if any).
    case " $* " in *" --force "*) [ -d "$FAKE_DIR/renewed" ] && cp "$FAKE_DIR/renewed/"*.pem "$FAKE_DIR/"; exit "${FAKE_FORCED:-0}" ;; esac
    exit "${FAKE_ISSUE:-0}" ;;
esac
while [ $# -gt 0 ]; do
    case "$1" in --fullchain-file) cp "$FAKE_DIR/fullchain.pem" "$2" ;; --key-file) cp "$FAKE_DIR/key.pem" "$2" ;; esac
    shift
done
"""


def make_certificate(directory, name, days=90):
    run = lambda *a: subprocess.run(["openssl", *a], check=True, capture_output=True, cwd=directory)
    run("req", "-x509", "-newkey", "ec", "-pkeyopt", "ec_paramgen_curve:P-256", "-nodes", "-keyout", "ca.key",
        "-out", "ca.crt", "-days", "100", "-subj", "/CN=Synthetic CA")
    run("req", "-new", "-newkey", "ec", "-pkeyopt", "ec_paramgen_curve:P-256", "-nodes", "-keyout", "key.pem",
        "-out", "leaf.csr", "-subj", "/CN=" + name)
    (Path(directory) / "ext").write_text(f"subjectAltName=DNS:{name}\n")
    run("x509", "-req", "-in", "leaf.csr", "-CA", "ca.crt", "-CAkey", "ca.key", "-CAcreateserial", "-days", str(days),
        "-extfile", "ext", "-out", "leaf.crt")
    (Path(directory) / "fullchain.pem").write_text((Path(directory) / "leaf.crt").read_text()
                                                   + (Path(directory) / "ca.crt").read_text())


class ConfigTests(unittest.TestCase):
    def test_sub_domain_accepts_the_full_name_and_capitals(self):
        self.assertEqual(own_domain.sub_domain(" MyCar.duckdns.org "), "mycar")
        for bad in ("", "my car", "-x", "a.b", "x" * 64):
            with self.assertRaises(ValueError):
                own_domain.sub_domain(bad)
        with self.assertRaises(ValueError):
            own_domain.check_token("short")

    def test_openwrt_reads_it_from_uci_and_ignores_a_bad_one(self):
        base = supervisor_openwrt.read_config("autoplay.main.duckdns_domain='MyCar'\n"
                                              f"autoplay.main.duckdns_token='{TOKEN}'\n")
        self.assertEqual(supervisor_openwrt.own_config(base), {"domain": "mycar", "provider": "duckdns", "token": TOKEN})
        self.assertIsNone(supervisor_openwrt.own_config(supervisor_openwrt.read_config("")))
        bad = supervisor_openwrt.read_config("autoplay.main.duckdns_domain='mycar'\nautoplay.main.duckdns_token='x'\n")
        self.assertIsNone(supervisor_openwrt.own_config(bad), "a wrong token turns it off, CarPlay still starts")

    # Tencent Cloud (DNSPod), the second provider (1.0.0) --------------------------------------------

    def test_dnspod_fields_are_checked_and_normalised(self):
        self.assertEqual(own_domain.fqdn(" Car.Example.COM. "), "car.example.com")
        for bad in ("", "car", "car.", ".example.com", "car example.com", "-car.example.com", "x" * 64 + ".com"):
            with self.subTest(bad=bad), self.assertRaises(ValueError):
                own_domain.fqdn(bad)
        self.assertEqual(own_domain.check_dnspod_id(" 123456 "), "123456")
        for bad in ("", "12", "12a456", "x" * 17):
            with self.subTest(bad=bad), self.assertRaises(ValueError):
                own_domain.check_dnspod_id(bad)
        self.assertEqual(own_domain.check_dnspod_token("a" * 32), "a" * 32)
        for bad in ("", "short", "a" * 65, "has-dash-" + "a" * 20):
            with self.subTest(bad=bad), self.assertRaises(ValueError):
                own_domain.check_dnspod_token(bad)

    def test_openwrt_reads_the_dnspod_provider_and_ignores_a_bad_one(self):
        good = supervisor_openwrt.read_config("autoplay.main.dns_provider='dnspod'\n"
                                              "autoplay.main.own_domain='Car.Example.com'\n"
                                              "autoplay.main.dnspod_id='123456'\n"
                                              f"autoplay.main.dnspod_token='{DNSPOD_TOKEN}'\n")
        self.assertEqual(supervisor_openwrt.own_config(good),
                         {"domain": "car.example.com", "provider": "dnspod", "id": "123456", "token": DNSPOD_TOKEN})
        # dnspod selected but no domain: off, not an error.
        self.assertIsNone(supervisor_openwrt.own_config(supervisor_openwrt.read_config("autoplay.main.dns_provider='dnspod'\n")))
        # A bad credential turns it off; CarPlay still starts.
        bad = supervisor_openwrt.read_config("autoplay.main.dns_provider='dnspod'\nautoplay.main.own_domain='car.example.com'\n"
                                             "autoplay.main.dnspod_id='12'\nautoplay.main.dnspod_token='x'\n")
        self.assertIsNone(supervisor_openwrt.own_config(bad))
        # A DuckDNS entry does not leak into the dnspod branch, and vice versa.
        mixed = supervisor_openwrt.read_config("autoplay.main.dns_provider='dnspod'\nautoplay.main.duckdns_domain='mycar'\n"
                                               f"autoplay.main.duckdns_token='{TOKEN}'\n")
        self.assertIsNone(supervisor_openwrt.own_config(mixed), "dnspod selected, no own_domain: off")

    def test_the_name_is_the_full_domain_for_dnspod_and_the_duckdns_one_otherwise(self):
        self.assertEqual(own_domain.name_of({"domain": "car.example.com", "provider": "dnspod", "id": "1", "token": "t"}),
                         "car.example.com")
        self.assertEqual(own_domain.name_of({"domain": "mycar", "provider": "duckdns", "token": TOKEN}), "mycar.duckdns.org")
        self.assertEqual(own_domain.name_of({"domain": "mycar", "token": TOKEN}), "mycar.duckdns.org", "pre-1.0.0 config")
        self.assertIsNone(own_domain.name_of(None))
        self.assertEqual(supervisor_openwrt.box_name({"domain": "car.example.com", "provider": "dnspod", "id": "1", "token": "t"}),
                         "car.example.com")

    def test_dnspod_has_no_record_to_update(self):
        with patch.object(own_domain.urllib.request, "urlopen") as network:
            self.assertTrue(own_domain.update_record({"domain": "car.example.com", "provider": "dnspod", "id": "1", "token": "t"},
                                                     "100.96.0.1"))
        network.assert_not_called()


@unittest.skipUnless(shutil.which("openssl"), "needs the openssl command")
class MaintainerTests(unittest.TestCase):
    def setUp(self):
        tmp = tempfile.TemporaryDirectory(); self.addCleanup(tmp.cleanup)
        self.root = Path(tmp.name) / "dashplay"; self.state = self.root / "state"
        (self.root / "acme").mkdir(parents=True); self.state.mkdir()
        self.fake = Path(tmp.name) / "fake"; self.fake.mkdir()
        acme = self.root / "acme" / "acme.sh"
        acme.write_text(FAKE_ACME); acme.chmod(0o755)
        self.config = {"domain": "mycar", "token": TOKEN}
        self.name = "mycar.duckdns.org"
        env = patch.dict(os.environ, FAKE_DIR=str(self.fake)); env.start(); self.addCleanup(env.stop)
        self.records = []
        record = patch.object(own_domain, "update_record", lambda config, address: self.records.append(address) or True)
        record.start(); self.addCleanup(record.stop)
        self.stopped = threading.Event()

    def maintainer(self, address="192.168.5.80", ready=None, said=None):
        worker = own_domain.Maintainer(self.root, self.config, address, self.stopped,
                                       say=said.append if said is not None else lambda _: None)
        worker.ready = ready or (lambda provider: None)   # the network is there unless a test says otherwise (D1)
        return worker

    def calls(self):
        return (self.fake / "calls").read_text()

    def test_obtains_installs_and_serves_the_certificate(self):
        make_certificate(self.fake, self.name)
        self.assertEqual(self.maintainer().check_certificate(), own_domain.CERT_CHECK)
        own = self.state / "tls" / "own"
        self.assertTrue(own_domain.certificate_for(self.state, self.name, own_domain.RENEW_DAYS))
        self.assertEqual((own / "key.pem").stat().st_mode & 0o777, 0o600)
        self.assertEqual(own_domain.read_status(self.state)["phase"], "ready")
        self.assertIn("--dns dns_duckdns", self.calls())
        self.assertIn("token in environment", self.calls())
        self.assertNotIn(TOKEN, self.calls(), "the token stays off acme.sh's command line")
        # The receiver still shows the browser a certificate of its own: this one is not left for the next start (2026-12-27).
        self.assertTrue(boxnet.serves_unfit(self.state))
        self.assertIn("新证书在关闭 CarPlay 画面后启用", own_domain.message(self.state, self.name))
        self.assertTrue(boxnet.ensure_keystore(self.state))
        self.assertTrue(own_domain.serving(self.state))
        self.assertFalse(boxnet.serves_unfit(self.state))
        self.assertNotIn("启用", own_domain.message(self.state, self.name))

    def test_dnspod_issues_through_the_dns_dp_hook_with_credentials_in_the_environment(self):
        config = {"domain": "car.example.com", "provider": "dnspod", "id": "123456", "token": DNSPOD_TOKEN}
        make_certificate(self.fake, "car.example.com")
        worker = own_domain.Maintainer(self.root, config, "100.96.0.1", self.stopped, say=lambda _: None)
        asked = []
        worker.ready = lambda provider: asked.append(provider)
        self.assertEqual(worker.name, "car.example.com")
        self.assertEqual(worker.check_certificate(), own_domain.CERT_CHECK)
        self.assertTrue(own_domain.certificate_for(self.state, "car.example.com", own_domain.RENEW_DAYS))
        calls = self.calls()
        self.assertIn("--dns dns_dp", calls)
        self.assertIn("-d car.example.com", calls)
        self.assertNotIn("dns_duckdns", calls)
        self.assertIn("dnspod credentials in environment", calls)
        self.assertNotIn("token in environment", calls, "no DuckDNS token is handed to acme.sh for a DNSPod name")
        self.assertNotIn(DNSPOD_TOKEN, calls, "the token stays off acme.sh's command line")
        self.assertNotIn("123456", calls.replace("car.example.com", ""), "the API id stays off the command line")
        self.assertEqual(own_domain.read_status(self.state)["phase"], "ready")
        self.assertEqual(asked, ["dnspod"], "the readiness probe knows which provider to resolve")

    def test_a_current_certificate_is_left_alone(self):
        make_certificate(self.fake, self.name)
        self.maintainer().check_certificate()
        (self.fake / "calls").unlink()
        self.assertEqual(self.maintainer().check_certificate(), own_domain.CERT_CHECK)
        self.assertFalse((self.fake / "calls").exists(), "acme.sh not run while more than 30 days remain")

    # Let's Encrypt's certificates last 64 days from 2027-02-10 and 45 from 2028-02-16 (review 2026-12-25) ---------

    def later(self, days):
        """The box clock `days` from now (the certificates here begin now)."""
        return patch.object(own_domain.time, "time", return_value=time.time() + days * 86400)

    def test_a_certificate_is_renewed_in_the_last_third_of_its_life(self):
        day = 86400
        self.assertEqual(own_domain.renew_margin((0, 90 * day)), 30 * day)
        self.assertAlmostEqual(own_domain.renew_margin((0, 64 * day)) / day, 21.33, places=2)
        self.assertEqual(own_domain.renew_margin((0, 45 * day)), 15 * day)
        self.assertEqual(own_domain.renew_margin((0, 365 * day)), 30 * day, "never earlier than 30 days before the end")
        self.assertEqual(own_domain.renew_margin((None, 64 * day)), 30 * day, "a start that could not be read: as before")
        self.assertTrue(own_domain.renewal_due(self.state, self.name), "no certificate yet")
        for life, still, due in ((90, 59, 61), (64, 42, 43), (45, 29, 31)):
            with self.subTest(life=life):
                make_certificate(self.fake, self.name, days=life)
                own = self.state / "tls" / "own"; own.mkdir(parents=True, exist_ok=True)
                shutil.copy(self.fake / "fullchain.pem", own); shutil.copy(self.fake / "key.pem", own)
                now = time.time()
                self.assertFalse(own_domain.renewal_due(self.state, self.name, now + still * 86400), f"day {still} of {life}")
                self.assertTrue(own_domain.renewal_due(self.state, self.name, now + due * 86400), f"day {due} of {life}")
                self.assertFalse(own_domain.renewal_due(self.state, self.name))
        self.assertTrue(own_domain.renewal_due(self.state, "another.duckdns.org"), "a certificate for another name")

    def test_acme_saying_not_due_is_neither_a_new_certificate_nor_a_warning(self):
        # Until 1.8.3 the box asked 30 days before the end whatever the certificate. acme.sh (3.1.6) keeps to the CA's
        # renewal window, 21 days before the end of a 64-day certificate, and answers 2 until then: the box installed
        # the same certificate again, said "installed until ...; used from the next start" at every start, and its
        # page said 「证书将于 … 到期」 for nine days of every 43.
        make_certificate(self.fake, self.name, days=64)
        said = []
        worker = self.maintainer(said=said)
        self.assertEqual(worker.check_certificate(), own_domain.CERT_CHECK)
        self.assertIn("installed until", said[-1])
        boxnet.ensure_keystore(self.state)   # the next start: the certificate is the one served
        chain = (self.state / "tls" / "own" / "fullchain.pem").read_bytes()
        with patch.dict(os.environ, FAKE_ISSUE="2"):
            for day, state in ((40, "ok"), (44, "ok"), (50, "expiring_soon")):
                with self.subTest(day=day), self.later(day):
                    (self.fake / "calls").unlink(missing_ok=True); said.clear()
                    self.assertEqual(worker.check_certificate(), own_domain.CERT_CHECK)
                    self.assertEqual(own_domain.read_status(self.state)["phase"], "ready")
                    self.assertEqual(own_domain.certificate_state(self.state, self.name, now=time.time())["state"], state)
                    if day == 40:   # 24 days left: not yet in the last third, acme.sh is not even asked
                        self.assertFalse((self.fake / "calls").exists())
                        continue
                    self.assertEqual(self.calls().count("--issue"), 1)
                    self.assertNotIn("--force", self.calls(), "acme.sh's own time is respected while there is time")
                    self.assertEqual(len(said), 1)
                    self.assertIn("not due for renewal at the CA yet", said[0])
                    self.assertNotIn("installed", said[0])
                    self.assertEqual((self.state / "tls" / "own" / "fullchain.pem").read_bytes(), chain)
                    self.assertTrue(own_domain.serving(self.state))
                    self.assertNotIn("下次开机", own_domain.message(self.state, self.name), "nothing new waits for a start")

    def test_with_half_the_renewal_time_gone_acme_is_no_longer_asked_whether_it_is_due(self):
        make_certificate(self.fake, self.name, days=64)
        said = []
        worker = self.maintainer(said=said)
        worker.check_certificate()
        old = (self.state / "tls" / "own" / "fullchain.pem").read_bytes()
        renewed = self.fake / "renewed"; renewed.mkdir()
        make_certificate(renewed, self.name, days=64)
        (self.fake / "calls").unlink(); said.clear()
        with patch.dict(os.environ, FAKE_ISSUE="2"), self.later(54):   # 10 days left of 64: under a sixth
            self.assertEqual(worker.check_certificate(), own_domain.CERT_CHECK)
            issues = [line for line in self.calls().splitlines() if "--issue" in line]
            self.assertEqual(len(issues), 2)
            self.assertNotIn("--force", issues[0]); self.assertIn("--force", issues[1])
            self.assertIn("installed until", said[-1])
            self.assertNotEqual((self.state / "tls" / "own" / "fullchain.pem").read_bytes(), old)
            self.assertEqual(own_domain.read_status(self.state)["phase"], "ready")
        # A forced run that fails is a failure like any other: counted and retried.
        (self.fake / "calls").unlink(); said.clear()
        with patch.dict(os.environ, FAKE_ISSUE="2", FAKE_FORCED="1"), self.later(54 + 54):
            self.assertEqual(worker.check_certificate(), own_domain.CERT_RETRIES[0])
            self.assertEqual(own_domain.read_status(self.state)["phase"], "retry")
            self.assertIn("deferred", said[-1])

    def test_a_newer_certificate_acme_already_holds_is_installed_when_it_says_not_due(self):
        # An earlier run cut off between issuing and installing: acme.sh answers 2, and what it holds is the new one.
        make_certificate(self.fake, self.name, days=64)
        said = []
        worker = self.maintainer(said=said)
        worker.check_certificate()
        boxnet.ensure_keystore(self.state)
        old = (self.state / "tls" / "own" / "fullchain.pem").read_bytes()
        make_certificate(self.fake, self.name, days=64)   # what acme.sh has by now
        said.clear()
        with patch.dict(os.environ, FAKE_ISSUE="2"), self.later(44):
            self.assertEqual(worker.check_certificate(), own_domain.CERT_CHECK)
            self.assertNotIn("--force", self.calls())
        self.assertIn("installed until", said[-1])
        self.assertNotEqual((self.state / "tls" / "own" / "fullchain.pem").read_bytes(), old)
        # The one served is good for weeks: nothing is interrupted for the new one.
        self.assertFalse(boxnet.serves_unfit(self.state))
        self.assertIn("下次开机时启用", own_domain.message(self.state, self.name))

    def test_a_new_certificate_is_used_at_once_when_the_one_served_has_run_out(self):
        make_certificate(self.fake, self.name, days=3)
        self.maintainer().check_certificate()
        boxnet.ensure_keystore(self.state)
        self.assertFalse(boxnet.serves_unfit(self.state), "there is no other yet")
        make_certificate(self.fake, self.name)
        with self.later(2.5):
            self.maintainer().check_certificate()
        self.assertFalse(own_domain.serving(self.state))
        self.assertTrue(boxnet.serves_unfit(self.state), "three days left")

    def test_a_token_duckdns_refuses_is_told_from_no_network(self):
        said = []
        for answer, record, shown in ((False, "refused", True), (OSError("no route"), "failed", False)):
            worker = self.maintainer(said=said)
            worker.check_certificate = lambda: 3600
            with patch.object(own_domain, "update_record", side_effect=[answer]):
                self.stopped.clear()
                thread = threading.Thread(target=worker.run, daemon=True)
                thread.start()
                for _ in range(100):
                    if own_domain.read_status(self.state).get("record") == record:
                        break
                    time.sleep(.02)
                self.stopped.set(); thread.join(5)
            self.assertEqual(own_domain.read_status(self.state)["record"], record)
            self.assertIn(record, said[-1])
            self.assertEqual("DuckDNS 未接受子域名或 Token" in own_domain.message(self.state, self.name), shown)

    def test_a_certificate_for_another_name_is_refused(self):
        make_certificate(self.fake, "someone-else.duckdns.org")
        self.assertEqual(self.maintainer().check_certificate(), own_domain.CERT_RETRIES[0])
        self.assertFalse((self.state / "tls" / "own" / "fullchain.pem").exists())
        self.assertEqual(own_domain.read_status(self.state)["phase"], "retry")
        self.assertIn("每小时重试", own_domain.message(self.state, self.name))

    def test_failure_is_retried_with_back_off_then_hourly(self):
        # reliability_audit #6: one try at start, then hourly, never renewed on drives shorter than an hour.
        worker = self.maintainer()
        with patch.dict(os.environ, FAKE_ISSUE="1"):
            delays = [worker.check_certificate() for _ in range(6)]
        self.assertEqual(delays, [60, 120, 300, 900, 3600, 3600])
        status = own_domain.read_status(self.state)
        self.assertEqual((status["phase"], status["failures"]), ("retry", 6))
        self.assertEqual(own_domain.certificate_state(self.state, self.name)["state"], "failed")
        make_certificate(self.fake, self.name)
        self.assertEqual(worker.check_certificate(), own_domain.CERT_CHECK)
        self.assertEqual(worker.cert_failures, 0)

    def test_no_route_or_dns_yet_is_waiting_not_a_failure(self):
        # D1 (DashPlay 2026.10.26): at boot the first attempt landed before the SIM was up and cost a back-off step.
        for missing in ("route", "dns"):
            with self.subTest(missing=missing):
                worker = self.maintainer(ready=lambda provider, m=missing: m)
                self.assertEqual(worker.check_certificate(), own_domain.READY_RETRY)
                self.assertEqual(worker.cert_failures, 0)
                status = own_domain.read_status(self.state)
                self.assertEqual((status["phase"], status["reason"]), ("waiting", missing))
                self.assertFalse((self.fake / "calls").exists(), "acme.sh is not run while the network is not there")
                self.assertEqual(own_domain.certificate_state(self.state, self.name)["state"], "issuing")
                self.assertEqual(own_domain.certificate_state(self.state, self.name)["reason"], missing)
                self.assertIn(own_domain.reason_text(missing), own_domain.message(self.state, self.name))
        # A probe that itself fails never kills the worker: treated as "route".
        def broken(provider):
            raise OSError("ip went away")
        self.assertEqual(self.maintainer(ready=broken).check_certificate(), own_domain.READY_RETRY)
        self.assertEqual(own_domain.read_status(self.state)["reason"], "route")

    def test_the_failure_reason_is_a_code_from_this_runs_log_never_a_message(self):
        # D3: the settings page gets a word (curl code, timeout, acme); the token in acme.sh's output never leaves the log.
        worker = self.maintainer()
        log = self.state / "acme" / "acme.log"
        log.parent.mkdir(parents=True, exist_ok=True)
        log.write_text("old run: curl: (6) Could not resolve host; error code: 6\n")
        with patch.dict(os.environ, FAKE_ISSUE="1"):
            worker.check_certificate()
        status = own_domain.read_status(self.state)
        self.assertEqual(status["phase"], "retry")
        self.assertEqual(status["reason"], "acme", "obtain() starts a fresh log and the fake acme.sh wrote nothing to it")
        self.assertNotIn(TOKEN, json.dumps(status))
        self.assertIn("申请未成功", own_domain.message(self.state, self.name))
        log.write_text("curl: (6) Could not resolve host; error code: 6\n")   # what this run's log would say
        self.assertEqual(own_domain.failure_reason(TimeoutError("x")), "timeout")
        self.assertEqual(own_domain.failure_reason(ValueError("x")), "certificate")
        self.assertEqual(own_domain.failure_reason(OSError("x")), "network")
        self.assertEqual(own_domain.failure_reason(RuntimeError("x")), "acme")
        self.assertEqual(own_domain.failure_reason(RuntimeError("x"), log), "curl6", "a log this run wrote names the curl code")
        # 2026-12-27: a wrong token, and a box set up for the sixth time in a week, are told apart from "no internet":
        # trying again every hour helps against neither, and nothing of the log is quoted.
        for line, reason, said in (
                ("[Sun Dec 27 04:00:00 UTC 2026] Error adding TXT record to domain: _acme-challenge.mycar.duckdns.org",
                 "credentials", "DNS 服务商未接受域名或 Token。请在 OpenWrt 后台核对"),
                ('Error creating new order. {"type": "urn:ietf:params:acme:error:rateLimited", "detail": "too many certificates"}',
                 "limit", "此域名近期申请的证书过多。请过几天再看")):
            log.write_text(line + "\n")
            self.assertEqual(own_domain.failure_reason(RuntimeError("x"), log), reason)
            own_domain.write_status(self.state, name=self.name, phase="retry", reason=reason)
            self.assertIn(said, own_domain.message(self.state, self.name))
        self.assertIn("curl 错误 6", own_domain.reason_text("curl6"))

    def test_acme_runs_with_a_bounded_curl_in_front_of_its_own(self):
        # D2: acme.sh 3.1.6 has no request timeout; a shim adds --connect-timeout/--max-time/--retry. acme.sh is unchanged.
        make_certificate(self.fake, self.name)
        self.assertEqual(self.maintainer().check_certificate(), own_domain.CERT_CHECK)
        shim = self.state / "acme" / "bin" / "curl"
        self.assertTrue(shim.exists(), "the shim is written beside acme.sh's config home")
        self.assertEqual(shim.stat().st_mode & 0o777, 0o700)
        text = shim.read_text()
        self.assertIn(f"--connect-timeout {own_domain.ACME_CONNECT_TIMEOUT}", text)
        self.assertIn(f"--max-time {own_domain.ACME_REQUEST_TIMEOUT}", text)
        self.assertIn('"$@"', text)
        self.assertEqual(hashlib.sha256((self.root / "acme" / "acme.sh").read_bytes()).hexdigest(),
                         hashlib.sha256(FAKE_ACME.encode()).hexdigest(), "acme.sh itself is byte-identical")

    def test_a_network_event_wakes_the_maintainer(self):
        wake = self.root / "wan-up"
        worker = own_domain.Maintainer(self.root, self.config, None, self.stopped, say=lambda _: None, wake_file=wake)
        self.assertFalse(worker.woken())
        wake.write_text("")
        self.assertTrue(worker.woken())
        self.assertFalse(wake.exists(), "consumed")

    def test_openssl_timeout_retries_instead_of_killing_the_worker(self):
        worker = self.maintainer()
        with patch.object(own_domain, 'certificate_for', side_effect=subprocess.TimeoutExpired('openssl', 30)):
            self.assertEqual(worker.check_certificate(), own_domain.CERT_RETRIES[0])
            self.assertEqual(worker.check_certificate(), own_domain.CERT_RETRIES[1])
        self.assertEqual(own_domain.read_status(self.state)['reason'], 'timeout')   # a code since 1.1.0 (D3), never a message

    def test_full_state_disk_does_not_end_certificate_maintenance(self):
        with patch.object(own_domain, 'save_json', side_effect=OSError('full')):
            own_domain.write_status(self.state, name=self.name, phase='retry')
            with patch.object(own_domain, 'renewal_due', return_value=False):
                self.assertEqual(self.maintainer().check_certificate(), own_domain.CERT_CHECK)

    def test_the_certificates_end_is_read_once_per_file(self):
        # Review 2026-11-22: the status asked openssl for the end date every 10 s.
        chain = self.state / "tls" / "own" / "fullchain.pem"
        self.assertIsNone(own_domain.not_after(self.state), "no certificate: openssl is not even asked")
        chain.parent.mkdir(parents=True, exist_ok=True)
        chain.write_text("first")
        answer = Mock(returncode=0, stdout="notBefore=Oct 13 08:00:01 2026 GMT\nnotAfter=Jan 11 08:00:00 2027 GMT\n")
        with patch.object(own_domain, "_openssl", return_value=answer) as openssl:
            first = own_domain.not_after(self.state)
            self.assertEqual(time.strftime("%Y-%m-%d", time.gmtime(first)), "2027-01-11")
            self.assertEqual(own_domain.not_after(self.state), first)
            self.assertEqual(own_domain.validity(self.state)[1] - own_domain.validity(self.state)[0], 90 * 86400 - 1)
            self.assertEqual(openssl.call_count, 1)
            # A renewal replaces the file: read again.
            renewed = chain.with_name("fullchain.new")
            renewed.write_text("second, renewed")
            renewed.replace(chain)
            answer.stdout = "notAfter=Mar 12 08:00:00 2027 GMT\n"
            self.assertEqual(time.strftime("%Y-%m-%d", time.gmtime(own_domain.not_after(self.state))), "2027-03-12")
            self.assertEqual(openssl.call_count, 2)
            # What could not be read is asked again, not remembered.
            chain.write_text("third, unreadable")
            answer.returncode = 1
            self.assertIsNone(own_domain.not_after(self.state))
            self.assertIsNone(own_domain.not_after(self.state))
            self.assertEqual(openssl.call_count, 4)

    def test_certificate_state_for_the_status_model(self):
        self.assertEqual(own_domain.certificate_state(self.state, None)["state"], "self_signed")
        self.assertEqual(own_domain.certificate_state(self.state, self.name)["state"], "issuing")
        own = self.state / "tls" / "own"; own.mkdir(parents=True)
        # expiring_soon is a renewal that is late (review 2026-12-25): a quarter of the renewal time gone, whatever the lifetime.
        for life, on_time, late in ((90, 66, 68), (64, 47, 49), (45, 33, 34)):
            with self.subTest(life=life):
                make_certificate(self.fake, self.name, days=life)
                shutil.copy(self.fake / "fullchain.pem", own); shutil.copy(self.fake / "key.pem", own)
                own_domain.write_status(self.state, name=self.name, phase="ready")
                at = lambda day: own_domain.certificate_state(self.state, self.name, now=time.time() + day * 86400)
                self.assertEqual(at(0)["state"], "ok")
                self.assertRegex(at(0)["not_after"], r"\d{4}-\d{2}-\d{2}")
                self.assertEqual(at(on_time)["state"], "ok", "its renewal time, and not yet late")
                self.assertEqual(at(late)["state"], "expiring_soon")
                self.assertEqual(at(life + 1)["state"], "expired")
                own_domain.write_status(self.state, name=self.name, phase="retry", reason="curl28")
                self.assertEqual((at(late)["state"], at(late)["reason"]), ("expiring_soon", "curl28"))
                self.assertEqual((at(on_time)["state"], at(on_time)["reason"]), ("ok", None))
                own_domain.write_status(self.state, name=self.name, phase="renewing")
                self.assertEqual(at(late)["state"], "renewing")

    def test_stopping_the_service_stops_acme(self):
        make_certificate(self.fake, self.name)
        with patch.dict(os.environ, FAKE_SLEEP="30"):
            worker = self.maintainer(None)
            worker.start()
            time.sleep(1)
            started = time.monotonic()
            self.stopped.set()
            worker.join(10)
        self.assertFalse(worker.is_alive())
        self.assertLess(time.monotonic() - started, 6)
        self.assertEqual(self.records, [], "no address: the record is left as it is")

    def test_the_record_follows_the_address(self):
        make_certificate(self.fake, self.name)
        worker = self.maintainer("192.168.78.1")
        worker.start()
        for _ in range(50):
            if self.records:
                break
            time.sleep(0.1)
        self.stopped.set(); worker.join(10)
        self.assertEqual(self.records[:1], ["192.168.78.1"])
        self.assertEqual(own_domain.read_status(self.state)["record"], "ok")






class RecordTests(unittest.TestCase):


    def test_record_query(self):
        urls = []
        class Answer:
            def __init__(self, url): urls.append(url)
            def __enter__(self): return self
            def __exit__(self, *a): return False
            def read(self, n): return b"OK"
        with patch.object(own_domain.urllib.request, "urlopen", lambda url, timeout: Answer(url)):
            self.assertTrue(own_domain.update_record({"domain": "mycar", "token": TOKEN}, "100.96.0.1"))
        self.assertIn("ip=100.96.0.1", urls[0]); self.assertIn("domains=mycar", urls[0]); self.assertIn(f"token={TOKEN}", urls[0])
        self.assertEqual(len(urls), 1)

    def test_tesla_guard_keeps_the_record_for_an_unreachable_address(self):
        with tempfile.TemporaryDirectory() as tmp:
            root = Path(tmp); (root / "state").mkdir()
            worker = own_domain.Maintainer(root, {"domain": "mycar", "token": TOKEN}, "192.168.1.1", threading.Event(),
                                           say=lambda _: None, tesla=True)
            self.assertIsNone(worker.address)
            self.assertEqual(own_domain.read_status(root / "state")["record"], "blocked")
            self.assertIn("已保留原域名记录", own_domain.message(root / "state", "mycar.duckdns.org"))
            worker = own_domain.Maintainer(root, {"domain": "mycar", "token": TOKEN}, "100.96.0.1", threading.Event(),
                                           say=lambda _: None, tesla=True)
            self.assertEqual(worker.address, "100.96.0.1")


class SettingsPageTests(unittest.TestCase):
    def test_the_page_shows_the_name_and_takes_no_form(self):
        with tempfile.TemporaryDirectory() as tmp:
            state = Path(tmp) / "state"; state.mkdir()
            status = {"mode": "openwrt", "entries": [], "home": "http://100.96.0.1:18080/", "own_name": "mycar.duckdns.org"}
            page = SettingsPage(state, lambda: status, lambda _: None, lambda: [])
            with self.assertRaises(ValueError):
                page.apply("/ddns", {"action": "save", "domain": "x", "token": TOKEN, "nonce": page.pairing.nonce})
            html = page.render("")
            self.assertIn("mycar.duckdns.org", html)
            self.assertIn("等待申请证书", html)
            self.assertNotIn("name=token", html)
            self.assertNotIn("自己的域名", SettingsPage(state, lambda: dict(status, own_name=None), lambda _: None,
                                                lambda: []).render(""))


if __name__ == "__main__":
    unittest.main()


class ReadinessTests(unittest.TestCase):
    """has_default_route() reads /proc (BusyBox ip has no JSON); network_ready() resolves the provider and the CA."""

    def proc(self, route="", ipv6=""):
        tmp = tempfile.TemporaryDirectory(); self.addCleanup(tmp.cleanup)
        net = Path(tmp.name) / "net"; net.mkdir()
        (net / "route").write_text("Iface\tDestination\tGateway\tFlags\tRefCnt\tUse\tMetric\tMask\tMTU\tWindow\tIRTT\n" + route)
        (net / "ipv6_route").write_text(ipv6)
        return Path(tmp.name)

    def test_default_route_detection(self):
        up = "wwan0\t00000000\t0A40600A\t0003\t0\t0\t0\t00000000\t0\t0\t0\n"
        down = "wwan0\t00000000\t0A40600A\t0002\t0\t0\t0\t00000000\t0\t0\t0\n"
        reject = "lo\t00000000\t00000000\t0203\t0\t0\t0\t00000000\t0\t0\t0\n"
        lan = "br-lan\t00006064\t00000000\t0001\t0\t0\t0\t00FFFFFF\t0\t0\t0\n"
        self.assertTrue(own_domain.has_default_route(self.proc(up + lan)))
        self.assertFalse(own_domain.has_default_route(self.proc(lan)), "a LAN route is not a default route")
        self.assertFalse(own_domain.has_default_route(self.proc(down)), "a default route that is not up")
        self.assertFalse(own_domain.has_default_route(self.proc(reject)), "an unreachable default is a reject route")
        v6 = "0" * 32 + " 00 " + "0" * 32 + " 00 " + "fe800000000000000000000000000001" + " 00000400 00000001 00000000 00000003 wwan0\n"
        self.assertTrue(own_domain.has_default_route(self.proc("", v6)), "an IPv6-only uplink counts")
        self.assertFalse(own_domain.has_default_route(self.proc("", v6.replace(" wwan0", " lo"))))
        self.assertFalse(own_domain.has_default_route(Path("/nonexistent")), "no /proc: not ready, never an exception")

    def test_network_ready_names_what_is_missing(self):
        proc = self.proc("wwan0\t00000000\t0A40600A\t0003\t0\t0\t0\t00000000\t0\t0\t0\n")
        asked = []
        def resolve(host, port, type=None):
            asked.append(host)
        self.assertIsNone(own_domain.network_ready("dnspod", resolve=resolve, proc=proc))
        self.assertEqual(asked, ["dnsapi.cn", "acme-v02.api.letsencrypt.org"] if own_domain.ACME_SERVER == "letsencrypt"
                         else ["dnsapi.cn", own_domain.directory_host()])
        asked.clear()
        self.assertIsNone(own_domain.network_ready("duckdns", resolve=resolve, proc=proc))
        self.assertEqual(asked[0], "www.duckdns.org")
        def failing(host, port, type=None):
            raise socket.gaierror("no DNS")
        self.assertEqual(own_domain.network_ready("duckdns", resolve=failing, proc=proc), "dns")
        self.assertEqual(own_domain.network_ready("duckdns", resolve=resolve, proc=self.proc("")), "route")
