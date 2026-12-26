"""Adding an iPhone (pairing_window.run_incoming) against a stand-in BlueZ on a private bus, NOT radio/iPhone tests.

Until the review of 2026-12-27 the search was only read, never run: a search that found nobody ended without a word, and
an iPhone that had forgotten the box never came up in it."""
import asyncio
import json
import os
from pathlib import Path
import sys
import tempfile
import time
import unittest

from dbus_next import Message, MessageType, PropertyAccess
from dbus_next.aio import MessageBus
from dbus_next.service import ServiceInterface, dbus_property, method

BOX = Path(__file__).resolve().parents[2]
ENTRY = BOX / 'scripts/onecloud/pair-phone.py'
sys.path.insert(0, str(BOX / 'scripts/onecloud'))
from pairing_window import nearby   # noqa: E402

ADAPTER = '/org/bluez/hci0'
IPHONE, HEADSET = 0x7a020c, 0x240404


def path(address):
    return f"{ADAPTER}/dev_{address.replace(':', '_')}"


class Device(ServiceInterface):
    """One device BlueZ knows; an iPhone while its Bluetooth page is open has RSSI (Seen)."""

    def __init__(self, bluez, address, name, paired=False, kind=IPHONE):
        super().__init__('org.bluez.Device1')
        self.bluez, self.address, self.name_, self.paired, self.kind, self.trusted = bluez, address, name, paired, kind, False

    @dbus_property(access=PropertyAccess.READ)
    def Address(self) -> 's':
        return self.address

    @dbus_property(access=PropertyAccess.READ)
    def Name(self) -> 's':
        return self.name_

    @dbus_property(access=PropertyAccess.READ)
    def Alias(self) -> 's':
        return self.name_

    @dbus_property(access=PropertyAccess.READ)
    def Class(self) -> 'u':
        return self.kind

    @dbus_property(access=PropertyAccess.READ)
    def Paired(self) -> 'b':
        return self.paired

    @dbus_property()
    def Trusted(self) -> 'b':
        return self.trusted

    @Trusted.setter
    def Trusted(self, value: 'b'):
        self.trusted = value

    @method()
    async def Pair(self):
        # As BlueZ: the agent is asked for the number both show, and the owner's yes makes the pairing.
        reply = await self.bluez.bus.call(Message(destination=self.bluez.agent[0], path=self.bluez.agent[1],
                                                  interface='org.bluez.Agent1', member='RequestConfirmation',
                                                  signature='ou', body=[path(self.address), 123456]))
        self.paired = reply.message_type == MessageType.METHOD_RETURN


class Seen(Device):
    @dbus_property(access=PropertyAccess.READ)
    def RSSI(self) -> 'n':
        return -48


class Adapter(ServiceInterface):
    def __init__(self, bluez):
        super().__init__('org.bluez.Adapter1')
        self.bluez, self.pairable, self.discoverable, self.discovering = bluez, False, False, False

    @dbus_property()
    def Pairable(self) -> 'b':
        return self.pairable

    @Pairable.setter
    def Pairable(self, value: 'b'):
        self.pairable = value

    @dbus_property()
    def Discoverable(self) -> 'b':
        return self.discoverable

    @Discoverable.setter
    def Discoverable(self, value: 'b'):
        self.discoverable = value

    @dbus_property(access=PropertyAccess.READ)
    def Discovering(self) -> 'b':
        return self.discovering

    @method()
    def StartDiscovery(self):
        self.discovering = True

    @method()
    def StopDiscovery(self):
        self.discovering = False

    @method()
    def RemoveDevice(self, device: 'o'):
        self.bluez.forget(device)


class AgentManager(ServiceInterface):
    def __init__(self, bluez):
        super().__init__('org.bluez.AgentManager1')
        self.bluez = bluez

    @method()
    def RegisterAgent(self, agent: 'o', capability: 's'):
        self.bluez.agent = (self.bluez.client, agent)

    @method()
    def RequestDefaultAgent(self, agent: 'o'):
        pass

    @method()
    def UnregisterAgent(self, agent: 'o'):
        pass


class BlueZ:
    def __init__(self, bus):
        self.bus, self.agent, self.client, self.devices, self.removed = bus, None, None, {}, []
        self.adapter = Adapter(self)
        bus.export(ADAPTER, self.adapter)
        bus.export('/org/bluez', AgentManager(self))
        bus.export('/', ServiceInterface('stand.in.Root'))   # so that the root is introspected with its ObjectManager
        bus.add_message_handler(self.who)

    def who(self, message):
        if message.member == 'RegisterAgent':
            self.client = message.sender

    def add(self, device):
        self.devices[path(device.address)] = device
        self.bus.export(path(device.address), device)

    def forget(self, device):
        """The pairing goes; the iPhone, whose Bluetooth page is still open, answers the next look round."""
        gone = self.devices.pop(device)
        self.bus.unexport(device)
        self.removed.append(device)
        asyncio.get_running_loop().call_later(1.5, lambda: self.add(Seen(self, gone.address, gone.name_)))


class SearchTests(unittest.IsolatedAsyncioTestCase):
    async def asyncSetUp(self):
        self.daemon = await asyncio.create_subprocess_exec(
            os.environ.get('DBUS_DAEMON_BINARY', 'dbus-daemon'),
            '--config-file=' + str(Path(__file__).with_name('session.conf')), '--nofork', '--print-address=1',
            stdout=asyncio.subprocess.PIPE, stderr=asyncio.subprocess.PIPE)
        self.address = (await self.daemon.stdout.readline()).decode().strip()
        self.bus = await MessageBus(bus_address=self.address).connect()
        self.bluez = BlueZ(self.bus)
        await self.bus.request_name('org.bluez')
        tmp = tempfile.TemporaryDirectory()
        self.addCleanup(tmp.cleanup)
        self.root = Path(tmp.name)
        self.window = self.root / 'state/receiver/pairing-window'
        self.process = None

    async def asyncTearDown(self):
        if self.process and self.process.returncode is None:
            self.process.kill()
            await self.process.wait()
        self.bus.disconnect()
        self.daemon.terminate()
        await self.daemon.wait()

    async def search(self, timeout):
        self.process = await asyncio.create_subprocess_exec(
            sys.executable, str(ENTRY), '--root', str(self.root), '--incoming', '--timeout', str(timeout),
            env=dict(os.environ, DBUS_SYSTEM_BUS_ADDRESS=self.address), stderr=asyncio.subprocess.PIPE)

    async def shows(self, wanted, seconds=15):
        """The page's state once wanted(state) holds."""
        until = time.monotonic() + seconds
        while time.monotonic() < until:
            try:
                state = json.loads((self.window / 'status.json').read_text())
            except (OSError, ValueError):
                state = {}
            if wanted(state):
                return state
            if self.process.returncode is not None and not state:
                break
            await asyncio.sleep(0.05)
        self.fail(f"never came: last {state}, {await self.process.stderr.read() if self.process.returncode is not None else ''}")

    async def test_an_iphone_that_forgot_the_box_is_listed_and_paired_anew(self):
        forgot, elsewhere = '02:00:00:00:00:01', '02:00:00:00:00:02'
        self.bluez.add(Seen(self.bluez, forgot, 'Wang', paired=True))
        self.bluez.add(Device(self.bluez, elsewhere, 'Li', paired=True))        # added, and not looking for anything
        self.bluez.add(Seen(self.bluez, '02:00:00:00:00:03', 'Headset', kind=HEADSET))
        await self.search(60)
        state = await self.shows(lambda s: s.get('found'))
        self.assertEqual(state['found'], [{'address': forgot, 'name': 'Wang', 'added': True}])
        self.assertTrue(self.bluez.adapter.discovering and self.bluez.adapter.discoverable)
        (self.window / 'pick.json').write_text(json.dumps({'address': forgot}))
        state = await self.shows(lambda s: s.get('phase') == 'pairing')
        self.assertEqual(state['name'], 'Wang')
        state = await self.shows(lambda s: s.get('phase') == 'confirm')
        self.assertEqual(self.bluez.removed, [path(forgot)], "the box's half of the old pairing is gone")
        self.assertEqual((state['name'], state['passkey']), ('Wang', '123456'))
        (self.window / 'confirm.json').write_text(json.dumps({'request_id': state['request_id'], 'accepted': True}))
        await self.shows(lambda s: s.get('phase') == 'paired')
        self.assertEqual(json.loads((self.root / 'state/receiver/pairing-request.json').read_text())['phone'], forgot)
        self.assertTrue(self.bluez.devices[path(forgot)].paired)
        self.assertEqual(await asyncio.wait_for(self.process.wait(), 10), 0)
        self.assertFalse(self.bluez.adapter.discoverable, "as it was before")

    async def test_a_search_that_finds_nobody_says_so(self):
        await self.search(3)
        state = await self.shows(lambda s: s.get('phase') == 'waiting' and s.get('waited', 0) >= 1)
        self.assertEqual(state['found'], [])
        state = await self.shows(lambda s: s.get('phase') not in (None, 'waiting'))
        self.assertEqual(state['phase'], 'nothing')
        self.assertLess(abs(time.time() - state['at']), 10)

    async def test_a_search_that_was_called_off_has_nothing_to_say(self):
        await self.search(60)
        await self.shows(lambda s: s.get('phase') == 'waiting')
        self.process.terminate()
        self.assertEqual((await self.shows(lambda s: s.get('phase') != 'waiting'))['phase'], 'closed')

    def test_only_iphones_with_a_name_are_offered(self):
        class V:
            def __init__(self, value): self.value = value
        device = {'Address': V('02:00:00:00:00:09'), 'Alias': V('02-00-00-00-00-09'), 'Class': V(IPHONE), 'Paired': V(False)}
        self.assertEqual(nearby({path('02:00:00:00:00:09'): {'org.bluez.Device1': device}}, ADAPTER), [])
        device['Name'] = V('Zhao')
        self.assertEqual(len(nearby({path('02:00:00:00:00:09'): {'org.bluez.Device1': device}}, ADAPTER)), 1)
        self.assertEqual(nearby({'/org/bluez/hci1/dev_1': {'org.bluez.Device1': device}}, ADAPTER), [])


if __name__ == '__main__':
    unittest.main()
