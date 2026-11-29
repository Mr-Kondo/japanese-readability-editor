"""配布 Python ソースに、見えない文字が直書きされていないことを確かめるテスト。

BOM や幅ゼロの空白は、直書きすると読めず、差分にも現れない。ソースには "\\ufeff" のようなエスケープ表記で書く。
"""

import unicodedata
import unittest

from helpers import REPO_ROOT, SKILL_DIR

# 意図して許可する文字と範囲は無し。タブ・改行は category が Cc で対象外。
# BOM を入力データとして扱う tests/ と tools/ は走査しない(走査するのは配布 Python ソースだけ)。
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
        if unicodedata.category(ch) == "Cf" or cp in EXTRA_INVISIBLE:
            found.append((line, cp))
    return found


def scan_distribution_sources():
    """skills/japanese-readability-editor/ 配下の Python ソースを走査し、'ファイル:行:U+XXXX' の列を返す。"""
    hits = []
    for path in sorted(SKILL_DIR.rglob("*.py")):
        if "__pycache__" in path.parts:
            continue
        rel = path.relative_to(REPO_ROOT).as_posix()
        for line, cp in find_invisible(path.read_text(encoding="utf-8")):
            hits.append(f"{rel}:{line}:U+{cp:04X}")
    return hits


class InvisibleCharSourceTest(unittest.TestCase):
    def test_distribution_python_sources_have_no_invisible_characters(self):
        """配布 Python ソースに Cf 分類の文字や幅ゼロ文字が直書きされていない。"""
        targets = [p for p in SKILL_DIR.rglob("*.py") if "__pycache__" not in p.parts]
        self.assertTrue(targets, "走査対象の Python ソースが見つからない")
        self.assertEqual([], scan_distribution_sources())


class FindInvisibleSelfCheckTest(unittest.TestCase):
    def test_a_bom_written_as_an_escape_is_detected(self):
        self.assertEqual([(1, 0xFEFF)], find_invisible("a\ufeffb"))

    def test_tab_and_newline_are_not_detected(self):
        self.assertEqual([], find_invisible("a\tb\n"))

    def test_a_zero_width_space_is_detected(self):
        self.assertEqual([(1, 0x200B)], find_invisible("\u200b"))


if __name__ == "__main__":
    unittest.main()
