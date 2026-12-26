"""Every link in the project's documents leads somewhere.

The README's link to the install guide led nowhere from 1.8.0 to 1.8.2: the guide's file name carries the version, and
only the file was renamed (review 2026-12-22). Links within the repository are checked, files and headings; nothing is
fetched."""
import re
import subprocess
import unittest
from pathlib import Path

ROOT = Path(__file__).resolve().parents[2]


def documents():
    names = subprocess.run(["git", "ls-files", "-z", "*.md"], cwd=ROOT, capture_output=True, check=True).stdout.decode()
    return [ROOT / name for name in names.split("\0") if name]


def anchors(path):
    """The headings of a document as GitHub names them in a link, and the anchors written in it."""
    found, fenced = set(), False
    for line in path.read_text(encoding="utf-8").splitlines():
        if line.lstrip().startswith("```"):
            fenced = not fenced
        heading = None if fenced else re.match(r"#{1,6}\s+(.*?)\s*#*$", line)
        if heading:
            text = re.sub(r"\[([^\]]*)\]\([^)]*\)", r"\1", heading.group(1))
            name = re.sub(r"[^\w\- ]", "", re.sub(r"[`*]", "", text).lower()).replace(" ", "-")
            again = sum(1 for other in found if other == name or re.fullmatch(re.escape(name) + r"-\d+", other))
            found.add(f"{name}-{again}" if again else name)
        found.update(re.findall(r'<a (?:name|id)="([^"]+)"', line))
    return found


def links(path):
    fenced = False
    for number, line in enumerate(path.read_text(encoding="utf-8").splitlines(), 1):
        if line.lstrip().startswith("```"):
            fenced = not fenced
        if fenced:
            continue
        line = re.sub(r"`[^`]*`", "", line)
        for match in re.finditer(r"\]\(<?([^)\s>]+)>?(?:\s+\"[^\"]*\")?\)|\b(?:src|href)=\"([^\"]+)\"", line):
            yield number, match.group(1) or match.group(2)


class TroubleTableTest(unittest.TestCase):
    def test_the_screens_say_what_the_guide_quotes(self):
        """The guide's table is found by the words on the screen (review 2026-12-27): they are the page's own."""
        guide = next((ROOT / "交付资料").glob("AutoPlay-*-安装使用说明.md")).read_text(encoding="utf-8")
        table = guide.split("## 七、出问题时", 1)[1].split("\n## ", 1)[0]
        rows = [line.split("|")[1] for line in table.splitlines() if line.startswith("| ")]
        said = "".join((ROOT / name).read_text(encoding="utf-8") for name in (
            "receiver/web/src/i18n.ts", "box/scripts/onecloud/settings_page.py", "box/scripts/onecloud/settings_ui.py"))
        quoted = [text for row in rows for text in re.findall(r"^ 「(.+)」 $", row)]
        self.assertGreater(len(quoted), 10)
        for text in quoted:
            self.assertIn(text.replace("你的 iPhone", "{name}"), said, "no screen says this")


class DocumentLinksTest(unittest.TestCase):
    def test_every_link_within_the_repository_leads_somewhere(self):
        broken, seen = [], 0
        for path in documents():
            for number, link in links(path):
                if re.match(r"[a-z][a-z0-9+.-]*:", link):
                    continue
                seen += 1
                name, _, heading = link.partition("#")
                target = (path.parent / name).resolve() if name else path
                where = f"{path.relative_to(ROOT)}:{number} {link}"
                if not target.exists():
                    broken.append(where)
                elif heading and target.suffix == ".md" and heading not in anchors(target):
                    broken.append(f"{where} (no such heading)")
        self.assertGreater(seen, 40, "the links were not read")
        self.assertEqual([], broken)


if __name__ == "__main__":
    unittest.main()
