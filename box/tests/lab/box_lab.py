#!/usr/bin/env python3
"""The whole box, from its start to the picture in the car, without a box or a car (review 2026-12-22).

Two throwaway network namespaces joined by a cable. In the "box" runs what an F50 runs, with the box's own files: the
supervisor, the receiver on the box's Java with its flags and start-up archive, the Bluetooth bridge, the phone helper, the settings
page, the Tesla's rules in the kernel, the diagnostics. Stand-ins are the Bluetooth controller with BlueZ
(board_stand_in.py), the router's uci, ubus, iw, logread and dnsmasq (scripts below), and a throwaway accessory
identity. In the "car" an iPhone and the page (receiver/server LabDrive.kt) take the invitation, join, bring CarPlay
up, get a picture, touch it, change the size once, end CarPlay on the box's own page and ask for it again.

A lab run, NOT a test on an F50, an iPhone or a Tesla: how long a real controller, a real iPhone and a real Wi-Fi take
is made up here. What the box adds to that is measured, and that every part of it meets the next one.

    cd receiver && ./gradlew :server:installDist :server:testClasses && (cd web && npm run build)
    sudo python3 box/tests/lab/box_lab.py                  # this tree's files
    sudo python3 box/tests/lab/box_lab.py BUNDLE.tar       # a built program bundle, as the release workflow runs it

Root, unshare, ip, nft, dbus-daemon, openssl, a Java 21 JDK (jlink); for this tree also dbus-next (pip). Starts the box twice,
as a car does by cutting the power in between, and a third time without its identity files, which are put in place while
it runs (2026-12-27). Prints the timeline and ends with 0 when everything happened, in time.

It exists because no test ran the parts together. Its first run found two things no other had: the receiver was started
twice at every start of a box without a name of its own, and Bluetooth lay there switched off for six seconds.
"""
import json
import os
from pathlib import Path
import re
import shutil
import signal
import subprocess
import sys
import tarfile
import tempfile
import time

HERE = Path(__file__).resolve().parent
REPO = HERE.parents[2]
RECEIVER = REPO / "receiver"
BOX, CAR = "100.96.0.1", "100.96.0.50"
WIFI_NAME, WIFI_PASSWORD = "LAB-WIFI", "lab-passphrase"
WIFI_UP = 7        # s from the start until the access point is up
JOINING = 1.6      # s an iPhone takes to join it
PHONE = "02:00:00:00:00:0A"


def program(root, bundle):
    """The box's /opt/autoplay: a built bundle, or this tree's files laid out the same way (build-bundle.sh)."""
    if bundle:
        with tarfile.open(bundle) as tar:
            tar.extractall(root, filter="tar")
        return
    for file in [*(REPO / "box/scripts/onecloud").glob("*.py"), REPO / "box/scripts/onecloud/tls.security"]:
        shutil.copy(file, root)
    lib = root / "playport/server/build/install/server/lib"
    shutil.copytree(RECEIVER / "server/build/install/server/lib", lib)
    shutil.copytree(RECEIVER / "web/dist", root / "playport/web/dist")
    (root / "launcher").mkdir()
    with tempfile.TemporaryDirectory() as work:
        subprocess.run(["javac", "-nowarn", "--release", "21", "-cp", f"{lib}/*", "-d", work,
                        str(REPO / "box/scripts/onecloud/launcher/onecloud/Launcher.java")], check=True)
        subprocess.run(["jar", "--create", "--file", str(root / "launcher/onecloud-launcher.jar"), "-C", work, "."], check=True)
    import dbus_next
    shutil.copytree(REPO / "box/linux/bt-bridge", root / "linux-bt-bridge", ignore=shutil.ignore_patterns("__pycache__", "*.test"))
    (root / "linux-bt-bridge/bt-bridge").chmod(0o755)
    shutil.copytree(Path(dbus_next.__file__).parent, root / "linux-bt-bridge/deps/dbus_next", ignore=shutil.ignore_patterns("__pycache__"))
    (root / "version.txt").write_text("0.0.0\n")


def java(lab):
    """The box's Java: only the modules the autoplay-jre package keeps, cut from this machine's JDK as the package does
    it. A library that needs another one then fails here, and not first on a box."""
    runtime = lab / "jre"
    if not runtime.exists():
        makefile = (REPO / "openwrt/autoplay-jre/Makefile").read_text()
        modules = re.search(r"^JRE_MODULES:=(\S+)$", makefile, re.M).group(1)
        subprocess.run(["jlink", "--add-modules", modules, "--no-man-pages", "--no-header-files", "--output", str(runtime)], check=True)
    return str(runtime / "bin/java")


def router(lab):
    """The commands of OpenWrt that the box asks, in front of the real ones on PATH."""
    tools = lab / "bin"
    tools.mkdir()

    def script(name, text):
        (tools / name).write_text("#!/bin/sh\n" + text)
        (tools / name).chmod(0o755)
    wireless = json.dumps({"radio0": {"up": True, "config": {"band": "5g", "channel": "149"}, "interfaces": [{
        "section": "default_radio0", "ifname": "wlan-ap", "config": {
            "mode": "ap", "ssid": WIFI_NAME, "key": WIFI_PASSWORD, "encryption": "psk2", "network": ["lan"]}}]}})
    lan = json.dumps({"up": True, "l3_device": "br-lan", "device": "br-lan", "ipv4-address": [{"address": BOX, "mask": 24}]})
    dhcp = json.dumps({"values": {"cfg01": {".type": "dnsmasq"}, "lan": {".type": "dhcp", "interface": "lan"}}})
    script("ubus", f"""case "$*" in
"call network.wireless status")
    if [ "$(cut -d. -f1 /proc/uptime)" -ge "$(cat {lab}/wifi-up-at)" ]; then echo '{wireless}'
    else echo '{wireless}' | sed 's/"up": true/"up": false/; s/"ifname": "wlan-ap"/"ifname": ""/'; fi ;;
"call network.interface.lan status") echo '{lan}' ;;
"call network.interface dump") echo '{{"interface": []}}' ;;
"call uci get "*) echo '{dhcp}' ;;
esac
""")
    script("uci", """[ "$*" = "-q show autoplay" ] || exit 0
printf "autoplay.main=main\\nautoplay.main.viewer_port='18443'\\nautoplay.main.update_check='0'\\n"
""")
    script("iw", f"""case "$*" in
*info) echo "	channel 149 (5745 MHz)" ;;
*dump) [ ! -e {lab}/joined ] || echo "Station $(cat {lab}/joined) (on wlan-ap)" ;;
esac
""")
    script("logread", 'case "$*" in *-f*) exec sleep 100000 ;; esac\n')
    script("ping", "exit 1\n")
    script("dnsmasq-init", "sleep 0.8\n")
    return tools


def namespace_box(lab, again=False):
    """In the box's namespaces: the cable, a /sys and a /run of its own, then the supervisor with the lab's paths. again:
    the supervisor has started itself anew, in the place of the process it was."""
    if not again:
        cable("br-lan", BOX)
        subprocess.run(["mount", "-t", "sysfs", "sysfs", "/sys"], check=True)
        subprocess.run(["mount", "-t", "tmpfs", "tmpfs", str(Path("/var/run").resolve())], check=True)
    execv = os.execv
    os.execv = lambda *_: execv(sys.executable, [sys.executable, str(Path(__file__).resolve()), "--box-again", str(lab)])
    root = lab / "root"
    sys.path.insert(0, str(root))
    import supervisor_openwrt as supervisor
    import tesla_openwrt
    hci = lab / "hci0"
    supervisor.JAVA = java(lab)
    supervisor.BluetoothManager.__init__.__defaults__ = tuple(
        hci if value == supervisor.HCI else value for value in supervisor.BluetoothManager.__init__.__defaults__)
    command = tesla_openwrt.OfflineChecks.command
    tesla_openwrt.OfflineChecks.command = lambda self, argv, *more, **options: command(
        self, ["dnsmasq-init"] if argv[0] == "/etc/init.d/dnsmasq" else argv, *more, **options)
    sys.argv = ["supervisor_openwrt.py", "--root", str(root)]
    supervisor.main()


def cable(name, address):
    for _ in range(200):
        if subprocess.run(["ip", "link", "show", name], capture_output=True).returncode == 0:
            break
        time.sleep(0.05)
    else:
        raise SystemExit(f"{name} never arrived")
    for argv in (["link", "set", "lo", "up"], ["addr", "add", f"{address}/24", "dev", name], ["link", "set", name, "up"]):
        subprocess.run(["ip", *argv], check=True)


def car_command(*args):
    classes = [RECEIVER / module / "build/classes/kotlin" / kind for module in ("server", "protocol") for kind in ("test", "main")]
    return ["java", "-Djdk.internal.httpclient.disableHostnameVerification=true", "-cp",
            ":".join(map(str, [*classes, RECEIVER / "server/build/install/server/lib/*"])), "com.playport.server.LabDrive", *map(str, args)]


def namespace_car(lab, began, *more):
    cable("wlan0", CAR)
    mac = json.loads(subprocess.run(["ip", "-j", "link", "show", "wlan0"], capture_output=True, text=True).stdout)[0]["address"]
    argv = car_command(lab, began, mac, JOINING, *more)
    os.execvp(argv[0], argv)


def start(lab, env, *more):
    """One start of the box, as after power-on, and one drive. Returns (what happened when, the logs, the car's exit code)."""
    seen = []
    for name in ("joined", "bluetooth.sock"):
        (lab / name).unlink(missing_ok=True)
    began = time.monotonic()
    (lab / "wifi-up-at").write_text(str(int(began) + WIFI_UP))
    me = [sys.executable, str(Path(__file__).resolve())]
    box = subprocess.Popen(["unshare", "-n", "-m", *me, "--box", str(lab)], env=env, stdout=subprocess.DEVNULL,
                           stderr=(lab / "box.err").open("w"), start_new_session=True)
    car = subprocess.Popen(["unshare", "-n", *me, "--car", str(lab), str(began), *more], env=env, stdout=subprocess.PIPE, text=True,
                           start_new_session=True)
    try:
        time.sleep(0.5)   # both are in their namespaces before the cable is handed over
        subprocess.run(["ip", "link", "add", "br-lan", "type", "veth", "peer", "name", "wlan0"], check=True)
        subprocess.run(["ip", "link", "set", "br-lan", "netns", str(box.pid)], check=True)
        subprocess.run(["ip", "link", "set", "wlan0", "netns", str(car.pid)], check=True)
        run = Path(f"/proc/{box.pid}/root") / str(Path("/var/run").resolve())[1:] / "autoplay"   # the box's own /run
        while not seen and time.monotonic() - began < WIFI_UP:   # what LuCI reads, while the Wi-Fi is not up yet
            try:
                seen += [(time.monotonic() - began, "lab: LuCI is told why there is no hotspot yet")] \
                    if "尚未就绪" in json.loads((run / "network-status.json").read_text())["warning"] else []
            except (OSError, ValueError):
                pass
            time.sleep(0.1)
        try:
            driven = car.communicate(timeout=90)[0]
        except subprocess.TimeoutExpired:
            os.killpg(car.pid, signal.SIGKILL)
            driven = car.communicate()[0] + "\n90.00 failed: gave up after 90 s\n"
        logs = {name: (run / f"{name}.log").read_text(errors="replace") if (run / f"{name}.log").exists() else ""
                for name in ("supervisor", "receiver", "bluetooth")}
    finally:
        # Everything of the box at once, as a power cut does it.
        for line in subprocess.run(["ps", "-eo", "pid=,args="], capture_output=True, text=True).stdout.splitlines():
            pid, _, args = line.strip().partition(" ")
            if str(lab) in args and int(pid) != os.getpid():
                try:
                    os.kill(int(pid), signal.SIGKILL)
                except ProcessLookupError:
                    pass
        box.wait()
    events = [(float(at) - began, f"box: {what}") for log in ("supervisor", "receiver")
              for at, what in re.findall(r"^boot ([\d.]+)s (.*)$", logs[log], re.M)]
    events += [(float(at) - began, f"lab: {what}") for at, what in re.findall(r"^lab ([\d.]+)s (.*)$", logs["bluetooth"], re.M)]
    events += seen + [(float(at), f"car: {what}") for at, what in re.findall(r"^([\d.]+) (.*)$", driven, re.M)]
    return sorted(events), logs, car.returncode


def judge(events, logs, code, lab, identity=True):
    """What is wrong with one start: [] when all of it happened, in time, and the record says it. identity: whether the
    files were there from the start."""
    wrong = []

    def at(what, nth=0):
        found = [when for when, name in events if what in name]
        if len(found) <= nth:
            wrong.append(f"never happened: {what!r}" + (f" ({nth + 1}. time)" if nth else ""))
            return None
        return found[nth]

    def within(seconds, first, then, nth=0, first_nth=0):
        a, b = at(first, first_nth), at(then, nth)
        if a is not None and b is not None and not 0 <= b - a <= seconds:
            wrong.append(f"{then!r} came {b - a:.2f} s after {first!r}, not within {seconds} s")
    if code:
        wrong.append(f"the car's side ended with {code}")
    # The generous side of what the lab shows (0.1, 3.3, 0.9 and 2 s), for a slow machine.
    at("LuCI is told why there is no hotspot yet")
    if identity:
        within(1.5, "adapter there", "Bluetooth powered")
        within(10, "adapter there", "car: live")
    else:
        within(15, "Wi-Fi up", "car: told that the identity is missing")
        within(30, "car: identity put in place", "car: live")
    within(3, "car: live", "car: picture on the page")
    within(6, "car: another size", "car: live", nth=1)
    at("car: picture at the new size")
    within(6, "car: asked for it again", "car: live", nth=2)
    at("car: picture again")
    for line in logs["supervisor"].splitlines():
        if not identity and line.startswith("restarting") and "MFi identity added" in line:
            continue
        if line.startswith(("receiver relaunch", "receiver exited", "bluetooth helper exited", "restarting")):
            wrong.append(f"started again without a reason: {line}")
    for name, log in logs.items():
        for line in log.splitlines():
            if re.search(r"Traceback|^fatal|Exception in thread|OutOfMemory", line):
                wrong.append(f"{name}.log: {line[:160]}")
    # The record the owner sends along says how the start went, and nothing about who and where. So does the events
    # file, which still has the start when a drive's samples have pushed it out of theirs (1.8.6), and it has none of
    # what comes round by the clock.
    record = (lab / "root/state/diag/diag.jsonl").read_text()
    events = (lab / "root/state/diag/events.jsonl").read_text()
    for wanted in ("supervisor start", "Bluetooth powered", "accepted by the iPhone", "set up in"):
        if wanted not in record:
            wrong.append(f"not in the diagnostics: {wanted!r}")
        if wanted not in events:
            wrong.append(f"not in the diagnostics' events: {wanted!r}")
    if not events.startswith('{"event":"start"'):
        wrong.append(f"the events do not begin with the start: {events[:60]!r}")
    for periodic in ("Receive: video", "sentFrames="):
        if periodic in record and periodic in "".join(line for line in events.splitlines() if " ev=" not in line):
            wrong.append(f"in the diagnostics' events: {periodic!r}")
    token = (lab / "root/state/receiver/browser-token").read_text().strip()
    for secret in (WIFI_NAME, WIFI_PASSWORD, token, PHONE.lower(), PHONE):
        if secret in record or secret in events or (secret not in (WIFI_NAME, PHONE) and secret in logs["receiver"]):
            wrong.append(f"in the diagnostics or the receiver's log: {secret[:6]}…")
    return wrong


def main(bundle):
    if Path("/opt/autoplay").exists():
        raise SystemExit("this is a box: the lab is for a workstation")
    lab = Path(tempfile.mkdtemp(prefix="autoplay-lab-"))
    env = {key: value for key, value in os.environ.items() if key not in ("JAVA_TOOL_OPTIONS", "_JAVA_OPTIONS")}
    tools = router(lab)
    env.update(PATH=f"{tools}:{env['PATH']}", AUTOPLAY_LAB=str(lab), PYTHONDONTWRITEBYTECODE="1")
    root = lab / "root"
    root.mkdir()
    try:
        program(root, bundle)
        shutil.copy(HERE / "board_stand_in.py", root / "board_zte_f50.py")
        subprocess.run(car_command("identity", root / "identity/offline-mfi"), env=env, check=True)
        receiver = root / "state/receiver"
        receiver.mkdir(parents=True, exist_ok=True)
        # The iPhone was added on the settings page and has used CarPlay before.
        (receiver / "phone-presence.known.json").write_text(json.dumps({"phones": {PHONE: {}}, "last_phone": PHONE}))
        # As the package does when it is installed.
        (lab / "prime.json").write_text(json.dumps({"ssid": "prime", "passphrase": "prime-cds"}))
        subprocess.run([sys.executable, str(root / "run-receiver.py"), "--root", str(root), "--bind", "127.0.0.1", "--interface", "lo",
                        "--channel", "36", "--hotspot", str(lab / "prime.json"), "--java", java(lab),
                        "--no-wireless", "--prime-cds"], env=env, check=True)
        wrong, certificates = [], set()
        for number in (1, 2, 3):
            print(f"\n== start {number}" + (", without the identity files at first" if number == 3 else ""), flush=True)
            if number == 3:
                (root / "identity/offline-mfi").rename(lab / "identity-away")
            events, logs, code = start(lab, env, *(["without-identity"] if number == 3 else []))
            print("".join(f"{when:7.2f}  {what}\n" for when, what in events), end="")
            found = judge(events, logs, code, lab, identity=number != 3)
            if (lab / "certificate.der").exists():
                certificates.add((lab / "certificate.der").read_bytes())
            wrong += [f"start {number}: {text}" for text in found]
            if found:
                print("".join(f"--- {name}.log\n{log[-6000:]}\n" for name, log in logs.items()), (lab / "box.err").read_text()[-3000:])
        if len(certificates) != 1:
            wrong.append(f"{len(certificates)} certificates in three starts: the browser is warned again at every one")
        print("\n" + ("\n".join(wrong) if wrong else "the box did everything, three times"))
        return 1 if wrong else 0
    finally:
        shutil.rmtree(lab, ignore_errors=True)


if __name__ == "__main__":
    if sys.argv[1:2] == ["--box"]:
        namespace_box(Path(sys.argv[2]))
    elif sys.argv[1:2] == ["--box-again"]:
        namespace_box(Path(sys.argv[2]), again=True)
    elif sys.argv[1:2] == ["--car"]:
        namespace_car(Path(sys.argv[2]), *sys.argv[3:])
    else:
        sys.exit(main(sys.argv[1] if len(sys.argv) > 1 else None))
