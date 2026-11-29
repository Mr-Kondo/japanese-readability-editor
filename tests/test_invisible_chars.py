"""配布 Python ソースに、見えない文字が直書きされていないことを確かめるテスト。

BOM や幅ゼロの空白は、直書きすると読めず、差分にも現れない。ソースには "\\ufeff" のようなエスケープ表記で書く。
"""

import unicodedata
import unittest

from helpers import REPO_ROOT, SKILL_DIR, TOOLS_DIR

# 意図して許可する文字と範囲は無し。tools/ も同じ。許可なし。タブ・改行は category が Cc で対象外。
# BOM を入力データとして扱う tests/ は走査しない(走査するのは配布 Python ソースと tools/ の Python)。
ALLOWED = frozenset()

# category が Cf でなくても見えない文字として扱う、代表的な幅ゼロ文字。
EXTRA_INVISIBLE = frozenset([0x200B, 0x200C, 0x200D, 0x2060, 0xFEFF])


def find_invisible(text):
    """見えない文字を (行番号, コードポイント) の列で返す。許可リストの文字は含めない。"""
    found = []
    line = 1
    for ch in text:
        if ch == "\n":
            line += 1
            continue
        cp = ord(ch)
        if cp in ALLOWED:
            continue
        if unicodedata.category(ch) in ("Cf", "Zl", "Zp") or cp in EXTRA_INVISIBLE:
            found.append((line, cp))
    return found


def python_sources(root):
    """root 配下の Python ソースを、__pycache__ を除いて並べて返す。"""
    return [p for p in sorted(root.rglob("*.py")) if "__pycache__" not in p.parts]


def scan_sources(root):
    """root 配下の Python ソースを走査し、'ファイル:行:U+XXXX' の列を返す。"""
    hits = []
    for path in python_sources(root):
        rel = path.relative_to(REPO_ROOT).as_posix()
        for line, cp in find_invisible(path.read_text(encoding="utf-8")):
            hits.append(f"{rel}:{line}:U+{cp:04X}")
    return hits


def scan_distribution_sources():
    """skills/japanese-readability-editor/ 配下の Python ソースを走査し、'ファイル:行:U+XXXX' の列を返す。"""
    return scan_sources(SKILL_DIR)


class InvisibleCharSourceTest(unittest.TestCase):
    def test_distribution_python_sources_have_no_invisible_characters(self):
        """配布 Python ソースに Cf 分類の文字や幅ゼロ文字が直書きされていない。"""
        targets = [p for p in SKILL_DIR.rglob("*.py") if "__pycache__" not in p.parts]
        self.assertTrue(targets, "走査対象の Python ソースが見つからない")
        self.assertEqual([], scan_distribution_sources())


class ToolsSourceTest(unittest.TestCase):
    def test_tools_python_sources_have_no_invisible_characters(self):
        """tools/ の Python ソースに Cf・Zl・Zp の文字や幅ゼロ文字が直書きされていない。"""
        self.assertTrue(python_sources(TOOLS_DIR), "走査対象の tools/ の Python ソースが見つからない")
        self.assertEqual([], scan_sources(TOOLS_DIR))


class FindInvisibleSelfCheckTest(unittest.TestCase):
    def test_a_bom_written_as_an_escape_is_detected(self):
        self.assertEqual([(1, 0xFEFF)], find_invisible("a\ufeffb"))

    def test_tab_and_newline_are_not_detected(self):
        self.assertEqual([], find_invisible("a\tb\n"))

    def test_a_zero_width_space_is_detected(self):
        self.assertEqual([(1, 0x200B)], find_invisible("\u200b"))

    def test_a_line_and_a_paragraph_separator_are_detected(self):
        self.assertEqual([(1, 0x2028), (1, 0x2029)], find_invisible("a\u2028b\u2029"))


if __name__ == "__main__":
    unittest.main()
