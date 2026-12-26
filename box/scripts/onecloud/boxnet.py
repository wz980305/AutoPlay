"""TLS keystore for the receiver (openssl CLI).

The box has no CA of its own any more (tesla_only_box_delta.md D7): a Tesla cannot install one, and the receiver
(PlayPort TlsCertificate.kt) makes itself a self-signed certificate with the bind address in its SAN whenever no
keystore exists, which is all the unverified IP route needs. What stays is the certificate of one's own: the
Let's Encrypt chain own_domain.py obtains for the own name (DuckDNS or DNSPod), wrapped into the PKCS12 keystore the receiver
loads (alias and password "playport", fixed in its source). When that certificate is gone or has run out, that
keystore is deleted so that the receiver self-signs again instead of serving an expired chain. The receiver's own
self-signed keystore is left alone.
"""
import hashlib
import json
from pathlib import Path
import subprocess
import tempfile

KEYSTORE_ALIAS = "playport"
KEYSTORE_PASSWORD = "playport"   # constant in PlayPort's TlsCertificate.kt; protects nothing


def _openssl(*args, cwd=None):
    subprocess.run(["openssl", *args], check=True, cwd=cwd, capture_output=True, timeout=120)


def _leaf_current(leaf: Path, days) -> bool:
    """The certificate stays valid for `days` more (a box without a clock may run behind; it renews late)."""
    if not leaf.exists():
        return False
    out = subprocess.run(["openssl", "x509", "-checkend", str(days * 86400), "-noout", "-in", str(leaf)],
                         capture_output=True, timeout=30)
    return out.returncode == 0


def keystore_path(state: Path):
    return Path(state) / "receiver" / "tls-keystore.p12"


def _keystore(state: Path, key: Path, chain: Path):
    """The PKCS12 keystore the PlayPort server loads, written atomically."""
    keystore = keystore_path(state)
    tls = state / "tls"
    tls.mkdir(mode=0o700, parents=True, exist_ok=True)
    with tempfile.TemporaryDirectory(dir=tls) as work:
        # One PBKDF2/MAC iteration: the password is public (see tls.security); 10000 cost ~2.7 s/start.
        _openssl("pkcs12", "-export", "-inkey", str(key), "-in", str(chain),
                 "-name", KEYSTORE_ALIAS, "-passout", f"pass:{KEYSTORE_PASSWORD}",
                 "-keypbe", "AES-256-CBC", "-certpbe", "AES-256-CBC", "-macalg", "sha256",
                 "-iter", "1", "-nomaciter", "-out", "tls-keystore.p12", cwd=Path(work))
        keystore.parent.mkdir(parents=True, exist_ok=True)
        target = keystore.with_suffix(".p12.new")
        (Path(work) / "tls-keystore.p12").replace(target)
        target.chmod(0o600)
        target.replace(keystore)


def own_certificate(state: Path):
    """state/tls/own/{fullchain,key}.pem (Let's Encrypt for the DuckDNS name, renewed by acme.sh), served while
    it is valid for one more day; else None."""
    own = Path(state) / "tls" / "own"
    chain, key = own / "fullchain.pem", own / "key.pem"
    return (chain, key) if key.exists() and _leaf_current(chain, days=1) else None


def serves_unfit(state: Path):
    """A certificate of one's own is there, and what the receiver serves instead makes the browser warn: one it made
    itself, or an older one that has run out or does so within a week. Until 1.8.4 a new certificate waited for the next
    start whatever was served: an owner who set up the name at a desk, or left the box plugged in at home, came to a car
    that still said the page was not safe (review 2026-12-27)."""
    state = Path(state).resolve()
    marker, own = state / "tls" / "leaf.san.json", own_certificate(state)
    if not own:
        return False
    try:
        served = json.loads(marker.read_text()).get("own")
    except (OSError, ValueError, AttributeError):
        return True   # its own
    if served == hashlib.sha256(own[0].read_bytes()).hexdigest()[:16]:
        return False
    out = subprocess.run(["openssl", "pkcs12", "-in", str(keystore_path(state)), "-passin", f"pass:{KEYSTORE_PASSWORD}",
                          "-clcerts", "-nokeys"], capture_output=True, timeout=30)
    still = subprocess.run(["openssl", "x509", "-checkend", str(7 * 86400), "-noout"], input=out.stdout,
                           capture_output=True, timeout=30)
    return out.returncode != 0 or still.returncode != 0


def ensure_keystore(state: Path):
    """Keep the receiver's keystore in step with the certificate of one's own. Returns True when the keystore
    was written or removed, i.e. the receiver has to restart to pick the change up (it reads it once).

    The marker says that the keystore is made from that certificate. Without one the keystore is the receiver's own,
    self-signed. Until 1.8.2 that one was removed too: the receiver, started before the Wi-Fi is up, had just made it
    when this was asked the second time, so on every box without a name of its own each start stopped the receiver
    again and started another, with another certificate for the browser to be told about (found by running the whole
    box in a lab, review 2026-12-22)."""
    state = Path(state).resolve()   # openssl runs in a scratch directory
    marker = state / "tls" / "leaf.san.json"
    keystore = keystore_path(state)
    own = own_certificate(state)
    if own:
        wanted = json.dumps({"own": hashlib.sha256(own[0].read_bytes()).hexdigest()[:16]})
        if keystore.exists() and marker.exists() and marker.read_text() == wanted:
            return False
        _keystore(state, own[1], own[0])
        marker.write_text(wanted)
        return True
    # No certificate of one's own (none yet, removed, or run out): the receiver self-signs for the bind address.
    if not marker.exists():
        return False
    keystore.unlink(missing_ok=True)
    marker.unlink(missing_ok=True)
    return True
