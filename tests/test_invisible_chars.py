"""配布 Python ソースに、見えない文字が直書きされていないことを確かめるテスト。

BOM や幅ゼロの空白は、直書きすると読めず、差分にも現れない。ソースには "\\ufeff" のようなエスケープ表記で書く。
"""

import unicodedata
import unittest

from helpers import REPO_ROOT, SKILL_DIR, TOOLS_DIR

EVALS_DIR = REPO_ROOT / "evals"

# 許可する文字は、タブ(U+0009)だけ。改行(U+000A)は行番号を数えるために別に扱う。範囲の許可は無し。
# どちらも category は Cc。それ以外の Cc と、Cf・Cn・Zl・Zp は検出する。
# BOM を入力データとして扱う tests/ は走査しない(走査するのは配布 Python ソースと tools/・evals/ の Python)。
ALLOWED = frozenset([0x09])

# 見えない・読めない文字として検出する category。Cn は未割り当て(使う Python の Unicode データベースによる)。
DETECTED_CATEGORIES = ("Cc", "Cf", "Cn", "Zl", "Zp")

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
        if unicodedata.category(ch) in DETECTED_CATEGORIES or cp in EXTRA_INVISIBLE:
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
        """配布 Python ソースに、検出対象の文字や幅ゼロ文字が直書きされていない。"""
        targets = [p for p in SKILL_DIR.rglob("*.py") if "__pycache__" not in p.parts]
        self.assertTrue(targets, "走査対象の Python ソースが見つからない")
        self.assertEqual([], scan_distribution_sources())


class ToolsSourceTest(unittest.TestCase):
    def test_tools_python_sources_have_no_invisible_characters(self):
        """tools/ の Python ソースに、検出対象の文字や幅ゼロ文字が直書きされていない。"""
        self.assertTrue(python_sources(TOOLS_DIR), "走査対象の tools/ の Python ソースが見つからない")
        self.assertEqual([], scan_sources(TOOLS_DIR))


class EvalsSourceTest(unittest.TestCase):
    def test_evals_python_sources_have_no_invisible_characters(self):
        """evals/ の Python ソースに、検出対象の文字や幅ゼロ文字が直書きされていない。"""
        self.assertTrue(python_sources(EVALS_DIR), "走査対象の evals/ の Python ソースが見つからない")
        self.assertEqual([], scan_sources(EVALS_DIR))


class FindInvisibleSelfCheckTest(unittest.TestCase):
    def test_a_bom_written_as_an_escape_is_detected(self):
        self.assertEqual([(1, 0xFEFF)], find_invisible("a\ufeffb"))

    def test_tab_and_newline_are_not_detected(self):
        self.assertEqual([], find_invisible("a\tb\n"))

    def test_a_zero_width_space_is_detected(self):
        self.assertEqual([(1, 0x200B)], find_invisible("\u200b"))

    def test_a_line_and_a_paragraph_separator_are_detected(self):
        self.assertEqual([(1, 0x2028), (1, 0x2029)], find_invisible("a\u2028b\u2029"))


class FindInvisibleWiderCategoriesTest(unittest.TestCase):
    def test_a_control_character_other_than_tab_and_newline_is_detected(self):
        self.assertEqual([(1, 0x01), (2, 0x0C)], find_invisible("a\x01b\n\x0c"))

    def test_an_unassigned_character_is_detected(self):
        """範囲の端に直書きされていた U+3040・U+FF00・U+FFEF は、どれも Cn。"""
        self.assertEqual([(1, 0x3040), (1, 0xFF00), (1, 0xFFEF)], find_invisible("\u3040\uff00\uffef"))

    def test_the_only_allowed_characters_are_tab_and_newline(self):
        self.assertEqual(frozenset([0x09]), ALLOWED)
        self.assertEqual([], find_invisible("a\tb\nc"))


if __name__ == "__main__":
    unittest.main()
