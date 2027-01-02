"""scripts/compare_rewrite.py のテスト。

SudachiPy を使う経路のテストは、SudachiPy と辞書が入っている環境だけで実行する。
"""

import json
import os
import subprocess
import sys
import unittest
from itertools import product
from pathlib import Path

from helpers import SCRIPTS_DIR, copy_real_skill, dedent, load_module, run_script, temporary_directory

compare = load_module("compare_rewrite", SCRIPTS_DIR / "compare_rewrite.py")
SCRIPT = SCRIPTS_DIR / "compare_rewrite.py"
REGEX = compare.RegexAnalyzer()
try:
    SUDACHI = compare.SudachiAnalyzer()
except ImportError:
    SUDACHI = None
ANALYZERS = [analyzer for analyzer in (REGEX, SUDACHI) if analyzer]  # SudachiPy がなければ regex だけで確かめる


def run(before: str, after: str, analyzer=REGEX) -> dict:
    return compare.compare_documents(compare.parse_document(dedent(before), "before.md", True, analyzer),
                                     compare.parse_document(dedent(after), "after.md", True, analyzer),
                                     analyzer.name)


def texts(items) -> list:
    return [item.text for item in items]


def numbers(text: str, analyzer=REGEX) -> list:
    return texts(compare.parse_document(dedent(text), "doc.md", True, analyzer).numbers)


def changed_markers(result: dict) -> dict:
    return {kind: (data["before"], data["after"]) for kind, data in result["markers"].items()
            if data["before"] != data["after"]}


def assignments(result: dict) -> dict:
    return compare.to_json(result, "before.md", "after.md")["assignments"]


def bounds(result: dict) -> tuple:
    found = result.get("bounds", {"missing": [], "added": []})
    return texts(found["missing"]), texts(found["added"])


def document_bounds(text: str) -> list:
    return texts(getattr(compare.parse_document(text, "doc.md", True, REGEX), "bounds", []))


class ItemsTest(unittest.TestCase):
    def test_identical_text_has_no_pointers(self):
        text = """
            # 設定

            タイムアウトは30秒である。詳細は https://example.com/docs を見る。

            `config.yaml` の GitHub Actions を使う。

            ```
            run: make test
            ```
        """
        result = run(text, text)
        for kind in compare.ITEM_KINDS:
            self.assertEqual(result[kind], {"missing": [], "added": []}, kind)
        self.assertEqual(result["unmatched"], {"after": [], "before": []})
        self.assertEqual(changed_markers(result), {})
        self.assertFalse(result["style"]["changed"])

    def test_changed_number_is_reported_on_both_sides(self):
        result = run("タイムアウトは30秒である。\n", "タイムアウトは3秒である。\n")
        self.assertEqual(texts(result["numbers"]["missing"]), ["30秒"])
        self.assertEqual(texts(result["numbers"]["added"]), ["3秒"])

    def test_full_width_digits_match_half_width(self):
        result = run("タイムアウトは３０秒である。\n", "タイムアウトは30秒である。\n")
        self.assertEqual(result["numbers"], {"missing": [], "added": []})

    def test_list_markers_are_not_numbers(self):
        result = run("1. 設定を開く。\n2. 保存する。\n", "- 設定を開く。\n- 保存する。\n")
        self.assertEqual(result["numbers"], {"missing": [], "added": []})

    def test_urls_and_code_are_compared(self):
        before = """
            手順は https://example.com/a にある。`config.yaml` を編集する。

            ```
            run: make test
            ```
        """
        after = """
            手順は別のページにある。`config.yml` を編集する。

            ```
            run: make check
            ```
        """
        result = run(before, after)
        self.assertEqual(texts(result["urls"]["missing"]), ["https://example.com/a"])
        self.assertEqual(texts(result["code"]["missing"]), ["`config.yaml`", "run: make test"])
        self.assertEqual(texts(result["code"]["added"]), ["`config.yml`", "run: make check"])

    def test_link_targets_are_compared(self):
        result = run("詳細は[手順](https://example.com/a)と[規則](references/rules.md)を見る。\n", "詳細は手順と規則を見る。\n")
        self.assertEqual(texts(result["urls"]["missing"]), ["https://example.com/a"])
        self.assertEqual(texts(result["terms"]["missing"]), ["references/rules.md"])

    def test_renamed_terms_are_reported(self):
        result = run("GitHub Actions で実行する。\n", "ギットハブのアクションで実行する。\n")
        self.assertEqual(texts(result["terms"]["missing"]), ["GitHub", "Actions"])
        self.assertEqual(texts(result["terms"]["added"]), ["ギットハブ", "アクション"])

    def test_repeated_numbers_are_counted_and_the_later_one_is_reported(self):
        result = run("上限は3回である。\n再試行も3回である。\n", "上限と再試行は3回である。\n")
        self.assertEqual([(i.line, i.text) for i in result["numbers"]["missing"]], [(2, "3回")])

    def test_a_term_used_fewer_times_is_not_reported(self):
        result = run("APIを呼ぶ。\nAPIを閉じる。\n", "APIを呼んで閉じる。\n")
        self.assertEqual(result["terms"], {"missing": [], "added": []})

    def test_a_term_gone_from_the_document_is_reported_once_at_its_first_line(self):
        result = run("APIを呼ぶ。\nAPIを閉じる。\n", "関数を呼んで閉じる。\n")
        self.assertEqual([(i.line, i.text) for i in result["terms"]["missing"]], [(1, "API")])


class NumberUnitTest(unittest.TestCase):
    """数値の単位は、解析器によらず同じに抜き出す。単位が違えば、別の数値として挙げる。"""

    def test_a_change_of_unit_prefix_is_reported(self):
        for analyzer in ANALYZERS:
            with self.subTest(analyzer=analyzer.name):
                result = run("待ち時間は100ミリ秒である。\n", "待ち時間は100マイクロ秒である。\n", analyzer)
                self.assertEqual(texts(result["numbers"]["missing"]), ["100ミリ秒"])
                self.assertEqual(texts(result["numbers"]["added"]), ["100マイクロ秒"])

    def test_katakana_units_belong_to_the_number(self):
        cases = {
            "100ミリ秒": "100ミリ秒", "100マイクロ秒": "100マイクロ秒", "100ナノ秒": "100ナノ秒", "100 ミリ秒": "100ミリ秒",
            "50パーセント": "50パーセント", "5キロ": "5キロ", "5キロメートル": "5キロメートル", "3センチ": "3センチ",
            "10ミリ": "10ミリ", "3ミリリットル": "3ミリリットル", "3キログラム": "3キログラム", "1.5メートル": "1.5メートル",
            "2メガバイト": "2メガバイト", "1.5ギガバイト": "1.5ギガバイト", "4テラバイト": "4テラバイト", "8ビット": "8ビット",
            "3ヘルツ": "3ヘルツ", "ﾐﾘ秒の100ﾐﾘ秒": "100ミリ秒",
        }
        for analyzer in ANALYZERS:
            for text, expected in cases.items():
                with self.subTest(analyzer=analyzer.name, text=text):
                    self.assertEqual(numbers(text + "である。\n", analyzer), [expected])

    def test_katakana_words_that_only_start_like_a_unit_are_not_units(self):
        for text in ("3ミリオン", "3テラス", "3メガネ", "3ビットコイン", "3キロメートルズ"):
            with self.subTest(text=text):
                self.assertEqual(numbers(text + "である。\n"), ["3"])

    def test_units_without_digits_are_not_numbers(self):
        for analyzer in ANALYZERS:
            with self.subTest(analyzer=analyzer.name):
                self.assertEqual(numbers("ミリ秒単位で測る。キロやメガの単位を使う。パーセントで示す。\n", analyzer), [])
                self.assertEqual(numbers("1. ミリ秒を測る。\n2. キロ単位に直す。\n", analyzer), [])

    def test_percent_notations(self):
        self.assertEqual(numbers("達成率は100％である。\n"), ["100%"])
        self.assertEqual(run("達成率は100％である。\n", "達成率は100%である。\n")["numbers"], {"missing": [], "added": []})
        # 「%」と「パーセント」は同じ量なので、書き換えても差にしない。値が違えば挙げる。
        for analyzer in ANALYZERS:
            with self.subTest(analyzer=analyzer.name):
                self.assertEqual(run("達成率は100%である。\n", "達成率は100パーセントである。\n", analyzer)["numbers"],
                                 {"missing": [], "added": []})
                result = run("達成率は100%である。\n", "達成率は50パーセントである。\n", analyzer)
                self.assertEqual(texts(result["numbers"]["missing"]), ["100%"])
                self.assertEqual(texts(result["numbers"]["added"]), ["50パーセント"])

    def test_currency_units(self):
        for analyzer in ANALYZERS:
            with self.subTest(analyzer=analyzer.name):
                self.assertEqual(numbers("費用は100ドルと5.5ユーロである。\n", analyzer), ["100ドル", "5.5ユーロ"])
                result = run("費用は100ドルである。\n", "費用は100ユーロである。\n", analyzer)
                self.assertEqual(texts(result["numbers"]["missing"]), ["100ドル"])
                self.assertEqual(texts(result["numbers"]["added"]), ["100ユーロ"])
        for text in ("3ドルフィン", "3ユーロッパ", "3ドルビー"):  # ドル・ユーロで始まるだけの語
            with self.subTest(text=text):
                self.assertEqual(numbers(text + "である。\n"), ["3"])
        self.assertEqual(numbers("ドルの相場とユーロの相場を見る。\n"), [])

    def test_counter_variants_are_one_unit_and_one_value(self):
        for analyzer in ANALYZERS:
            with self.subTest(analyzer=analyzer.name):
                self.assertEqual(numbers("3ヶ所、4ケ所、5カ所、6ヵ所、7箇所、8か所と、3ヶ月、4ケ月、5カ月、6ヵ月、7箇月、8か月。\n", analyzer),
                                 ["3ヶ所", "4ケ所", "5カ所", "6ヵ所", "7箇所", "8か所", "3ヶ月", "4ケ月", "5カ月", "6ヵ月", "7箇月", "8か月"])
                # skill が勧める「か所」「か月」への書き換えは、数値の差にしない(KOKUGO-NUM-001)。
                result = run("3ヶ所を直す。7カ月かかる。\n", "3か所を直す。7か月かかる。\n", analyzer)
                self.assertEqual(result["numbers"], {"missing": [], "added": []})
                # 所と月、月と日、個数の違いは別の数値として挙げる。
                for before, after, missing, added in (("3ヶ月", "3ヶ所", "3ヶ月", "3ヶ所"), ("3か月", "3月", "3か月", "3月"),
                                                      ("3ヶ月", "4ヶ月", "3ヶ月", "4ヶ月")):
                    result = run(f"期間は{before}である。\n", f"期間は{after}である。\n", analyzer)
                    self.assertEqual((texts(result["numbers"]["missing"]), texts(result["numbers"]["added"])),
                                     ([missing], [added]), (before, after))

    def test_a_bare_ka_after_a_number_is_not_a_counter(self):
        for text in ("3かもしれない", "3カメラ", "3ケーブル", "3箇条", "3ヶ国"):
            with self.subTest(text=text):
                self.assertEqual(numbers(text + "。\n"), ["3"])
        self.assertEqual(numbers("3か4かを選ぶ。\n"), ["3", "4"])

    def test_hours_are_not_clock_times(self):
        self.assertEqual(numbers("3時間かかる。3時に始まる。\n"), ["3時間", "3時"])
        result = run("会議は3時間である。\n", "会議は3時である。\n")
        self.assertEqual(texts(result["numbers"]["missing"]), ["3時間"])
        self.assertEqual(texts(result["numbers"]["added"]), ["3時"])

    def test_fiscal_year_and_calendar_year_are_distinct(self):
        for before, after in (("2025年度", "2025年"), ("2025年", "2025年度")):
            with self.subTest(before=before, after=after):
                result = run(f"対象は{before}からです。", f"対象は{after}からです。")
                self.assertEqual(texts(result["numbers"]["missing"]), [before])
                self.assertEqual(texts(result["numbers"]["added"]), [after])
                self.assertEqual(texts(result["bounds"]["missing"]), [before + "から"])
                self.assertEqual(texts(result["bounds"]["added"]), [after + "から"])
        swapped = run("A班は2025年度、B班は2025年。", "A班は2025年、B班は2025年度。")
        self.assertEqual(assignments(swapped), {
            "missing": [{"line": 1, "text": "A班: 2025年度"}, {"line": 1, "text": "B班: 2025年"}],
            "added": [{"line": 1, "text": "A班: 2025年"}, {"line": 1, "text": "B班: 2025年度"}],
        })

    def test_fiscal_year_spelling_and_emphasis_keep_the_value(self):
        for variant in ("２０２５年度", "**2025年度**", "**2025年**度", "2025年**度**"):
            with self.subTest(variant=variant):
                result = run("対象は2025年度からです。", f"対象は{variant}からです。")
                for kind in ("numbers", "bounds", "assignments"):
                    self.assertEqual(result[kind], {"missing": [], "added": []})
        self.assertEqual(numbers("1年*度数*2\n"), ["1年", "2"])

    def test_the_kan_of_a_duration_is_not_part_of_the_unit(self):
        self.assertEqual(numbers("30秒間待つ。5分間待つ。\n"), ["30秒", "5分"])
        self.assertEqual(run("30秒間待つ。\n", "30秒待つ。\n")["numbers"], {"missing": [], "added": []})

    def test_magnitude_markers_belong_to_the_number(self):
        for analyzer in ANALYZERS:
            with self.subTest(analyzer=analyzer.name):
                self.assertEqual(numbers("費用は3万円、利用者は2.5億人、予算は1兆円である。\n", analyzer), ["3万円", "2.5億人", "1兆円"])
                self.assertEqual(numbers("費用は1億2000万円、容量は3,000万である。\n", analyzer), ["1億", "2000万円", "3,000万"])
                for after, expected in (("3億円", "3億円"), ("3万人", "3万人"), ("3円", "3円")):
                    result = run("費用は3万円である。\n", f"費用は{after}である。\n", analyzer)
                    self.assertEqual((texts(result["numbers"]["missing"]), texts(result["numbers"]["added"])),
                                     (["3万円"], [expected]), after)


class SignedClockNumberTest(unittest.TestCase):
    def test_frozen_signed_clock_cases(self):
        cases = json.loads((Path(__file__).parent / "fixtures" / "signed-clock-numbers.json").read_text(encoding="utf-8"))
        for analyzer in ANALYZERS:
            for case in cases:
                with self.subTest(analyzer=analyzer.name, case=case["id"]):
                    result = run(case["before"], case["after"], analyzer)["numbers"]
                    self.assertEqual({key: texts(result[key]) for key in ("missing", "added")},
                                     {key: case[key] for key in ("missing", "added")})

    def test_other_padding_and_durations_keep_existing_differences(self):
        for before, after in (("03時間", "3時間"), ("03人", "3人")):
            with self.subTest(before=before):
                result = run(before, after)["numbers"]
                self.assertEqual(texts(result["missing"]), [before])
                self.assertEqual(texts(result["added"]), [after])

    def test_context_beyond_adjacent_signs_and_hours_needs_human_check(self):
        cases = [
            ("午後1時から5時", "午後1時から午後5時", ["5時"], ["午後5時"]),
            ("▲3.2%", "マイナス3.2%", ["▲3.2%"], ["3.2%"]),
            ("3時", "午後3時", ["3時"], ["午後3時"]),
        ]
        for before, after, missing, added in cases:
            with self.subTest(before=before):
                result = run(before, after)["numbers"]
                self.assertEqual({key: texts(result[key]) for key in ("missing", "added")},
                                 {"missing": missing, "added": added})
        self.assertEqual(numbers("-1,-3"), ["-1", "3"])
        self.assertEqual(numbers("5人 **-3人**"), ["5人", "3人"])
        for prefix in ("前年比", "コスト"):
            self.assertEqual(run(prefix + "-3.2%", prefix + "3.2%")["numbers"], {"missing": [], "added": []})
        result = run("3回ほど-5回ほど", "3回ほど～5回ほど")["numbers"]
        self.assertEqual(texts(result["missing"]), ["-5回"])
        self.assertEqual(texts(result["added"]), ["5回"])

    def test_numbers_after_url_punctuation_are_not_hidden(self):
        for punctuation in ("。", ")", "」", "！", "？", "：", "；", "）", "】", "…", "］", "｝", "〉", "》", "〕", "‥", "]", "}"):
            with self.subTest(punctuation=punctuation):
                self.assertEqual(numbers("https://example.com/午後3時/▲120" + punctuation + "開場は午後5時。"),
                                 ["午後5時"])

    def test_signed_clock_items_keep_source_lines(self):
        for analyzer in ANALYZERS:
            result = run("見出し\n午後3時\n▲120円", "見出し\n午前3時\n120円", analyzer)["numbers"]
            self.assertEqual([item.to_dict() for item in result["missing"]],
                             [{"line": 2, "text": "午後3時"}, {"line": 3, "text": "▲120円"}])
            self.assertEqual([item.to_dict() for item in result["added"]],
                             [{"line": 2, "text": "午前3時"}, {"line": 3, "text": "120円"}])

    def test_masked_identifier_hyphens_are_not_negative_signs(self):
        for count in range(1, 7):
            masked = "090-" + "*" * count + "-5678 "
            self.assertEqual(numbers(masked * 2), ["090", "5678"] * 2)
        self.assertEqual(numbers("090-****-5678 " * 100), ["090", "5678"] * 100)
        self.assertEqual(numbers(r"090-\*\*\*\*-5678"), ["090", "5678"])
        self.assertEqual(numbers("090-****-5678"), ["090", "5678"])
        for prefix in ("No.", "識別"):
            self.assertEqual(numbers(prefix + "****-5678と" + prefix + "****-1234"), ["5678", "1234"])
        for marker in ("●", "○", "〇", "×", "・"):
            with self.subTest(marker=marker):
                self.assertEqual(numbers("090-" + marker * 4 + "-5678"), ["090", "5678"])
        self.assertEqual(run("3°-5°", "3°～5°")["numbers"], {"missing": [], "added": []})

    def test_bare_iri_tokens_end_at_a_delimiter(self):
        for path in ("で午後5時に/配信", "案内を/参照"):
            with self.subTest(path=path):
                self.assertEqual(numbers("https://example.com/" + path), [])
        self.assertEqual(numbers("https://example.com/。開場は午後5時"), ["午後5時"])
        before, after = "https://example.com/docsを参照", "https://example.com/docsをご覧ください"
        result = run(before, after)["urls"]
        self.assertEqual(result, {"missing": [], "added": []})
        self.assertEqual(numbers("https://example.com/a午後3時"), ["午後3時"])

    def test_non_ascii_url_changes_are_reported_as_urls(self):
        before, after = "https://example.com/第3版/案内", "https://example.com/第4版/案内"
        result = run(before, after)
        self.assertEqual(texts(result["urls"]["missing"]), [before])
        self.assertEqual(texts(result["urls"]["added"]), [after])
        self.assertEqual(result["numbers"], {"missing": [], "added": []})

    def test_url_paths_do_not_hide_markdown_table_cells(self):
        result = run("|https://example.com/案内/入口|120円|", "|https://example.com/案内/入口|150円|")
        self.assertEqual(texts(result["numbers"]["missing"]), ["120円"])
        self.assertEqual(texts(result["numbers"]["added"]), ["150円"])

    def test_url_paths_do_not_hide_numbers_after_markdown_emphasis(self):
        for marker in ("*", "**", "_", "__", "~~"):
            with self.subTest(marker=marker):
                gap = " " if "_" in marker else ""
                result = run(marker + "https://example.com/案内/入口" + marker + gap + "料金120円",
                             marker + "https://example.com/案内/入口" + marker + gap + "料金150円")
                self.assertEqual(texts(result["numbers"]["missing"]), ["120円"])
                self.assertEqual(texts(result["numbers"]["added"]), ["150円"])
                self.assertEqual(result["urls"], {"missing": [], "added": []})

    def test_non_ascii_url_paths_keep_internal_markdown_characters(self):
        for path in ("案内_続き", "案内a_第", "案内*続き", "案内~続き"):
            for marker in ("", "**", "_"):
                with self.subTest(path=path, marker=marker):
                    before = "https://example.com/" + path + "3版/入口"
                    after = "https://example.com/" + path + "4版/入口"
                    result = run(marker + before + marker, marker + after + marker)
                    self.assertEqual(texts(result["urls"]["missing"]), [before])
                    self.assertEqual(texts(result["urls"]["added"]), [after])
                    self.assertEqual(result["numbers"], {"missing": [], "added": []})
        before = "https://example.com/価格/*-120円*/一覧"
        after = before.replace("-120", "−120")
        result = run(before, after)
        self.assertEqual(result["numbers"], {"missing": [], "added": []})
        self.assertEqual(texts(result["urls"]["missing"]), [before])
        self.assertEqual(texts(result["urls"]["added"]), [after])

    def test_negative_signs_inside_markdown_emphasis_are_preserved(self):
        for outer, inner in (("**", "_"), ("**", "__"), ("**", "*"), ("~~", "_"),
                             ("~~", "__"), ("~~", "*"), ("_", "**"), ("__", "*")):
            for sign in ("-", "−", "▲", "△", r"\-"):
                with self.subTest(outer=outer, inner=inner, sign=sign):
                    amount = outer + inner + "120円" + inner + outer
                    before = sign + amount
                    self.assertEqual(run(before, "-120円")["numbers"], {"missing": [], "added": []})
                    changed = run(before, amount)["numbers"]
                    self.assertTrue(changed["missing"])
                    self.assertTrue(changed["added"])
        for before, after in (("GPT-4", "**GPT**-4"), ("差額-120円", "**差額**-120円"),
                              ("GPT-4", "GPT**-4**"), ("差額-120円", "差額**-120円**"),
                              ("GPT-4", "_GPT_-4"), ("GPT-4", "__GPT__-4"),
                              ("GPT-4", "~~GPT~~-4"), ("GPT-4", r"GPT\-4"),
                              ("03-1234-5678", r"03\-1234\-5678"),
                              ("-120円", r"\-120円"), ("3-5", r"3\-5"),
                              ("**-120円**", r"**\-120円**")):
            with self.subTest(before=before, after=after):
                self.assertEqual(run(before, after)["numbers"], {"missing": [], "added": []})
        for marker in ("", "*", "**", "_", "__", "~~"):
            escaped = marker + r"\-120円" + marker
            self.assertEqual(run(escaped, "-120円")["numbers"], {"missing": [], "added": []})
            changed = run(escaped, marker + "120円" + marker)["numbers"]
            self.assertEqual(texts(changed["missing"]), ["-120円"])
            self.assertEqual(texts(changed["added"]), ["120円"])
        for marker in ("*", "**", "_", "__", "~~"):
            label = marker + "差額：" + marker
            self.assertEqual(run("差額：-120円", "差額：-" + marker + "120円" + marker)["numbers"],
                             {"missing": [], "added": []})
            self.assertEqual(run("差額：-120円", label + "-120円")["numbers"], {"missing": [], "added": []})
            self.assertEqual(run("差額：-120円", label + r"\-120円")["numbers"],
                             {"missing": [], "added": []})
            escaped_change = run(label + r"\-120円", label + "120円")["numbers"]
            self.assertEqual(texts(escaped_change["missing"]), ["-120円"])
            self.assertEqual(texts(escaped_change["added"]), ["120円"])
            for amount_marker in ("", "*", "**", "_", "__", "~~"):
                amount = amount_marker + "120円" + amount_marker
                escaped = label + r"\-" + amount
                self.assertEqual(run(escaped, "差額：-120円")["numbers"], {"missing": [], "added": []})
                changed = run(escaped, label + amount)["numbers"]
                self.assertEqual(texts(changed["missing"]), ["-120円"])
                self.assertEqual(texts(changed["added"]), ["120円"])
                identifier = marker + "GPT" + marker + r"\-" + amount_marker + "4" + amount_marker
                self.assertEqual(run(identifier, "GPT-4")["numbers"], {"missing": [], "added": []})
            changed = run(label + "-120円", label + "120円")["numbers"]
            self.assertEqual(texts(changed["missing"]), ["-120円"])
            self.assertEqual(texts(changed["added"]), ["120円"])
        for marker in ("*", "**", "***"):
            with self.subTest(marker=marker):
                negative = marker + "-120円" + marker
                equivalent = run(marker + "△120円" + marker, negative)
                self.assertEqual(equivalent["numbers"], {"missing": [], "added": []})
                result = run(negative, marker + "120円" + marker)
                self.assertEqual(texts(result["numbers"]["missing"]), ["-120円"])
                self.assertEqual(texts(result["numbers"]["added"]), ["120円"])
        for sign in ("▲", "△"):
            for marker in ("*", "**", "_", "__", "~~"):
                for before in (sign + marker + "120円" + marker, marker + sign + "120円" + marker):
                    with self.subTest(before=before):
                        self.assertEqual(run(before, "-120円")["numbers"], {"missing": [], "added": []})
                        changed = run(before, before.replace(sign, ""))["numbers"]
                        self.assertTrue(changed["missing"])
                        self.assertTrue(changed["added"])

    def test_emphasis_can_start_before_a_url_without_hiding_numbers(self):
        for marker in ("*", "**", "_", "~~"):
            with self.subTest(marker=marker):
                before = marker + "第2版 https://example.com/案内/入口" + marker + " 料金120円"
                after = before.replace("120円", "150円")
                result = run(before, after)
                self.assertEqual(texts(result["numbers"]["missing"]), ["120円"])
                self.assertEqual(texts(result["numbers"]["added"]), ["150円"])
                self.assertEqual(numbers(before), ["2", "120円"])
                self.assertEqual(result["urls"], {"missing": [], "added": []})
        before = "**第2版 https://example.com/3 https://example.com/案内/入口** 料金120円"
        self.assertEqual(numbers(before), ["2", "120円"])
        result = run(before, before.replace("com/3", "com/4"))
        self.assertEqual(texts(result["urls"]["missing"]), ["https://example.com/3"])
        self.assertEqual(texts(result["urls"]["added"]), ["https://example.com/4"])

    def test_nested_negative_emphasis_keeps_the_sign(self):
        for count in range(1, 7):
            before = "*" * count + "-120円" + "*" * count
            result = run(before, before.replace("-120", "120"))["numbers"]
            self.assertEqual(texts(result["missing"]), ["-120円"])
            self.assertEqual(texts(result["added"]), ["120円"])
        for outer, inner in product(("*", "**", "_", "__", "~~"), repeat=2):
            shared = outer + "注記 " + inner + "-120円" + inner + outer
            result = run(shared, shared.replace("-120", "120"))["numbers"]
            self.assertEqual(texts(result["missing"]), ["-120円"])
            self.assertEqual(texts(result["added"]), ["120円"])
            before = outer + "注記 " + inner + "-120円" + inner + " を確認" + outer
            result = run(before, before.replace("-120", "120"))["numbers"]
            self.assertEqual(texts(result["missing"]), ["-120円"])
            self.assertEqual(texts(result["added"]), ["120円"])
        for closing in ("*", "**"):
            with self.subTest(closing=closing):
                negative = "***-120円" + closing + "の説明" + "*" * (3 - len(closing))
                result = run(negative, negative.replace("-120", "120"))["numbers"]
                self.assertEqual(texts(result["missing"]), ["-120円"])
                self.assertEqual(texts(result["added"]), ["120円"])

    def test_url_emphasis_preserves_underscores_and_multiple_urls(self):
        before = "**a_b https://example.com/案内/入口**料金120円"
        result = run(before, before.replace("120円", "150円"))
        self.assertEqual(texts(result["numbers"]["missing"]), ["120円"])
        self.assertEqual(texts(result["numbers"]["added"]), ["150円"])
        self.assertEqual(result["urls"], {"missing": [], "added": []})
        before = "**https://example.com/第3版/案内 https://example.com/別/入口**"
        result = run(before, before.replace("第3版", "第4版"))
        self.assertEqual(result["numbers"], {"missing": [], "added": []})
        self.assertEqual(texts(result["urls"]["missing"]), ["https://example.com/第3版/案内"])
        self.assertEqual(texts(result["urls"]["added"]), ["https://example.com/第4版/案内"])

    def test_recognized_counter_ranges_keep_equivalent_hyphens(self):
        for unit in ("回", "年", "月", "日", "件", "kg"):
            with self.subTest(unit=unit):
                result = run("3" + unit + "-5" + unit, "3" + unit + "～5" + unit)
                self.assertEqual(result["numbers"], {"missing": [], "added": []})
        self.assertEqual(numbers("-3～-1 ▲3%～▲1%"), ["-3", "-1", "▲3%", "▲1%"])

    def test_legacy_unrecognized_and_spaced_ranges_do_not_gain_alarms(self):
        for before, after in (("3名-5名", "3名～5名"), ("第3章-2節", "第3章の2節"),
                              ("3人 -5人", "3人～5人"), ("(03)-1234-5678", "03-1234-5678"),
                              ("（03）-1234-5678", "03-1234-5678")):
            with self.subTest(before=before):
                self.assertEqual(run(before, after)["numbers"], {"missing": [], "added": []})

    def test_ascii_url_paths_do_not_swallow_attached_prose(self):
        self.assertEqual(numbers("https://example.com/第3版"), ["3"])
        result = run("https://example.com/docsに3件", "https://example.com/docsに4件")
        self.assertEqual(texts(result["numbers"]["missing"]), ["3件"])
        self.assertEqual(texts(result["numbers"]["added"]), ["4件"])
        self.assertEqual(result["urls"], {"missing": [], "added": []})

    def test_extended_url_punctuation_and_escaped_emphasis(self):
        code = (f"import sys; sys.path.insert(0, {str(SCRIPTS_DIR)!r}); import compare_rewrite as c; "
                "c.parse_document('*' + r'\\a' * 40, 'input.md', True, c.RegexAnalyzer()); "
                "n = 256000; c.parse_document('*' * n + 'a' + '*' * (n - 1) + 'b' * n, "
                "'input.md', True, c.RegexAnalyzer()); "
                "c.parse_document(''.join('*' * k + 'a' for k in range(1600, 0, -1)), "
                "'input.md', True, c.RegexAnalyzer()); "
                "c.parse_document('*a ' * 256 + 'b' * 20000, 'input.md', True, c.RegexAnalyzer())")
        subprocess.run([sys.executable, "-c", code], check=True, timeout=15, capture_output=True)
        before = r"*注記 \* https://example.com/案内/入口*料金120円"
        result = run(before, before.replace("120円", "150円"))
        self.assertEqual(texts(result["numbers"]["missing"]), ["120円"])
        self.assertEqual(texts(result["numbers"]["added"]), ["150円"])
        self.assertEqual(result["urls"], {"missing": [], "added": []})
        for count in (2, 4):
            with self.subTest(backslashes=count):
                before = "\\" * count + "**https://example.com/案内/入口**料金120円"
                result = run(before, before.replace("120円", "150円"))
                self.assertEqual(texts(result["numbers"]["missing"]), ["120円"])
                self.assertEqual(texts(result["numbers"]["added"]), ["150円"])
                self.assertEqual(result["urls"], {"missing": [], "added": []})
        for delimiter in ("，", "．", "“", "”", "‘", "’"):
            with self.subTest(delimiter=delimiter):
                self.assertEqual(numbers("https://example.com/案内/入口" + delimiter + "3件"), ["3件"])
        before, after = r"\*https://example.com/案内*第3版/入口", r"\*https://example.com/案内*第4版/入口"
        result = run(before, after)
        self.assertEqual(result["numbers"], {"missing": [], "added": []})
        self.assertEqual(texts(result["urls"]["missing"]), [before[2:]])
        self.assertEqual(texts(result["urls"]["added"]), [after[2:]])

    def test_clock_emphasis_keeps_qualifiers(self):
        for prefix_marker, unit_marker in product(("", "*", "**", "~~"), repeat=2):
            for hour in ("3", "10", "03", "12", "0"):
                with self.subTest(prefix_marker=prefix_marker, unit_marker=unit_marker, hour=hour):
                    before = prefix_marker + "午後" + prefix_marker + hour + unit_marker + "時" + unit_marker
                    self.assertEqual(run(before, "午後" + hour + "時")["numbers"],
                                     {"missing": [], "added": []})
                    changed = run(before, before.replace("午後", "午前"))["numbers"]
                    self.assertTrue(changed["missing"])
                    self.assertTrue(changed["added"])
        for template in ("**午後*3時***", "*午後**3時***", "~~午後*3時*~~",
                         "__午後*3時*__", "_午後**3時**_", "**午後3*時***"):
            for hour in ("3", "10", "03", "12", "0"):
                with self.subTest(nested=template, hour=hour):
                    before = template.replace("3", hour)
                    self.assertEqual(run(before, "午後" + hour + "時")["numbers"],
                                     {"missing": [], "added": []})
                    changed = run(before, before.replace("午後", "午前"))["numbers"]
                    self.assertTrue(changed["missing"])
                    self.assertTrue(changed["added"])
        for marker in ("*", "**", "~~"):
            for before in ("午後" + marker + "3時" + marker,
                           marker + "午後" + marker + "3時",
                           "午後" + marker + "3" + marker + "時",
                           "午後3" + marker + "時" + marker,
                           marker + "午後3時" + marker):
                with self.subTest(before=before):
                    for hour in ("3", "10", "03", "12", "0"):
                        formatted = before.replace("3", hour)
                        self.assertEqual(run(formatted, "午後" + hour + "時")["numbers"],
                                         {"missing": [], "added": []})
                        changed = run(formatted, formatted.replace("午後", "午前"))["numbers"]
                        self.assertTrue(changed["missing"])
                        self.assertTrue(changed["added"])
        self.assertTrue(run("午後**15時**", "午後3時")["numbers"]["missing"])
        self.assertEqual(run("午後**3時間**", "午後3時間")["numbers"], {"missing": [], "added": []})
        for marker in ("*", "**", "~~"):
            for hour in ("3", "10", "03", "12", "0"):
                for unit in ("時" + marker + "間" + marker, marker + "時間" + marker):
                    with self.subTest(duration=unit, hour=hour):
                        before = "午後" + hour + unit
                        self.assertEqual(run(before, "午後" + hour + "時間")["numbers"],
                                         {"missing": [], "added": []})
                        changed = run(before, "15" + unit)["numbers"]
                        self.assertTrue(changed["missing"])
                        self.assertTrue(changed["added"])
        for hour in ("10", "03"):
            for qualifier in ("午前", "午後"):
                self.assertEqual(run("**" + qualifier + "**" + hour + "時間",
                                     qualifier + hour + "時間")["numbers"], {"missing": [], "added": []})

    def test_emphasis_budget_boundary_keeps_numeric_comparison(self):
        for count, expected in ((252, "-120円"), (253, "120円")):
            with self.subTest(markers=count + 4):
                line = "注記 " + "~" * count + " **-120円**"
                self.assertEqual(numbers(line), [expected])
                result = run(line, line.replace("120", "150"))["numbers"]
                self.assertEqual(texts(result["missing"]), [expected])
                self.assertEqual(texts(result["added"]), [expected.replace("120", "150")])
                sign_change = run(line, line.replace("-120", "120"))["numbers"]
                self.assertEqual(bool(sign_change["missing"] or sign_change["added"]), count == 252)
                clock = "注記 " + "~" * count + " 午後**3時**"
                self.assertEqual(numbers(clock), ["午後3時" if count == 252 else "3時"])
                changed = run(clock, clock.replace("午後", "午前"))["numbers"]
                self.assertEqual(bool(changed["missing"] or changed["added"]), count == 252)
                formatting = run(clock, clock.replace("**", ""))["numbers"]
                self.assertEqual(bool(formatting["missing"] or formatting["added"]), count == 253)

    def test_invalid_qualified_hours_are_not_equal_to_valid_times(self):
        for before, after in (("午前13時", "午後1時"), ("午後15時", "午後3時"), ("午後15時", "15時")):
            with self.subTest(before=before):
                result = run(before, after)["numbers"]
                self.assertTrue(result["missing"])
                self.assertTrue(result["added"])

    def test_nested_url_emphasis_does_not_hide_following_numbers(self):
        for outer, inner in product(("*", "**", "_", "__", "~~"), repeat=2):
            shared = outer + "参照 " + inner + "https://example.com/案内/入口" + inner + outer + " 料金120円"
            result = run(shared, shared.replace("120円", "150円"))
            self.assertEqual(texts(result["numbers"]["missing"]), ["120円"])
            self.assertEqual(texts(result["numbers"]["added"]), ["150円"])
            self.assertEqual(result["urls"], {"missing": [], "added": []})
            gap = " " if "_" in inner else ""
            before = outer + "参照 " + inner + "https://example.com/案内/入口" + inner + gap + "料金120円" + outer
            result = run(before, before.replace("120円", "150円"))
            self.assertEqual(texts(result["numbers"]["missing"]), ["120円"])
            self.assertEqual(texts(result["numbers"]["added"]), ["150円"])
            self.assertEqual(result["urls"], {"missing": [], "added": []})
        for closing in ("*", "**"):
            with self.subTest(closing=closing):
                before = "***https://example.com/案内/入口" + closing + "料金120円***"
                after = "***https://example.com/案内/入口" + closing + "料金150円***"
                result = run(before, after)
                self.assertEqual(texts(result["numbers"]["missing"]), ["120円"])
                self.assertEqual(texts(result["numbers"]["added"]), ["150円"])
                self.assertEqual(result["urls"], {"missing": [], "added": []})


class UnmatchedTest(unittest.TestCase):
    def test_a_closing_replaced_with_a_new_action_has_no_source(self):
        before = "設定ファイルは、すべてこのリポジトリにまとめてあります。今日から、チームの開発環境を一緒に育てていきましょう。\n"
        after = "設定ファイルは、すべてこのリポジトリにまとめてあります。まずは、自分の端末に設定ファイルを一つ取り込んでみてください。\n"
        result = run(before, after)
        self.assertEqual(texts(result["unmatched"]["after"]), ["まずは、自分の端末に設定ファイルを一つ取り込んでみてください。"])
        self.assertEqual(texts(result["unmatched"]["before"]), ["今日から、チームの開発環境を一緒に育てていきましょう。"])

    def test_a_split_sentence_is_not_reported(self):
        result = run("入力を検証し、問題がなければデータベースに保存し、問題があればエラーを返す。\n",
                     "入力を検証する。問題がなければデータベースに保存する。問題があればエラーを返す。\n")
        self.assertEqual(result["unmatched"], {"after": [], "before": []})

    def test_reordered_clauses_are_matched(self):
        result = run("エラーがあれば、処理をすぐに止める。\n", "処理をすぐに止めるのは、エラーがあるときだ。\n")
        self.assertEqual(result["unmatched"], {"after": [], "before": []})


class MarkersTest(unittest.TestCase):
    def test_a_folded_double_negative_is_reported_at_the_original_line(self):
        result = run("この設定を外すと、負荷が増えないとは言えない。\n", "この設定を外すと、負荷が増える。\n")
        self.assertEqual(changed_markers(result), {"negation": (2, 0)})
        self.assertEqual([i.line for i in result["markers"]["negation"]["removed"]], [1])

    def test_dropped_conjecture_is_reported(self):
        result = run("キャッシュを無効にすると、応答が遅くなる可能性がある。\n", "キャッシュを無効にすると、応答が遅くなる。\n")
        self.assertEqual(changed_markers(result), {"conjecture": (1, 0)})

    def test_added_ability_is_reported_at_the_rewritten_line(self):
        result = run("このオプションで、ログの出力先を指定する。\n", "このオプションで、ログの出力先を指定できる。\n")
        self.assertEqual(changed_markers(result), {"ability": (0, 1)})
        self.assertEqual([i.line for i in result["markers"]["ability"]["added"]], [1])

    def test_dropped_formal_ability_is_reported(self):
        result = run("運用担当者は、ログからエラーの内容を確認することが可能である。\n",
                     "運用担当者は、ログからエラーの内容を確認する。\n")
        self.assertEqual(changed_markers(result), {"ability": (1, 0)})

    def test_ability_counts_each_form_but_not_kanousei(self):
        for text, expected in (("確認が可能でした。", 1), ("確認が可能であり、記録も残る。", 1), ("確認が可能。", 1),
                               ("確認できれば十分だ。", 1), ("確認できず、終了した。", 1), ("失敗する可能性がある。", 0)):
            with self.subTest(text=text):
                self.assertEqual(compare.count_markers(text, REGEX)["ability"], expected)

    def test_a_rewritten_residual_condition_is_reported(self):
        result = run("削除に失敗したファイルがある場合は、終了コード2を返す。それ以外の場合は、0を返す。\n",
                     "削除に失敗したファイルがある場合は、終了コード2を返す。すべて削除できた場合は、0を返す。\n")
        self.assertEqual(changed_markers(result)["residual"], (1, 0))

    def test_an_invitation_turned_into_a_request_is_reported(self):
        result = run("設定を見直す作業を、今日から始めましょう。\n", "設定を見直す作業を、今日から始めてください。\n")
        self.assertEqual(changed_markers(result), {"request": (0, 1), "invitation": (1, 0)})

    def test_each_kind_counts_common_forms_and_skips_lookalikes(self):
        cases = (
            ("conjecture", "障害の可能性もある。", 1), ("conjecture", "設定は反映されたはずである。", 1),
            ("conjecture", "情報が漏れる恐れもある。", 1), ("conjecture", "メモリ不足と推測される。", 1),
            ("conjecture", "処理が遅れたと見られる。", 1), ("conjecture", "おそらく、設定の誤りだ。", 1),
            ("conjecture", "原因は設定のようである。", 1), ("conjecture", "素晴らしい結果だ。", 0),
            ("conjecture", "予測可能性を高める。", 0), ("conjecture", "このように設定する。", 0),
            ("obligation", "設定しなければならず、手間がかかる。", 1), ("obligation", "再起動しなくてはならない。", 1),
            ("obligation", "保存しないといけない。", 1), ("obligation", "管理者の承認が必要である。", 1),
            ("obligation", "再起動が必要となる。", 1), ("obligation", "設定は変更しないこと。", 1),
            ("obligation", "つまり、設定を変えるということ。", 0), ("obligation", "必要に応じて設定する。", 0),
            ("request", "設定をご確認ください。", 1), ("request", "結果を共有してほしい。", 1),
            ("request", "ご協力をお願いします。", 1),
            ("emphasis", "外部へは一切送信しない。", 1), ("emphasis", "かならず保存する。", 1),
            ("limit", "対象は日本語に限る。", 1), ("limit", "用途を社内に限定する。", 1),
            ("limit", "管理者しか変更できない。", 1), ("limit", "しかし、設定は残る。", 0),
            ("limit", "しかも、高速だ。", 0), ("limit", "たしかに速い。", 0), ("limit", "設定が難しかった。", 0),
            ("limit", "速い。だけど、重い。", 0),
            ("residual", "管理者以外は変更できない。", 1), ("residual", "そうでない場合は、0を返す。", 1),
            ("residual", "前記以外の値は無視する。", 1), ("residual", "上記以外のときは、0を返す。", 1),
            ("residual", "その他の設定は変えない。", 0),
            ("negation", "変更せざるを得ない。", 2), ("negation", "1ないし3を選ぶ。", 0),
        )
        for kind, text, expected in cases:
            with self.subTest(kind=kind, text=text):
                self.assertEqual(compare.count_markers(text, REGEX)[kind], expected)

    def test_regex_negation_skips_words_that_only_look_negative(self):
        for text in ("少ない手順で済む。", "危ない操作は避ける。", "まず、設定を確認する。", "必ず、保存してから閉じる。"):
            with self.subTest(text=text):
                self.assertEqual(REGEX.negations(text), 0)


class StyleTest(unittest.TestCase):
    def test_a_change_from_polite_to_plain_is_reported(self):
        self.assertTrue(run("設定を開きます。値を確認します。\n", "設定を開く。値を確認する。\n")["style"]["changed"])

    def test_the_same_style_is_not_reported(self):
        self.assertFalse(run("設定を開きます。\n", "設定画面を開きます。\n")["style"]["changed"])


@unittest.skipUnless(SUDACHI, "SudachiPy と辞書が入っていない")
class SudachiTest(unittest.TestCase):
    def test_negation_is_counted_by_part_of_speech(self):
        for text, expected in (("エラーがなくなりました。", 0), ("情けない結果だった。", 0), ("迷わず選べる。", 1),
                               ("ログを残さず削除する。", 1), ("知らぬ間に変わっていた。", 1), ("せざるを得ない。", 2)):
            with self.subTest(text=text):
                self.assertEqual(SUDACHI.negations(text), expected)

    def test_katakana_spelling_variants_are_the_same_term(self):
        before, after = "サーバに接続する。\n", "サーバーに接続する。\n"
        self.assertEqual(run(before, after, SUDACHI)["terms"], {"missing": [], "added": []})
        self.assertEqual(texts(run(before, after, REGEX)["terms"]["missing"]), ["サーバ"])

    def test_ascii_terms_are_not_replaced_by_their_katakana_reading(self):
        self.assertEqual(SUDACHI.term_key("Skill"), "Skill")
        result = run("Skill を使う。\n", "スキルを使う。\n", SUDACHI)
        self.assertEqual(texts(result["terms"]["missing"]), ["Skill"])

    def test_auto_prefers_sudachi(self):
        self.assertTrue(compare.load_analyzer("auto").name.startswith("sudachi"))

    def test_nashi_negation_is_counted_once(self):
        for text in ("承認なしで公開します。", "承認無しで公開します。", "確認することなしに送ります。"):
            with self.subTest(text=text):
                self.assertEqual(SUDACHI.negations(text), 1)
        # 形態素の位置が文字数でなければ、「ず」と「なし」が重なって見えて1になる
        self.assertEqual(SUDACHI.negations("確認せず、管理者の承認なしで公開します。"), 2)
        for before, after in (("承認なしで公開します。", "承認無しで公開します。"), ("かならず保存する。", "必ず保存する。")):
            with self.subTest(before=before, after=after):
                self.assertNotIn("negation", changed_markers(run(before, after, SUDACHI)))


class CommandLineTest(unittest.TestCase):
    def setUp(self):
        self._tmp = temporary_directory()
        self.tmp = Path(self._tmp.name)
        self.before = self.tmp / "before.md"
        self.after = self.tmp / "after.md"
        self.before.write_text("この設定を外すと、負荷が増えないとは言えない。タイムアウトは30秒である。\n", encoding="utf-8")
        self.after.write_text("この設定を外すと、負荷が増える。タイムアウトは3秒である。\n", encoding="utf-8")

    def tearDown(self):
        self._tmp.cleanup()

    def test_text_output_lists_pointers(self):
        code, out, _ = run_script(SCRIPT, "--tokenizer", "regex", str(self.before), str(self.after))
        self.assertEqual(code, 0)
        self.assertIn("tokenizer: regex", out)
        self.assertIn("pointers (info only, not verdicts):", out)
        self.assertIn(f"{self.before}:1  missing  30秒", out)
        self.assertIn("negation: 2 -> 0", out)
        self.assertIn("assignments: 0 missing, 0 added", out)

    def test_text_output_lists_assignments(self):
        self.before.write_text("A班は午後3時、B班は午後4時。\n", encoding="utf-8")
        self.after.write_text("A班は16時、B班は15時。\n", encoding="utf-8")
        code, out, _ = run_script(SCRIPT, "--tokenizer", "regex", str(self.before), str(self.after))
        self.assertEqual(code, 0)
        self.assertIn("assignments: 2 missing, 2 added", out)
        self.assertIn(f"{self.before}:1  missing  A班: 午後3時", out)
        self.assertIn(f"{self.after}:1  added    B班: 15時", out)

    def test_a_unit_prefix_change_is_reported(self):
        self.before.write_text("待ち時間は100ミリ秒である。\n", encoding="utf-8")
        self.after.write_text("待ち時間は100マイクロ秒である。\n", encoding="utf-8")
        code, out, _ = run_script(SCRIPT, "--tokenizer", "regex", str(self.before), str(self.after))
        self.assertEqual(code, 0)
        self.assertIn("numbers: 1 missing, 1 added", out)
        self.assertIn(f"{self.before}:1  missing  100ミリ秒", out)
        self.assertIn(f"{self.after}:1  added    100マイクロ秒", out)

    def test_json_output(self):
        code, out, _ = run_script(SCRIPT, "--json", "--tokenizer", "regex", str(self.before), str(self.after))
        data = json.loads(out)
        self.assertEqual(code, 0)
        self.assertEqual(data["tokenizer"], "regex")
        self.assertEqual(data["numbers"]["missing"], [{"line": 1, "text": "30秒"}])
        self.assertEqual(data["assignments"], {"missing": [], "added": []})
        self.assertEqual(set(data["markers"]), set(compare.MARKER_KINDS))

    def test_unreadable_file_is_an_error(self):
        code, _, err = run_script(SCRIPT, str(self.before), str(self.tmp / "missing.md"))
        self.assertEqual(code, 2)
        self.assertIn("cannot read", err)

    @unittest.skipIf(SUDACHI, "SudachiPy が入っている")
    def test_requesting_sudachi_without_it_explains_how_to_install(self):
        code, _, err = run_script(SCRIPT, "--tokenizer", "sudachi", str(self.before), str(self.after))
        self.assertEqual(code, 2)
        self.assertIn("pip install sudachipy sudachidict-core", err)

    def test_running_the_script_writes_no_files_into_the_skill(self):
        skill = copy_real_skill(self.tmp / "installed")
        env = {key: value for key, value in os.environ.items() if key != "PYTHONDONTWRITEBYTECODE"}
        env.update(PYTHONUTF8="1", PYTHONIOENCODING="utf-8")
        completed = subprocess.run(
            [sys.executable, str(skill / "scripts" / "compare_rewrite.py"), "--tokenizer", "regex",
             str(self.before), str(self.after)],
            capture_output=True, text=True, encoding="utf-8", env=env, timeout=60,
        )
        self.assertEqual(completed.returncode, 0, completed.stderr)
        self.assertFalse((skill / "scripts" / "__pycache__").exists())


class AssignmentsTest(unittest.TestCase):
    """明示された主題と数値の対応だけを候補として示す。"""

    def test_swapped_clock_values_are_reported_with_source_locations(self):
        result = run("A班は午後3時、B班は午後4時。", "A班は16時、B班は15時。")
        self.assertEqual({key: [(item.line, item.text) for item in result["numbers"][key]]
                          for key in ("missing", "added")}, {"missing": [], "added": []})
        self.assertEqual(assignments(result), {
            "missing": [{"line": 1, "text": "A班: 午後3時"}, {"line": 1, "text": "B班: 午後4時"}],
            "added": [{"line": 1, "text": "A班: 16時"}, {"line": 1, "text": "B班: 15時"}],
        })

    def test_equivalent_clock_notation_and_reordered_subjects_are_not_reported(self):
        equivalent = run("A班は午後3時。", "A班は15時。")
        reordered = run("A班は3時。\nB班は4時。", "B班は4時。\nA班は3時。")
        self.assertEqual(assignments(equivalent), {"missing": [], "added": []})
        self.assertEqual(assignments(reordered), {"missing": [], "added": []})

    def test_single_changed_subject_is_not_duplicated_in_number_pointers(self):
        result = run("料金は500円。", "料金は600円。")
        self.assertEqual({key: [(item.line, item.text) for item in result["numbers"][key]]
                          for key in ("missing", "added")},
                         {"missing": [(1, "500円")], "added": [(1, "600円")]})
        self.assertEqual(assignments(result), {"missing": [], "added": []})

    def test_assignment_remains_when_multiple_number_candidates_exist(self):
        before = "A班は1件。全体で2件。"
        after = "A班は3件。全体で4件。"
        result = run(before, after)
        self.assertEqual({key: [(item.line, item.text) for item in result["numbers"][key]]
                          for key in ("missing", "added")},
                         {"missing": [(1, "1件"), (1, "2件")],
                          "added": [(1, "3件"), (1, "4件")]})
        self.assertEqual(assignments(result), {
            "missing": [{"line": 1, "text": "A班: 1件"}],
            "added": [{"line": 1, "text": "A班: 3件"}],
        })

    def test_multiple_subject_changes_keep_both_swap_candidates(self):
        before = "A班は1件。B班は2件。C班は1件。D班は3件。"
        after = "A班は2件。B班は1件。C班は3件。D班は2件。"
        result = run(before, after)
        self.assertEqual({key: [(item.line, item.text) for item in result["numbers"][key]]
                          for key in ("missing", "added")},
                         {"missing": [(1, "1件")], "added": [(1, "2件")]})
        self.assertEqual(assignments(result), {
            "missing": [{"line": 1, "text": "A班: 1件"}, {"line": 1, "text": "B班: 2件"},
                        {"line": 1, "text": "C班: 1件"}, {"line": 1, "text": "D班: 3件"}],
            "added": [{"line": 1, "text": "A班: 2件"}, {"line": 1, "text": "B班: 1件"},
                       {"line": 1, "text": "C班: 3件"}, {"line": 1, "text": "D班: 2件"}],
        })

    def test_one_subject_assignment_remains_when_number_multiset_is_unchanged(self):
        before = "A班は500円。予備として600円。"
        after = "A班は600円。予備として500円。"
        result = run(before, after)
        self.assertEqual({key: [(item.line, item.text) for item in result["numbers"][key]]
                          for key in ("missing", "added")}, {"missing": [], "added": []})
        self.assertEqual(assignments(result), {
            "missing": [{"line": 1, "text": "A班: 500円"}],
            "added": [{"line": 1, "text": "A班: 600円"}],
        })

    def test_comma_grouped_values_remain_single_assignment_values(self):
        cases = (
            ("grouped digits", "費用は3,000円。送料は4,000円。", "費用は4,000円。送料は3,000円。",
             [{"line": 1, "text": "費用: 3,000円"}, {"line": 1, "text": "送料: 4,000円"}],
             [{"line": 1, "text": "費用: 4,000円"}, {"line": 1, "text": "送料: 3,000円"}]),
            ("decimals", "比率は1.5。時間は2.5。", "比率は2.5。時間は1.5。",
             [{"line": 1, "text": "比率: 1.5"}, {"line": 1, "text": "時間: 2.5"}],
             [{"line": 1, "text": "比率: 2.5"}, {"line": 1, "text": "時間: 1.5"}]),
        )
        for label, before, after, missing, added in cases:
            with self.subTest(label=label):
                self.assertEqual(assignments(run(before, after)), {"missing": missing, "added": added})

    def test_emphasis_and_inline_code_delimiters_do_not_change_subject_identity(self):
        result = run("**A班**は3件。B班は4件。", "`A班`は4件。**B班**は3件。")
        self.assertEqual(assignments(result), {
            "missing": [{"line": 1, "text": "A班: 3件"}, {"line": 1, "text": "B班: 4件"}],
            "added": [{"line": 1, "text": "A班: 4件"}, {"line": 1, "text": "B班: 3件"}],
        })

    def test_duplicate_subjects_and_ambiguous_clauses_are_excluded(self):
        duplicate = run("A班は1件。A班は2件。", "A班は3件。A班は4件。")
        ambiguous = run("A班はB班が1件。C班はD班が2件。", "A班はB班が2件。C班はD班が1件。")
        self.assertEqual(assignments(duplicate), {"missing": [], "added": []})
        self.assertEqual({key: [(item.line, item.text) for item in ambiguous["numbers"][key]]
                          for key in ("missing", "added")}, {"missing": [], "added": []})
        self.assertEqual(assignments(ambiguous), {"missing": [], "added": []})

    def test_subject_repeated_inside_ambiguous_clause_is_excluded(self):
        before = "A班は1件。A班はB班が2件を担当すると説明した。"
        after = "A班は2件。A班はB班が1件を担当すると説明した。"
        self.assertEqual(assignments(run(before, after)), {"missing": [], "added": []})

        before = "B班は1件。A班はB班が2件を担当すると説明した。"
        after = "B班は2件。A班はB班が1件を担当すると説明した。"
        self.assertEqual(assignments(run(before, after)), {"missing": [], "added": []})

        before = "B班は1件。A班は作業後にB班が2件を担当すると説明した。"
        after = "B班は2件。A班は作業後にB班が1件を担当すると説明した。"
        self.assertEqual(assignments(run(before, after)), {"missing": [], "added": []})

        before = "A班は1件。**_A班_**はB班が2件。"
        after = "A班は2件。**_A班_**はB班が1件。"
        self.assertEqual(assignments(run(before, after)), {"missing": [], "added": []})

        cases = (
            ("adjacent closed decoration", "**注記**A班はB班が2件。"),
            ("whole clause emphasis", "**A班はB班が2件**"),
            ("crossing emphasis", "***A班**はB班が2件*"),
            ("spaced nested emphasis", "** _A班_ **はB班が2件"),
            ("code before subject", "`v2`A班はB班が2件"),
            ("spaced code subject", "` A班 `はB班が2件"),
            ("strikethrough subject", "~~A班~~はB班が2件"),
        )
        for label, clause in cases:
            with self.subTest(label=label):
                before = f"A班は1件。{clause}"
                after = clause.replace("2件", "1件")
                after = "A班は2件。" + after
                self.assertEqual(assignments(run(before, after)), {"missing": [], "added": []})

    def test_unpaired_emphasis_before_particle_does_not_hide_other_assignment(self):
        before = "A班は1件。B班は2件。対象はA班**はじめて**の作業が3件。"
        after = "A班は2件。B班は1件。対象はA班**はじめて**の作業が3件。"
        self.assertEqual(assignments(run(before, after)), {
            "missing": [{"line": 1, "text": "A班: 1件"}, {"line": 1, "text": "B班: 2件"}],
            "added": [{"line": 1, "text": "A班: 2件"}, {"line": 1, "text": "B班: 1件"}],
        })

    def test_whole_clause_emphasis_keeps_subject_identity(self):
        before = "A班は1件。**A班は2件**。"
        after = "A班は2件。**A班は1件**。"
        self.assertEqual(assignments(run(before, after)), {"missing": [], "added": []})

    def test_embedded_particle_words_are_not_treated_as_subjects(self):
        result = run("または5回、確認しながら3回。", "または3回、確認しながら5回。")
        self.assertEqual(assignments(result), {"missing": [], "added": []})

        before = "料金は100円。送料は200円。料金がらみの件。"
        after = "料金は200円。送料は100円。料金がらみの件。"
        result = run(before, after)
        self.assertEqual(assignments(result), {
            "missing": [{"line": 1, "text": "料金: 100円"}, {"line": 1, "text": "送料: 200円"}],
            "added": [{"line": 1, "text": "料金: 200円"}, {"line": 1, "text": "送料: 100円"}],
        })

    def test_plain_text_assignments_ignore_urls_and_inline_code_values(self):
        before = compare.parse_document("公式は`https://x.example/100`。", "before.txt", False, REGEX)
        after = compare.parse_document("公式は`https://x.example/200`。", "after.txt", False, REGEX)
        self.assertEqual(before.numbers, [])
        self.assertEqual(after.numbers, [])
        result = compare.compare_documents(before, after, REGEX.name)
        self.assertEqual(assignments(result), {"missing": [], "added": []})

    def test_numbers_inside_inline_code_are_not_assignment_values(self):
        result = run("A班は`3件`。", "A班は`4件`。")
        self.assertEqual(assignments(result), {"missing": [], "added": []})

    def test_assignment_values_follow_number_masking_for_emphasis(self):
        equivalent_clock = run("A班は午後**3時**。", "A班は15時。")
        equivalent_negative = run("温度は**-5**度。", "温度は-5度。")
        equivalent_escaped_negative = run("温度は**\\-5**度。", "温度は-5度。")
        self.assertEqual(assignments(equivalent_clock), {"missing": [], "added": []})
        self.assertEqual(assignments(equivalent_negative), {"missing": [], "added": []})
        self.assertEqual(assignments(equivalent_escaped_negative), {"missing": [], "added": []})

    def test_multiple_emphasized_subject_spans_are_not_partially_unwrapped(self):
        result = run("**A班**と**B班**は3件。C班は8回。", "**A班**と**B班**は4件。C班は9回。")
        self.assertEqual(assignments(result), {
            "missing": [{"line": 1, "text": "**A班**と**B班**: 3件"}, {"line": 1, "text": "C班: 8回"}],
            "added": [{"line": 1, "text": "**A班**と**B班**: 4件"}, {"line": 1, "text": "C班: 9回"}],
        })

    def test_url_and_markdown_targets_are_not_assignment_values(self):
        cases = (
            ("bare URL", "公式は https://x.example/v1", "公式は https://x.example/v2"),
            ("link target", "資料は[版](https://x.example/v1)。", "資料は[版](https://x.example/v2)。"),
            ("image target", "図は![図](https://x.example/v1)", "図は![図](https://x.example/v2)"),
            ("HTML target", '図は<img src="https://x.example/v1">。', '図は<img src="https://x.example/v2">。'),
        )
        for label, before, after in cases:
            with self.subTest(label=label):
                result = run(before, after)
                self.assertEqual({key: [(item.line, item.text) for item in result["numbers"][key]]
                                  for key in ("missing", "added")}, {"missing": [], "added": []})
                self.assertEqual(assignments(result), {"missing": [], "added": []})

    def test_plain_text_urls_are_not_assignment_values(self):
        before = compare.parse_document("公式は https://x.example/v1", "before.txt", False, REGEX)
        after = compare.parse_document("公式は https://x.example/v2", "after.txt", False, REGEX)
        result = compare.compare_documents(before, after, REGEX.name)
        self.assertEqual({key: [(item.line, item.text) for item in result["numbers"][key]]
                          for key in ("missing", "added")}, {"missing": [], "added": []})
        self.assertEqual(assignments(result), {"missing": [], "added": []})

    def test_unit_changes_remain_distinct_and_ranges_are_not_single_assignments(self):
        unit_change = run("A班は5秒。全体で8回。", "A班は5分。全体で9回。")
        self.assertEqual(assignments(unit_change), {
            "missing": [{"line": 1, "text": "A班: 5秒"}],
            "added": [{"line": 1, "text": "A班: 5分"}],
        })
        range_change = run("期間は9時-17時。", "期間は10時−18時。")
        self.assertEqual({key: [(item.line, item.text) for item in range_change["numbers"][key]]
                          for key in ("missing", "added")},
                         {"missing": [(1, "9時"), (1, "17時")], "added": [(1, "10時"), (1, "18時")]})
        self.assertEqual(assignments(range_change), {"missing": [], "added": []})

    def test_unclosed_list_fence_stops_at_container_exit_and_keeps_code_comparison(self):
        before = "- 設定例\n  ```\n  value = 1\n料金は500円。\n"
        after = "- 設定例\n  ```\n  value = 2\n料金は600円。\n"
        result = run(before, after)
        self.assertEqual({key: [(item.line, item.text) for item in result["numbers"][key]]
                          for key in ("missing", "added")},
                         {"missing": [(4, "500円")], "added": [(4, "600円")]})
        self.assertEqual({key: [(item.line, item.text) for item in result["code"][key]]
                          for key in ("missing", "added")},
                         {"missing": [(2, "  value = 1")], "added": [(2, "  value = 2")]})

    def test_unclosed_fence_content_remains_in_code_comparison(self):
        cases = (
            ("closed", "- 設定例\n  ```\n  value = 1\n  ```\n",
             "- 設定例\n  ```\n  value = 2\n  ```\n"),
            ("unclosed", "- 設定例\n  ```\n  value = 1\n",
             "- 設定例\n  ```\n  value = 2\n"),
        )
        for label, before, after in cases:
            with self.subTest(label=label):
                result = run(before, after)
                self.assertEqual({key: [(item.line, item.text) for item in result["numbers"][key]]
                                  for key in ("missing", "added")}, {"missing": [], "added": []})
                self.assertEqual({key: [(item.line, item.text) for item in result["code"][key]]
                                  for key in ("missing", "added")},
                                 {"missing": [(2, "  value = 1")], "added": [(2, "  value = 2")]})

class PermissionStatusCausalMarkersTest(unittest.TestCase):
    """許可・未定の状態・因果の接続の語を、表現の種類として数える(#141)。"""

    def assert_changed(self, before: str, after: str, kind: str):
        self.assertIn(kind, changed_markers(run(before, after)), (before, after))

    def test_permission_changes_are_reported(self):
        self.assert_changed("設定を変更してよい。", "設定を変更できる。", "permission")
        self.assert_changed("削除しても構わない。", "削除する。", "permission")
        self.assert_changed("この操作は許可されている。", "この操作を行う。", "permission")

    def test_status_words_lost_are_reported(self):
        self.assert_changed("公開日は未定である。", "公開日は来月である。", "status")
        self.assert_changed("原因は調査中である。", "原因は設定の誤りである。", "status")
        self.assert_changed("結論はまだ出ていない。", "結論は出ている。", "status")

    def test_added_or_dropped_causal_links_are_reported(self):
        self.assert_changed("速度が改善した。", "キャッシュを削除した結果、速度が改善した。", "causal")
        self.assert_changed("削除した。速度が改善した。", "削除したことで、速度が改善した。", "causal")
        self.assert_changed("負荷が高いため、応答が遅れた。", "負荷が高い。応答が遅れた。", "causal")

    def test_unchanged_wording_is_not_reported(self):
        for before, after in (("公開日は未定である。", "公開日は未定です。"),
                              ("設定を変更してよい。", "設定を変更してよいです。"),
                              ("負荷が高いため、応答が遅れた。", "負荷が高いため、応答が遅れました。")):
            changed = changed_markers(run(before, after))
            for kind in ("permission", "status", "causal"):
                self.assertNotIn(kind, changed, (before, after))

    def test_koto_de_aru_is_not_a_causal_link(self):
        """「ことである」「ことでは」は、手段・原因の「ことで」ではない。"""
        self.assertNotIn("causal", changed_markers(run("原因は共有していたことである。", "原因は共有していたことだ。")))

    def test_boundaries_of_each_pattern(self):
        for kind, before, after in (
            ("permission", "削除してもよく、保存してもよい。", "削除する。保存する。"),
            ("permission", "この変更は認められている。", "この変更を行う。"),
            ("status", "公開の予定はない。", "公開する。"),
            ("status", "結論はまだ誰も確かめていない。", "結論は確かめられている。"),
            ("causal", "利用者が増えた結果、負荷が上がった。", "利用者が増えた。負荷が上がった。"),
            ("causal", "この変更は遅延の解消につながる。", "この変更は遅延を解消する。"),
        ):
            self.assert_changed(before, after, kind)
        self.assertNotIn("causal", changed_markers(run("確認したことでは足りない。", "確認したのでは足りない。")))
        self.assertNotIn("status", changed_markers(run("まだ使う。確認した。ない。", "使う。確認した。ない。")))

    def test_known_limit_synonyms_of_the_causal_words_are_not_matched(self):
        """既知の限界: 「ので」と「ため」の言い換えは、同じ型に数える。「により」の読点のない形は数えない。"""
        self.assertNotIn("causal", changed_markers(run("負荷が高いため、応答が遅れた。", "負荷が高いので、応答が遅れた。")))
        self.assertIn("causal", changed_markers(run("削除により速度が改善した。", "削除したことにより速度が改善した。")))


class RolesTest(unittest.TestCase):
    """書き換えで原文にない担当・役割の語が足された文を、情報として示す(#136)。"""

    def test_added_roles_are_reported(self):
        result = run("APIのエラーを返す。", "担当者がAPIのエラーを確認して、管理者に通知する。")
        self.assertEqual(texts(result["roles"]["added"]), ["担当者", "管理者"])
        self.assertEqual(result["roles"]["missing"], [])

    def test_role_already_in_source_is_not_reported(self):
        result = run("担当者がAPIのエラーを確認する。", "APIのエラーは担当者が確認する。")
        self.assertEqual(result["roles"]["added"], [])

    def test_dropped_role_is_not_reported(self):
        result = run("管理者がAPIのエラーを確認する。", "APIのエラーを確認する。")
        self.assertEqual(result["roles"], {"missing": [], "added": []})

    def test_allowed_roles_are_skipped(self):
        before = compare.parse_document("APIのエラーを返す。", "b.md", True, REGEX)
        after = compare.parse_document("担当者がAPIのエラーを確認して、管理者に通知する。", "a.md", True, REGEX)
        result = compare.compare_documents(before, after, REGEX.name, allow_roles=("管理者",))
        self.assertEqual(texts(result["roles"]["added"]), ["担当者"])

    def test_roles_in_code_are_ignored(self):
        result = run("エラーを返す。", "エラーを返す。`manager` の `担当者` 設定を使う。")
        self.assertEqual(result["roles"]["added"], [])

    def test_longest_role_word_wins(self):
        result = run("エラーを返す。", "システム管理者がエラーを確認する。")
        self.assertEqual(texts(result["roles"]["added"]), ["システム管理者"])

    def test_presence_is_per_document_so_a_role_word_in_a_compound_hides_a_new_one(self):
        """既知の限界: 原文のどこかに同じ語(複合語の一部を含む)があれば、足された語は挙がらない。terms と同じ設計。"""
        result = run("営業担当者がエラーを返す。", "担当者がエラーを確認する。")
        self.assertEqual(result["roles"]["added"], [])

    def test_json_output_has_roles(self):
        with temporary_directory() as tmp:
            before, after = Path(tmp) / "b.md", Path(tmp) / "a.md"
            before.write_text("エラーを返す。\n", encoding="utf-8")
            after.write_text("管理者がエラーを確認する。\n", encoding="utf-8")
            code, out, _ = run_script(SCRIPT, str(before), str(after), "--tokenizer", "regex", "--json")
            self.assertEqual(code, 0)
            roles = json.loads(out)["roles"]
            self.assertEqual([item["text"] for item in roles["added"]], ["管理者"])
            self.assertEqual(roles["missing"], [])

    def test_cli_prints_roles_and_accepts_allow_role(self):
        with temporary_directory() as tmp:
            before, after = Path(tmp) / "b.md", Path(tmp) / "a.md"
            before.write_text("エラーを返す。\n", encoding="utf-8")
            after.write_text("担当者がエラーを確認する。\n", encoding="utf-8")
            code, out, _ = run_script(SCRIPT, str(before), str(after), "--tokenizer", "regex")
            self.assertEqual(code, 0)
            self.assertIn("roles: 0 missing, 1 added", out)
            code, out, _ = run_script(SCRIPT, str(before), str(after), "--tokenizer", "regex", "--allow-role", "担当者")
            self.assertEqual(code, 0)
            self.assertIn("roles: 0 missing, 0 added", out)


class ListIndentedCodeTest(unittest.TestCase):
    def test_changes_in_list_indented_code_are_reported_as_code(self):
        result = run("- 手順\n\n      limit = 30\n", "- 手順\n\n      limit = 45\n")
        self.assertEqual(texts(result["numbers"]["missing"]), ["30"])  # 本文の比較は、v0.26.0 と同じく行う
        self.assertEqual(texts(result["code"]["missing"]), ["limit = 30"])
        self.assertEqual(texts(result["code"]["added"]), ["limit = 45"])

    def test_unchanged_list_indented_code_has_no_pointers(self):
        text = "- 手順\n\n      limit = 30\n"
        result = run(text, text)
        for kind in compare.ITEM_KINDS:
            self.assertEqual(result[kind], {"missing": [], "added": []}, kind)

    def test_indented_code_and_a_fence_are_not_interchangeable(self):
        for fenced in ("x = 45", "      x = 45", "\0x = 45"):
            with self.subTest(fenced):
                before = f"- 手順\n\n      x = 30\n\n~~~\n{fenced}\n~~~\n"
                after = before.replace("30", "99").replace("45", "30").replace("99", "45")
                self.assertNotEqual(run(before, after)["code"], {"missing": [], "added": []})

    def test_a_fence_still_matches_the_same_inline_code(self):
        before = "設定名は `option` です。\n既定の `option` を使います。\n"
        after = "設定名は次のとおりです。\n\n~~~text\n`option`\n~~~\n既定の `option` を使います。\n"
        self.assertEqual(run(before, after)["code"], {"missing": [], "added": []})

    def test_a_number_in_code_does_not_hide_a_removed_number_in_the_text(self):
        before = "- 受け付ける件数の上限は、\n  30件です。\n\n      # 30件まで\n"
        after = "- 受け付ける件数には、\n上限があります。\n\n      # 30件まで\n"  # 後ろは継続行のあとで、認識しない
        self.assertEqual(texts(run(before, after)["numbers"]["missing"]), ["30件"])

    def test_code_recognized_on_one_side_only_changes_code_alone(self):
        result = run("- 手順は\n次のとおり。\n\n      limit = 30\n", "- 手順は次のとおり。\n\n      limit = 30\n")
        self.assertEqual(texts(result["code"]["added"]), ["limit = 30"])
        for kind in compare.ITEM_KINDS:
            if kind != "code":
                self.assertEqual(result[kind], {"missing": [], "added": []}, kind)

    def test_the_list_marker_width_does_not_change_indented_code(self):
        result = run("- 手順\n\n      x = 30\n", "1. 手順\n\n       x = 30\n")
        self.assertEqual(result["code"], {"missing": [], "added": []})


class RequestAndLimitTest(unittest.TestCase):
    """「いただけます」「できるだけ」は限定にせず(#257)、問いと条件の形の依頼は依頼に数える(#259)。"""

    def test_itadake_and_dekirudake_are_not_limits(self):
        for text in ("資料を送っていただけますか。", "承認をいただけないと困ります。", "ご確認いただけましたら幸いです。",
                     "できるだけ早く返送します。", "できる限り早く返送します。", "可能な限り早く返送します。",
                     "出来るだけ早く返送します。", "今後できるだけ早く返送します。", "できるだけ、早く返送します。",
                     "できるだけとなりの席に座ります。"):
            with self.subTest(text=text):
                counts = compare.count_markers(text, REGEX)
                self.assertEqual((counts["limit"], counts["ability"]), (0, 0))

    def test_real_limits_stay(self):
        for text in ("管理者だけが設定できます。", "受付を聞いただけです。", "予約できるだけで、支払いはできない。",
                     "作業ができるだけの時間がある。", "閲覧できるだけ、編集はしない。", "対象は閲覧できるだけとなります。",
                     "対象は閲覧できるだけとされています。", "対象は閲覧できるだけとさせていただきます。",
                     "今後できるだけ、早く返送します。", "ゲストは閲覧できるだけ。", "ゲストは閲覧できるだけだ。",
                     "閲覧できるだけなので、編集は頼む。", "閲覧できるだけなら無料です。", "権限を閲覧できるだけに絞る。",
                     "ゲストは閲覧できるだけとします。"):
            with self.subTest(text=text):
                self.assertEqual(compare.count_markers(text, REGEX)["limit"], 1)
        # かっこ書きと「という」が続く形も、限定と可能のまま残す。
        for text in ("閲覧できるだけ(編集は管理者)です。", "閲覧できるだけ（編集は管理者）です。",
                     "閲覧できるだけという制限があります。", "閲覧できるだけといった制限があります。"):
            with self.subTest(text=text):
                counts = compare.count_markers(text, REGEX)
                self.assertEqual((counts["limit"], counts["ability"], counts["effort"]), (1, 1, 0))
        self.assertEqual(changed_markers(run("閲覧できるだけ(編集は管理者)です。", "閲覧だけできます(編集は管理者)。")), {})
        for before, after in (("管理者だけが設定できます。", "管理者が設定できます。"), ("受付を聞いただけです。", "受付を聞きました。")):
            with self.subTest(before=before, after=after):
                self.assertEqual(changed_markers(run(before, after)), {"limit": (1, 0)})

    def test_losing_an_effort_word_is_reported(self):
        # 「できるだけ」を限定と可能から外しても、努力目標が確約に変わる書き換えは、努力の程度(effort)の減少として出す。
        for before, after in (("可能な限り24時間以内に復旧します。", "24時間以内に復旧します。"), ("できるだけ早く返送します。", "早く返送します。"),
                              ("できる限り早く返送します。", "早く返送します。"), ("なるべく早く返送します。", "早く返送します。"),
                              ("極力、手作業を減らします。", "手作業を減らします。")):
            with self.subTest(before=before, after=after):
                self.assertEqual(changed_markers(run(before, after)), {"effort": (1, 0)})
        self.assertEqual(changed_markers(run("必ず対応します。", "できるだけ対応します。")), {"emphasis": (1, 0), "effort": (0, 1)})

    def test_effort_words_and_limits_are_told_apart(self):
        for text in ("できるだけ早く返送します。", "できるだけの時間を確保します。", "できるだけ、早く返送します。", "可能なかぎり対応します。",
                     "出来る限り対応します。", "なるべく早く返送します。", "極力減らします。"):
            with self.subTest(text=text):
                self.assertEqual(compare.count_markers(text, REGEX)["effort"], 1)
        for text in ("予約できるだけで、支払いはできない。", "作業ができるだけの時間がある。", "閲覧できるだけ、編集はしない。",
                     "ゲストは閲覧できるだけ。", "今後できるだけ、早く返送します。", "管理者だけが設定できます。"):
            with self.subTest(text=text):
                self.assertEqual(compare.count_markers(text, REGEX)["effort"], 0)

    def test_narubeku_that_is_not_an_effort_word(self):
        # 「責任者となるべく(なるために)」の「なるべく」は、努力の程度ではない。「異なるべく」「なるべくしてなった」も同じ。
        # 「に」に続く形は、読点が続くとき(「リーダーになるべく、」)だけ、「なるために」の意味として除く。
        for text in ("次の責任者となるべく、研修を受けています。", "次の責任者となるべく研修を受けています。", "リーダーになるべく、努力しています。",
                     "他社と異なるべく設計しました。", "この障害は、なるべくしてなりました。", "リーダーになるべくしてなりました。",
                     "この結果は、なるべくしてなった。", "なるべくして成った結果です。"):
            with self.subTest(text=text):
                self.assertEqual(compare.count_markers(text, REGEX)["effort"], 0)
        for before, after in (("次の責任者となるべく、研修を受けています。", "次の責任者になるために、研修を受けています。"),
                              ("リーダーになるべく、研修を受けています。", "リーダーになるために、研修を受けています。")):
            with self.subTest(before=before):
                self.assertEqual(changed_markers(run(before, after)), {})

    def test_narubeku_after_ni_is_an_effort_word(self):
        # 「に」に続く「なるべく」は、手元の実例(外来語の表記の「原音や原つづりになるべく近く」)で、努力の程度だった。落とすと、候補が出る。
        # 「なるべくしてください」の「して」は、「なるべくしてなった」と違い、努力の程度に続く動詞である。
        for text in ("今後なるべく早く返送します。", "明日からなるべく早く起きます。", "変更は、なるべくしないでください。", "作業をなるべく減らします。",
                     "今週中になるべく対応します。", "お客様になるべく早く回答します。", "原音になるべく近く書き表します。",
                     "事前の連絡は、なるべくしてください。", "事前の連絡はなるべくしてほしいです。", "担当者になるべくしてもらいます。"):
            with self.subTest(text=text):
                self.assertEqual(compare.count_markers(text, REGEX)["effort"], 1)
        self.assertEqual(changed_markers(run("今週中になるべく対応します。", "今週中に対応します。")), {"effort": (1, 0)})
        self.assertEqual(changed_markers(run("事前の連絡はなるべくしてほしいです。", "事前の連絡はしてほしいです。")), {"effort": (1, 0)})
        self.assertEqual(changed_markers(run("お客様にできるだけ早く回答します。", "お客様になるべく早く回答します。")), {})
        # 限界: 形では区別できない。「に・く」に続く「なるために」の意味は数え、「と」に続く努力の程度と「に…なるべく、」は数えない。
        for text, count in (("リーダーになるべく努力しています。", 1), ("強くなるべく練習しています。", 1),
                            ("担当者となるべく早く相談します。", 0), ("午前中になるべく、済ませます。", 0)):
            with self.subTest(text=text):
                self.assertEqual(compare.count_markers(text, REGEX)["effort"], count)

    def test_question_and_conditional_requests_are_counted(self):
        for text in ("資料を送っていただけますか。", "お送りいただけますか。", "ご対応いただけませんか。", "ご対応いただけないでしょうか。",
                     "確認をお願いできますでしょうか。", "手伝ってもらえますか。", "教えてくれませんか。", "承認をもらえますか。",
                     "資料を送っていただければ幸いです。", "資料を送っていただけましたら幸いです。", "資料を送っていただけますと幸いです。",
                     "資料を読んでもらえますか。", "資料を送っていただけるでしょうか。", "ご確認頂けますと幸いです。"):
            with self.subTest(text=text):
                self.assertEqual(compare.count_markers(text, REGEX)["request"], 1)
        for text in ("素材をいただければ反映します。", "確認してもらえると助かります。"):
            with self.subTest(text=text):
                self.assertEqual(compare.count_markers(text, REGEX)["request"], 0)

    def test_losing_a_question_request_is_reported(self):
        for before, after in (("資料を送っていただけますか。", "資料を送ります。"), ("お送りいただけますか。", "お送りします。"),
                              ("資料を送っていただければ幸いです。", "資料を送ります。"), ("いただけましたら幸いです。", "送ります。")):
            with self.subTest(before=before, after=after):
                self.assertEqual(changed_markers(run(before, after)).get("request"), (1, 0))

    def test_rewrites_between_request_forms_change_no_marker(self):
        for before, after in (("資料を送っていただけますか。", "資料を送ってください。"),
                              ("できるだけ早く返送します。", "なるべく早く返送します。"),
                              ("確認して頂けますか。", "確認していただけますか。"),
                              ("お送りいただけますか。", "お送りください。"),
                              ("可能な限り対応します。", "可能なかぎり対応します。"),
                              ("できるだけ早く返送します。", "できる限り早く返送します。"),
                              ("可能な限り対応します。", "できるだけ対応します。"),
                              ("出来るだけ対応します。", "できるだけ対応します。"),
                              ("資料を確認していただけますと幸いです。", "資料をご確認ください。"),
                              ("資料を確認していただけましたら幸いです。", "資料をご確認ください。")):
            with self.subTest(before=before, after=after):
                self.assertEqual(changed_markers(run(before, after)), {})


class NegationFormsTest(unittest.TestCase):
    """漢字が続く「ず」、「なしで」などの打ち消しを否定に数える(#260)。"""

    def test_new_negation_forms_are_counted(self):
        for before, after, expected in (("内容を確認して送信します。", "内容を確認せず送信します。", (0, 1)),
                                        ("管理者の承認を得て公開します。", "管理者の承認なしで公開します。", (0, 1)),
                                        ("AIを使わずに作成します。", "AIを使って作成します。", (1, 0)),
                                        ("説明を読まずに同意します。", "説明を読んで同意します。", (1, 0)),
                                        ("`sudo` を使って実行します。", "`sudo` なしで実行します。", (0, 1))):
            with self.subTest(after=after):
                self.assertEqual(changed_markers(run(before, after)).get("negation"), expected)
        for text in ("間をおかず再試行します。", "使わず API を呼びます。", "VPNなしで接続します。", "「申請」なしで公開します。",
                     "確認することなしに送ります。", "許可を得ずサーバーを止めます。", "確認せず「送信」を押します。"):
            with self.subTest(text=text):
                self.assertEqual(REGEX.negations(text), 1)

    def test_words_that_only_look_negative_are_not_counted(self):
        for text in ("ゆず果汁を加える。", "くず鉄を回収する。", "当日まず会場を確認する。", "必ず保存する。", "思わず声が出た。",
                     "相変わらず好調です。", "少なからず影響がある。", "残らず回収する。", "とりあえず保存する。", "かならず確認する。",
                     "おもわず声が出た。", "相変らず好調です。", "あいかわらず好調です。", "すくなからず影響がある。", "のこらず回収する。",
                     "取り敢えず保存する。", "雨にも関わらず実施する。", "雨にも拘らず実施する。", "先ず会場を確認する。"):
            with self.subTest(text=text):
                self.assertEqual(REGEX.negations(text), 0)

    def test_only_the_conjunction_nimo_kakawarazu_is_not_a_negation(self):
        # 逆接の「にもかかわらず」は数えない。「誰とも関わらず」「何も拘らず」は打ち消しなので、これまでどおり数える。
        for text in ("誰とも関わらずに作業します。", "誰とも関わらず、作業します。", "だれともかかわらずに過ごします。", "何も拘らずに決めます。"):
            with self.subTest(text=text):
                self.assertEqual(REGEX.negations(text), 1)
        for text in ("雨にも関わらず、実施します。", "それにもかかわらず続けます。", "大型にも拘らず、静かです。"):
            with self.subTest(text=text):
                self.assertEqual(REGEX.negations(text), 0)
        self.assertEqual(changed_markers(run("誰とも関わらずに作業します。", "皆と関わって作業します。")).get("negation"), (1, 0))

    def test_verb_negations_spelled_like_adverbs_are_still_counted(self):
        # 「残らず」「絶えず」は動詞の打ち消しにもなる。「に・と・も」か句読点が続く形は、これまでどおり数える。
        for text in ("ログが残らず、追跡に困ります。", "設定が残らずに終わります。", "履歴がのこらず、追跡に困ります。",
                     "問い合わせが絶えず、件数を記録します。", "通信が途絶えずに続きます。", "影響をあたえずに実行します。"):
            with self.subTest(text=text):
                self.assertEqual(REGEX.negations(text), 1)
        for before, after in (("ログが残らず、追跡に困ります。", "ログが残り、追跡に使えます。"),
                              ("通信が途絶えずに続きます。", "通信が途絶えて続きます。")):
            with self.subTest(before=before, after=after):
                self.assertEqual(changed_markers(run(before, after)).get("negation"), (1, 0))
        # 限界: 副詞でも、読点が続く形は数える(これまでと同じ)。漢字などが続く形では、副詞として除く。
        for text, expected in (("一つ残らず、回収します。", 1), ("絶えず、監視します。", 1), ("一つ残らず回収します。", 0),
                               ("絶えず監視します。", 0), ("通信が途絶えず継続します。", 0)):
            with self.subTest(text=text):
                self.assertEqual(REGEX.negations(text), expected)

    def test_spelling_changes_do_not_change_the_negation_count(self):
        for before, after in (("かならず保存する。", "必ず保存する。"), ("大型にもかかわらず静かです。", "大型なのに静かです。"),
                              ("承認無しで公開します。", "承認なしで公開します。"), ("取りあえず確認する。", "とりあえず確認する。"),
                              ("たえず監視する。", "絶えず監視する。"), ("有無にかかわらず適用する。", "有無に関係なく適用する。")):
            with self.subTest(before=before, after=after):
                self.assertNotIn("negation", changed_markers(run(before, after)))


class BoundsTest(unittest.TestCase):
    """数値の境界の語(まで・から・以上など)の入れ替えと脱落を示す(#255)。"""

    def test_swapped_and_dropped_bounds_are_reported(self):
        for before, after, expected in (
            ("提出は14時からです。", "提出は14時までです。", (["14時から"], ["14時まで"])),
            ("17時までに提出します。", "17時から提出します。", (["17時まで"], ["17時から"])),
            ("添付は3件までです。", "添付は3件です。", (["3件まで"], [])),
            ("5人以上で申請できます。", "5人超で申請できます。", (["5人以上"], ["5人超"])),
            ("上限は10%以下です。", "上限は10%未満です。", (["10%以下"], ["10%未満"])),
            ("3日以内に返送します。", "3日以降に返送します。", (["3日以内"], ["3日以降"])),
            ("3日前まで変更できます。", "3日前から変更できます。", (["3日前まで"], ["3日前から"])),
            ("3月31日(火)までに出します。", "3月31日(火)から出します。", (["31日(火)まで"], ["31日(火)から"])),
            ("2026年度からは対象外です。", "2026年度までは対象外です。", (["2026年度から"], ["2026年度まで"])),
            ("3営業日以内に返します。", "3営業日以降に返します。", (["3営業日以内"], ["3営業日以降"])),
            ("200文字以内で書きます。", "200文字以上で書きます。", (["200文字以内"], ["200文字以上"])),
            ("14時半から受け付けます。", "14時半まで受け付けます。", (["14時半から"], ["14時半まで"])),
            ("3月末まで有効です。", "3月末から有効です。", (["3月末まで"], ["3月末から"])),
            ("添付は**3件**までです。", "添付は**3件**以上です。", (["3件まで"], ["3件以上"])),
            ("定員は10名以上です。", "定員は10名以下です。", (["10名以上"], ["10名以下"])),
            ("2時間以内に返します。", "2時間以降に返します。", (["2時間以内"], ["2時間以降"])),
            ("10%超伸びた。", "10%伸びた。", (["10%超"], [])),
            ("10 名超が参加した。", "10 名が参加した。", (["10名超"], [])),
            ("5%超低下した。", "5%低下した。", (["5%超"], [])),
            ("3.10 超が対象だ。", "3.10 が対象だ。", (["3.10超"], [])),
            ("3日以前の記録を消します。", "3日以降の記録を消します。", (["3日以前"], ["3日以降"])),
            ("添付は3件まで、画像も3件までです。", "添付は3件まで、画像も3件です。", (["3件まで"], [])),
            ("参加者が10 名超増えた。", "参加者が10 名増えた。", (["10名超"], [])),
            ("10時からなるべく早く来る。", "10時になるべく早く来る。", (["10時から"], [])),
            ("5ユーザーまで使えます。", "5ユーザーが使えます。", (["5ユーザーまで"], [])),
        ):
            with self.subTest(before=before, after=after):
                self.assertEqual(bounds(run(before, after)), expected)

    def test_words_that_are_not_bounds(self):
        for text in ("3名超過です。", "5台 超小型PCを配る。", "5台超小型PCを配る。", "5台 超軽量のPCを配る。",
                     "3人からなる班です。", "5名から成る班です。", "金曜日までに提出する。", "3部からなり、付録もある。",
                     "3章から成り、付録もある。"):
            with self.subTest(text=text):
                self.assertEqual(document_bounds(text), [])
        for text, expected in (("10時からなら対応する。", ["10時から"]), ("4月から成績を付ける。", ["4月から"])):
            with self.subTest(text=text):
                self.assertEqual(document_bounds(text), expected)

    def test_emphasis_and_multiplication_do_not_change_bounds(self):
        for before, after in (
            ("添付は**3**件までです。", "添付は3件までです。"), ("添付は3件**まで**です。", "添付は3件までです。"),
            ("5台 **超**軽量のPCを配る。", "5台 超軽量のPCを配る。"), ("3人**から**なる班です。", "3人からなる班です。"),
            ("2*3万円まで、**税込**です。", "2×3万円まで、**税込**です。"),
            ("2＊3万円まで、**税込**です。", "2×3万円まで、**税込**です。"),
            ("作業は2*3時間まで、**移動時間を含む**。", "作業は2×3時間まで、**移動時間を含む**。"),
            ("詳細は https://example.com/2*3/2026年まで.pdf を参照してください。",
             "詳細は https://example.com/2*3/2026年まで.pdf を見てください。"),
            ("受付は10~17時までです。", "受付は10〜17時までです。"),
        ):
            with self.subTest(before=before, after=after):
                self.assertEqual(bounds(run(before, after)), ([], []))
        # 乗算の記号を消すと値が変わるので、差が出る
        self.assertEqual(bounds(run("2*3万円まで、**税込**です。", "23万円まで、**税込**です。")), (["3万円まで"], ["23万円まで"]))
        self.assertEqual(bounds(run("作業は2*3時間まで、**移動時間を含む**。", "作業は23時間まで、**移動時間を含む**。")),
                         (["3時間まで"], ["23時間まで"]))
        self.assertEqual(document_bounds("詳細は https://example.com/2*3/2026年まで.pdf を参照。"), [])

    def test_rewording_that_keeps_the_bound_is_quiet(self):
        for before, after in (
            ("受付は3件迄です。", "受付は3件までです。"), ("受付は午後5時までです。", "受付は17時までです。"),
            ("申込は3月以降で、定員は10名以内です。", "申込は3月以降です。定員は10名以内です。"),
            ("定員は10名以内です。申込は3月以降です。", "申込は3月以降、定員は10名以内です。"),
            ("午後5時までに提出してください。", "提出は午後5時までにしてください。"),
            ("定員は１０名以内です。", "定員は10名以内です。"), ("3名超過です。", "3名上回る見込みです。"),
        ):
            with self.subTest(before=before, after=after):
                self.assertEqual(bounds(run(before, after)), ([], []))

    def test_tables_code_and_prefixed_lines(self):
        for text, expected in (
            ("| 件数 | 期限 |\n| --- | --- |\n| 10件まで | 3日以内 |\n", ["10件まで", "3日以内"]),
            ("| 10件 | まで受け付ける |\n", []), ("```\n3件まで\n```\n", []), ("`3件まで` と書く。\n", []),
            ("> - 定員は10名以内です。\n", ["10名以内"]), ("## 受付は3件まで\n", ["3件まで"]),
        ):
            with self.subTest(text=text):
                self.assertEqual(document_bounds(text), expected)

    def test_cli_shows_bounds_in_text_and_json(self):
        with temporary_directory() as tmp:
            before, after = Path(tmp) / "b.md", Path(tmp) / "a.md"
            before.write_text("添付は3件までです。\n受付は5人以上です。\n期限は3日以内です。\n", encoding="utf-8")
            after.write_text("添付は3件です。\n受付は5人超です。\n期限は3日です。\n", encoding="utf-8")
            code, out, _ = run_script(SCRIPT, str(before), str(after), "--tokenizer", "regex")
            self.assertEqual(code, 0)
            self.assertIn("bounds: 3 missing, 1 added", out)
            self.assertIn(f"{before}:1  missing  3件まで", out)
            self.assertIn(f"{after}:2  added    5人超", out)
            code, out, _ = run_script(SCRIPT, str(before), str(after), "--tokenizer", "regex", "--json")
            self.assertEqual(code, 0)
            found = json.loads(out).get("bounds", {"missing": [], "added": []})
            self.assertEqual(found["missing"], [{"line": 1, "text": "3件まで"}, {"line": 2, "text": "5人以上"},
                                                {"line": 3, "text": "3日以内"}])
            self.assertEqual(found["added"], [{"line": 2, "text": "5人超"}])
            code, out, _ = run_script(SCRIPT, str(before), str(after), "--tokenizer", "regex", "--max", "1")
            self.assertEqual(code, 0)
            self.assertIn("bounds: 3 missing, 1 added", out)
            self.assertIn("2 more not shown", out)
            self.assertNotIn("missing  5人以上", out)

    def test_every_item_kind_is_listed(self):
        result = run("添付は3件までです。", "添付は3件です。")
        item_results = {key for key, value in result.items()
                        if isinstance(value, dict) and set(value) == {"missing", "added"}}
        self.assertEqual(item_results, set(compare.ITEM_KINDS))
        self.assertIn("bounds", compare.ITEM_KINDS)


class CountsTest(unittest.TestCase):
    """同じ値が書き換え後にも残る欠落に、出現回数を添える(#256)。"""

    CASES = (
        ("受付は午後2時です。説明会も午後2時です。", "受付と説明会は午後2時です。", [(1, "午後2時", (2, 1))]),
        ("受付は午後2時です。\n説明会も午後2時です。\n", "受付は午後2時です。\n", [(2, "午後2時", (2, 1))]),
        ("受付の定員は10名です。説明会の定員も10名です。", "受付と説明会の定員はどちらも10名です。", [(1, "10", (2, 1))]),
        ("点検は午前9時。撮影も午前9時。反省会は午後5時。", "点検と撮影は午前9時。", [(1, "午前9時", (2, 1)), (1, "午後5時", None)]),
        ("受付の定員は10名です。説明会の定員も10名です。", "受付の定員は10名です。", [(1, "10", (2, 1))]),
        ("受付は 10 名です。説明会も 10 名です。", "どちらも 10 名です。", [(1, "10", (2, 1))]),
    )

    def missing(self, before: str, after: str) -> list:
        return compare.to_json(run(before, after), "before.md", "after.md")["numbers"]["missing"]

    def test_kept_values_show_counts(self):
        for before, after, expected in self.CASES:
            with self.subTest(before=before, after=after):
                self.assertEqual([(item["line"], item["text"], item.get("counts")) for item in self.missing(before, after)],
                                 [(line, text, count and {"before": count[0], "after": count[1]})
                                  for line, text, count in expected])

    def test_missing_items_are_unchanged(self):
        for before, after, expected in self.CASES:
            with self.subTest(before=before, after=after):
                self.assertEqual([(item["line"], item["text"]) for item in self.missing(before, after)],
                                 [(line, text) for line, text, _ in expected])

    def test_no_counts_when_the_value_is_gone_or_differs(self):
        for before, after in (
            ("参加は10社。定員は10名。", "定員は10名。"), ("参加は 10 社。定員は 10 名。", "定員は 10 名。"),
            ("定員は10名。契約は10名義。", "定員は10名。"), ("予定は10人と10人日。", "予定は10人。"),
            ("台数は10サーバーと10サービス。", "台数は10サーバー。"), ("会議は午後9時に始まる。", "会議は9時に始まる。"),
            ("版は3.10です。別の版も3.10です。", "版はどちらも3.10です。"),
        ):
            with self.subTest(before=before, after=after):
                missing = self.missing(before, after)
                self.assertTrue(missing)
                self.assertEqual([item.get("counts") for item in missing], [None] * len(missing))

    def test_cli_text_shows_counts(self):
        with temporary_directory() as tmp:
            before, after = Path(tmp) / "b.md", Path(tmp) / "a.md"
            before.write_text("受付は午後2時です。説明会も午後2時です。\n", encoding="utf-8")
            after.write_text("受付と説明会は午後2時です。\n", encoding="utf-8")
            code, out, _ = run_script(SCRIPT, str(before), str(after), "--tokenizer", "regex")
            self.assertEqual(code, 0)
            self.assertIn(f"{before}:1  missing  午後2時  (count 2 -> 1)", out)
            code, out, _ = run_script(SCRIPT, str(before), str(after), "--tokenizer", "regex", "--json")
            self.assertEqual(code, 0)
            self.assertEqual(json.loads(out)["numbers"]["missing"],
                             [{"line": 1, "text": "午後2時", "counts": {"before": 2, "after": 1}}])


class SudachiNashiOverlapTest(unittest.TestCase):
    """形態素で数えた位置と重なる「なしで」は足さない(#260)。偽の形態素を使うので、辞書は要らない。"""

    def count(self, text: str, counted: str = "") -> int:
        class Morpheme:
            def part_of_speech(self):
                return ("形容詞",)

            def normalized_form(self):
                return "無い"

            def begin(self):
                return text.index(counted)

            def end(self):
                return text.index(counted) + len(counted)

        analyzer = object.__new__(compare.SudachiAnalyzer)
        analyzer._morphemes = lambda _: [Morpheme()] if counted else []
        return analyzer.negations(text)

    def test_nashi_missed_by_the_dictionary_is_added(self):
        self.assertEqual(self.count("承認なしで公開します。"), 1)

    def test_nashi_counted_by_the_dictionary_is_not_added_again(self):
        self.assertEqual(self.count("承認なしで公開します。", "なし"), 1)
        # 正規表現は前の空白も含めて拾うので、形態素とは一部だけ重なる
        self.assertEqual(self.count("承認 なしで公開します。", "なし"), 1)
        self.assertEqual(self.count("確認せず、承認なしで公開します。", "ず"), 2)


if __name__ == "__main__":
    unittest.main()
