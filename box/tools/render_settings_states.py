"""Render the box page (settings_page.SettingsPage) in its states as static HTML, for screenshots and eyeballing.

    python3 box/tools/render_settings_states.py <output dir>

Writes box-<state>.html for: fresh (no identity, no iPhone yet), live (two phones, one in use), live-open (a phone's
row unfolded), pair-waiting, pair-looking (nobody found yet, after 12 s), pair-nothing (nobody found at all), pair-again (one
the box still has paired), pair-confirm (passkey), bt-failed, ask-remove, ask-add and ask-update (the confirmation screens),
checking (a check from the button running in place), invited (a phone being invited, 「正在接入…」 in its row), hot (slowed for
heat), available (an update to install), upgrading, identity (files that cannot be used), no-domain, capsule, notices, diag
(where 「下载诊断记录」 leads in the car) and reset (the factory-reset page). Every one is also written in English, as en-<state>.html (settings_en). Since 1.5.0 the
page has categories: open a file with #net, #update or #more for the other three, and with ?night=1 or ?night=0 for
the colours the CarPlay page would hand over. receiver/web/scripts/ui-shots.mjs photographs them at the Tesla window
shapes. No device, D-Bus or network is touched: the page is given fake status and pairing data.
"""
import json
import sys
import time
import tempfile
from pathlib import Path
from unittest.mock import patch

ROOT = Path(__file__).resolve().parents[2]
OUT = Path(sys.argv[1]) if len(sys.argv) > 1 else ROOT / "out/ui-states"
OUT.mkdir(parents=True, exist_ok=True)
sys.path.insert(0, str(ROOT / "box/scripts/onecloud"))
from settings_page import SettingsPage           # noqa: E402
import settings_en                                # noqa: E402
from status_model import Status                   # noqa: E402
import own_domain                                 # noqa: E402

tmp = tempfile.TemporaryDirectory()
root = Path(tmp.name)
state = root / "state"
(state / "receiver").mkdir(parents=True)
(root / "identity/offline-mfi").mkdir(parents=True)
(root / "version.txt").write_text("1.5.0\n")   # what a release build carries (update.bundled_version)

BASE = dict(mode="openwrt", ssid="AutoPlay-5G", home="http://100.96.0.1:18080/", identity=True,
            entries=["https://car.example.com/", "https://100.96.0.2/"], name="car.example.com",
            own_name="car.example.com", version="1.3.0")
PHONES = {"02:00:00:00:00:01": "小王的 iPhone", "02:00:00:00:00:02": "家人的 iPhone"}
LIVE = {"bluetooth": ("on", None), "identity": ("provided", None), "phone": ("live", None),
        "certificate": ("ok", None, {"not_after": "2027-01-28"}), "uplink": ("online", None)}


def make(fields, devices=None, presence=None, pair=None, cert=None, query="", update_check=None, checking=False,
         thermal=({"soc": 58, "nr": 47, "chg": 41}, {}), joining=None):
    status = Status(clock=lambda: 1_793_600_000, **{**BASE, **fields})
    for domain, value in (cert or {}).items():
        status.set(domain, *value[:2], **(value[2] if len(value) > 2 else {}))
    page = SettingsPage(state, status.snapshot, lambda reason: None, lambda: [], root=root, thermal=lambda: thermal)
    page.pairing.devices = lambda: devices or {}
    page.pairing.presence = lambda: presence or {}
    page.pairing.joining = lambda: joining
    page.check_stale = lambda found: False   # a static file: opening 更新 must not post a check (live pages do)
    if pair:
        page.pairing.status = lambda: pair
    if checking:
        page.checking.set()
        page.check_started = time.monotonic()
    check = state / "update-check.json"
    if update_check is not None:
        check.write_text(json.dumps(update_check))
    try:
        with patch.object(own_domain, "message", lambda s, n: "证书有效期至 2027-01-28"):
            if query.startswith("reset"):
                return page.render_reset(query.partition("?")[2])
            if query == "diag":
                return page.render_diag()
            return page.render(query, "car.example.com:18080")
    finally:
        if update_check is not None:
            check.unlink()


def unfold(html, index):
    """Open the index-th <details> of a rendered page (the actions of a phone that is not in use)."""
    at = -1
    for _ in range(index + 1):
        at = html.find("<details>", at + 1)
        assert at >= 0, "no such row to unfold"
    return html[:at] + "<details open>" + html[at + len("<details>"):]


states = {
    "fresh": make({"identity": False}, cert={"bluetooth": ("on", None), "identity": ("missing", None),
                                            "certificate": ("issuing", "route")}),
    "live": make({}, devices=PHONES, presence={"active": "02:00:00:00:00:01", "last_phone": "02:00:00:00:00:02"},
                 cert={**LIVE, "update": ("available", None, {"version": "1.4.0"})}),
    "pair-waiting": make({}, pair={"phase": "waiting", "found": [{"address": "02:00:00:00:00:03", "name": "iPhone 15 Pro"}], "error": ""},
                         cert={"bluetooth": ("on", None), "identity": ("provided", None)}),
    "pair-confirm": make({}, pair={"phase": "confirm", "name": "iPhone 15 Pro", "passkey": "482913", "request_id": "r1"},
                         cert={"bluetooth": ("on", None), "identity": ("provided", None)}),
    "bt-failed": make({}, devices={"02:00:00:00:00:01": "小王的 iPhone"},
                      cert={"bluetooth": ("failed", "controller-init-failed", {"retry_in": 60}), "identity": ("provided", None),
                            "certificate": ("expiring_soon", None, {"not_after": "2026-11-20"}), "uplink": ("offline", None)}),
    "ask-remove": make({}, devices=PHONES, presence={"active": "02:00:00:00:00:01"}, cert=LIVE,
                       query="ask=remove&phone=02%3A00%3A00%3A00%3A00%3A02"),
}
ONE = {"02:00:00:00:00:01": "小王的 iPhone"}
states["checking"] = make({}, devices=ONE, presence={"active": "02:00:00:00:00:01"}, cert=LIVE, checking=True)
states["invited"] = make({}, devices=PHONES, presence={"last_phone": "02:00:00:00:00:02"}, cert=LIVE,
                         joining="02:00:00:00:00:02",
                         update_check={"available": False, "online": True, "latest": "1.5.0", "current": "1.5.0",
                                       "checked_at": 1_793_500_000})
states["live-open"] = unfold(make({}, devices=PHONES, presence={"active": "02:00:00:00:00:01", "last_phone": "02:00:00:00:00:02"},
                                  cert=LIVE), 0)
# 1.5.0: the box in a parked car in the sun, the kernel holding the processor back.
states["hot"] = make({}, devices=ONE, presence={"active": "02:00:00:00:00:01"}, cert=LIVE,
                     thermal=({"soc": 74, "nr": 61, "chg": 52}, {"cpufreq-0": "2/9", "cpufreq-1": "3/9"}))
NOTES = ("车辆定位的坐标系新增「自动」并设为默认：在中国大陆自动按 GCJ-02 换算。盒子网页重新排版，和投屏页的\n"
         "「AutoPlay」一个样子；过热降速时提醒。\n\n- 细节……")
states["available"] = make({}, devices=PHONES, presence={"last_phone": "02:00:00:00:00:02"}, cert=LIVE,
                           update_check={"available": True, "online": True, "latest": "1.5.1", "current": "1.5.0",
                                         "checked_at": 1_793_500_000, "notes": NOTES})
states["reset"] = make({}, query="reset")
# 1.6.0: the notices as a title and a line; 1.6.2: what an action could not do, as a capsule at the page's foot.
states["capsule"] = make({}, devices=ONE, presence={"active": "02:00:00:00:00:01"}, cert=LIVE,
                       query="m=错误：CarPlay 正在使用中，请先断开再添加 iPhone。")
states["notices"] = make({"warning": "特斯拉不支持信道 52：请将 AutoPlay 热点改为信道 149 或 36，国家代码选 CN。", "tesla_upstream": "offline"},
                         devices=ONE, cert={"bluetooth": ("failed", "hci-busy"), "identity": ("provided", None),
                                            "phone": ("pairing-lost", None), "uplink": ("online", None),
                                            "certificate": ("ok", None, {"not_after": "2027-01-28"})})
# 2026-12-27: what the two kinds of CarPlay in use are asked before they end it, a search that found nobody (yet), an
# iPhone the box still has paired, identity files that cannot be used, no name of its own, an upgrade under way.
IN_USE = dict(devices=PHONES, presence={"active": "02:00:00:00:00:01"}, cert=LIVE)
READY = {"bluetooth": ("on", None), "identity": ("provided", None)}
states["diag"] = make({}, query="diag")
states["ask-add"] = make({}, **IN_USE, query="ask=add")
states["ask-update"] = make({}, **IN_USE, query="ask=update")
states["pair-looking"] = make({}, pair={"phase": "waiting", "found": [], "error": "", "waited": 14}, cert=READY)
states["pair-nothing"] = make({}, pair={"phase": "nothing"}, cert=READY)
states["pair-again"] = make({}, devices=ONE, pair={"phase": "waiting", "error": "配对已取消或超时：请再点一次 iPhone 的名称。", "found": [
    {"address": "02:00:00:00:00:01", "name": "小王的 iPhone", "added": True}, {"address": "02:00:00:00:00:03", "name": "iPhone 15 Pro"}]}, cert=READY)
states["identity"] = make({}, devices=ONE, cert={"bluetooth": ("on", None), "identity": ("unusable", None), "uplink": ("online", None)})
states["no-domain"] = make({"own_name": None, "entries": ["https://100.96.0.2/"], "name": "autoplay.lan"}, devices=ONE, cert=LIVE)
(state / "update-status.json").write_text(json.dumps({"phase": "downloading", "message": "正在下载 1.5.1，共 17 MB", "progress": 0.42,
                                                       "at": int(time.time())}))
states["upgrading"] = make({}, devices=PHONES, cert=LIVE)
(state / "update-status.json").unlink()
for name, html in states.items():
    (OUT / f"box-{name}.html").write_text(html)
    (OUT / f"en-{name}.html").write_text(settings_en.english(html))
    print(f"wrote {OUT / f'box-{name}.html'} ({len(html)} bytes)")
