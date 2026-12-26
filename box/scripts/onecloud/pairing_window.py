"""Bounded, operator-confirmed incoming pairing; never accepts a passkey automatically."""
import fcntl
import json
import os
import re
import secrets
import subprocess
from platform_api import get_platform
import sys
import threading
import time

import release

PHONE = re.compile(r'(?:[0-9A-F]{2}:){5}[0-9A-F]{2}')
GRANT_SECONDS = 90
# An open window waits up to its timeout (180 s) for someone to start pairing; each attempt (a phone picked
# on the page, or a phone's own request) then gets ATTEMPT_SECONDS from when it begins, within
# WINDOW_LIMIT_SECONDS in all. A retry late in the window was cut off while the iPhone was confirming (F50, 2026-10-19).
ATTEMPT_SECONDS = 120
WINDOW_LIMIT_SECONDS = 600
# A search that found nobody says so on its screen until it is left or begun again, this long at the most.
NOTHING_SECONDS = 600
SEEN_SECONDS = 60   # how long the last list of iPhones stands in for a BlueZ that does not answer
AGAIN_SECONDS = 25   # s an iPhone whose old pairing was dropped may take to show up again (a new look round takes ~10)


def attempt_deadline(deadline, now, opened):
    """The window's end once a pairing attempt begins at `now`: never earlier than before, never past the limit."""
    return max(deadline, min(now + ATTEMPT_SECONDS, opened + WINDOW_LIMIT_SECONDS))


def read_json(path):
    try:
        return json.loads(path.read_text())
    except (OSError, ValueError):
        return {}


def save_json(path, value):
    path.parent.mkdir(parents=True, exist_ok=True)
    temporary = path.with_suffix('.tmp')
    fd = os.open(temporary, os.O_CREAT | os.O_TRUNC | os.O_WRONLY, 0o600)
    with os.fdopen(fd, 'w') as stream:
        json.dump(value, stream)
    temporary.replace(path)


class PairingWindow:
    def __init__(self, root, run=None):
        self.root = root
        self.run = run or root / 'state'   # the supervisor's directory (release.py)
        self.directory = root / 'state/receiver/pairing-window'
        self.status_file = self.directory / 'status.json'
        self.confirm_file = self.directory / 'confirm.json'
        self.pick_file = self.directory / 'pick.json'
        self.process = None
        self.seen = (0.0, {})   # when devices() last had an answer, and what it was
        self.lock = threading.Lock()
        self.nonce = secrets.token_urlsafe(24)

    def status(self):
        if self.process:
            status = read_json(self.status_file)
            if self.process.poll() is None or status.get('phase') == 'paired':
                return status
            # The search came to its end without an iPhone (review 2026-12-27). Until 1.8.4 the screen went back to the
            # list of iPhones then, three minutes on, without a word.
            if status.get('phase') == 'nothing' and 0 <= time.time() - status.get('at', 0) < NOTHING_SECONDS:
                return status
        return {'phase': 'closed'}

    def end_carplay(self, seconds=None):
        """The receiver ends CarPlay and invites nobody for `seconds` (None: until it is asked for)."""
        if not release.end(self.run, lambda: bool(self.presence().get('active')), seconds):
            raise ValueError('暂时无法断开 CarPlay，请稍后再试。')

    def start(self):
        with self.lock:
            if self.presence().get('active'):
                raise ValueError('CarPlay 正在使用中，请先断开再添加 iPhone。')
            if self.process and self.process.poll() is None:
                return
            # Nobody is invited while the box looks round for a new iPhone: calling one takes the same radio, five
            # seconds for each that does not answer.
            release.ask(self.run, WINDOW_LIMIT_SECONDS)
            self.directory.mkdir(parents=True, exist_ok=True, mode=0o700)
            self.confirm_file.unlink(missing_ok=True)
            self.pick_file.unlink(missing_ok=True)
            save_json(self.status_file, {'phase': 'starting'})
            self.process = subprocess.Popen(['python3', str(self.root / 'pair-phone.py'), '--root', str(self.root),
                                             '--incoming', '--timeout', '180'],
                                            stdout=subprocess.DEVNULL, stderr=subprocess.DEVNULL)
            threading.Thread(target=self.ended, args=(self.process,), name='pairing-window', daemon=True).start()

    def ended(self, process):
        """The window has closed: the iPhones may be invited again, the one just added first (its grant)."""
        process.wait()
        if process is self.process:
            release.over(self.run)

    def confirm(self, request_id, accepted):
        with self.lock:
            status = self.status()
            if status.get('phase') != 'confirm' or not request_id or status.get('request_id') != request_id:
                raise ValueError('配对请求已变化，请重新核对配对码。')
            save_json(self.confirm_file, {'request_id': request_id, 'accepted': accepted})

    def pick(self, address):
        """Box-initiated pairing with a phone seen while its Bluetooth settings page is open."""
        with self.lock:
            status = self.status()
            if self.presence().get('active'):
                raise ValueError('CarPlay 正在使用中，请先断开再添加 iPhone。')
            if status.get('phase') != 'waiting' or address not in {d['address'] for d in status.get('found', [])}:
                raise ValueError('此 iPhone 已不在附近，请让它停留在「设置 → 蓝牙」。')
            save_json(self.pick_file, {'address': address})

    def presence(self):
        return read_json(self.root / 'state/receiver/phone-presence.json')

    def devices(self):
        """Paired, unblocked BlueZ devices as {address: name}; empty when BlueZ is unavailable."""
        import asyncio   # only the settings page and pairing need it; keeps it off the boot path
        try:
            self.seen = (time.monotonic(), asyncio.run(asyncio.wait_for(paired_devices(self.root), 3)))
        except Exception:
            # BlueZ is slow to answer while it calls an iPhone: a page that follows what happens (settings_ui.FOLLOW)
            # must not say 「尚未添加 iPhone」 for that moment.
            if time.monotonic() - self.seen[0] > SEEN_SECONDS:
                self.seen = (0.0, {})
        return dict(self.seen[1])

    def use(self, phone):
        """Give one already-paired phone the next bounded invitation, e.g. on a new hotspot. Another one in use hands
        over: its CarPlay ends, and while the grant holds the receiver neither invites it nor lets it back in."""
        with self.lock:
            if not PHONE.fullmatch(phone) or phone not in self.devices():
                raise ValueError('此 iPhone 尚未配对，请先添加。')
            active = self.presence().get('active')
            if active == phone:
                return
            grant = self.root / 'state/receiver/pairing-request.json'
            save_json(grant, {'phone': phone, 'boot': get_platform().boot_id(),
                              'expires': time.monotonic() + GRANT_SECONDS})
            if active:
                try:
                    self.end_carplay(GRANT_SECONDS)
                except ValueError:
                    grant.unlink(missing_ok=True)
                    raise
                release.over(self.run)

    def joining(self):
        """The phone the box is inviting right now (a 接入 CarPlay, or a pairing that just finished), while its
        invitation holds; None otherwise. The box page shows 「正在接入…」 in that phone's row (1.6.0)."""
        grant = read_json(self.root / 'state/receiver/pairing-request.json')
        try:
            current = grant.get('boot') == get_platform().boot_id() and grant.get('expires', 0) > time.monotonic()
        except Exception:
            return None
        return grant.get('phone') if current else None

    def remove(self, phone):
        """Forget a phone on the box too: BlueZ pairing, Wi-Fi identities, back-off and any grant."""
        with self.lock:
            if not PHONE.fullmatch(phone) or phone not in self.devices():
                raise ValueError('此 iPhone 已不在列表中。')
            in_use = self.presence().get('active') == phone
            if in_use:
                self.end_carplay(GRANT_SECONDS)
            import asyncio
            asyncio.run(asyncio.wait_for(remove_device(self.root, phone), 5))
            self.seen = (0.0, {})
            state_path = self.root / 'state/receiver/phone-presence.json'
            with state_path.with_suffix('.lock').open('a') as lock:
                fcntl.flock(lock, fcntl.LOCK_EX)
                state = read_json(state_path)
                state.get('phones', {}).pop(phone, None)
                state.get('declined', {}).pop(phone, None)
                if state.get('last_phone') == phone:
                    state.pop('last_phone')
                if phone in state.get('paired', []):
                    state['paired'].remove(phone)
                state.get('names', {}).pop(phone, None)
                save_json(state_path, state)
                # The flushed copy still knew it, and gave it back as the last one used (phone-presence.load_state): the
                # next start called an iPhone that was gone. It is written again from the state.
                state_path.with_name('phone-presence.known.json').unlink(missing_ok=True)
            grant = self.root / 'state/receiver/pairing-request.json'
            if read_json(grant).get('phone') == phone:
                grant.unlink(missing_ok=True)
            if in_use:
                release.over(self.run)
            os.sync()

    def reset_all(self):
        """First-run reset: forget every phone on the box, whoever is using it."""
        self.stop()
        with self.lock:
            import asyncio
            for phone in self.devices():
                asyncio.run(asyncio.wait_for(remove_device(self.root, phone), 5))
            state_path = self.root / 'state/receiver/phone-presence.json'
            with state_path.with_suffix('.lock').open('a') as lock:
                fcntl.flock(lock, fcntl.LOCK_EX)
                # Keep only the boot marker, so the reset does not grant another boot-time invitation.
                save_json(state_path, {key: value for key, value in read_json(state_path).items() if key == 'boot'})
                state_path.with_name('phone-presence.known.json').unlink(missing_ok=True)
            (self.root / 'state/receiver/pairing-request.json').unlink(missing_ok=True)
            os.sync()

    def stop(self):
        if self.process and self.process.poll() is None:
            self.process.terminate()
            try:
                self.process.wait(timeout=8)
            except subprocess.TimeoutExpired:
                self.process.kill()
                self.process.wait(timeout=2)
        if read_json(self.status_file).get('phase') == 'nothing':   # said and seen
            save_json(self.status_file, {'phase': 'closed'})


async def remove_device(root, phone):
    sys.path.insert(0, str(root / 'linux-bt-bridge/deps'))
    from dbus_next import BusType
    from dbus_next.aio import MessageBus
    bus = await MessageBus(bus_type=BusType.SYSTEM).connect()
    try:
        node = await bus.introspect('org.bluez', '/')
        manager = bus.get_proxy_object('org.bluez', '/', node).get_interface('org.freedesktop.DBus.ObjectManager')
        suffix = '/dev_' + phone.replace(':', '_')
        for path, interfaces in (await manager.call_get_managed_objects()).items():
            if path.endswith(suffix) and 'org.bluez.Device1' in interfaces:
                adapter_path = path[:-len(suffix)]
                node = await bus.introspect('org.bluez', adapter_path)
                adapter = bus.get_proxy_object('org.bluez', adapter_path, node).get_interface('org.bluez.Adapter1')
                await adapter.call_remove_device(path)
    finally:
        bus.disconnect()


async def paired_devices(root):
    sys.path.insert(0, str(root / 'linux-bt-bridge/deps'))
    from dbus_next import BusType, Message, MessageType
    from dbus_next.aio import MessageBus
    bus = await MessageBus(bus_type=BusType.SYSTEM).connect()
    try:
        # Asked at every look of an open page (settings_ui.FOLLOW): the one call, without asking BlueZ first what it has.
        reply = await bus.call(Message(destination='org.bluez', path='/', interface='org.freedesktop.DBus.ObjectManager',
                                       member='GetManagedObjects'))
        if reply.message_type == MessageType.ERROR:
            raise RuntimeError(reply.error_name)
        result = {}
        for interfaces in reply.body[0].values():
            props = interfaces.get('org.bluez.Device1', {})
            if props.get('Paired') and props['Paired'].value and not (props.get('Blocked') and props['Blocked'].value):
                address = props['Address'].value.upper()
                result[address] = props['Alias'].value if 'Alias' in props else address
        return result
    finally:
        bus.disconnect()


def is_phone(props):
    """Major device class Phone (iPhones report 0x7a020c); hides headsets, TVs and computers."""
    value = props.get('Class')
    return value is not None and (value.value >> 8) & 0x1f == 2


def nearby(objects, adapter_path):
    """The iPhones to choose from, by name: [{address, name}], with added=True for one the box still has paired. Such a
    one is listed when it answers the search (BlueZ keeps RSSI only for those), and it answers only while its Bluetooth
    page is open: somebody wants to add it, because the iPhone has forgotten the box. Until 1.8.4 it was left out, and
    the search went on for ever beside it (review 2026-12-27)."""
    found = []
    for path, interfaces in objects.items():
        d = interfaces.get('org.bluez.Device1')
        if not d or not path.startswith(adapter_path + '/dev_') or not is_phone(d) or 'Name' not in d:
            continue
        added = bool(d['Paired'].value)
        if not added or 'RSSI' in d:
            found.append({'address': d['Address'].value.upper(), 'name': d['Alias'].value, **({'added': True} if added else {})})
    return sorted(found, key=lambda item: item['name'])


async def run_incoming(root, timeout):
    """One bounded pairing window.

    Either direction ends in the same numeric comparison: the box pairs with a phone picked on the
    page (verified path: iPhones are discoverable while Settings > Bluetooth is open), or a phone
    that lists the box initiates. Every passkey still needs explicit confirmation on the page.
    """
    import asyncio
    import signal
    from dbus_next import BusType, Variant
    from dbus_next.aio import MessageBus
    from dbus_next.errors import DBusError
    from dbus_next.service import ServiceInterface, method

    os.umask(0o077)
    directory = root / 'state/receiver/pairing-window'
    status_file, confirm_file, pick_file = directory / 'status.json', directory / 'confirm.json', directory / 'pick.json'
    directory.mkdir(parents=True, exist_ok=True, mode=0o700)
    stopped = asyncio.Event()
    loop = asyncio.get_running_loop()
    loop.add_signal_handler(signal.SIGTERM, stopped.set)
    loop.add_signal_handler(signal.SIGINT, stopped.set)
    bus = await MessageBus(bus_type=BusType.SYSTEM).connect()
    selected = None
    confirmed = False
    pairing = None
    error = ''
    # One generation per confirmation attempt (DashPlay 2026.10.31): BlueZ has its own confirmation timeout and calls
    # Cancel; a delayed reply or coroutine of the cancelled attempt must then neither confirm nor clear the next
    # phone's request, or a stranger's phone could be confirmed by a stale "yes".
    attempt_generation = 0
    opened = time.monotonic()
    deadline = opened + min(timeout, 180)
    again, again_until = None, 0.0   # an iPhone the box had still paired, dropped to be paired anew

    def busy():
        return bool(read_json(root / 'state/receiver/phone-presence.json').get('active'))

    async def proxy(path, interface):
        node = await bus.introspect('org.bluez', path)
        return bus.get_proxy_object('org.bluez', path, node).get_interface(interface)

    object_manager = await proxy('/', 'org.freedesktop.DBus.ObjectManager')
    objects = await object_manager.call_get_managed_objects()
    adapters = [path for path, interfaces in objects.items() if 'org.bluez.Adapter1' in interfaces]
    if len(adapters) != 1:
        bus.disconnect()
        raise RuntimeError('Expected a dedicated adapter')
    adapter_path = adapters[0]
    adapter = await proxy(adapter_path, 'org.bluez.Adapter1')
    props = await proxy(adapter_path, 'org.freedesktop.DBus.Properties')
    previous = {key:(await props.call_get('org.bluez.Adapter1', key)).value for key in ('Pairable','Discoverable')}

    class Agent(ServiceInterface):
        def __init__(self):
            super().__init__('org.bluez.Agent1')

        @method()
        async def RequestConfirmation(self, device: 'o', passkey: 'u'):
            nonlocal selected, confirmed, deadline
            if (not device.startswith(adapter_path + '/dev_') or stopped.is_set() or
                    (selected is not None and selected != device) or busy()):
                raise DBusError('org.bluez.Error.Rejected', 'Receiver busy')
            generation = attempt_generation
            selected = device
            deadline = attempt_deadline(deadline, time.monotonic(), opened)
            request_id = secrets.token_urlsafe(20)
            device_props = await proxy(device, 'org.bluez.Device1')
            name = await device_props.get_alias()
            if generation != attempt_generation:
                raise DBusError('org.bluez.Error.Canceled', 'Request cancelled')
            save_json(status_file, {'phase':'confirm', 'name':name, 'passkey':f'{passkey:06d}', 'request_id':request_id})
            while time.monotonic() < deadline and not stopped.is_set() and generation == attempt_generation:
                reply = read_json(confirm_file)
                if reply.get('request_id') == request_id:
                    if reply.get('accepted') is True:
                        confirmed = True
                        save_json(status_file, {'phase':'finishing'})
                        return
                    break
                await asyncio.sleep(0.25)
            if generation != attempt_generation:
                # Cancel() already reset the prompt for the next phone: this attempt must not touch it.
                raise DBusError('org.bluez.Error.Canceled', 'Request cancelled')
            selected = None
            raise DBusError('org.bluez.Error.Rejected', 'Passkey not confirmed')

        @method()
        def RequestAuthorization(self, device: 'o'):
            raise DBusError('org.bluez.Error.Rejected', 'Numeric confirmation required')

        @method()
        def AuthorizeService(self, device: 'o', uuid: 's'):
            if device != selected or not confirmed or uuid.lower() != '00000000-deca-fade-deca-deafdecacafe':
                raise DBusError('org.bluez.Error.Rejected', 'Unexpected service')

        @method()
        def Cancel(self):
            nonlocal selected, confirmed, error, attempt_generation
            # BlueZ's own confirmation timeout (or the phone giving up): invalidate the prompt at once, so a delayed
            # reply from this attempt cannot confirm or clear the next phone's request.
            attempt_generation += 1
            selected, confirmed = None, False
            error = '配对已取消或超时：请再点一次 iPhone 的名称。'
            save_json(status_file, {'phase': 'waiting', 'found': [], 'error': error})
            confirm_file.unlink(missing_ok=True)

        @method()
        def Release(self):
            stopped.set()

    async def pair(path):
        nonlocal selected, confirmed, error
        generation = attempt_generation
        try:
            await (await proxy(path, 'org.bluez.Device1')).call_pair()
        except Exception:
            if generation != attempt_generation:
                return   # Cancel() already reported this attempt; the prompt belongs to the next one
            try:
                done = await (await proxy(path, 'org.bluez.Device1')).get_paired()
            except Exception:
                done = False
            if generation != attempt_generation:
                return
            if not done:
                # Also when the page already confirmed: the iPhone never answered (it only shows the
                # request while Settings > Bluetooth is open). Go back to the list instead of waiting.
                selected, confirmed = None, False
                error = 'iPhone 未确认配对：请让 iPhone 停留在「设置 → 蓝牙」，再点一次它的名称。'
                save_json(status_file, {'phase': 'waiting', 'found': [], 'error': error})
                confirm_file.unlink(missing_ok=True)

    agent_path = '/onecloud/incoming_pair_agent'
    manager = await proxy('/org/bluez', 'org.bluez.AgentManager1')
    bus.export(agent_path, Agent())
    registered = discovering = False
    try:
        await manager.call_register_agent(agent_path, 'DisplayYesNo')
        registered = True
        await manager.call_request_default_agent(agent_path)
        for key in previous:
            # A Barrot USB dongle (33fa:0001) answers the first change with "Authentication Failed"
            # and accepts the next one (2026-10-12).
            for attempt in range(5):
                try:
                    await props.call_set('org.bluez.Adapter1', key, Variant('b', True))
                    break
                except DBusError:
                    await asyncio.sleep(1)   # the failed change may still be "in progress"
                    if (await props.call_get('org.bluez.Adapter1', key)).value:
                        break
                    if attempt == 4:
                        raise
        for attempt in range(5):   # same dongle: "Operation already in progress" right after the above
            try:
                await adapter.call_start_discovery()
                break
            except DBusError:
                await asyncio.sleep(1)
                if (await props.call_get('org.bluez.Adapter1', 'Discovering')).value:
                    break
                if attempt == 4:
                    raise
        discovering = True
        while time.monotonic() < deadline and not stopped.is_set():
            if selected and confirmed:
                device = await proxy(selected, 'org.bluez.Device1')
                if await device.get_paired():
                    await device.set_trusted(True)
                    # BlueZ keeps link keys under /var/lib/bluetooth; flush them before the car is switched off.
                    os.sync()
                    phone = (await device.get_address()).upper()
                    save_json(root / 'state/receiver/pairing-request.json', {
                        'phone':phone, 'boot':get_platform().boot_id(),
                        'expires':time.monotonic() + GRANT_SECONDS})
                    # When (1.6.0): the box page says "connecting" for a few minutes at most, not until the next pairing.
                    save_json(status_file, {'phase':'paired', 'at': int(time.time())})
                    return
            elif selected is None:
                objects = await object_manager.call_get_managed_objects()
                found = nearby(objects, adapter_path)
                pick = read_json(pick_file).get('address') or again
                pick_file.unlink(missing_ok=True)
                chosen = next((item for item in found if item['address'] == pick), None)
                if chosen and not busy() and chosen.get('added'):
                    # Its owner told the iPhone to forget the box; the box's half of the pairing is of no use any more
                    # and kept the two from pairing. BlueZ finds it again on its next look round.
                    deadline = attempt_deadline(deadline, time.monotonic(), opened)
                    again, again_until, error = pick, time.monotonic() + AGAIN_SECONDS, ''
                    save_json(status_file, {'phase':'pairing', 'name':chosen['name']})
                    await adapter.call_remove_device(f"{adapter_path}/dev_{pick.replace(':', '_')}")
                elif chosen and not busy():
                    selected, error, again = f"{adapter_path}/dev_{pick.replace(':', '_')}", '', None
                    deadline = attempt_deadline(deadline, time.monotonic(), opened)
                    save_json(status_file, {'phase':'pairing', 'name':chosen['name']})
                    pairing = asyncio.ensure_future(pair(selected))
                elif again is None or time.monotonic() >= again_until:
                    if again:
                        again, error = None, '此 iPhone 已不在附近，请让它停留在「设置 → 蓝牙」。'
                    save_json(status_file, {'phase':'waiting', 'found':found, 'error':error,
                                            'waited':round(time.monotonic() - opened)})
            await asyncio.sleep(1)
        # Stopped on the page, or nobody came.
        save_json(status_file, {'phase':'closed'} if stopped.is_set() else {'phase':'nothing', 'at':int(time.time())})
    finally:
        if pairing and not pairing.done():
            pairing.cancel()
        if discovering:
            try:
                await adapter.call_stop_discovery()
            except Exception:
                pass
        for key,value in previous.items():
            try:
                await props.call_set('org.bluez.Adapter1', key, Variant('b', value))
            except Exception:
                pass
        if registered:
            try:
                await manager.call_unregister_agent(agent_path)
            except Exception:
                pass
        confirm_file.unlink(missing_ok=True)
        pick_file.unlink(missing_ok=True)
        bus.disconnect()
