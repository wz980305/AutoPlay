"""The box page in English (settings_en): nothing the page can say stays in Chinese, and names stay what they are."""
import ast
import http.client
import ipaddress
from pathlib import Path
import re
import subprocess
import sys
import tempfile
import unittest
from unittest.mock import patch
import urllib.parse

ROOT = Path(__file__).resolve().parents[2]
CODE = ROOT / 'scripts/onecloud'
sys.path.insert(0, str(CODE))
import own_domain
import settings_en as en
import settings_ui as ui
import supervisor_openwrt
from settings_page import BLUETOOTH_TEXT, SettingsPage, check_failure, upgrade_failure
from status_model import Status

# The programs whose words reach the page.
SPEAKS = ("settings_page.py", "settings_ui.py", "pairing_window.py", "own_domain.py", "update.py", "supervisor_openwrt.py",
          "tesla_openwrt.py")
# Chinese in them that no page shows: words another message is recognised by, pieces of a sentence that is checked as a
# whole below (WHOLE), a form's rules (LuCI has its own), a command's answer in a terminal, and tesla_internet, which is
# for the diagnostics.
NOT_SHOWN = re.compile(r"X，X。|；|。CarPlay 不受影响。|.*输入「X」.*|签名|下载失败.*|格式不认识|更新清单的签名.*|已停止|已忽略|错误：|，请|无法启动升级：?|并删除认证文件|，新证书.*|"
                       r"）(。网络恢复后再试.*)?|：X 秒内没有拿到更新清单|X 的发布文件里没有|X 的 X|升级计划不成立：|此次升级会改动.*涉及：|"
                       r"接收端 X，蓝牙 X|原来的版本也未能正常启动，|；退回：|检查更新失败：X|"
                       r"DuckDNS 子域名只能.*|域名格式不对.*|DuckDNS token 格式不对.*|DNSPod (ID|Token) 格式不对.*|"
                       r"这台盒子的系统没有 mu300-user-packages.*|已登记.*|没有登记.*|mu300-user-packages keep 没有成功：|上游.*局域网 CarPlay 正常.*|上游在线.*")
WHOLE = ["确认词不正确，请输入「重置」。", "车机会提示不安全。此域名近期申请的证书过多，请过几天再看，盒子会自动重试。",
         "DNS 服务商未接受域名或 Token，请在 OpenWrt 后台核对。", "RuntimeError: 联网检查别名地址已被 LAN 使用。CarPlay 不受影响。",
         "升级计划不成立：ERROR: unable to select packages",
         "此次升级会改动内核或系统蓝牙，已停止，请按安装说明手动升级。涉及：kernel、bluez-daemon",
         "无法启动升级：退出码 2", "1.8.5 的发布文件里没有 aarch64_generic 的 autoplay-jre-21.apk",
         "CarPlay 不受影响，车机自带的音乐、地图无法联网。", "新版本未能正常启动，正在退回原来的版本", "新版本未能正常启动，已退回 1.8.4",
         "安装软件包时出错，退回也未成功：请按安装说明用电脑恢复，数据备份在 /opt/autoplay-backup.tar.gz",
         "此版本改动了系统，无法在线升级 1.9.0：请按安装说明手动升级", "此版本改动了系统，需要按发布说明手动升级。",
         "上次升级到 1.8.5 时断电，已退回 1.8.4", "升级出错：OSError: [Errno 28] No space left on device"]


def chinese(path):
    """(line, text) for every string of a program with Chinese in it; what an f-string fills in is an X. No docstrings."""
    tree = ast.parse(path.read_text())
    skip = set()
    for node in ast.walk(tree):
        if isinstance(node, (ast.Module, ast.FunctionDef, ast.ClassDef)) and node.body and isinstance(node.body[0], ast.Expr):
            skip.add(id(node.body[0].value))
        if isinstance(node, ast.JoinedStr):
            skip.update(id(inner) for inner in ast.walk(node) if inner is not node)
    for node in ast.walk(tree):
        if id(node) in skip:
            continue
        text = ("".join(v.value if isinstance(v, ast.Constant) else "X" for v in node.values) if isinstance(node, ast.JoinedStr)
                else node.value if isinstance(node, ast.Constant) and isinstance(node.value, str) else "")
        if en.HAN.search(text) and "@media" not in text:   # not the style sheet
            yield node.lineno, text


def left(text):
    """What stays in Chinese of a text: said as one line (a row, a capsule), or as a notice's title and line."""
    if "<" in text:
        return "".join(en.HAN.findall(en.english(text)))
    whole = "".join(en.HAN.findall(en.say(text)))
    notice = "".join(en.HAN.findall("".join(en.say(part) for part in ui.parts(text))))
    return min(whole, notice, key=len)


class EveryTextTests(unittest.TestCase):
    def test_nothing_the_page_says_stays_in_chinese(self):
        for name in SPEAKS:
            for line, text in chinese(CODE / name):
                if NOT_SHOWN.fullmatch(text.strip()):
                    continue
                self.assertFalse(left(text), f"{name}:{line}: no English in settings_en: {text[:120]}")

    def test_the_sentences_put_together_while_it_runs(self):
        for text in WHOLE:
            self.assertFalse(en.HAN.search(en.say(text)), f"{text} -> {en.say(text)}")
        self.assertEqual(en.say("新版本未能正常启动，已退回 1.8.4"), "The new version didn’t start properly. The box is back on 1.8.4")
        for failure in ("下载失败（https://x 超时）。网络恢复后再试", "更新清单的签名不对，已忽略（x）", "更新清单格式不认识：请先手动升级到较新的版本", "x"):
            for said in (check_failure(failure), upgrade_failure(failure)):
                self.assertFalse(en.HAN.search(en.say(said)), said)
        for title, line in BLUETOOTH_TEXT.values():
            self.assertFalse(en.HAN.search(en.say(title) + en.say(line)), title)

    def test_the_certificate_s_line_in_every_phase(self):
        with tempfile.TemporaryDirectory() as tmp:
            state = Path(tmp)
            for phase in ("issuing", "renewing", "waiting", "retry", None):
                for reason in ("route", "dns", "timeout", "curl28", "network", "certificate", "credentials", "limit", "acme"):
                    for record in (None, "blocked", "failed", "refused"):
                        with patch.object(own_domain, "read_status", lambda s: {"name": "car.example.com", "phase": phase,
                                                                                "reason": reason, "record": record}):
                            line = own_domain.message(state, "car.example.com")
                        self.assertFalse(en.HAN.search(en.say(line)), line)
            with patch.object(own_domain, "end_date", lambda s: "2027-01-28"), patch.object(own_domain, "certificate_for", lambda *a: True):
                for unfit in (True, False):
                    with patch.object(own_domain, "serving", lambda s: False), patch.object(own_domain.boxnet, "serves_unfit", lambda s: unfit):
                        line = own_domain.message(state, "car.example.com")
                    self.assertFalse(en.HAN.search(en.say(line)), line)
        self.assertEqual(en.say("证书暂未申请到：DNS 服务商未接受域名或 Token。请在 OpenWrt 后台核对"),
                         "There is no certificate yet. The DNS provider didn’t accept the domain or the token. Check both in OpenWrt")

    def test_the_network_s_warnings(self):
        reasons = ("no Wi-Fi network is switched on", "Wi-Fi AutoPlay is not up yet", "no Wi-Fi network with a password type an iPhone takes",
                   "network lan for Wi-Fi AutoPlay has no IPv4 address yet", "Wi-Fi AutoPlay has no channel yet")
        self.assertEqual(len(reasons), len(supervisor_openwrt.WAITING_REASONS))
        for warning in (supervisor_openwrt.lan_warning(ipaddress.ip_interface("192.168.1.1/24")), supervisor_openwrt.channel_warning(52),
                        supervisor_openwrt.channel_warning(6), *map(supervisor_openwrt.waiting_warning, reasons)):
            self.assertTrue(en.HAN.search(warning), warning)
            for part in filter(None, warning.split("；")):
                html = en.english(ui.banner(part, "bad"))
                self.assertFalse(en.HAN.search(html), html)

    def test_the_rules_for_english_copy(self):
        # The owner's: no colons, no semicolons, no middle dots, no long dashes; the curly apostrophe of the CarPlay page.
        for chinese_text, text in list(en.TEXT.items()) + [(p.pattern, words) for p, words in en.PATTERNS if p.pattern != r"(\w+): (.+)"]:
            self.assertFalse(re.search(r"[;·•—–']|:(?!//)", text.replace("--", "")), f"{chinese_text}: {text}")

    def test_the_same_words_as_the_carplay_page(self):
        source = (ROOT.parent / "receiver/web/src/i18n.ts").read_text()
        pairs = dict(re.findall(r"\['((?:[^'\\]|\\.)*)', '((?:[^'\\]|\\.)*)'\]", source))
        both = {text for text in pairs if text in en.TEXT}
        self.assertGreater(len(both), 5)
        for text in both:
            self.assertEqual(en.TEXT[text], pairs[text], text)


class LanguageTests(unittest.TestCase):
    def test_which_language(self):
        say = en.language
        self.assertEqual(say(), "zh", "a browser that names none")
        self.assertEqual(say(accept="zh-CN,zh;q=0.9,en;q=0.8"), "zh")
        self.assertEqual(say(accept="en-US,en;q=0.9,zh;q=0.8"), "en")
        self.assertEqual(say(accept="de-DE"), "en", "as on the CarPlay page")
        self.assertEqual(say(cookie="autoplay-lang=zh", accept="en-US"), "zh", "what the CarPlay page is in")
        self.assertEqual(say("night=1&lang=en&from=page", "a=b; autoplay-lang=zh", "zh-CN"), "en", "handed over just now")
        self.assertEqual(say("lang=xx", "xautoplay-lang=en", "zh"), "zh")
        self.assertIsNone(en.keep("m=1"))
        self.assertTrue(en.keep("from=page&lang=en").startswith("autoplay-lang=en; Path=/;"))

    def test_names_stay_what_they_are(self):
        # An iPhone may be called what the page calls the box.
        html = en.english(ui.page("AutoPlay 设置", ui.phone_rows({"02:00:00:00:00:01": "盒子", "02:00:00:00:00:02": "小王的 iPhone"},
                                                             None, None, "n") + ui.chain(("on", "小王家", "AutoPlay 热点"), ("off", "iPhone", "未添加"))))
        self.assertIn("<b translate=no>盒子</b>", html)
        self.assertIn("<b translate=no>小王的 iPhone</b>", html)
        self.assertIn(">小王家</div><div class=state>AutoPlay hotspot</div>", html)
        self.assertIn("<div class=name>Box</div><div class=state>Running</div>", html)
        self.assertIn("<html lang=en>", html)
        self.assertEqual(en.say("「小王的 iPhone」已不再与此盒子配对"), "“小王的 iPhone” is no longer paired with this box")

    def test_a_release_s_notes_are_in_chinese_and_left_out(self):
        html = en.english('<div class="cell tall"><span class=main><b>有新版本 1.9.0</b><span class=clamp>设置页支持英文。</span></span></div>')
        self.assertIn("Version 1.9.0 is available", html)
        self.assertNotIn("clamp", html)


class EveryStateTests(unittest.TestCase):
    def test_every_state_of_the_page_reads_in_english(self):
        with tempfile.TemporaryDirectory() as tmp:
            subprocess.run([sys.executable, str(ROOT / "tools/render_settings_states.py"), tmp], check=True, capture_output=True, timeout=120)
            files = sorted(Path(tmp).glob("box-*.html"))
            self.assertGreater(len(files), 15)
            for file in files:
                html = en.english(file.read_text())
                body = re.sub(r"<script\b.*?</script>|<style\b.*?</style>|<(\w+)[^>]* translate=no>[^<]*</\1>", "", html, flags=re.S)
                body = re.sub(r'aria-label="[^"]*"', "", body) if "小王" in body or "家人" in body else body
                body = re.sub(r"“[^”]*”", "", body)   # a name in a sentence
                left = en.HAN.findall(body)
                self.assertFalse(left, f"{file.name}: {''.join(left)[:60]}")


class OverHttpTests(unittest.TestCase):
    def setUp(self):
        self.tmp = tempfile.TemporaryDirectory()
        self.addCleanup(self.tmp.cleanup)
        root = Path(self.tmp.name)
        (root / "state").mkdir()
        status = Status(ssid="AutoPlay", home="http://100.96.0.1:18080/")
        self.page = SettingsPage(root / "state", status.snapshot, lambda reason: None, lambda: [], root=root)
        self.page.pairing.devices = lambda: {}
        self.page.start(0)
        self.addCleanup(self.page.stop)
        self.port = self.page.server.server_address[1]

    def ask(self, method, path, body=None, **headers):
        connection = http.client.HTTPConnection("127.0.0.1", self.port, timeout=5)
        self.addCleanup(connection.close)
        connection.request(method, path, body, {"Host": f"127.0.0.1:{self.port}", "Content-Type": "application/x-www-form-urlencoded",
                                                **{k.replace("_", "-"): v for k, v in headers.items()}})
        reply = connection.getresponse()
        return reply, reply.read().decode()

    def test_the_page_comes_in_the_language_of_the_carplay_page(self):
        reply, html = self.ask("GET", "/")
        self.assertIn("<h1>AutoPlay 设置</h1>", html)
        self.assertIsNone(reply.getheader("Set-Cookie"))
        reply, html = self.ask("GET", "/?night=0&from=panel&lang=en", Accept_Language="zh-CN")
        self.assertIn("<h1>AutoPlay settings</h1>", html)
        kept = reply.getheader("Set-Cookie").split(";")[0]
        self.assertEqual(kept, "autoplay-lang=en")
        for path in ("/", "/reset", "/nothing-here"):
            _, html = self.ask("GET", path, Cookie=kept, Accept_Language="zh-CN")
            self.assertIn("<html lang=en>", html, path)
        # The mark an open page compares is the same in both languages: it asks without saying which it is in.
        mark = re.search(r'data-now="(\w+)"', self.ask("GET", "/", Cookie=kept)[1]).group(1)
        self.assertEqual(self.ask("GET", "/now")[1], mark)

    def test_the_icon(self):
        """Neither page named one (ADR-29): every visit asked for /favicon.ico, and a favourite had no picture."""
        import settings_page
        _, html = self.ask("GET", "/")
        self.assertIn("<link rel=icon type=image/png sizes=180x180 href=/icon.png>", html)
        self.assertEqual(self.ask("GET", "/icon.png")[0].status, 404, "a tree without the page's build")
        icon = self.page.root / settings_page.ICON
        icon.parent.mkdir(parents=True)
        icon.write_bytes(b"png")
        reply, body = self.ask("GET", "/icon.png")
        self.assertEqual((reply.status, reply.getheader("Content-Type"), body), (200, "image/png", "png"))
        copies = {(ROOT / "assets/autoplay-icon.png").read_bytes(), (ROOT.parent / "receiver/web/public/icon.png").read_bytes(),
                  (ROOT.parent / "receiver/server/src/main/resources/autoplay-icon.png").read_bytes()}
        self.assertEqual(len(copies), 1, "one picture everywhere (box/scripts/render-autoplay-icon.py)")

    def test_what_it_asks_to_have_typed(self):
        _, html = self.ask("GET", "/reset", Accept_Language="en-GB")
        self.assertIn('placeholder="Type “reset”"', html)
        self.assertIn('placeholder="Type “delete files”"', html)

        def reset(**form):
            with patch("settings_page.factory_reset.wipe", return_value=[]) as wipe:
                reply, _ = self.ask("POST", "/reset", urllib.parse.urlencode({"nonce": self.page.pairing.nonce, **form}))
            return wipe.call_args, urllib.parse.unquote_plus(reply.getheader("Location"))
        self.assertIsNone(reset(confirm="yes")[0])
        called, where = reset(confirm=" Reset ", identity="Delete  files")
        self.assertTrue(called.kwargs["identity"])
        self.assertTrue(where.startswith("/?m=已恢复出厂设置并删除认证文件"), where)
        self.assertIsNotNone(reset(confirm="重置")[0])
        _, html = self.ask("GET", "/" + "?" + urllib.parse.urlencode({"m": "错误：确认词不正确，请输入「重置」。"}), Accept_Language="en")
        self.assertIn("<p class=capsule role=status>That wasn’t the word. Type “reset”</p>", html)


if __name__ == "__main__":
    unittest.main()
