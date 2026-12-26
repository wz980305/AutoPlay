import unittest
from pathlib import Path

REPO = Path(__file__).resolve().parents[3]

# What a person reads on a screen or in the two README files. The CarPlay page's own sources are held by
# receiver/web/check-car.mjs.
SHOWN = [
    "box/scripts/onecloud/settings_ui.py", "box/scripts/onecloud/settings_page.py", "box/scripts/onecloud/status_model.py",
    "box/scripts/onecloud/settings_en.py", "box/scripts/onecloud/pairing_window.py",
    "box/scripts/onecloud/update.py", "box/scripts/onecloud/supervisor_openwrt.py", "box/scripts/onecloud/own_domain.py",
    "openwrt/luci-app-autoplay/htdocs/luci-static/resources/view/autoplay.js",
    "openwrt/luci-app-autoplay/po/zh_Hans/autoplay.po",
    "tools/probe/index.html", "README.md", "README.en.md",
]
MIDDLE_DOTS = "·•∙‧・"


class WordingTests(unittest.TestCase):
    def test_no_middle_dot_joins_phrases(self):
        # docs/DECISIONS.md ADR-22 point 7 (1.6.0): the owner reads phrases strung together with a middle dot as
        # machine-made. The panel and the notices lost theirs then; the debug overlay and the probe page kept theirs
        # until the owner pointed at them again (2026-12-15). Nothing a person reads may bring one back.
        for name in SHOWN:
            text = (REPO / name).read_text(encoding="utf-8")
            for number, line in enumerate(text.splitlines(), 1):
                found = [dot for dot in MIDDLE_DOTS if dot in line]
                self.assertFalse(found, f"{name}:{number}: a middle dot joins phrases: {line.strip()[:80]}")


if __name__ == "__main__":
    unittest.main()
