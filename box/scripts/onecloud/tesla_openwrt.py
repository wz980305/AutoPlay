"""F50 Tesla connectivity checks, answered for as long as the box runs. Own only selected DNS/DHCP fields and
one nft table.

A separate LAN address routes port 80 to SettingsPage without changing uhttpd. The original UCI values are
journalled before changes and restored on exit/restart. Since 2026-10-25 the LAN never flips with the SIM's
signal (tesla_only_box_delta.md D4, R3): only the upstream probe's status text changes. The own name
(DuckDNS or autoplay.lan) is answered here too, by one address= record (D2).

Since 1.6.8 the Tesla opens https://<name>/ and shows the name alone: the same table leads port 443 to the CarPlay
page (page_rules). Since 1.6.9 that is on the alias, AutoPlay's own address, and the own name is answered with the
alias: the router's address (100.96.0.1) is left exactly as OpenWrt has it, LuCI on 80 and 443 included.
"""
import ipaddress
import json
from pathlib import Path
import socket
import subprocess
import threading

import state as state_files
import tesla_checks
import viewer_port

TABLE = 'autoplay_tesla_checks'
# Any one answering means the upstream works. A Chinese SIM may drop 1.1.1.1:443 and 8.8.8.8:443 while the
# rest of the internet works (F50, 2026-10-15), so domestic resolvers come first.
PROBES = (('223.5.5.5', 443), ('1.12.12.12', 443), ('1.1.1.1', 443))
# Background upstream probe interval; the LAN never waits for it.
PROBE_EVERY = 10


def offline_fields(sections, network, host, own_name, own_on_alias=False):
    """UCI field map; refuse ambiguous multi-dnsmasq layouts rather than modify another LAN. own_on_alias: the own
    name is answered with the alias, where page_rules() leads 443 to the CarPlay page (1.6.9); else with the
    router's address, as before 1.6.8 (the page then has its port in the address)."""
    dns = [key for key, value in sections.items() if value.get('.type') == 'dnsmasq']
    lan = [key for key, value in sections.items()
           if value.get('.type') == 'dhcp' and value.get('interface') == network]
    if len(dns) != 1 or len(lan) != 1:
        raise ValueError('联网检查需要一个明确的 LAN DHCP 和 dnsmasq 实例')
    address = ipaddress.ip_interface(host)
    alias = str(address.network.network_address + 2)
    if alias == str(address.ip):
        raise ValueError('联网检查别名地址已被 LAN 使用')
    entries = [f'/{name}/{alias}' for name in tesla_checks.TESLA_CHECK_NAMES]
    if own_name:
        entries.append(f'/{own_name}/{alias if own_on_alias else address.ip}')
    # Preserve unrelated DHCP options, replacing only router and DNS. The box is the router: Teslas left a network
    # without a default route ~30 s after joining (two N1 users, 2026-10-16), as supervisor.hotspot_router.
    existing = sections[lan[0]].get('dhcp_option', [])
    existing = [existing] if isinstance(existing, str) else existing
    dhcp = [v for v in existing if v.split(',', 1)[0] not in ('3', '6')]
    # Only the check names are answered here; the upstream (server/resolvfile/noresolv) stays as it was,
    # so the internet for everything else keeps working and only disappears when the 4G itself does.
    fields = {f'{dns[0]}.address': entries,
              f'{dns[0]}.logqueries': '1', f'{dns[0]}.logfacility': None,
              f'{lan[0]}.dhcp_option': dhcp + [f'3,{address.ip}', f'6,{address.ip}']}
    return alias, fields


def redirect_rules(device, alias, port):
    if not device or any(c not in 'abcdefghijklmnopqrstuvwxyzABCDEFGHIJKLMNOPQRSTUVWXYZ0123456789_.-' for c in device):
        raise ValueError('Invalid LAN device')
    ipaddress.IPv4Address(alias)
    if not 1024 <= int(port) <= 65535:
        raise ValueError('Invalid settings port')
    return (f'add table ip {TABLE}\n'
            f'add chain ip {TABLE} inbound {{ type nat hook prerouting priority -101; policy accept; }}\n'
            f'add rule ip {TABLE} inbound iifname "{device}" ip daddr {alias} tcp dport 80 redirect to :{port}\n')


def page_rules(device, alias, viewer):
    """The CarPlay page without a port in its address (the owner, 2026-11-16: the address bar should show the name
    alone). A browser leaves the port out only when it is the scheme's own, 443. On the router's address uhttpd
    (LuCI) holds 443; 1.6.8 led that one to the page, and one address meant two things (http LuCI, https CarPlay).
    Since 1.6.9 (the owner, 2026-11-18: no mixing, as little change to the router as can be) it is the alias's 443,
    AutoPlay's own address, which already answers the Tesla's checks on port 80; the own name points there
    (offline_fields). uhttpd is not touched and the viewer keeps its own port. Added to redirect_rules()'s table:
    from the LAN only, gone with the table."""
    if not device or any(c not in 'abcdefghijklmnopqrstuvwxyzABCDEFGHIJKLMNOPQRSTUVWXYZ0123456789_.-' for c in device):
        raise ValueError('Invalid LAN device')
    ipaddress.IPv4Address(alias)
    if not viewer_port.valid(viewer):
        raise ValueError('Invalid viewer port')
    return (f'add rule ip {TABLE} inbound iifname "{device}" ip daddr {alias} tcp dport 443 '
            f'redirect to :{int(viewer)}\n')


def has_address(listing, address):
    """Whether `ip -4 -o addr show dev <device>` lists address (as a /32 or with any other prefix)."""
    for line in (listing or '').splitlines():
        fields = line.split()
        if len(fields) >= 4 and fields[2] == 'inet' and fields[3].split('/')[0] == address:
            return True
    return False


def wan_available(run=subprocess.run, connect=socket.create_connection):
    """Probe from an up, non-LAN interface with a default route; bypass our offline DNS.
    TCP success proves an upstream path, not the availability of each Tesla service.
    """
    try:
        data = json.loads(run(['ubus', 'call', 'network.interface', 'dump'],
                              capture_output=True, text=True, timeout=5).stdout)
        for item in data.get('interface', []):
            if not item.get('up') or item.get('interface') in ('lan', 'loopback', 'tailscale'):
                continue
            if not any(r.get('target') == '0.0.0.0' and r.get('mask') == 0 for r in item.get('route', [])):
                continue
            for address in item.get('ipv4-address', []):
                for target in PROBES:
                    try:
                        with connect(target, timeout=2, source_address=(address['address'], 0)):
                            return True
                    except OSError:
                        pass
    except (OSError, ValueError, subprocess.SubprocessError):
        pass
    return False


class OfflineChecks:
    def __init__(self, state, run=subprocess.run, platform=None):
        self.path = Path(state) / 'tesla-dhcp-before.json'
        self.run = run
        self.active = False
        self.wanted = None
        self.platform = platform
        self.query_process = None
        self.query_error = None
        self.upstream = None
        self.probe_stop = threading.Event()
        self.probe_thread = None
        self.page_host = None   # the alias, when https://<name>/ leads to the CarPlay page (page_rules is in place)
        self.page_note = None   # why it does not
        self.plumbing = None    # (device, alias, settings port, viewer port) while the checks are answered: keep()

    def start_query_log(self):
        if self.platform is None or self.query_process is not None and self.query_process.poll() is None:
            return
        self.platform.stop_child('tesla-dns-log')
        try:
            target = self.path.parent / 'diag/tesla-dns.log'
            target.parent.mkdir(mode=0o700, parents=True, exist_ok=True)
            # ubox logread -S takes KiB despite its usage text saying bytes.
            # Native rotation keeps one .old file; both files are created 0600.
            self.query_process = self.platform.start('tesla-dns-log',
                ['logread', '-f', '-e', 'dnsmasq', '-F', str(target), '-S', '1024'])
            self.query_error = None
        except OSError as error:
            self.query_process = None
            self.query_error = type(error).__name__

    def stop_query_log(self):
        if self.platform is not None:
            self.platform.stop_child('tesla-dns-log')
        self.query_process = None

    def command(self, argv, check=True, **kwargs):
        return self.run(argv, capture_output=True, text=True, timeout=20, check=check, **kwargs)

    def sections(self):
        return json.loads(self.command(['ubus', 'call', 'uci', 'get', '{"config":"dhcp"}']).stdout)['values']

    def write_fields(self, fields):
        for key, value in fields.items():
            self.command(['uci', '-q', 'delete', 'dhcp.' + key], check=False)
            if isinstance(value, list):
                for entry in value:
                    self.command(['uci', 'add_list', f'dhcp.{key}={entry}'])
            elif value is not None:
                self.command(['uci', 'set', f'dhcp.{key}={value}'])
        self.command(['uci', 'commit', 'dhcp'])
        self.command(['/etc/init.d/dnsmasq', 'restart'])

    @property
    def bare(self):
        """https://<name>/ and https://<alias>/ lead to the CarPlay page: the address needs no port."""
        return self.page_host is not None

    def lead_to_page(self, network, alias, viewer):
        """page_rules(), after the checks' own rule and never in its way: a Tesla needs its checks answered to stay
        on the Wi-Fi; an address with a port in it only looks worse."""
        self.page_host, self.page_note = None, None
        if viewer is None:
            return
        try:
            self.command(['nft', '-f', '-'], input=page_rules(network['device'], alias, viewer))
            self.page_host = alias
        except Exception as error:   # noqa: BLE001 - whatever it is, the checks stay
            self.page_note = type(error).__name__ + ': ' + str(error)[:120]

    def restore(self):
        self.stop_probe()
        self.stop_query_log()
        self.page_host = None
        self.plumbing = None
        if not self.path.exists():
            return
        saved = json.loads(self.path.read_text())
        # Remove our network plumbing even if it was only partly installed.
        self.command(['nft', 'delete', 'table', 'ip', TABLE], check=False)
        self.command(['ip', 'addr', 'del', saved['alias'] + '/32', 'dev', saved['device']], check=False)
        self.write_fields(saved['before'])
        self.path.unlink()
        self.active = False

    def enable(self, network, own_name, port, viewer=None):
        sections = self.sections()
        alias, fields = offline_fields(sections, network['network'], str(network['address']), own_name)
        before = {key: sections[key.split('.')[0]].get(key.split('.')[1]) for key in fields}
        # A journal still here was not put back (restore failed at the start): it has the owner's values, the
        # configuration read just now has ours.
        before.update((state_files.load_json(self.path, None) or {}).get('before', {}))
        state_files.save_json(self.path, {'before': before, 'alias': alias, 'device': network['device']})
        try:
            self.command(['ip', 'addr', 'add', alias + '/32', 'dev', network['device']])
            self.command(['nft', '-f', '-'], input=redirect_rules(network['device'], alias, port))
            self.lead_to_page(network, alias, viewer)
            if self.bare:   # the same fields, the own name answered with the alias (journalled above all the same)
                fields = offline_fields(sections, network['network'], str(network['address']), own_name, True)[1]
            self.start_query_log()
            self.write_fields(fields)
            self.active = True
            self.plumbing = (network['device'], alias, port, viewer)
            self.start_probe()
        except Exception:
            self.restore()
            raise

    def keep(self):
        """The alias address and the rules are still there; what is gone is put back. Returns what was, for the log.

        Both are made once, at the start, and only this service knows of them. netifd clears a device's addresses
        when it brings the LAN up again (a network restart, a LAN setting applied in LuCI), and a flushed ruleset
        takes the table: the Tesla's checks then went unanswered, and since 1.6.9 the address without a port led
        nowhere, until the service was next started (review 2026-11-22). Asked every 10 s by the supervisor; a
        check that cannot be made changes nothing."""
        if not self.active or not self.plumbing:
            return []
        device, alias, port, viewer = self.plumbing
        back = []
        listed = self.command(['ip', '-4', '-o', 'addr', 'show', 'dev', device], check=False)
        if listed.returncode == 0 and not has_address(listed.stdout, alias):
            self.command(['ip', 'addr', 'add', alias + '/32', 'dev', device])
            back.append('address')
        table = self.command(['nft', 'list', 'table', 'ip', TABLE], check=False)
        if table.returncode != 0 and 'No such file' in (table.stderr or ''):
            self.command(['nft', '-f', '-'], input=redirect_rules(device, alias, port))
            back.append('rules')
            if self.page_host:
                self.command(['nft', '-f', '-'], input=page_rules(device, alias, viewer))
        return back

    def start_probe(self):
        if self.probe_thread is not None and self.probe_thread.is_alive():
            return
        self.probe_stop.clear()
        self.probe_thread = threading.Thread(target=self._probe, name='tesla-upstream', daemon=True)
        self.probe_thread.start()

    def _probe(self):
        while not self.probe_stop.is_set():
            self.upstream = wan_available(self.run)
            if self.probe_stop.wait(PROBE_EVERY):
                break

    def stop_probe(self):
        self.probe_stop.set()
        self.probe_thread = None
        self.upstream = None

    def start(self, network, own_name, port, status, viewer=None):
        """Answer the checks from now on (always wanted: D4). CarPlay must keep running even if the Tesla
        plumbing cannot be built, so a failure only becomes a status reason (reliability work 6c). viewer: the
        CarPlay page's port, for the address without one (self.page_host says whether and where that is)."""
        self.wanted = True
        try:
            if not self.active:
                self.enable(network, own_name, int(port), viewer)
        except Exception as error:
            self.active = False
            status['tesla_error'] = type(error).__name__ + ': ' + str(error)
        else:
            status.pop('tesla_error', None)
        self.refresh(status)

    def refresh(self, status, online=None):
        """The status fields: whether the checks are answered, the query log, and the upstream probe's verdict."""
        status['tesla_offline'] = self.active
        if self.active:
            self.start_query_log()  # a failed logger retries without interrupting CarPlay
        status['tesla_dns_log'] = ('error: ' + self.query_error if self.query_error else
                                   'recording' if self.query_process is not None and self.query_process.poll() is None else 'stopped')
        if online is not None:
            self.upstream = bool(online)
        state = self.upstream
        status['tesla_upstream'] = 'unknown' if state is None else ('online' if state else 'offline')
        status['tesla_internet'] = (
            '上游状态检测中；局域网 CarPlay 正常。' if state is None else
            '上游在线；特斯拉自带音乐、地图可以上网。' if state else
            '上游不可用（没有 4G 信号）；局域网 CarPlay 正常；特斯拉自带音乐、地图不能上网。')
        return False
