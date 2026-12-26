"""The LuCI page (luci-app-autoplay's view/autoplay.js) and its Chinese translation: the script parses, and every
text it shows has a translation and every translation a text.

Why (2026-11-18): an apostrophe written into one of its single-quoted strings ended the string early, which would
have stopped the whole AutoPlay page in LuCI from loading; nothing checked the script until then. Needs node for
the parse (skipped without it; CI has it).

The page is also run (2026-12-27), with as much of LuCI as it uses made up below: what it says of the network, the
certificate and an update, in both of its languages.

Run: python3 -m unittest discover -s openwrt/tests
"""
import json
from pathlib import Path
import re
import shutil
import subprocess
import sys
import time
import unittest

LUCI = Path(__file__).resolve().parents[1] / "luci-app-autoplay"
VIEW = LUCI / "htdocs/luci-static/resources/view/autoplay.js"
PO = LUCI / "po/zh_Hans/autoplay.po"


sys.path.insert(0, str(Path(__file__).resolve().parents[2] / "box/scripts/onecloud"))
import settings_en   # noqa: E402 - what the box writes beside its Chinese

# LuCI as far as the page needs it. In: {files, po, press}; out: {warning, certificate, update, ran, asked}.
HARNESS = r"""
const input = JSON.parse(require('fs').readFileSync(0, 'utf8')), ran = [], asked = [], polled = [];
class Node {
  constructor(tag, attrs, children) { this.tag = tag; this.attrs = attrs || {}; this.id = this.attrs.id; this.children = [].concat(children == null ? [] : children); }
  get textContent() { return this.children.map(c => c instanceof Node ? c.textContent : String(c)).join(''); }
  set textContent(text) { this.children = [text]; }
  all() { return [this, ...this.children.filter(c => c instanceof Node).flatMap(c => c.all())]; }
  querySelector(query) { return this.all().find(n => n.id === query.slice(1)) || null; }
}
const E = (tag, attrs, children) => attrs instanceof Node || typeof attrs === 'string' || Array.isArray(attrs) ? new Node(tag, {}, attrs) : new Node(tag, attrs, children);
const _ = text => input.po[text] ?? text;
String.prototype.format = function(...args) { return this.replace(/%s/g, () => args.shift()); };
class Section {
  constructor() { this.options = []; }
  tab() {} option(kind, name) { const o = { name, depends() {}, value() {} }; this.options.push(o); return o; }
  taboption(tab, kind, name) { return this.option(kind, name); }
}
const form = { Map: class { constructor() { this.sections = []; } section() { const s = new Section(); this.sections.push(s); return s; }
  render() { return Promise.resolve(new Node('div', {}, this.sections.flatMap(s => s.options).flatMap(o => o.renderWidget ? [o.renderWidget()]
    : o.cfgvalue ? [...o.cfgvalue().matchAll(/<a id="([^"]+)"/g)].map(m => new Node('a', { id: m[1] })) : []))); } },
  NamedSection: 1, DummyValue: 1, Flag: 1, Value: 1, ListValue: 1 };
const globals = { form, view: { extend: page => page }, rpc: { declare: () => () => Promise.resolve({ autoplay: { instances: { a: { running: true } } } }) },
  uci: { load: () => Promise.resolve(), get: () => null }, dom: { content: (box, items) => { box.children = items; } }, poll: { add: f => polled.push(f) },
  fs: { read: path => path in input.files ? Promise.resolve(input.files[path]) : Promise.reject(new Error('no such file')), exec: (path, args) => { ran.push([path, ...args]); return Promise.resolve({ stdout: 'x' }); } },
  ui: { createHandlerFn: (self, f, ...args) => () => f.apply(self, args) }, L: { resolveDefault: (p, d) => Promise.resolve(p).catch(() => d) },
  E, _, window: { location: { hostname: '100.96.0.1' } }, confirm: text => { asked.push(text); return true; } };
const page = new Function(...Object.keys(globals), input.source)(...Object.values(globals));
page.load().then(data => page.render(data)).then(async node => {
  if (input.press) await node.all().find(n => n.tag === 'button' && n.textContent === _(input.press)).attrs.click();
  await Promise.all(polled.map(f => f()));
  const said = id => node.querySelector(id).textContent;
  console.log(JSON.stringify({ warning: said('#autoplay-network-warning'), certificate: said('#autoplay-certificate'), update: said('#autoplay-update'),
    screen: node.querySelector('#autoplay-screen').href, ran, asked }));
}).catch(error => { console.error(error); process.exit(1); });
"""


def texts(script):
    """The first argument of each _('...') call, as LuCI looks it up."""
    return {m.group(1).replace("\\'", "'") for m in re.finditer(r"_\('((?:[^'\\]|\\.)*)'", script)}


def msgids(po):
    return {m.group(1).replace('\\"', '"') for m in re.finditer(r'^msgid "((?:[^"\\]|\\.)*)"$', po, re.M)} - {""}


class LuciViewTests(unittest.TestCase):
    @unittest.skipUnless(shutil.which("node"), "needs node")
    def test_the_script_parses(self):
        result = subprocess.run(["node", "--check", str(VIEW)], capture_output=True, text=True, timeout=60)
        self.assertEqual(result.returncode, 0, result.stderr[-800:])

    @unittest.skipUnless(shutil.which("node"), "needs node")
    def test_the_screen_button_opens_the_own_name_once_there_is_one(self):
        # Review 2026-12-04: it opened the router's address, whose certificate is not the name's.
        script = VIEW.read_text()
        start = script.index("function screenAddress(")
        source = script[start:script.index("\n}\n", start) + 3]
        cases = [None, {}, {"name": "mycar.duckdns.org", "phase": "ready"}, {"name": "car.example.com"},
                 {"name": "javascript:alert(1)//x.com"}, {"name": "bad name.com"}, {"name": 42}]
        program = source + "\n" + "".join(
            f"console.log(screenAddress({__import__('json').dumps(case)}, '100.96.0.1', '18443'));\n" for case in cases)
        result = subprocess.run(["node", "-e", program], capture_output=True, text=True, timeout=60)
        self.assertEqual(result.returncode, 0, result.stderr[-800:])
        self.assertEqual(result.stdout.splitlines(), [
            "https://100.96.0.1:18443/", "https://100.96.0.1:18443/", "https://mycar.duckdns.org:18443/",
            "https://car.example.com:18443/", "https://100.96.0.1:18443/", "https://100.96.0.1:18443/",
            "https://100.96.0.1:18443/"])

    def run_page(self, chinese=False, press=None, network=None, own=None, check=None, status=None):
        """The page's own words after it has read the box's files, and what it ran and asked."""
        def file(value):
            return json.dumps({**value, **settings_en.told(**{k: v for k, v in value.items() if isinstance(v, str)})}, ensure_ascii=False)
        files = {"/var/run/autoplay/network-status.json": network, "/opt/autoplay/state/own-domain.json": own,
                 "/opt/autoplay/state/update-check.json": check, "/opt/autoplay/state/update-status.json": status}
        po = dict(re.findall(r'^msgid "((?:[^"\\]|\\.)*)"\nmsgstr "((?:[^"\\]|\\.)*)"$', PO.read_text(), re.M)) if chinese else {}
        given = {"files": {path: file(value) for path, value in files.items() if value is not None}, "source": VIEW.read_text(),
                 "po": {k.replace('\\"', '"'): v.replace('\\"', '"') for k, v in po.items()}, "press": press}
        result = subprocess.run(["node", "-e", HARNESS], input=json.dumps(given), capture_output=True, text=True, timeout=60)
        self.assertEqual(result.returncode, 0, result.stderr[-1500:])
        return json.loads(result.stdout)

    @unittest.skipUnless(shutil.which("node"), "needs node")
    def test_what_the_box_says_in_the_reader_s_language(self):
        now = time.time()
        box = dict(network={"warning": "AutoPlay 热点尚未就绪：路由器的 Wi-Fi 均已关闭。", "certificate": "证书暂未申请到：DNS 服务商未接受域名或 Token。请在 OpenWrt 后台核对",
                            "checked_at": now}, own={"name": "car.example.com", "phase": "retry"},
                   status={"phase": "failed", "message": "新版本未能正常启动，已退回 1.8.4", "at": now - 60},
                   check={"latest": "1.8.5", "current": "1.8.4", "available": True, "online": True, "checked_at": now - 60})
        said = self.run_page(chinese=True, **box)
        self.assertEqual(said["warning"], "AutoPlay 热点尚未就绪：路由器的 Wi-Fi 均已关闭。")
        self.assertEqual(said["certificate"], "car.example.com: 证书暂未申请到：DNS 服务商未接受域名或 Token。请在 OpenWrt 后台核对")
        self.assertIn("上次升级没有完成： 新版本未能正常启动，已退回 1.8.4", said["update"])
        self.assertEqual(said["screen"], "https://car.example.com:18443/")
        said = self.run_page(**box)
        self.assertEqual(said["warning"], "The AutoPlay hotspot isn’t ready yet. All of the router’s Wi-Fi networks are off.")
        self.assertIn("The DNS provider didn’t accept the domain or the token", said["certificate"])
        self.assertIn("The box is back on 1.8.4", said["update"])
        self.assertFalse(settings_en.HAN.search("".join(said[key] for key in ("warning", "certificate", "update"))), said)

    @unittest.skipUnless(shutil.which("node"), "needs node")
    def test_a_service_that_does_not_run_is_not_quoted(self):
        said = self.run_page(network={"warning": "x", "certificate": "y", "checked_at": time.time() - 60}, own={"name": "car.example.com"})
        self.assertIn("Network check unavailable", said["warning"])
        self.assertIn("car.example.com: Network check unavailable", said["certificate"])
        said = self.run_page()
        self.assertEqual(said["certificate"], "No custom domain set.")

    @unittest.skipUnless(shutil.which("node"), "needs node")
    def test_an_update_from_here_is_asked_once_and_not_refused(self):
        # Until 1.8.4 LuCI asked "CarPlay is interrupted for a few minutes", and the box then refused: CarPlay was in use.
        said = self.run_page(press="Update now", check={"latest": "1.8.5", "current": "1.8.4", "available": True, "online": True})
        self.assertEqual(said["ran"], [["/usr/libexec/autoplay-update", "start"]])
        self.assertEqual(len(said["asked"]), 1)
        self.assertIn("CarPlay disconnects", said["asked"][0])
        script = (LUCI.parent / "autoplay/files/autoplay-update").read_text()
        self.assertIn("start) exec /usr/bin/python3 /opt/autoplay/update.py launch --carplay-ends ", script)

    def test_every_text_has_its_translation(self):
        shown, translated = texts(VIEW.read_text()), msgids(PO.read_text())
        self.assertTrue(shown)
        self.assertEqual(sorted(shown - translated), [], "texts without a translation")
        self.assertEqual(sorted(translated - shown), [], "translations no text uses")


if __name__ == "__main__":
    unittest.main()
