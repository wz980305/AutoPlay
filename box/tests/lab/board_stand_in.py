#!/usr/bin/env python3
"""The F50's Bluetooth for box_lab.py, in the place of board_zte_f50.py: a real private D-Bus, a stand-in for BlueZ whose
adapter arrives some seconds after the start, as the controller does, and one paired iPhone at the end of a Unix
socket (receiver/server LabDrive.kt) instead of a radio. What it does is said in its log with the time since the
kernel's start, for box_lab.py to compare with the supervisor's own stamps."""
import asyncio
import os
from pathlib import Path
import signal
import socket
import subprocess
import sys
import time

LAB = Path(os.environ["AUTOPLAY_LAB"])
BUS = Path("/var/run/autoplay/bluetooth")
HERE = Path(__file__).resolve().parent
sys.path[:0] = [str(HERE / "linux-bt-bridge/deps"), str(HERE / "linux-bt-bridge")]
from bridge import ManagedBus, PROFILE   # noqa: E402
from dbus_next import Message, MessageType, Variant   # noqa: E402

COMING_UP = 6.5    # s from the helper's start to hci0, about what the F50 takes
REGISTERED = 0.3   # s from hci0 to BlueZ's adapter
PAGING = 0.8       # s to reach an iPhone that is there
ADAPTER, PHONE = "/org/bluez/hci0", "02:00:00:00:00:0A"
DEVICE = f"{ADAPTER}/dev_{PHONE.replace(':', '_')}"


def said(what):
    print(f"lab {time.monotonic():.2f}s {what}", flush=True)


class BlueZ:
    def __init__(self, bus):
        self.bus, self.powered, self.connected, self.profile = bus, False, False, None
        # The links that are up. The event loop holds its tasks by weak references only, and the streams of an idle
        # link hold nothing: a task nobody else holds on to is destroyed at the next garbage collection, and its link
        # with it. On 2027-01-02 that ended an invitation 15 ms into its handoff (GitHub's run of pull request 9:
        # "Task was destroyed but it is pending!" here, "iAP2 link ended" at the receiver; every run before had passed).
        self.links = set()

    def objects(self):
        return {ADAPTER: {"org.bluez.Adapter1": {
                    "Address": Variant("s", "02:00:00:00:00:0C"), "Alias": Variant("s", "AutoPlay"),
                    "Powered": Variant("b", self.powered)}},
                DEVICE: {"org.bluez.Device1": {
                    "Address": Variant("s", PHONE), "Alias": Variant("s", "Lab iPhone"), "Name": Variant("s", "Lab iPhone"),
                    "Adapter": Variant("o", ADAPTER), "Paired": Variant("b", True), "Blocked": Variant("b", False),
                    "Connected": Variant("b", self.connected)}}}

    def handle(self, message):
        if message.message_type != MessageType.METHOD_CALL:
            return None
        if message.member == "GetManagedObjects":
            return Message.new_method_return(message, "a{oa{sa{sv}}}", [self.objects()])
        if message.member == "Get":
            return Message.new_method_return(message, "v", [self.objects()[message.path][message.body[0]][message.body[1]]])
        if message.member == "Set" and message.body[1] == "Powered":
            self.powered = message.body[2].value
            said("adapter on" if self.powered else "adapter off")
        if message.member == "RegisterProfile":
            self.profile = message.sender
        if message.member == "ConnectProfile":
            link = asyncio.get_running_loop().create_task(self.connect(message))
            self.links.add(link)
            link.add_done_callback(self.links.discard)
            return True
        return Message.new_method_return(message)

    async def connect(self, message):
        await asyncio.sleep(PAGING)
        try:
            reader, writer = await asyncio.open_unix_connection(str(LAB / "bluetooth.sock"))
        except OSError:   # nobody near
            await asyncio.sleep(4)
            await self.bus.send(Message.new_error(message, "org.bluez.Error.Failed", "br-connection-page-timeout"))
            return
        ours, theirs = socket.socketpair()
        self.connected = True
        await self.bus.call(Message(destination=self.profile, path=PROFILE, interface="org.bluez.Profile1",
                                    member="NewConnection", signature="oha{sv}", body=[DEVICE, 0, {}], unix_fds=[theirs.fileno()]))
        theirs.close()
        await self.bus.send(Message.new_method_return(message))
        box_reader, box_writer = await asyncio.open_connection(sock=ours)

        async def pump(source, sink):
            try:
                while data := await source.read(65536):
                    sink.write(data)
                    await sink.drain()
            except OSError:
                pass
            sink.close()
        await asyncio.gather(pump(reader, box_writer), pump(box_reader, writer))
        self.connected = False


async def main():
    hci = LAB / "hci0"
    if hci.exists():
        hci.rmdir()
    BUS.mkdir(parents=True, exist_ok=True)
    (BUS / "system_bus_socket").unlink(missing_ok=True)
    (BUS / "dbus.conf").write_text(
        f'<busconfig><type>system</type><listen>unix:path={BUS}/system_bus_socket</listen><auth>EXTERNAL</auth>'
        '<policy user="root"><allow own="*"/><allow send_destination="*"/><allow receive_sender="*"/></policy></busconfig>\n')
    daemon = subprocess.Popen(["dbus-daemon", "--nofork", f"--config-file={BUS / 'dbus.conf'}"])
    signal.signal(signal.SIGTERM, lambda *_: (daemon.terminate(), os._exit(0)))
    print("Marlin3 Bluetooth reset (quick) in 0.31 s", flush=True)
    await asyncio.sleep(COMING_UP)
    hci.mkdir()
    await asyncio.sleep(REGISTERED)
    bus = await ManagedBus(bus_address=f"unix:path={BUS}/system_bus_socket", negotiate_unix_fd=True).connect()
    bluez = BlueZ(bus)
    bus.add_message_handler(bluez.handle)
    await bus.request_name("org.bluez")
    said("adapter there")
    await asyncio.Event().wait()


asyncio.run(main())
