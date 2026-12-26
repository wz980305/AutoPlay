# Status model

One place for "how is the box doing", with a reason word for every failure, so
that the settings page, LuCI, the health check of an update and the log all say
the same thing (settings_onboarding_audit S2/S7/S13, reliability_audit #13).

Implementation: `scripts/onecloud/status_model.py` (`Status`), filled by
`supervisor_openwrt.py`, written to `/var/run/autoplay/status.json` (tmpfs, on
change only) and served by the settings page at `/status.json`. The receiver
log at `/var/run/autoplay/receiver.log` is the source of the `phone` reasons.

## Shape

```json
{
  "updated": 1761475200,
  "mode": "openwrt", "ssid": "AutoPlay", "home": "http://100.96.0.1:18080/",
  "entries": ["https://autoplay.lan/"], "name": "autoplay.lan",
  "bluetooth":   {"state": "on",       "reason": null, "since": 1761475130},
  "wifi":        {"state": "up",       "reason": null, "since": 1761475125, "ssid": "AutoPlay", "channel": 149, "address": "100.96.0.1"},
  "uplink":      {"state": "offline",  "reason": null, "since": 1761475125},
  "identity":    {"state": "provided", "reason": null, "since": 1761475120},
  "phone":       {"state": "idle",     "reason": null, "since": 1761475120, "active": false},
  "certificate": {"state": "self_signed", "reason": null, "since": 1761475120, "not_after": null},
  "update":      {"state": "current",  "reason": "1.2.0", "since": 1761475120},
  "system":      {"state": "ok",       "reason": null, "since": 1761475140, "temp_c": 61},
  "tesla":       {"state": "on",       "reason": null, "since": 1761475126}
}
```

Every domain is `{state, reason, since, ...extra}`. `since` is the wall-clock
time the state *or the reason* last changed; a page that polls can grey out an
entry whose `since` is far behind `updated`. `reason` is a short machine word
(or `null`); the page maps the words to sentences (`settings_page.BLUETOOTH_TEXT`,
`own_domain.message`), LuCI shows them as they are. The flat keys next to the
domains (`mode`, `ssid`, `home`, `entries`, `name`, `warning`, `own_name`,
`tesla_offline`, `tesla_upstream`, ...) are what the page and the receiver
already read from DashPlay; they stay. `slowed` (since 2026-12-27) is true while
the kernel holds the processor back for heat: the receiver passes it on to the
CarPlay page, where the stutter is seen.

Readers: the settings page, the update's health check, and since 2026-12-27 the
receiver (`BoxFiles.kt`), which makes one short note of it for the CarPlay page
(`BoxNote`). LuCI reads `/var/run/autoplay/network-status.json`: the network's
warning and the certificate's line as this service says them, with their English
under `en` (`supervisor_openwrt.tell_luci`).

## Domains

### bluetooth — the F50's controller and bluetoothd (6a)

| state | reason | meaning |
|---|---|---|
| `starting` | `helper-starting` | `board_zte_f50.py` is bringing up btattach/bluetoothd |
| `starting` | `powering` | waiting for the controller, looked for every 0.25 s for the first 30 s and powered as soon as it is there; after that retries at 10/20/40 s (`retry_in`) |
| `on` | — | powered; the receiver may start |
| `failed` | `adapter-not-powered` | still not powered after three tries; retried every 60 s for ever |
| `failed` | `controller-init-failed` | Marlin3 firmware refused the configuration |
| `failed` | `controller-timeout` | the controller did not come up |
| `failed` | `bluez-missing` | the private BlueZ root is not installed (run `python3 /opt/autoplay/board_zte_f50.py --setup`) |
| `failed` | `rfkill` | the Bluetooth rfkill was not found after hci0 appeared, or unblocking it failed (1.1.0: every bluetooth-type rfkill is unblocked; `rfkill-hard` = hard-blocked) |
| `failed` | `hci-busy` | another program owns the HCI |
| `failed` | `hci-lost` | hci0 vanished (Wi-Fi chip reset); the helper is restarted |
| `failed` | `storage-conflict` | `/var/lib/bluetooth` belongs to something else |
| `failed` | `daemon-exit`, `helper-exit-<code>` | the helper exited; restart with back-off |

Extras: `retry_in` (seconds), `degraded` (true after five failures in ten
minutes; the restart delay is then at its cap). The page shows a red bar with
the sentence for the reason while the state is `failed`.

### wifi — the box's own AP

| state | reason |
|---|---|
| `up` | — (`ssid`, `channel`, `address`) |
| `waiting` | the platform's text, e.g. `Wi-Fi AutoPlay is not up yet` |

The AP is counted down only after three consecutive misses (`supervision.Misses`),
so one slow `ubus` answer does not restart anything.

### uplink — can the box itself reach the internet (SIM)

`online`, `offline`, `unknown`. Derived from the Tesla check plumbing
(`tesla_upstream`). Only informational: the car and the iPhone never depend on
it; DuckDNS and the certificate do.

### identity — the owner's accessory identity

`provided`, `missing` (`files-missing`) or `unusable` (`files-unusable`, since
2026-12-27: the receiver said at its start that it cannot sign with them). Only
the presence of the two files under `identity/offline-mfi/` is checked here;
their contents are never read by the box side. In both failures the receiver
runs without wireless CarPlay and its page says what is missing; the box starts
anew once the files are there, or are other files.

### phone — the paired iPhone (6i)

| state | reason |
|---|---|
| `live` | — : CarPlay is streaming (`active`) |
| `idle` | last bridge word, if any: `page-timeout`, `busy`, `aborted`, `timeout`, `refused`, `not-paired`, `powered-off`, `blocked`, `no-adapter`, `bluez-gone`, `auth-failed`, `unknown` |
| `declined` | — : the owner declined the last invitation on the page |
| `pairing-lost` | `pairing-lost` or `auth-failed` twice in a row: the iPhone forgot the pairing; `phone` is its address (2026-12-27), so the page names it. Adding it again is enough: it is listed under 附近的 iPhone with 「重新配对」 |

The words come from `bt-bridge: reason=<word>` lines that `bridge.py` prints
on failure (`bridge_reasons.py`); the supervisor reads the last five.

### certificate — the viewer's TLS (6f)

| state | reason | page |
|---|---|---|
| `self_signed` | — | no own name (DuckDNS or DNSPod): the JVM self-signs, the car's browser warns once |
| `issuing` | `route` (no default route yet), `dns` (provider or CA does not resolve), `waiting-for-internet`, or — | acme.sh is running, or the readiness probe says the network is not there yet (looked at every 15 s, no back-off spent; 1.1.0 D1) |
| `ok` | — (`not_after`) | |
| `renewing` | — | acme.sh is running for a certificate in the last third of its life (30 days before the end of a 90-day certificate, 21 of a 64-day one, 15 of a 45-day one; `own_domain.renew_margin`) |
| `expiring_soon` | retry reason or — | the renewal is late: a quarter of the renewal time is gone and the old certificate is still the one installed (under 22.5 days of a 90-day certificate, 16 of 64, 11 of 45). Orange bar. Until 1.8.3: under 30 days, which a certificate renewed on time also passed through |
| `expired` | retry reason or — | orange bar: renews when the box is online |
| `failed` | `not-obtained`, or a failure code (1.1.0 D3): `curl<N>` (curl's exit code from acme.sh's log: 6 name lookup, 7 connect, 28 timeout), `timeout` (acme.sh's 600 s cap or openssl hanging), `network`, `certificate` (the issued chain did not verify), `credentials` (the DNS provider refused the domain or the token) and `limit` (too many certificates for this name lately), both since 2026-12-27, `acme` (anything else acme.sh refused) | the settings page turns the code into words (`own_domain.reason_text`); never a message, which could carry the token |

Retries 60/120/300/900 s then hourly; a WAN-up or NTP hotplug event wakes the
maintainer at once (`/var/run/autoplay/wan-up`). Every acme.sh request runs through a
curl shim with `--connect-timeout 10 --max-time 90 --retry 2` (`state/acme/bin/curl`,
1.1.0 D2; acme.sh 3.1.6 itself sends requests without a timeout and stays byte-identical).

acme.sh keeps a renewal time of its own, taken from the CA's renewal window, and answers 2 ("not due") until
then. The box asks from the start of the last third of the certificate's life; an answer of 2 that leaves the
installed certificate as it was is logged as "not due for renewal at the CA yet" and asked again 12 h later or at
the next start. With half of the renewal time gone the box asks with `--force` (ADR-29).

A new certificate is served from the next start on. When the one being served no longer fits (expired, for another
name, or self-signed beside a name of one's own) the receiver is started again with it as soon as no page is connected
(`boxnet.serves_unfit`, `supervisor_openwrt.use_certificate`, ADR-30).

### update — the online update (6e)

`current` (reason = latest version), `available` (reason = version),
`installing` (reason = phase: `starting`, `checking`, `backup`, `downloading`, `installing`, `verifying`
(1.6.4: the new version is in and being checked, up to 4 min), `restoring`), `failed` (reason = message), `check-failed`,
`check-off`. `update.healthy()` — used by the update's own health check and by
`recover()` after a power cut — requires `system` `ok` and `bluetooth` `on`.

### system — the receiver JVM and the board (6b)

| state | reason |
|---|---|
| `starting` | — |
| `ok` | — |
| `restarting` | `receiver-exit-<code>`, `receiver-liveness` (three missed `/api/display` probes), `retry_in` |
| `degraded` | same words; five failures in ten minutes, delay at cap; the page says "程序反复重启" |
| any | `hot` when the SoC is at 95 °C or more (`temp_c`); cleared when it cools |

### tesla — answering the car's connectivity checks (6c)

`on` (DNS entries and the port-80 redirect are in place), `off`, `failed`
(`plumbing: <error>`). The car is never deauthenticated to make it re-check;
the checks are answered as long as the AP is up.

## Rules

- Set, never toggle: a domain is written with its full `(state, reason)`
  every time it is evaluated; `since` moves only when something changed.
- A check that cannot run is a *reason*, not an exception: every periodic
  check runs under `supervision.Guard`, which logs the first failure and
  keeps the loop alive.
- Words are stable: a reason word is an interface for the page, LuCI and the
  log. Add words, do not rename them.
- The file is tmpfs and written on change only (`state.save_json(sync=False)`),
  so polling it costs nothing on the SD card.

## What earns a bar at the top of the box page (1.4.1)

A bar under the title bar - on every category since 1.5.0, when the page took
the layout of the CarPlay page's settings panel (`docs/UI-1.5.0.md`) -
is for a state the owner has to act on, or an error: Bluetooth not starting, the identity missing, a certificate that cannot
be renewed, an expired page, and (1.5.0) the box overheating - only while the
kernel really holds the processor back for heat (a cooling device of the
processor above state 0), not above some temperature of our choosing. Everything else is said where it happened:

- what a button did goes in the footer of its own group (`?m=…&at=phones` or
  `&at=update`): "已邀请，1 分钟内有效…" under the iPhones, a refused
  upgrade under 程序更新;
- a check for updates runs in place: the update group shows a spinner row
  "正在检查更新…" and the page reloads every 2 s until the result row replaces it
  (until 1.4.0 a bar said "正在检查更新，几秒后刷新页面就能看到结果", and the owner
  had to reload by hand). Since 1.5.3 a check gives up as a whole within 60 s
  (`update.CHECK_LIMIT`) and the spinner stays until it has; until then a check
  could run past the spinner's 90 s where GitHub stalled, and the page went back to
  the last result. A page that refreshes also reloads from a script half a second
  after its refresh tag: a browser may take the tag to an address ending in
  `#update` as a scroll;
- an action that leads to its own screen (pairing, removal, upgrade) says
  nothing at all: the screen is the answer;
- with nothing going on a group has no line under it (1.5.0): the standing
  lines ("每天自动检查一次，不会自动安装。", "添加 iPhone 时，请在车机或另一台设备上操作。"
  and the like) are gone, as on the panel. A footer speaks only while something
  is happening: an invitation sent, an upgrade refused or running, Bluetooth
  not ready yet.

An error from any action (`错误：…`) still goes to the top, red.

## Receiver-side tasks noted here

- **`/time` hint for the clock floor (6g).** `clock_floor.py` never lets the
  clock go earlier than the last time seen, but without a SIM the box has no
  second time source. The viewer page already has `Date.now()` and the WebSocket
  to the receiver; a small receiver endpoint (or a line in `/api/display`) that
  exposes the newest client time would let the supervisor call
  `clock_floor.touch()` with a real time. Until then the floor only stops the
  clock from going backwards.
- **`receiver-access.json` in tmpfs.** `run-receiver.py` writes it only on
  change; moving it under `/var/run/autoplay` needs the receiver to read the
  path from an argument.
