"""Optional: an own name with a Let's Encrypt certificate. The only route verified on a Tesla (F50 2026-10-14,
again 2026-11-02): its browser opens https://<name>:18443/ without a certificate warning (tesla_only_box_delta.md 0;
since 1.6.8 the address is https://<name>/, tesla_openwrt.page_rules; since 1.6.9 the name points at 100.96.0.2).
Off unless the owner enters a name in LuCI. Two DNS providers (uci dns_provider):

- duckdns (default): a DuckDNS sub-domain and its token (uci duckdns_domain / duckdns_token). The public DuckDNS
  record is pointed where the box's own DNS points the name (DuckDNS takes a private address) by update_record():
  AutoPlay's own address 100.96.0.2 since 1.6.9, the router's 100.96.0.1 before or when port 443 is not led there.
- dnspod: a full domain the owner manages in Tencent Cloud DNS (uci own_domain / dnspod_id / dnspod_token). acme.sh's
  dns_dp hook creates the DNS-01 TXT record through the DNSPod API; the A record is the owner's to create in the
  DNSPod console (recommended: <name> -> 100.96.0.2 since 1.6.9, so the name also resolves when the car asks a public
  resolver).
  The DNSPod API token can change every record of the account: keep it to a box the owner controls.

In both cases the box's own dnsmasq answers the name locally for the Tesla (tesla_openwrt.OfflineChecks).
- The certificate comes from Let's Encrypt through acme.sh (bundled in acme/) with a DNS-01 challenge: only
  outgoing HTTPS, nothing has to reach the box, so it works over the SIM. It is installed in state/tls/own/,
  which boxnet wraps into the receiver's keystore; a new one loads on the next receiver start, never mid-drive.
  Renewed in the last third of its life (renew_margin: 30 days before the end of a 90-day certificate, 21 of a
  64-day one, 15 of a 45-day one), whenever the box is online.
- The credentials reach acme.sh by its environment only (not its command line); they are never logged or shown.
"""
import fcntl
import hashlib
import json
import os
from pathlib import Path
import re
import shutil
import signal
import subprocess
import socket
import tempfile
import threading
import time
import urllib.parse
import urllib.request

import boxnet
from state import tesla_reaches, save_json

SUFFIX = ".duckdns.org"
DOMAIN = re.compile(r"[a-z0-9][a-z0-9-]{0,62}")
TOKEN = re.compile(r"[A-Za-z0-9-]{16,64}")   # DuckDNS shows a UUID
FQDN = re.compile(r"[a-z0-9]([a-z0-9-]{0,61}[a-z0-9])?(\.[a-z0-9]([a-z0-9-]{0,61}[a-z0-9])?)+")
DNSPOD_ID = re.compile(r"\d{3,16}")              # DNSPod API ID (a number)
DNSPOD_TOKEN = re.compile(r"[A-Za-z0-9]{16,64}")  # DNSPod API Token
# Renewed this long before the end at most. Let's Encrypt's certificates last 90 days until 2027-02-10, 64 days from
# then and 45 days from 2028-02-16: a shorter-lived one is renewed in the last third of its life (renew_margin).
RENEW_DAYS = 30
RECORD_REFRESH = 1800      # seconds between DuckDNS updates once one succeeded
RECORD_RETRY = 60
CERT_CHECK = 12 * 3600
LATE = 3 / 4               # of the renewal time left without a renewal: the settings page says so (certificate_state)
URGENT = 1 / 2             # of it left and acme.sh still says "not due": asked with --force (check_certificate)
# Retries after a failed issue/renewal: 60 s, 2 min, 5 min, 15 min, then hourly; a WAN-up or NTP hotplug event
# (the supervisor's wake file) tries at once. Daily drives shorter than an hour never renewed before
# (reliability_audit #6).
CERT_RETRIES = (60, 120, 300, 900)
CERT_RETRY = 3600
ACME_TIMEOUT = 600
# acme.sh 3.1.6 sends its requests without any timeout: one dead connection held a whole run until ACME_TIMEOUT. A
# curl shim in state/acme/bin bounds every request (D2, DashPlay 2026.10.31); the pinned acme.sh itself is untouched.
ACME_CONNECT_TIMEOUT = 10
ACME_REQUEST_TIMEOUT = 90
ACME_RETRY = 2
# Not a failure: no default route or no DNS yet (boot, SIM registering). Looked at again this often instead of
# spending the 60/120/300/900 s back-off on "no internet" (D1, DashPlay 2026.10.26).
READY_RETRY = 15
DNS_SLEEP = 60             # wait for the TXT record instead of acme.sh's DoH check (blocked on some networks)
ACME_SERVER = os.environ.get("AUTOPLAY_ACME_SERVER", "letsencrypt")   # tests: letsencrypt_test
ACME_HOSTS = {"letsencrypt": "acme-v02.api.letsencrypt.org", "letsencrypt_test": "acme-staging-v02.api.letsencrypt.org"}
PROVIDER_HOSTS = {"duckdns": "www.duckdns.org", "dnspod": "dnsapi.cn"}   # what acme.sh's hook talks to


def sub_domain(text):
    """'MyCar', 'mycar.duckdns.org' -> 'mycar'; ValueError when not a DuckDNS sub-domain."""
    domain = (text or "").strip().lower().removesuffix(SUFFIX)
    if not DOMAIN.fullmatch(domain):
        raise ValueError("DuckDNS 子域名只能包含小写字母、数字和连字符。")
    return domain


def fqdn(text):
    """'Car.Example.com' -> 'car.example.com'; ValueError when not a full domain name."""
    domain = (text or "").strip().lower().rstrip(".")
    if not FQDN.fullmatch(domain):
        raise ValueError("域名格式不对：形如 car.example.com，只能包含字母、数字、连字符和点。")
    return domain


def check_token(token):
    token = (token or "").strip()
    if not TOKEN.fullmatch(token):
        raise ValueError("DuckDNS token 格式不对：在 duckdns.org 登录后页面上方的 token 一栏复制。")
    return token


def check_dnspod_id(text):
    value = (text or "").strip()
    if not DNSPOD_ID.fullmatch(value):
        raise ValueError("DNSPod ID 格式不对：在 DNSPod 控制台「API Token」里复制 ID。")
    return value


def check_dnspod_token(text):
    value = (text or "").strip()
    if not DNSPOD_TOKEN.fullmatch(value):
        raise ValueError("DNSPod Token 格式不对：在 DNSPod 控制台「API Token」里复制 Token。")
    return value


def name_of(config):
    if not config:
        return None
    return config["domain"] if config.get("provider") == "dnspod" else config["domain"] + SUFFIX


def forget_certificate(state):
    """When the name changes or the feature is turned off: the certificate is for the old name."""
    shutil.rmtree(Path(state) / "tls" / "own", ignore_errors=True)
    (Path(state) / "own-domain.json").unlink(missing_ok=True)


def update_record(config, address, timeout=15):
    """Point the name at address (private addresses allowed); False when DuckDNS refuses: it answers KO to a sub-domain
    or a token that is not the account's, and nothing else. The DNSPod A record is managed in its console and
    the box answers the name locally for the Tesla (OfflineChecks), so there is nothing to update here."""
    if config.get("provider") == "dnspod":
        return True
    query = urllib.parse.urlencode({"ip": address, "domains": config["domain"], "token": config["token"]})
    with urllib.request.urlopen("https://www.duckdns.org/update?" + query, timeout=timeout) as response:
        return response.read(16).strip() == b"OK"


def _openssl(*args):
    return subprocess.run(["openssl", *args], capture_output=True, text=True, timeout=30)


def certificate_for(state, name, days=0):
    """The installed certificate is for name and stays valid `days` more."""
    chain = Path(state) / "tls" / "own" / "fullchain.pem"
    if not chain.exists():
        return False
    host = _openssl("x509", "-noout", "-checkhost", name, "-in", str(chain))
    return "does match" in host.stdout and _openssl(
        "x509", "-noout", "-checkend", str(days * 86400), "-in", str(chain)).returncode == 0


def end_date(state):
    """'2027-01-11' for the installed certificate, or None."""
    out = _openssl("x509", "-noout", "-enddate", "-in", str(Path(state) / "tls" / "own" / "fullchain.pem"))
    if out.returncode:
        return None
    try:
        return time.strftime("%Y-%m-%d", time.strptime(out.stdout.strip().split("=", 1)[1], "%b %d %H:%M:%S %Y %Z"))
    except (IndexError, ValueError):
        return None


def installed(state):
    """The installed chain's SHA-256, or None: whether a run left another certificate than it found."""
    try:
        return hashlib.sha256((Path(state) / "tls" / "own" / "fullchain.pem").read_bytes()).hexdigest()
    except OSError:
        return None


def directory_host():
    """The ACME server's host name (acme.sh takes a short name or a full directory URL)."""
    if "://" in ACME_SERVER:
        return urllib.parse.urlsplit(ACME_SERVER).hostname or ""
    return ACME_HOSTS.get(ACME_SERVER, ACME_HOSTS["letsencrypt"])


def has_default_route(proc=Path("/proc")):
    """An IPv4 or IPv6 default route that is up and not a reject route. /proc, since OpenWrt's BusyBox `ip` has no
    JSON (DashPlay default_route_families, the /proc branches)."""
    try:   # Iface Destination Gateway Flags ... Mask ...: /0, up (0x1), not a reject route (0x200)
        for line in (proc / "net/route").read_text().splitlines()[1:]:
            fields = line.split()
            if (len(fields) >= 11 and fields[0] != "lo" and fields[1] == fields[7] == "00000000"
                    and int(fields[3], 16) & 1 and not int(fields[3], 16) & 0x200):
                return True
    except (OSError, ValueError):
        pass
    try:   # ::/0 must be UP and not REJECT; Linux also lists an unreachable ::/0 on lo
        for line in (proc / "net/ipv6_route").read_text().splitlines():
            fields = line.split()
            if (len(fields) == 10 and fields[0] == "0" * 32 and fields[1] == "00" and fields[9] != "lo"
                    and int(fields[8], 16) & 1 and not int(fields[8], 16) & 0x200):
                return True
    except (OSError, ValueError):
        pass
    return False


def network_ready(provider="duckdns", resolve=socket.getaddrinfo, proc=Path("/proc")):
    """None when the box can reach its DNS provider and the CA, else "route" or "dns" (D1). Looked at before
    acme.sh runs: at boot the first attempt landed before the SIM was up and cost the first back-off step."""
    if not has_default_route(proc):
        return "route"
    for host in (PROVIDER_HOSTS.get(provider, PROVIDER_HOSTS["duckdns"]), directory_host()):
        try:
            resolve(host, 443, type=socket.SOCK_STREAM)
        except OSError:
            return "dns"
    return None


CURL_FAILURE = re.compile(r"error code: (\d{1,3})")


def curl_failure(log):
    """The curl exit code from acme.sh's log ("6" name lookup, "28" timeout), digits only."""
    try:
        found = CURL_FAILURE.findall(Path(log).read_text(errors="replace"))
    except OSError:
        return None
    return found[-1] if found else None


# What acme.sh writes itself when its DNS hook could not set the record, and what Let's Encrypt answers to the sixth
# certificate for one name within a week (a box set up over and over).
HOOK_REFUSED = re.compile(r"Error adding TXT record to domain")
CA_LIMIT = re.compile(r"rateLimited|too many certificates|too many failed", re.I)


def failure_reason(error, log=None):
    """A short code for the status (D3): never a message, which may carry the token. The log is read only when
    this run wrote to it (the caller compares mtimes), so an old failure is not reported again."""
    code = curl_failure(log) if log else None
    if code:
        return "curl" + code
    if log:
        # The likeliest mistake of a first installation, a wrong token or a domain of another account, read
        # 「申请未成功。请检查网络和 DNS 凭证」 like everything else (review 2026-12-27).
        try:
            text = Path(log).read_text(errors="replace")
        except OSError:
            text = ""
        if CA_LIMIT.search(text):
            return "limit"
        if HOOK_REFUSED.search(text):
            return "credentials"
    if isinstance(error, (TimeoutError, subprocess.TimeoutExpired)):   # acme.sh's cap, or openssl hanging
        return "timeout"
    if isinstance(error, ValueError):
        return "certificate"
    if isinstance(error, OSError):
        return "network"
    return "acme"


def reason_text(reason):
    """The settings page's words for failure_reason() and the readiness codes."""
    if reason == "route":
        return "SIM 卡尚未联网"
    if reason == "dns":
        return "域名解析不到"
    if reason == "timeout":
        return "申请超时"
    if reason and reason.startswith("curl") and reason[4:].isdigit():
        return f"连接失败，curl 错误 {reason[4:]}"
    if reason == "network":
        return "网络中断"
    if reason == "certificate":
        return "证书内容不对"
    if reason == "credentials":
        return "DNS 服务商未接受域名或 Token"
    if reason == "limit":
        return "此域名近期申请的证书过多"
    return "申请未成功"


def advice(reason):
    """What to do about it. The box tries again by itself whatever the reason; that helps against a network that was
    not there, and never against a wrong token."""
    if reason == "credentials":
        return "请在 OpenWrt 后台核对"
    if reason == "limit":
        return "请过几天再看，盒子会自动重试"
    return "请检查网络，盒子每小时重试"


def curl_shim(home):
    """A curl in front of acme.sh's own (D2): --connect-timeout/--max-time/--retry on every request. PATH only for the
    acme.sh process; the bundled acme.sh stays byte-identical to its pinned hash. None when curl is not there."""
    real = shutil.which("curl")
    if not real:
        return None
    directory = Path(home) / "bin"
    path = directory / "curl"
    text = ("#!/bin/sh\n"
            f'exec "{real}" --connect-timeout {ACME_CONNECT_TIMEOUT} --max-time {ACME_REQUEST_TIMEOUT} '
            f'--retry {ACME_RETRY} --retry-delay 2 "$@"\n')
    try:
        directory.mkdir(mode=0o700, parents=True, exist_ok=True)
        if not path.exists() or path.read_text() != text:
            fd = os.open(path, os.O_WRONLY | os.O_CREAT | os.O_TRUNC, 0o700)
            with os.fdopen(fd, "w") as out:
                out.write(text)
            path.chmod(0o700)
    except OSError:
        return None
    return str(directory)


def write_status(state, **fields):
    """Fixed, public fields only (phase, record, address): never an error text, which may carry the token."""
    path = Path(state) / "own-domain.json"
    try:
        old = json.loads(path.read_text())
    except (OSError, ValueError):
        old = {}
    value = dict(old if isinstance(old, dict) else {}, **fields)
    try:
        save_json(path, value, sync=False)
    except OSError:
        # A full/read-only card must not silently kill the certificate maintenance thread. Its
        # network checks and retry timer can still recover; status publication is best effort.
        pass


def read_status(state):
    try:
        value = json.loads((Path(state) / "own-domain.json").read_text())
        return value if isinstance(value, dict) else {}
    except (OSError, ValueError):
        return {}


class Maintainer(threading.Thread):
    """Keeps the DuckDNS record on `address` (None: leave it) and the certificate current, until stopped."""

    def __init__(self, root, config, address, stopped, say=print, tesla=False, wake_file=None):
        super().__init__(name="own-domain", daemon=True)
        self.root, self.state = Path(root), Path(root) / "state"
        self.config, self.name, self.address = config, name_of(config), address
        self.wake_file = Path(wake_file) if wake_file else None
        self.cert_failures = 0
        if tesla and address and not tesla_reaches(address):
            # Cannot happen once the LAN is the install-time constant (D1); kept as a guard for a hand-edited LAN.
            self.address = None
            write_status(self.state, name=self.name, record="blocked", warning="特斯拉无法打开当前地址，已保留原域名记录")
            say("own name record kept: Tesla cannot reach the current address")
        self.stopped, self.say = stopped, say
        self.sent, self.sent_at = None, 0.0   # address last accepted by DuckDNS, and when
        self.ready = network_ready               # the readiness probe (D1); tests replace it

    def woken(self):
        """A hotplug event (WAN up, NTP synced) since the last look: the supervisor's wake file, consumed here."""
        if self.wake_file is None:
            return False
        try:
            self.wake_file.unlink()
            return True
        except OSError:
            return False

    def run(self):
        next_record = next_cert = time.monotonic()
        while not self.stopped.is_set():
            now = time.monotonic()
            if self.woken():
                self.say("own name: network event, retrying now")
                next_record = next_cert = now
            if self.address and now >= next_record:
                if self.address == self.sent and now < self.sent_at + RECORD_REFRESH:
                    ok = True   # nothing changed since DuckDNS took it
                else:
                    try:
                        ok = update_record(self.config, self.address)
                    except (OSError, ValueError):   # no internet yet; URLError is an OSError
                        ok = None
                    if ok:
                        self.sent, self.sent_at = self.address, now
                    self.say(f"{self.config.get('provider', 'duckdns')} {self.name} -> {self.address}: "
                             f"{'OK' if ok else 'failed' if ok is None else 'refused'}")
                write_status(self.state, name=self.name, record="ok" if ok else "failed" if ok is None else "refused",
                             address=self.address)
                next_record = now + (RECORD_RETRY if not ok else RECORD_REFRESH)
            if now >= next_cert:
                next_cert = now + self.check_certificate()
            if not self.address:
                next_record = float("inf")
            # Wake up every few seconds to see the wake file; the real work waits for its own deadline.
            self.stopped.wait(max(1.0, min(next_record, next_cert, time.monotonic() + 5) - time.monotonic()))

    def retry_delay(self):
        """Back-off of the certificate retries: CERT_RETRIES, then CERT_RETRY."""
        index = self.cert_failures - 1
        return CERT_RETRIES[index] if 0 <= index < len(CERT_RETRIES) else CERT_RETRY

    def check_certificate(self):
        """Seconds until the next look."""
        log = self.state / "acme" / "acme.log"
        before = None
        try:
            # OpenSSL can time out or fail to start too, not just acme.sh. These failures must use
            # the same retry policy instead of ending the only renewal thread for this boot.
            if not renewal_due(self.state, self.name):
                self.cert_failures = 0
                write_status(self.state, name=self.name, phase="ready")
                return CERT_CHECK
            # D1: no route or no DNS yet is not a failure (boot, SIM registering): look again in READY_RETRY s
            # instead of spending a back-off step; the settings page shows why.
            try:
                missing = self.ready(self.config.get("provider", "duckdns"))
            except Exception:   # never kill the worker on a readiness probe
                missing = "route"
            if missing:
                write_status(self.state, name=self.name, phase="waiting", reason=missing)
                return READY_RETRY
            renewing = certificate_for(self.state, self.name)
            write_status(self.state, name=self.name, phase="renewing" if renewing else "issuing")
            before = log.stat().st_mtime_ns if log.exists() else None
            was, span = installed(self.state), validity(self.state)
            issued = self.obtain()
            # acme.sh keeps a renewal time of its own (inside the CA's window, which may end a little after ours
            # begins) and answers "not due" until then. With half of the renewal time gone it is no longer asked.
            if (not issued and span and installed(self.state) == was
                    and span[1] - time.time() < renew_margin(span) * URGENT):
                self.say(f"certificate for {self.name}: acme.sh still calls it current, renewing it all the same")
                issued = self.obtain(force=True)
            until = end_date(self.state)
        except InterruptedError:
            return CERT_CHECK
        except Exception as error:   # no internet, the DNS provider or Let's Encrypt refused; texts may carry the token
            self.cert_failures += 1
            delay = self.retry_delay()
            after = log.stat().st_mtime_ns if log.exists() else None
            reason = failure_reason(error, log if before is not None and after != before else None)
            write_status(self.state, name=self.name, phase="retry", failures=self.cert_failures, reason=reason)
            self.say(f"certificate for {self.name} deferred ({reason}); next try in {delay} s")
            return delay
        self.cert_failures = 0
        write_status(self.state, name=self.name, phase="ready")
        if issued or installed(self.state) != was:
            self.say(f"certificate for {self.name} installed until {until}")
        else:
            # Nothing new: until 1.8.3 this too was reported as "installed ...; used from the next start".
            self.say(f"certificate for {self.name} is not due for renewal at the CA yet (until {until}); "
                     f"asked again in {CERT_CHECK // 3600} h")
        return CERT_CHECK

    def obtain(self, force=False):
        """True when acme.sh issued a certificate, False when it kept the one it has (which is installed all the
        same: it is newer than the installed one when an earlier run was cut off between the two steps)."""
        home = self.state / "acme"
        home.mkdir(mode=0o700, exist_ok=True)
        log = home / "acme.log"
        log.unlink(missing_ok=True)   # one run's log only (private, 0600)
        # One worker at a time, also across a supervisor restart while acme.sh is still running.
        fd = os.open(home / "autoplay.lock", os.O_RDWR | os.O_CREAT, 0o600)
        with os.fdopen(fd, "a") as lock:
            fcntl.flock(lock, fcntl.LOCK_EX | fcntl.LOCK_NB)
            if self.config.get("provider") == "dnspod":
                dns, extra_env = ["--dns", "dns_dp"], {"DP_Id": self.config["id"], "DP_Key": self.config["token"]}
            else:
                dns, extra_env = ["--dns", "dns_duckdns"], {"DuckDNS_Token": self.config["token"]}
            # 2: acme.sh still has a certificate it considers current (its renewal time has not come); --force
            # asks for a new one whatever that time is.
            code = self.acme(["--issue", *dns, "--dnssleep", str(DNS_SLEEP), "-d", self.name,
                              "--keylength", "ec-256", *(["--force"] if force else [])], log, extra_env)
            if code not in ((0,) if force else (0, 2)):
                raise RuntimeError("acme.sh could not obtain the certificate")
            with tempfile.TemporaryDirectory(dir=home) as scratch:
                chain, key = Path(scratch) / "fullchain.pem", Path(scratch) / "key.pem"
                if self.acme(["--install-cert", "-d", self.name, "--ecc", "--fullchain-file", str(chain),
                              "--key-file", str(key)], log) != 0:
                    raise RuntimeError("acme.sh could not export the certificate")
                self.install(chain, key)
        return code == 0

    def install(self, chain, key):
        """Only a certificate for this name whose key matches replaces the installed one."""
        pub = lambda *args: _openssl(*args).stdout
        if "does match" not in pub("x509", "-noout", "-checkhost", self.name, "-in", str(chain)) or (
                pub("x509", "-noout", "-pubkey", "-in", str(chain)) != pub("pkey", "-pubout", "-in", str(key))):
            raise ValueError("certificate does not match")
        own = self.state / "tls" / "own"
        own.mkdir(mode=0o700, parents=True, exist_ok=True)
        key.chmod(0o600)
        key.replace(own / "key.pem")
        chain.replace(own / "fullchain.pem")

    def acme(self, arguments, log, extra_env=None):
        """acme.sh in its own process group, cancelled when the service stops; the credentials only in its environment."""
        home = self.state / "acme"
        command = [str(self.root / "acme" / "acme.sh"), "--home", str(self.root / "acme"), "--config-home", str(home),
                   "--cert-home", str(home / "certs"), *arguments, "--server", ACME_SERVER, "--no-color"]
        env = dict(os.environ)
        if extra_env:
            env.update(extra_env)
        shim = curl_shim(home)   # D2: every request bounded; acme.sh itself unchanged
        if shim:
            env["PATH"] = shim + os.pathsep + env.get("PATH", "")
        fd = os.open(log, os.O_WRONLY | os.O_CREAT | os.O_APPEND, 0o600)
        with os.fdopen(fd, "ab") as out, subprocess.Popen(
                command, env=env, stdin=subprocess.DEVNULL, stdout=out, stderr=subprocess.STDOUT,
                start_new_session=True) as process:
            deadline = time.monotonic() + ACME_TIMEOUT
            try:
                while True:
                    if self.stopped.is_set():
                        raise InterruptedError("service stopping")
                    if time.monotonic() > deadline:
                        raise TimeoutError("acme.sh took too long")
                    try:
                        return process.wait(timeout=0.5)
                    except subprocess.TimeoutExpired:
                        pass
            finally:
                if process.poll() is None:
                    os.killpg(process.pid, signal.SIGTERM)
                    try:
                        process.wait(timeout=3)
                    except subprocess.TimeoutExpired:
                        os.killpg(process.pid, signal.SIGKILL)
                        process.wait()


def reason_of(status):
    return status.get("reason") if status.get("phase") == "retry" else None


def message(state, name):
    """The settings page's line about the name and its certificate."""
    if not name:
        return ""
    status = read_status(state)
    if status.get("name") != name:
        status = {}
    until = end_date(state) if certificate_for(state, name) else None
    if until:
        text = f"证书有效期至 {until}"
        if not serving(state):   # supervisor_openwrt.use_certificate: at once when it matters and nobody looks
            text += "，新证书在关闭 CarPlay 画面后启用" if boxnet.serves_unfit(state) else "，新证书下次开机时启用"
    else:
        phase, reason = status.get("phase"), status.get("reason")
        text = {"issuing": "正在申请证书，通常需要几分钟",
                "renewing": "正在续签证书",
                "waiting": f"等待申请证书：{reason_text(reason)}",
                "retry": f"证书暂未申请到：{reason_text(reason)}。{advice(reason)}",
                }.get(phase, "等待申请证书：盒子联网后自动开始")
    # One line under the name, iOS-style without a closing full stop (1.4.1); extra facts join it as sentences.
    parts = [text]
    if status.get("record") == "blocked":
        parts.append(status.get("warning", "已保留原域名记录").rstrip("。"))
    if status.get("record") == "failed":
        parts.append(f"{name} 的解析更新失败，盒子会继续重试")
    if status.get("record") == "refused" and reason_of(status) != "credentials":
        parts.append("DuckDNS 未接受子域名或 Token，请在 OpenWrt 后台核对")
    return "。".join(parts)


_SPAN = {}   # {chain path: (the file as it was read, (its start or None, its end))}: validity()


def validity(state):
    """The installed certificate's start and end as Unix times, (start or None, end), or None. The status asks every
    10 s: openssl is run again only when the file is another one (a renewal replaces it), not six times a minute for
    dates that change every two months (review 2026-11-22)."""
    chain = Path(state) / "tls" / "own" / "fullchain.pem"
    try:
        stat = chain.stat()
    except OSError:
        return None
    seen = (stat.st_ino, stat.st_size, stat.st_mtime_ns)
    kept = _SPAN.get(str(chain))
    if kept and kept[0] == seen:
        return kept[1]
    out = _openssl("x509", "-noout", "-startdate", "-enddate", "-in", str(chain))
    if out.returncode:
        return None
    import calendar
    dates = {}
    for line in out.stdout.splitlines():
        key, _, value = line.partition("=")
        try:
            dates[key.strip()] = calendar.timegm(time.strptime(value.strip(), "%b %d %H:%M:%S %Y %Z"))
        except ValueError:
            pass
    if "notAfter" not in dates:
        return None
    span = (dates.get("notBefore"), dates["notAfter"])
    _SPAN[str(chain)] = (seen, span)
    return span


def not_after(state):
    """The installed certificate's end as a Unix time, or None."""
    span = validity(state)
    return span[1] if span else None


def renew_margin(span):
    """Seconds before its end from which a certificate is renewed: the last third of its life, where Let's Encrypt
    asks for the renewal (its renewal window lies around that point, and the bundled acme.sh keeps to that window),
    and RENEW_DAYS at most. 30 days of 90, 21 of 64, 15 of 45. Until 1.8.3 it was 30 days whatever the certificate:
    of a 64-day one that is nine days before acme.sh renews anything (review 2026-12-25)."""
    start, end = span
    most = RENEW_DAYS * 86400
    return min(most, (end - start) / 3) if start is not None and end > start else most


def renewal_due(state, name, now=None):
    """There is no certificate for name, it has run out, or it is in the last third of its life. By the box clock,
    which clock_floor keeps from running backwards."""
    if not certificate_for(state, name):
        return True
    span = validity(state)
    return not span or span[1] - (now if now is not None else time.time()) < renew_margin(span)


def certificate_state(state, name, now=None):
    """The `certificate` domain of the status (docs/STATUS-MODEL.md): self_signed (no own name), ok,
    expiring_soon, expired, renewing, issuing, failed; with not_after (ISO date) when known.
    Judged by the box clock, which clock_floor keeps from running backwards.
    expiring_soon is a renewal that is late: a quarter of the time in which it should have happened is gone and the
    old certificate is still the one installed (under 22.5 days of a 90-day certificate, 16 of 64, 11 of 45). Until
    1.8.3 it was "under 30 days", which is also every day on which a shorter-lived certificate waits for its turn."""
    if not name:
        return {"state": "self_signed", "reason": None, "not_after": None}
    status = read_status(state)
    if status.get("name") != name:
        status = {}
    phase = status.get("phase")
    span = validity(state)
    end = span[1] if span else None
    end_text = time.strftime("%Y-%m-%d", time.gmtime(end)) if end else None
    current = now if now is not None else time.time()
    if end is None:
        if phase == "retry":
            return {"state": "failed", "reason": status.get("reason") or "not-obtained", "not_after": None}
        if phase == "waiting":   # D1: no route / no DNS yet, not a failure
            return {"state": "issuing", "reason": status.get("reason") or "waiting-for-internet", "not_after": None}
        return {"state": "issuing", "reason": None if phase == "issuing" else "waiting-for-internet", "not_after": None}
    if end <= current:
        return {"state": "expired", "reason": status.get("reason") if phase == "retry" else None, "not_after": end_text}
    if phase == "renewing":
        return {"state": "renewing", "reason": None, "not_after": end_text}
    if end - current < renew_margin(span) * LATE:
        return {"state": "expiring_soon", "reason": status.get("reason") if phase == "retry" else None, "not_after": end_text}
    return {"state": "ok", "reason": None, "not_after": end_text}


def serving(state):
    """The web server's keystore holds the installed certificate of one's own (boxnet's marker: its hash)."""
    try:
        marker = json.loads((Path(state) / "tls" / "leaf.san.json").read_text())
        chain = (Path(state) / "tls" / "own" / "fullchain.pem").read_bytes()
        return marker.get("own") == hashlib.sha256(chain).hexdigest()[:16]
    except (OSError, ValueError, TypeError, AttributeError):
        return False
