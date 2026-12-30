"""Check release references without launching the installer or fetching files."""
from pathlib import Path
import re
import unittest


ROOT = Path(__file__).resolve().parents[1]


def version(script):
    source = (ROOT / script).read_text(encoding="utf-8")
    return re.search(r'^VERSION = "([^"]+)"$', source, re.MULTILINE)[1]


class ReleaseVersions(unittest.TestCase):
    def test_mobile_release_references(self):
        tag = version("main.py")
        client = version("mobile/build.py")
        for name in ("README.md", "TECHNICAL.md", "docs/INSTALLATION.md", "mobile/NOTICE.txt"):
            with self.subTest(path=name):
                self.assertIn(f"/{tag}", (ROOT / name).read_text(encoding="utf-8"))
        for name in ("docs/INSTALLATION.md", "mobile/NOTICE.txt", "mobile/START.html"):
            with self.subTest(path=name):
                self.assertIn(client, (ROOT / name).read_text(encoding="utf-8"))
