"""Drive diagnostics that survive a power cut: one JSON line every 10 s in state/diag/, and the
full logs of each boot in state/logs/ (LogMirror).

In the car the box is simply switched off, and OpenWrt keeps /var/run in RAM, so the logs of a drive
were lost (2026-10-11: the boots of a laggy test drive kept 3 s each). This log is written to the SD
card and fsynced. Each line holds the box side (load, temperature, memory, stations) and the noteworthy
receiver log lines since the previous line, including the viewer's own playback numbers ("viewer stats").
Two files of at most MAX_BYTES each are kept.

1.8.6: the samples hold about three hours of driving, and the record of 2026-12-28 began 14 minutes into its boot: how
that start had gone was no longer in it. So what tells of a start and of each connection (the events, and the lines
that do not come round by the clock) is also kept in two small files of their own (EVENTS_BYTES each), which a drive
does not fill, and a box with nobody connected writes one sample in QUIET_EVERY seconds, not one in ten.
"""
import json
import os
from pathlib import Path
import re
import shutil
import subprocess
import threading
import time

import update

MAX_BYTES = 1_000_000
INTERVAL = 10
MAX_LINES = 40
# While neither the iPhone nor the car has a connection to the box and the receiver has nothing to say, one sample in
# this many seconds (1.8.6). A box left powered at home wrote 270 equal samples an hour over those of the drives.
QUIET_EVERY = 300
# The events file: two files of this size. The five hours of 2026-12-28 would have put 10 KB into it.
EVENTS_BYTES = 300_000
# An event that comes round by the clock is not a part of the story (the car's connectivity checks, once a minute each).
PERIODIC_EVENTS = {"tesla_check"}
# So that a flood cannot push the starts out of the events file: this many lines at once, then one more in this many
# seconds. A start and its connection are about 40 lines.
EVENT_BURST = 120
EVENT_EVERY = 30
# Written into the events file each time the samples begin a new file. The samples are two files, so they begin where
# the events file has the last mark but one: what stands before it there is older than every sample (DiagLog.download).
ROTATED = '{"event":"rotated"}'
KEEP = re.compile(r"viewer stats|Receive: (video|audio)|session (active|ended)|display changed|wireless bootstrap"
                  r"|accepted by the iPhone|CarPlay is live|rejecting|WARN|ERROR|^boot "
                  # 1.4.3: why a session ended or came back by the box's own doing (the drive of 2026-11-10 showed a
                  # 5-minute idle release and the one re-invitation only as their effects)
                  r"|no viewer for|a viewer opened the page|wireless session dropped|idle release|incomplete after"
                  # 1.5.0: switching car location on reconnects CarPlay on purpose. Without this line the two
                  # reconnections of 2026-11-10 read as drops; its summary each minute says which datum is applied.
                  r"|car location"
                  # 1.6.7: the only two lines the receiver has about sound (the iPhone taking or giving back the main
                  # audio, and asking for the music to be lowered under a prompt). The drive record of 2026-11-15 had
                  # nothing to say on the owner's "no sound after the Tesla's own Apple Music" (docs/AUDIO.md §六).
                  r"|resource ownership|audio (un)?duckAudio"
                  # 1.6.10: the iPhone's call, Siri and navigation states, logged with the ownership (2026-11-22:
                  # sound gone after a call, and the record could not say when the call had ended).
                  r"|CarPlay app states"
                  # Review 2026-12-04: the receiver ends a session whose iPhone has left the Wi-Fi (StationWatch).
                  r"|left the access point"
                  # Review 2026-12-27: somebody waits at a page and the iPhones are called in turn (whom, and what came of
                  # it, the invitations' own lines say), and CarPlay ended on the box's page.
                  r"|for CarPlay: inviting|ended on the box's page"
                  # 1.8.6: the box calls an iPhone that has come back to its Wi-Fi, before any page is open.
                  r"|back on the box's Wi-Fi")
# The kept lines that come round by the clock: the page's report (its events, " ev=", are no report), the receiver's
# five-second counts, and what the iPhone repeats while it plays. All others tell of something that happened once.
PERIODIC = re.compile(r"viewer stats (?!.* ev=)|Receive: (video|audio)|resource ownership|audio (un)?duckAudio"
                      r"|CarPlay app states|car location: last")
# The supervisor's own lines (review 2026-12-22): when each part of a start was ready and when one was started again.
# None of them was in the record, so what a slow start waited for had to be worked out from the receiver's. The others
# name the Wi-Fi and stay on the box (state/logs).
KEEP_SUPERVISOR = re.compile(r"^boot |^receiver (relaunch|exited|answers no)|^bluetooth helper|^hci0 |^Bluetooth adapter"
                             r"|^update journal|^fatal")
LINE_CHARS = 300
# The page's own report is the longest line and its end is what explains a frozen picture (stalls, lag, revived,
# location); cut at 300 it ended in the middle of "height" (1.4.3).
VIEWER_CHARS = 1500


class Budget:
    """Lines that may still be written: `burst` at once, one more every `every` seconds."""

    def __init__(self, burst=EVENT_BURST, every=EVENT_EVERY, clock=time.monotonic):
        self.burst, self.every, self.clock = burst, every, clock
        self.left, self.at, self.refused = burst, clock(), 0
        self.lock = threading.Lock()

    def take(self, count=1):
        """How many of `count` lines may be written now; the others are counted (see told)."""
        with self.lock:
            gained = int((self.clock() - self.at) / self.every)
            if gained > 0:
                self.left, self.at = min(self.burst, self.left + gained), self.at + gained * self.every
            allowed = min(count, self.left)
            self.left -= allowed
            self.refused += count - allowed
            return allowed

    def told(self):
        """The lines refused since the last call, which the next record written says ("left_out")."""
        with self.lock:
            refused, self.refused = self.refused, 0
            return refused


class DiagLog:
    def __init__(self, directory: Path, max_bytes=MAX_BYTES, events_bytes=EVENTS_BYTES, budget=None):
        self.directory, self.max_bytes, self.events_bytes = directory, max_bytes, events_bytes
        self.current, self.previous = directory / "diag.jsonl", directory / "diag.1.jsonl"
        self.events, self.events_previous = directory / "events.jsonl", directory / "events.1.jsonl"
        self.budget = budget or Budget()

    @staticmethod
    def _write(current, previous, limit, line):
        """One line at the end of `current`, which becomes `previous` first when it is full. True when it did."""
        rotated = current.exists() and current.stat().st_size >= limit
        if rotated:
            current.replace(previous)
        fd = os.open(current, os.O_WRONLY | os.O_CREAT | os.O_APPEND, 0o600)
        try:
            os.write(fd, line.encode())
            os.fsync(fd)
        finally:
            os.close(fd)
        return rotated

    def _event(self, line):
        self._write(self.events, self.events_previous, self.events_bytes, line)

    def append(self, record):
        """One line of the record. An event that is a part of the story (all but PERIODIC_EVENTS) goes into the events
        file as well, the same line: a start always, the others while the budget lasts."""
        self.directory.mkdir(mode=0o700, parents=True, exist_ok=True)
        line = json.dumps(record, ensure_ascii=False, separators=(",", ":")) + "\n"
        if self._write(self.current, self.previous, self.max_bytes, line):
            self._event(ROTATED + "\n")   # before anything that is written into the samples' new file
        kind = record.get("event")
        if kind and kind not in PERIODIC_EVENTS and (kind == "start" or self.budget.take()):
            self._event(line)

    def story(self, uptime, log=(), supervisor=()):
        """The lines of a sample that tell of something that happened once (not PERIODIC), into the events file as one
        "lines" record with the sample's uptime. More lines than the budget has are left out and counted."""
        log = [line for line in log if not PERIODIC.search(line)]
        allowed = self.budget.take(len(log) + len(supervisor))
        if not allowed:
            return
        record = {"event": "lines", "uptime": uptime}
        if supervisor[:allowed]:
            record["supervisor"] = list(supervisor[:allowed])
        if log[:max(0, allowed - len(supervisor))]:
            record["log"] = log[:max(0, allowed - len(supervisor))]
        left_out = self.budget.told()
        if left_out:
            record["left_out"] = left_out
        self.directory.mkdir(mode=0o700, parents=True, exist_ok=True)
        self._event(json.dumps(record, ensure_ascii=False, separators=(",", ":")) + "\n")

    def text(self, header=None):
        """Both files, oldest first. header: a first line for a download - the release and the clock, which the
        "start" line no longer says once it has rotated out (2026-11-10: a download began 27 minutes into a boot)."""
        parts = [path.read_text(errors="replace") for path in (self.previous, self.current) if path.exists()]
        first = json.dumps(header, ensure_ascii=False, separators=(",", ":")) + "\n" if header else ""
        return first + "".join(parts)

    def download(self, header):
        """What a download holds (1.8.6), oldest first: the header, then what the events file has of the time before
        the samples begin (events, and "lines" records with the lines that told of each start and connection), then
        the samples, which have the events of their own time at their places. The header says how many lines the
        first part has ("earlier"); it has none while the samples still hold all there is.

        Where the samples begin: at the last mark but one (ROTATED) in the events file. What the events file has
        after it is of the samples' own time and is left out, so that nothing is there twice."""
        earlier = []
        for path in (self.events_previous, self.events):
            if path.exists():
                earlier += path.read_text(errors="replace").splitlines()
        marks = [index for index, line in enumerate(earlier) if line == ROTATED]
        earlier = [line for line in earlier[:marks[-2]] if line != ROTATED] if len(marks) >= 2 else []
        first = json.dumps({**header, "earlier": len(earlier)}, ensure_ascii=False, separators=(",", ":")) + "\n"
        return first + "".join(line + "\n" for line in earlier) + self.text()


class LogTail:
    """New lines of a log that may be truncated or recreated (each receiver start rewrites it)."""

    def __init__(self, path: Path):
        self.path, self.offset, self.inode = path, 0, None

    def read(self):
        try:
            stat = self.path.stat()
        except OSError:
            return []
        if stat.st_ino != self.inode or stat.st_size < self.offset:
            self.inode, self.offset = stat.st_ino, 0
        with self.path.open("rb") as log:
            log.seek(self.offset)
            data = log.read(2_000_000)
        end = data.rfind(b"\n") + 1   # keep a partial last line for the next read
        self.offset += end
        return data[:end].decode(errors="replace").splitlines()


LOG_BOOTS = 8                 # boots whose logs are kept
LOG_FILE_MAX = 5_000_000      # per mirrored file and boot: a 5 MB persisted tail (reliability_audit #11)
MIRROR_INTERVAL = 60          # the RAM logs (/var/run, tmpfs) are the ring; the SD card sees them once a minute
# A RAM log the mirror has copied this far begins again (review 2026-12-04). Until then each one grew for as long as
# its child ran: a receiver up for a long drive filled RAM with a log whose copy on the card had stopped at
# LOG_FILE_MAX anyway. What readers of the RAM logs look for is in their last lines (log_tail, helper_reason).
RUN_LOG_MAX = 2_000_000
ERROR_LINE = re.compile(r"\b(ERROR|fatal|Traceback|exited with|hs_err|OutOfMemory)\b")


class LogMirror:
    """Logs that survive a power cut: every /var/run/autoplay/*.log (the supervisor, the receiver, the Bluetooth
    helper; tmpfs is the RAM ring) appended to root/<boot>/ and fsynced once a minute, when a child is started again
    (renew: what the one before it wrote last), and at shutdown; at most LOG_FILE_MAX per file and boot. A RAM log
    copied up to RUN_LOG_MAX is emptied, so that it begins again (its writers append: platform.start). Offsets are
    kept beside them, so a supervisor restart within the same boot neither repeats nor skips lines (2026-10-12: every
    drive's logs were lost on power-off; 2026-10-20: a 5 s fsync of 40 MB files wore the SD card).
    """

    def __init__(self, root: Path, run: Path, boot_id: str):
        self.root, self.run = root, run
        self.directory = root / boot_id[:8]
        self.state_file = self.directory / ".offsets.json"
        self.wake = threading.Event()   # flush_now() sets it
        # One cycle at a time: the mirror's own thread, and renew() on the supervisor's.
        self.lock = threading.Lock()
        self.offsets, self.handles = {}, {}

    def prune(self):
        boots = sorted((d for d in self.root.iterdir() if d.is_dir() and d != self.directory),
                       key=lambda d: d.stat().st_mtime)
        for old in boots[:max(0, len(boots) - (LOG_BOOTS - 1))]:
            shutil.rmtree(old, ignore_errors=True)

    def load(self):
        try:
            return json.loads(self.state_file.read_text())
        except (OSError, ValueError):
            return {}

    def append(self, name, data, handles):
        target = self.directory / name
        try:
            size = target.stat().st_size
        except OSError:
            size = 0
        if size >= LOG_FILE_MAX:
            return
        if size + len(data) > LOG_FILE_MAX:
            data = data[:LOG_FILE_MAX - size] + b"\n[log mirror: size limit reached]\n"
        fd = handles.get(name)
        if fd is None:
            fd = handles[name] = os.open(target, os.O_WRONLY | os.O_CREAT | os.O_APPEND, 0o600)
        os.write(fd, data)

    def flush_now(self):
        """Ask the mirror thread for a cycle now (an error was logged)."""
        self.wake.set()

    def cycle(self, offsets, handles):
        urgent = False
        for path in sorted(self.run.glob("*.log")):
            key = path.name
            try:
                stat = path.stat()
            except OSError:
                continue
            inode, offset = offsets.get(key, (None, 0))
            if inode != stat.st_ino or stat.st_size < offset:
                if inode is not None:
                    self.append(key, f"[log mirror: {key} restarted]\n".encode(), handles)
                offset = 0
            if stat.st_size > offset:
                with path.open("rb") as log:
                    log.seek(offset)
                    data = log.read(4_000_000)
                end = data.rfind(b"\n") + 1
                if end:
                    self.append(key, data[:end], handles)
                    offset += end
                    if ERROR_LINE.search(data[:end].decode(errors="replace")):
                        urgent = True
            if offset >= RUN_LOG_MAX:
                # Copied: the log begins again, with whatever came in since the read above copied first.
                with path.open("rb") as log:
                    log.seek(offset)
                    rest = log.read(4_000_000)
                    os.truncate(path, 0)
                if rest:
                    self.append(key, rest if rest.endswith(b"\n") else rest + b"\n", handles)
                offset = 0
            offsets[key] = (stat.st_ino, offset)
        for fd in handles.values():
            os.fsync(fd)
        self.save(offsets)
        return urgent

    def save(self, offsets):
        """The offsets, replaced whole: a power cut while they were written in place left a cut-off file, read as
        none at all, and the next start copied every log of this boot a second time."""
        temporary = self.state_file.with_name(self.state_file.name + ".tmp")
        temporary.write_text(json.dumps(offsets))
        temporary.replace(self.state_file)

    def renew(self, name):
        """RUN/<name>.log is about to begin again for a child that is started anew (platform.start). What the child
        before it wrote since the last cycle goes to the card first, and the new log is read from its beginning.

        Until 1.6.9 that part was lost with every restart: the log was emptied up to a minute after its last copy,
        so the kept logs of a receiver that had crashed ended before the reason. A new log that outgrew the old
        one within the minute was not even seen as new, and its beginning was skipped (review 2026-11-22). The log
        is emptied here, under the lock, so that no cycle can find the old text with the new offset. A child's
        first start after a boot finds no log and costs nothing, not even the wait for a cycle under way."""
        key = name + ".log"
        path = self.run / key
        try:
            if not (path.is_file() and path.stat().st_size) and not self.offsets.get(key, (None, 0))[1]:
                return
        except OSError:
            pass
        with self.lock:
            try:
                if not self.directory.is_dir():
                    return   # not started: nothing has been copied, nothing to keep in step
                again = self.offsets.get(key, (None, 0))[1] > 0   # a log of this name has been copied before
                if path.is_file() and path.stat().st_size:
                    self.cycle(self.offsets, self.handles)
                    with path.open("rb") as log:
                        log.seek(self.offsets.get(key, (None, 0))[1])
                        rest = log.read(4_000_000)
                    if rest:   # a last line cut off before its end
                        self.append(key, rest + b"\n", self.handles)
                    os.truncate(path, 0)
                    again = True
                if again:
                    self.append(key, f"[log mirror: {key} restarted]\n".encode(), self.handles)
                    if path.is_file():
                        self.offsets[key] = (path.stat().st_ino, 0)
                    else:
                        self.offsets.pop(key, None)
                    if key in self.handles:
                        os.fsync(self.handles[key])
                    self.save(self.offsets)
            except Exception as error:   # logging must never keep a child from starting
                print(f"log mirror: {key} not copied before its restart: {type(error).__name__}", flush=True)

    def start(self, stopped, interval=MIRROR_INTERVAL):
        self.directory.mkdir(mode=0o700, parents=True, exist_ok=True)
        os.utime(self.directory)
        self.prune()
        with self.lock:
            self.offsets.update({key: tuple(value) for key, value in self.load().items()})
        offsets, handles = self.offsets, self.handles

        def cycle():
            with self.lock:
                self.cycle(offsets, handles)

        def loop():
            while True:
                try:
                    cycle()
                except Exception as error:   # logging must never take the service down
                    print(f"log mirror skipped: {type(error).__name__}", flush=True)
                # Wait a minute, or until an error asks for a flush; a quick second cycle then copies the rest.
                woke = self.wake.wait(interval) if not stopped.is_set() else False
                self.wake.clear()
                if stopped.is_set():
                    break
                if woke:
                    stopped.wait(2)
            try:
                cycle()   # what the shutdown itself logged
            except Exception:
                pass

        self.thread = threading.Thread(target=loop, name="log-mirror", daemon=True)
        self.thread.start()


def net_counters():
    """TCP retransmissions and UDP receive drops, cumulative since boot (/proc/net/snmp)."""
    try:
        lines = Path("/proc/net/snmp").read_text().splitlines()
    except OSError:
        return {}
    values = {}
    for header, row in zip(lines[::2], lines[1::2]):
        names, numbers = header.split()[1:], row.split()[1:]
        values[header.split(":")[0]] = dict(zip(names, numbers))
    tcp, udp = values.get("Tcp", {}), values.get("Udp", {})
    return {key: int(value) for key, value in (("tcp_out", tcp.get("OutSegs")), ("tcp_retrans", tcp.get("RetransSegs")),
            ("udp_in", udp.get("InDatagrams")), ("udp_rcvbuf_err", udp.get("RcvbufErrors"))) if value is not None}


def ping_stats(address, count=5):
    """A short burst: {min, avg, max, loss %}. The gateway (the SIM's WAN) versus the phone shows whether
    the phone's power save adds the delay, or the radio link itself."""
    # 1.4.3: a ping that will not take "-i 0.1" (the drive of 2026-11-10 logged "phone": null 941 times) is asked
    # again the plain way, three pings a second apart, and remembered; a burst that still says nothing says why.
    global _ping_interval
    attempts = ([["-c", str(count), "-i", "0.1"]] if _ping_interval else []) + [["-c", "3"]]
    for options in attempts:
        try:
            done = subprocess.run(["ping", *options, "-W", "1", "-q", address],
                                  capture_output=True, text=True, timeout=count + 3)
        except subprocess.TimeoutExpired:
            return {"error": "timeout"}
        except OSError as error:
            return {"error": type(error).__name__}
        out = done.stdout or ""
        loss = re.search(r"([\d.]+)% packet loss", out)
        times = re.search(r"= ([\d.]+)/([\d.]+)/([\d.]+)", out)
        result = {"loss": float(loss.group(1))} if loss else {}
        if times:
            result.update(min=float(times.group(1)), avg=float(times.group(2)), max=float(times.group(3)))
        if result:
            return result
        if "-i" in options:
            _ping_interval = False
    words = (getattr(done, "stderr", "") or out or "").strip().splitlines()
    return {"error": str(words[0])[:80] if words else "no output"}


_ping_interval = True


def tcp_stats(address, table=None):
    """The receiver's TCP connections from the phone (AirPlay control, video, iAP2 tunnel), from
    `ss -tin`: smoothed RTT, retransmissions and bytes received per connection. Where there is no ss (the F50's
    OpenWrt: "no ss" in all 1,356 samples of 2026-12-05), the kernel's own table instead (kernel_tcp_stats)."""
    try:
        out = subprocess.run(["ss", "-tinH", "dst", address], capture_output=True, text=True, timeout=3).stdout
    except FileNotFoundError:
        return kernel_tcp_stats(address, table)
    except (OSError, subprocess.TimeoutExpired):
        return None
    connections = []
    for header, info in zip(out.splitlines()[::2], out.splitlines()[1::2]):
        fields = header.split()
        entry = {"local": fields[3].rsplit(":", 1)[-1] if len(fields) > 3 else "?"}
        for key, pattern in (("rtt", r"\brtt:([\d.]+)"), ("rcv_rtt", r"rcv_rtt:([\d.]+)"),
                             ("retrans", r"retrans:\d+/(\d+)"), ("rx_bytes", r"bytes_received:(\d+)"),
                             ("lost", r"\blost:(\d+)")):
            match = re.search(pattern, info)
            if match:
                entry[key] = float(match.group(1))
        connections.append(entry)
    return connections


def kernel_tcp_stats(address, table=None):
    """The box's established TCP connections with the phone from the kernel's tables, the worst of them in one small
    record (1.7.2): {"n": connections, "rx": bytes the receiver has not read yet, "tx": bytes the phone has not
    acknowledged yet, "rto": retransmission timeout in ms (200 on a clean link, more as round trips grow or vary),
    "retr": retransmissions without an answer}. None when no table can be read.

    1.8.2: /proc/net/tcp6 as well. The receiver is Java, and Java opens its sockets as IPv6 ones that take IPv4 too: the
    kernel lists their connections in tcp6, each IPv4 address as ::ffff:a.b.c.d. Read from tcp alone, the phone's and
    the car's connections were 0 in every sample of the drives of 2026-12-20 (1,550 of them, 1.8.0 and 1.8.1) while
    both were connected throughout, so the car was never pinged (its ping waits for a connection)."""
    import socket
    import struct
    if table is None:
        tables = []
        for name in ("tcp", "tcp6"):
            try:
                tables.append(Path("/proc/net", name).read_text())
            except OSError:
                continue
        if not tables:
            return None
        table = "\n".join(tables)
    try:
        # The kernel prints each address as the 32-bit numbers it holds, in this machine's byte order: one for IPv4,
        # four for IPv6, of which an IPv4 address in an IPv6 socket is 0, 0, the ffff word and the IPv4 one.
        word = "%08X" % struct.unpack("=I", socket.inet_aton(address))[0]
    except OSError:
        return None
    wanted = {word, "0" * 16 + "%08X" % struct.unpack("=I", b"\x00\x00\xff\xff")[0] + word}
    found = []
    for line in table.splitlines()[1:]:
        fields = line.split()
        # sl local remote st tx_queue:rx_queue tr:when retrnsmt uid timeout inode ref sk rto ato qack cwnd ssthresh
        # (a second table's own heading has "st" there, not "01", and is passed over like any other line)
        if len(fields) < 10 or fields[3] != "01" or fields[2].split(":")[0] not in wanted:   # 01: established
            continue
        tx, _, rx = fields[4].partition(":")
        entry = {"rx": int(rx, 16), "tx": int(tx, 16), "retr": int(fields[6], 16)}
        if len(fields) > 12 and fields[12].isdigit():
            entry["rto"] = int(fields[12]) * 10   # clock ticks (USER_HZ 100)
        found.append(entry)
    worst = {"n": len(found)}
    for key in ("rx", "tx", "rto", "retr"):
        values = [entry[key] for entry in found if key in entry]
        if values:
            worst[key] = max(values)
    return worst


def local_networks():
    import ipaddress
    try:
        out = subprocess.run(["ip", "-4", "-o", "addr", "show"], capture_output=True, text=True, timeout=3).stdout
    except (OSError, subprocess.TimeoutExpired):
        return []
    return [ipaddress.ip_interface(line.split()[3]).network for line in out.splitlines()
            if len(line.split()) > 3 and " lo " not in line]


def ping_targets(state: Path, networks=None):
    """The default gateway (the SIM's WAN, when up) and the phone's address on a network the box is on now:
    the phones remember several, and the first test drive (2026-10-12) pinged an address on another network."""
    import ipaddress
    networks = local_networks() if networks is None else networks
    targets = {}
    try:
        route = subprocess.run(["ip", "-4", "route", "show", "default"], capture_output=True, text=True, timeout=3).stdout
        match = re.search(r"via (\S+)", route)
        if match:
            targets["gateway"] = match.group(1)
    except (OSError, subprocess.TimeoutExpired):
        pass
    try:
        presence = json.loads((state / "receiver/phone-presence.json").read_text())
        for phone in presence.get("phones", {}).values():
            for network in phone.get("networks", {}).values():
                address = network.get("ip")
                if address and any(ipaddress.ip_address(address) in net for net in networks):
                    targets.setdefault("phone", address)
    except (OSError, ValueError, AttributeError):
        pass
    return targets


def car_address(peers):
    """The car's address on the box's Wi-Fi (2026-12-15): the station whose DHCP name is a Tesla's ("Tesla_Model_3"
    on the drives of November and December 2026), or None."""
    for peer in peers or []:
        if str(peer.get("name") or "").lower().startswith("tesla") and peer.get("ip"):
            return peer["ip"]
    return None


def connections(tcp):
    """How many connections a tcp_stats() result holds: the kernel table's {"n": ...} or ss's list; 0 for none."""
    if isinstance(tcp, dict):
        return tcp.get("n", 0)
    return len(tcp) if isinstance(tcp, list) else 0


WIFI_COUNTERS = (("tx", "tx_packets"), ("tx_err", "tx_errors"), ("tx_drop", "tx_dropped"),
                 ("rx", "rx_packets"), ("rx_err", "rx_errors"), ("rx_drop", "rx_dropped"))


def wifi_counters(interface, root=Path("/sys/class/net")):
    """The hotspot's own counters, cumulative since it came up (2026-12-15): frames sent and received, and those that
    failed or were dropped. The F50's driver reports nothing per station, not even the signal (platform_openwrt
    .neighbours), so this is what the box can say about its Wi-Fi: the rise between two samples. {} when unreadable."""
    counters = {}
    for key, name in WIFI_COUNTERS:
        try:
            counters[key] = int((root / interface / "statistics" / name).read_text())
        except (OSError, ValueError):
            continue
    return counters


STATION_EVERY = 2     # s between looks at the access point's station list
LEAVE_LINES = 12      # the system log's lines about a phone that left, at most
LEAVE_LINE_CHARS = 200
MAC = re.compile(r"\b(?:[0-9a-fA-F]{2}[:-]){4}([0-9a-fA-F]{2}[:-][0-9a-fA-F]{2})\b")


def short_macs(text):
    """Every MAC address in text cut to its last two bytes, as the samples name stations."""
    return MAC.sub(lambda match: ".." + match.group(1).lower().replace("-", ":"), text)


class StationEvents:
    """Who joins and leaves the box's Wi-Fi, when it happens (review 2026-12-04). The samples, ~12 s apart, showed
    the iPhone gone, not when it went or why (the drives of 2026-11-29). Now each join and leave is a line of its own,
    and for the phone's leave, what the system log says about its address: hostapd's disassociation or
    deauthentication and its reason, if the Wi-Fi driver's flood has not pushed it out yet. MAC addresses keep their
    last two bytes only."""

    def __init__(self, log, platform, phone=lambda: None, run=subprocess.run):
        self.log, self.platform, self.phone, self.run = log, platform, phone, run
        self.present = None   # the stations at the last look; None before the first
        self.known = {}       # MAC -> {"ip", "name"}, kept from while each station was there

    def stations(self, interface):
        try:
            out = self.run(["iw", "dev", interface, "station", "dump"], capture_output=True, text=True, timeout=3)
        except (OSError, subprocess.SubprocessError):
            return None
        if out.returncode != 0:
            return None
        return {block.split()[0].lower() for block in re.split(r"^Station ", out.stdout, flags=re.M)[1:]
                if block.split()}

    def syslog(self, mac):
        try:
            out = self.run(["logread", "-l", "1000"], capture_output=True, text=True, timeout=3).stdout
        except (OSError, subprocess.SubprocessError):
            return []
        lines = [line for line in out.splitlines() if mac in line.lower() or mac.replace(":", "-") in line.lower()]
        return [short_macs(line.strip())[:LEAVE_LINE_CHARS] for line in lines[-LEAVE_LINES:]]

    def look(self):
        interface = self.platform.ap_interface
        now = self.stations(interface) if interface else None
        if now is None:
            return   # not readable: nothing is known to have changed
        if self.present is None or now != self.present:
            self.known.update(self.platform.neighbours())
        if self.present is not None and now != self.present:
            phone = self.phone()
            for change, macs in (("leave", self.present - now), ("join", now - self.present)):
                for mac in sorted(macs):
                    known = self.known.get(mac, {})
                    record = {"event": "wifi", "change": change, "uptime": round(time.monotonic(), 1),
                              "peer": mac[-5:], **known}
                    if phone and known.get("ip") == phone:
                        record["is"] = "phone"
                        if change == "leave":
                            record["syslog"] = self.syslog(mac)
                    self.log.append(record)
        self.present = now


# A warning or error of the receiver (slf4j-simple: "<ms> [thread] WARN logger - text"), and the first line of a Java
# exception that the logger writes under it with its stack.
WARNING = re.compile(r"^\d+ \[[^\]]*\] (WARN|ERROR) ")
EXCEPTION = re.compile(r"^(?:Caused by: )?[\w$]+(?:\.[\w$]+)+(?:Exception|Error|Throwable)\b")
STACK = re.compile(r"^\s+at |^\s*\.\.\. \d+ (?:more|common frames omitted)|^Caused by: |^\s+Suppressed: ")
CAUSE_CHARS = 240
# The hotspot's name in the receiver's "wireless bootstrap: iPhone=… hostBt=… wifi=<name> ch=<n>" line.
HOTSPOT_NAME = re.compile(r"\bwifi=.*?(?= ch=\d|$)")


def exception_under(lines, index):
    """The exception the receiver wrote under the line at index, as "Exception: message", with its root cause
    ("<- Cause: message") when that says more; None when no stack follows. The TLS handshake warnings of 2026-12-01
    and 2026-12-05 ended in "failed:", their cause being on the next lines, which were not kept."""
    following = lines[index + 1:index + 1 + 80]
    if not following or not EXCEPTION.match(following[0].strip()):
        return None
    first, root = following[0].strip(), None
    for line in following[1:]:
        if not STACK.match(line):
            break
        if line.startswith("Caused by: "):
            root = line[len("Caused by: "):].strip()
    return first + (f" <- {root}" if root and root not in first else "")


def keep(lines, limit=MAX_LINES):
    """The receiver's lines worth keeping (KEEP), cut short. A warning or error takes the exception written under it
    along (exception_under). MAC addresses keep their last two bytes and the hotspot's name is left out (1.7.2): the
    "wireless bootstrap" line brought the iPhone's and the box's whole Bluetooth addresses and the Wi-Fi's name into
    every download, which the Wi-Fi records of 1.7.1 already left out."""
    kept = []
    for index, line in enumerate(lines):
        if not KEEP.search(line):
            continue
        text = line.strip()[:VIEWER_CHARS if "viewer stats" in line else LINE_CHARS]
        if WARNING.match(line.strip()):
            cause = exception_under(lines, index)
            if cause:
                text += " | " + cause[:CAUSE_CHARS]
        kept.append(HOTSPOT_NAME.sub("wifi=-", short_macs(text)))
    return kept[-limit:]


def keep_supervisor(lines, limit=MAX_LINES):
    """The supervisor's lines worth keeping. Its log goes on over a restart of the service within one boot; the first
    read of a new one begins at that start, or the lines of the one before it came a second time."""
    begin = max((index for index, line in enumerate(lines) if re.match(r"boot \S+ supervisor start", line)), default=0)
    return [short_macs(line.strip()[:LINE_CHARS]) for line in lines[begin:] if KEEP_SUPERVISOR.search(line)][-limit:]


CLOCK_STEP = 30   # s: a change of the wall clock against the uptime that gets a line of its own


def clock_offset():
    """The wall clock minus the uptime: steady while the clock only runs, a step when it is set."""
    return time.time() - time.monotonic()


def start(stopped, log: DiagLog, receiver_log: Path, platform, status, interval=INTERVAL, state: Path = None,
          program: Path = Path(__file__).resolve().parent, supervisor_log: Path = None, quiet_every=QUIET_EVERY):
    tail = LogTail(receiver_log)
    supervisor_tail = LogTail(supervisor_log) if supervisor_log else None
    # The release this box runs opens every start, so a user's diagnostics say it (2026-10-20: a box still on the
    # image's 2026.10.15 program was only told apart by the viewer's build stamp).
    log.append({"event": "start", "wall": round(time.time()), "uptime": round(time.monotonic(), 1),
                "boot": platform.boot_id()[:8], "version": update.bundled_version(program)})

    said = {"clock": clock_offset()}

    def loop():
        while not stopped.wait(interval):
            try:
                # The box has no clock battery: it starts from its last saved time (saved hourly) and is set once it
                # reaches NTP or a web server. The "wall" of a start line is then early, by 6 h 23 min on 2026-12-05,
                # and the receiver's line stamps (ms since its start by the wall clock) jump by as much. A line says
                # when the clock moved and by how much, so both can be put right (1.7.2).
                offset = clock_offset()
                if abs(offset - said["clock"]) > CLOCK_STEP:
                    log.append({"event": "clock", "uptime": round(time.monotonic(), 1), "wall": round(time.time()),
                                "moved": round(offset - said["clock"])})
                said["clock"] = offset
                record = {"uptime": round(time.monotonic(), 1), "mode": status.get("mode")}
                # Only when it changes (1.4.3): the same sentence 941 times was a tenth of the file.
                car = {key: status[key] for key in ("tesla_offline", "tesla_internet", "tesla_dns_log") if key in status}
                changed = car != said.get("car", {})
                if changed:
                    said["car"] = car
                    record.update(car)
                record.update(platform.diagnostics())
                record["net"] = net_counters()
                interface = getattr(platform, "ap_interface", None)
                if interface:
                    # The hotspot itself (2026-12-15): what it sent and failed to send. Not `iw survey dump`: some
                    # drivers hop channels to answer it, which would freeze the picture this record is to explain.
                    wifi = wifi_counters(interface)
                    if wifi:
                        record["wifi"] = wifi
                if state is not None:
                    # Car-hotspot round trips explain lag when the iPhone and the box share it.
                    targets = ping_targets(state)
                    # And the car's (2026-12-15): a frozen picture is the iPhone's side or the car's; the page says
                    # which (viewer stats "stallsPhone", "stallsLink"), the car's round trips and connections say why.
                    car = car_address(record.get("peers"))
                    car_tcp = tcp_stats(car) if car else None
                    # Pinged only while it holds a connection to the box (the page is open): nothing is sent to a car
                    # that is on the Wi-Fi without using the box.
                    if car and connections(car_tcp):
                        targets["car"] = car
                    record["ping"] = {name: ping_stats(address) for name, address in targets.items()}
                    if targets.get("phone"):
                        record["tcp"] = tcp_stats(targets["phone"])
                        for peer in record.get("peers") or []:
                            if peer.get("ip") == targets["phone"]:
                                peer["is"] = "phone"
                    if car:
                        record["tcp_car"] = car_tcp
                        for peer in record.get("peers") or []:
                            if peer.get("ip") == car:
                                peer["is"] = "car"
                lines = keep(tail.read())
                if lines:
                    record["log"] = lines
                own = keep_supervisor(supervisor_tail.read()) if supervisor_tail else []
                if own:
                    record["supervisor"] = own
                # Quiet (1.8.6): the box has looked (state) and neither the iPhone nor the car holds a connection to
                # it, the receiver and the supervisor said nothing worth keeping, and what the car is told has not
                # changed. Such a sample is written after a sample that was not quiet and then once in quiet_every
                # seconds; the next one written says how many were not ("skipped").
                quiet = state is not None and not (lines or own or changed or connections(record.get("tcp"))
                                                   or connections(record.get("tcp_car")))
                if quiet and said.get("quiet") and time.monotonic() - said["quiet_at"] < quiet_every:
                    said["skipped"] = said.get("skipped", 0) + 1
                    continue
                if quiet:
                    said["quiet_at"] = time.monotonic()
                said["quiet"] = quiet
                if said.get("skipped"):
                    record["skipped"] = said.pop("skipped")
                log.append(record)
                log.story(record["uptime"], lines, own)
            except Exception as error:   # diagnostics must never take the service down
                print(f"diagnostics skipped: {type(error).__name__}", flush=True)

    threading.Thread(target=loop, name="diagnostics", daemon=True).start()

    events = StationEvents(log, platform, phone=lambda: ping_targets(state).get("phone") if state is not None else None)

    def watch_stations():
        while not stopped.wait(STATION_EVERY):
            try:
                events.look()
            except Exception as error:   # diagnostics must never take the service down
                print(f"station events skipped: {type(error).__name__}", flush=True)

    threading.Thread(target=watch_stations, name="station-events", daemon=True).start()
