"""Check maintained paths and text for Han characters, including encoded text."""
import codecs
import html
import os
from pathlib import Path
import re
import tempfile
import unittest


ROOT = Path(__file__).resolve().parents[1]
SKIP_DIRS = {
    ".git", ".venv", "venv", "node_modules", "vendor", "third_party", "third-party",
    "__pycache__", ".pytest_cache", ".mypy_cache", ".ruff_cache", ".tox", ".nox",
    ".aws", ".codex", ".agents",
}
PRIVATE_ROOTS = {"data", "datasets", "annotations"}
NOTICE_FILES = {"LICENSE", "COPYING", "NOTICE", "THIRD_PARTY_NOTICES"}
# Include unified ideographs, their extensions, and compatibility forms.
HAN = re.compile("[" + "".join(chr(lo) + "-" + chr(hi) for lo, hi in (
    (0x3400, 0x4DBF), (0x4E00, 0x9FFF), (0xF900, 0xFAFF),
    (0x20000, 0x2EE5F), (0x2F800, 0x2FA1F), (0x30000, 0x3347F),
)) + "]")
ESCAPE = re.compile(r"\\(?:u([0-9a-fA-F]{4})|U([0-9a-fA-F]{8})|u\{([0-9a-fA-F]{1,6})\})")


def decode_escape(match):
    code = int(next(value for value in match.groups() if value), 16)
    return chr(code) if code <= 0x10FFFF else match.group()


def read_text(path):
    data = path.read_bytes()
    if data.startswith((codecs.BOM_UTF32_LE, codecs.BOM_UTF32_BE)):
        return data.decode("utf-32")
    if data.startswith((codecs.BOM_UTF16_LE, codecs.BOM_UTF16_BE)):
        return data.decode("utf-16")
    if b"\x00" in data:
        return None
    try:
        return data.decode("utf-8-sig")
    except UnicodeDecodeError:
        return None


def violations(root):
    for base, directories, files in os.walk(root):
        folder = Path(base)
        directories[:] = [
            name for name in directories
            if name not in SKIP_DIRS and (folder != root or name not in PRIVATE_ROOTS)
            and not (folder / name).is_symlink()
            and not (folder / name / "pyvenv.cfg").is_file()
        ]
        for name in directories + files:
            if HAN.search(name):
                yield f"{(folder / name).relative_to(root)} (path)"
        for name in files:
            path = folder / name
            notice = path.stem.upper() in NOTICE_FILES and path.suffix.lower() in {"", ".txt", ".md"}
            if path.is_symlink() or not path.is_file() or notice:
                continue
            text = read_text(path)
            if text is None:
                continue
            for line_number, line in enumerate(text.splitlines(), 1):
                if HAN.search(ESCAPE.sub(decode_escape, html.unescape(line))):
                    yield f"{path.relative_to(root)}:{line_number}"


class LanguageTests(unittest.TestCase):
    def test_project_text_and_names(self):
        problems = sorted(violations(ROOT))
        self.assertFalse(problems, "Use English in these files and paths:\n" + "\n".join(problems))

    def test_detector_and_exclusions(self):
        with tempfile.TemporaryDirectory() as temp:
            root = Path(temp)
            marker = chr(0x4E00)
            for name in ("data", "annotations", ".git", "node_modules", "vendor", ".venv"):
                (root / name).mkdir()
                (root / name / "private.txt").write_text(marker, encoding="utf-8")
            (root / "LICENSE").write_text(marker, encoding="utf-8")
            (root / "sample.bin").write_bytes(b"\x00" + marker.encode())
            (root / marker).mkdir()
            (root / "instructions").write_text("English\n" + marker, encoding="utf-8")
            (root / "ui.js").write_text("\\u" + format(ord(marker), "04x"), encoding="utf-8")
            (root / "page.html").write_text(f"&#{ord(marker)};", encoding="utf-8")
            self.assertCountEqual(violations(root), [
                marker + " (path)", "instructions:2", "ui.js:1", "page.html:1",
            ])
