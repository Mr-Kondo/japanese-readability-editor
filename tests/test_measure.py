"""scripts/measure.py のテスト。"""

import json
import time
import unittest
from pathlib import Path

from helpers import FIXTURES, SCRIPTS_DIR, load_module, run_script, temporary_directory

measure = load_module("measure", SCRIPTS_DIR / "measure.py")
SCRIPT = SCRIPTS_DIR / "measure.py"


def analyze(text: str, **kwargs):
    return measure.analyze_text(text, "test.md", **kwargs)


class OrdinaryTextTest(unittest.TestCase):
    def test_counts_for_plain_sentences(self):
        text = (FIXTURES / "sample_ja.md").read_text(encoding="utf-8")
        metrics = analyze(text).metrics
        self.assertEqual(metrics.paragraphs, 2)
        self.assertEqual(metrics.sentences, 4)
        self.assertEqual(metrics.chars, 38)  # 見出しは数えない
        self.assertEqual(metrics.long_paragraphs, 0)
        self.assertEqual(metrics.long_sentences, 0)
        self.assertEqual(metrics.commas, 0)

    def test_character_ratios(self):
        metrics = analyze("漢字ひらがな。").metrics
        data = metrics.to_dict()
        self.assertEqual(metrics.chars, 7)
        self.assertEqual(metrics.kanji, 2)
        self.assertEqual(metrics.hiragana, 4)
        self.assertAlmostEqual(data["kanji_ratio"], 2 / 7, places=3)
        self.assertAlmostEqual(data["hiragana_ratio"], 4 / 7, places=3)

    def test_commas_per_sentence(self):
        data = analyze("りんご、みかん、ぶどうを買った。次に帰った。").metrics.to_dict()
        self.assertEqual(data["sentences"], 2)
        self.assertEqual(data["commas_per_sentence"], 1.0)

    def test_average_lengths(self):
        data = analyze("あいう。\n\nえおかきく。").metrics.to_dict()
        self.assertEqual(data["paragraphs"], 2)
        self.assertEqual(data["avg_paragraph_length"], 5.0)
        self.assertEqual(data["avg_sentence_length"], 5.0)

    def test_empty_text_does_not_divide_by_zero(self):
        data = analyze("").metrics.to_dict()
        self.assertEqual(data["chars"], 0)
        self.assertEqual(data["avg_sentence_length"], 0.0)


class LongSentenceTest(unittest.TestCase):
    def test_sentence_threshold_is_inclusive_at_46(self):
        self.assertEqual(analyze("あ" * 45 + "。").metrics.long_sentences, 1)  # 句点を含めて46字
        self.assertEqual(analyze("あ" * 44 + "。").metrics.long_sentences, 0)  # 句点を含めて45字

    def test_thresholds_are_configurable(self):
        metrics = analyze("あ" * 20 + "。", sentence_threshold=10).metrics
        self.assertEqual(metrics.long_sentences, 1)

    def test_quoted_period_does_not_split_a_sentence(self):
        sentences = measure.split_sentences("「今日は晴れ。」と言った。次の文。")
        self.assertEqual([s for _, s in sentences], ["「今日は晴れ。」と言った。", "次の文。"])

    def test_parenthetical_sentence_ends_at_the_closing_bracket(self):
        sentences = measure.split_sentences("（詳細は後述する。）次へ進む。")
        self.assertEqual([s for _, s in sentences], ["（詳細は後述する。）", "次へ進む。"])

    def test_text_without_a_terminator_is_one_sentence(self):
        self.assertEqual(analyze("句点のない箇条書き").metrics.sentences, 1)


class ShortRunTest(unittest.TestCase):
    def runs(self, text: str, **kwargs) -> int:
        return analyze(text, **kwargs).metrics.short_runs

    def test_three_short_sentences_in_a_row_are_a_run(self):
        self.assertEqual(self.runs("あ。い。う。"), 1)
        self.assertEqual(self.runs("あ。い。"), 0)

    def test_sentence_threshold_is_exclusive_at_20(self):
        self.assertEqual(self.runs(("あ" * 18 + "。") * 3), 1)  # 句点を含めて19字
        self.assertEqual(self.runs(("あ" * 19 + "。") * 3), 0)  # 句点を含めて20字

    def test_thresholds_are_configurable(self):
        self.assertEqual(self.runs("あ。い。", short_run_length=2), 1)
        self.assertEqual(self.runs(("あ" * 19 + "。") * 3, short_sentence_threshold=21), 1)

    def test_a_longer_sentence_ends_the_run(self):
        longer = "あ" * 24 + "。"
        text = f"あ。い。{longer}う。え。"
        self.assertEqual(self.runs(text), 0)
        self.assertEqual(self.runs(text, short_run_length=2), 2)

    def test_two_runs_in_one_paragraph_are_counted_separately(self):
        self.assertEqual(self.runs("あ。い。う。" + "あ" * 24 + "。え。お。か。"), 2)

    def test_fragment_without_a_terminator_ends_the_run(self):
        self.assertEqual(self.runs("あ。い。う"), 0)  # 「う」は句点がなく、短い文ではない
        self.assertEqual(self.runs("あ。い。う。え"), 1)

    def test_exclamation_and_question_marks_count_as_terminators(self):
        self.assertEqual(self.runs("本当？ そう！ ええ。"), 1)

    def test_closing_bracket_after_the_period_is_ignored(self):
        self.assertEqual(self.runs("あ。（い。）う。"), 1)  # 「（い。）」は括弧の直後で1文になる

    def test_a_run_does_not_cross_paragraphs(self):
        self.assertEqual(self.runs("あ。い。\n\nう。え。"), 0)

    def test_a_run_does_not_cross_list_items(self):
        self.assertEqual(self.runs("- あ。\n- い。\n- う。"), 0)

    def test_a_minimum_length_below_one_does_not_count_empty_runs(self):
        self.assertEqual(self.runs("あ。", short_run_length=0), 1)
        self.assertEqual(self.runs("あ" * 24 + "。", short_run_length=0), 0)

    def test_candidate_reports_line_sentences_length_and_preview(self):
        text = "# 題\n\nここは短くない長さを超えている文章で書かれています。はい。そう。です。"
        (candidate,) = analyze(text).short_runs
        self.assertEqual(
            (candidate.line, candidate.sentences, candidate.length, candidate.preview),
            (3, 3, 9, "はい。そう。です。"))


class LongParagraphTest(unittest.TestCase):
    def test_paragraph_threshold_is_inclusive_at_200(self):
        exactly_200 = ("あ" * 49 + "。") * 4
        self.assertEqual(analyze(exactly_200).metrics.long_paragraphs, 1)
        self.assertEqual(analyze(exactly_200[:-1]).metrics.long_paragraphs, 0)

    def test_short_sentences_can_still_make_a_long_paragraph(self):
        metrics = analyze(("あ" * 39 + "。") * 5).metrics  # 200字。文は40字ずつ
        self.assertEqual(metrics.long_paragraphs, 1)
        self.assertEqual(metrics.long_sentences, 0)

    def test_blank_line_ends_a_paragraph(self):
        text = ("あ" * 49 + "。") * 2 + "\n\n" + ("あ" * 49 + "。") * 2
        self.assertEqual(analyze(text).metrics.long_paragraphs, 0)

    def test_wrapped_lines_are_one_paragraph_and_report_the_first_line(self):
        lines = ["あ" * 49 + "。"] * 4
        result = analyze("# 見出し\n\n" + "\n".join(lines))
        self.assertEqual(result.metrics.paragraphs, 1)
        self.assertEqual(result.long_paragraphs[0].line, 3)


class MarkdownHandlingTest(unittest.TestCase):
    def test_closing_fence_indentation_is_independent_from_opener(self):
        for opening_indent in range(4):
            for closing_indent in range(4):
                with self.subTest(
                    opening_indent=opening_indent,
                    closing_indent=closing_indent,
                ):
                    text = (
                        f"{' ' * opening_indent}```\n"
                        f"code\n"
                        f"{' ' * closing_indent}```\n"
                        "tail"
                    )
                    body_rows, fences = measure.scan_markdown(text.splitlines())

                    self.assertEqual(body_rows, [(1, None), (4, "tail")])
                    self.assertEqual(
                        [(fence.start_line, fence.end_line, fence.text) for fence in fences],
                        [(1, 4, "code")],
                    )

    def test_closing_fence_with_three_spaces_after_container_prefix(self):
        body_rows, fences = measure.scan_markdown(
            ["  ```", " code", "   ```", "tail"]
        )

        self.assertEqual(body_rows, [(1, None), (4, "tail")])
        self.assertEqual(
            [(fence.start_line, fence.end_line, fence.text) for fence in fences],
            [(1, 4, " code")],
        )

    def test_list_container_closing_fence_allows_zero_to_three_extra_spaces(self):
        for closing_indent in range(4):
            with self.subTest(closing_indent=closing_indent):
                lines = [
                    "- item",
                    "  ```",
                    "  code",
                    f"  {' ' * closing_indent}```",
                    "tail",
                ]
                body_rows, fences = measure.scan_markdown(lines)

                self.assertEqual(body_rows, [(1, "- item"), (2, None), (5, "tail")])
                self.assertEqual(
                    [(f.start_line, f.end_line, f.text) for f in fences],
                    [(2, 5, "  code")],
                )

    def test_tabbed_quote_prefix_is_preserved_in_fence_text_and_closes(self):
        body_rows, fences = measure.scan_markdown(
            [">\t```", ">\tcode", ">\t```", "tail"]
        )

        self.assertEqual(body_rows, [(1, None), (4, "tail")])
        self.assertEqual(
            [(fence.start_line, fence.end_line, fence.text) for fence in fences],
            [(1, 4, ">\tcode")],
        )

    def test_unclosed_container_fences_resume_visible_prose(self):
        cases = [
            (
                "unclosed list fence",
                "- 項目\n  ```python\n  code\n500円\n",
                [(1, "- 項目"), (2, None), (4, "500円"), (5, "")],
            ),
            (
                "unclosed quote fence",
                "> ```\n> code\n本文\n",
                [(1, None), (3, "本文"), (4, "")],
            ),
            (
                "nested quote and list fence",
                "> - item\n>   ```\n>   code\n外側の本文\n",
                [(1, "> - item"), (2, None), (4, "外側の本文"), (5, "")],
            ),
            (
                "tab-indented list fence exits at sibling item",
                "- 親\n\t```\n\tcode\n- 兄弟\n",
                [(1, "- 親"), (2, None), (4, "- 兄弟"), (5, "")],
            ),
            (
                "initial tab is not fence indentation",
                "\t```\n本文\n",
                [(1, "\t```"), (2, "本文"), (3, "")],
            ),
            (
                "fullwidth space is not fence indentation",
                "　```\n本文\n",
                [(1, "　```"), (2, "本文"), (3, "")],
            ),
            (
                "backtick in fence info does not open a fence",
                "- ```lang`tag\n本文\n",
                [(1, "- ```lang`tag"), (2, "本文"), (3, "")],
            ),
        ]
        for name, text, expected in cases:
            with self.subTest(name=name):
                self.assertEqual(list(measure.markdown_lines(measure.split_lines(text))), expected)

    def test_prose_after_unclosed_list_fence_is_extracted_and_counted(self):
        text = "- 項目\n  ```python\n  code\n500円\n"
        self.assertEqual([block.text for block in measure.extract_blocks(text)], ["項目", "500円"])
        self.assertEqual(analyze(text).metrics.chars, 6)

    def test_valid_container_close_excludes_code_but_keeps_following_prose(self):
        text = "- 項目\n  ```python\n  これはコード。\n  ```\n  項目内の本文。\n外側の本文。\n"
        self.assertEqual(
            list(measure.markdown_lines(measure.split_lines(text))),
            [(1, "- 項目"), (2, None), (5, "  項目内の本文。"), (6, "外側の本文。"), (7, "")],
        )
        self.assertEqual(
            [block.text for block in measure.extract_blocks(text)],
            ["項目", "項目内の本文。外側の本文。"],
        )

    def test_unclosed_container_fence_at_eof_excludes_code_and_preserves_line_numbers(self):
        text = "- 項目\n  ```\n  これはコード。\n  600円"
        self.assertEqual(
            list(measure.markdown_lines(measure.split_lines(text))),
            [(1, "- 項目"), (2, None)],
        )
        self.assertEqual([block.first_line for block in measure.extract_blocks(text)], [1])

    def test_scan_markdown_reports_fence_bounds_and_preserves_code_rows(self):
        text = "- 親\n-\t```python\n    actual code\n    ```\n- 兄弟\n"
        body_rows, fences = measure.scan_markdown(measure.split_lines(text))
        self.assertEqual(
            body_rows,
            [(1, "- 親"), (2, None), (5, "- 兄弟"), (6, "")],
        )
        self.assertEqual(
            [(f.start_line, f.end_line, f.text) for f in fences],
            [(2, 5, "    actual code")],
        )

    def test_scan_markdown_reprocesses_exit_line_and_finds_later_fence(self):
        text = "- 項目\n  ```\n  first code\n本文。\n```\nsecond code\n```\n"
        body_rows, fences = measure.scan_markdown(measure.split_lines(text))
        self.assertEqual(body_rows, [(1, "- 項目"), (2, None), (4, "本文。"), (5, None), (8, "")])
        self.assertEqual(
            [(f.start_line, f.end_line, f.text) for f in fences],
            [(2, 4, "  first code"), (5, 8, "second code")],
        )

    def test_top_level_fence_after_list_is_not_kept_in_the_list_container(self):
        text = "- 項目\n```\ncode\n```\n本文。\n"
        body_rows, fences = measure.scan_markdown(measure.split_lines(text))
        self.assertEqual(body_rows, [(1, "- 項目"), (2, None), (5, "本文。"), (6, "")])
        self.assertEqual([(f.start_line, f.end_line, f.text) for f in fences], [(2, 5, "code")])

    def test_extra_quote_prefix_in_fence_content_is_literal(self):
        text = "> ```\n> > ```\n> literal\n> ```\n本文\n"
        body_rows, fences = measure.scan_markdown(measure.split_lines(text))
        self.assertEqual(body_rows, [(1, None), (5, "本文"), (6, "")])
        self.assertEqual([(f.start_line, f.end_line, f.text) for f in fences], [(1, 5, "> > ```\n> literal")])

    def test_blank_row_inside_list_fence_does_not_exit_container(self):
        text = "- item\n  ```\n\n  value=1\n  ```\n本文\n"
        body_rows, fences = measure.scan_markdown(measure.split_lines(text))
        self.assertEqual(body_rows, [(1, "- item"), (2, None), (6, "本文"), (7, "")])
        self.assertEqual([(f.start_line, f.end_line, f.text) for f in fences], [(2, 6, "\n  value=1")])

    def test_eof_fence_text_drops_trailing_newline(self):
        text = "```python\nactual code\n"
        body_rows, fences = measure.scan_markdown(measure.split_lines(text))
        self.assertEqual(body_rows, [(1, None)])
        self.assertEqual([(f.start_line, f.end_line, f.text) for f in fences], [(1, 4, "actual code")])

    def test_nested_list_fence_exits_to_parent_prose(self):
        text = "- outer\n  - inner\n    ```\n    code\n  parent prose\ntail"
        body_rows, fences = measure.scan_markdown(measure.split_lines(text))
        self.assertEqual(
            body_rows,
            [(1, "- outer"), (2, "  - inner"), (3, None), (5, "  parent prose"), (6, "tail")],
        )
        self.assertEqual([(f.start_line, f.end_line, f.text) for f in fences], [(3, 5, "    code")])

    def test_parent_list_fence_is_found_after_nested_fence_exits(self):
        text = "- outer\n  - inner\n    ```\n    inner code\n  parent prose\n  ```\n  parent code\n  ```\ntail"
        body_rows, fences = measure.scan_markdown(measure.split_lines(text))
        self.assertEqual(
            body_rows,
            [(1, "- outer"), (2, "  - inner"), (3, None), (5, "  parent prose"), (6, None), (9, "tail")],
        )
        self.assertEqual(
            [(f.start_line, f.end_line, f.text) for f in fences],
            [(3, 5, "    inner code"), (6, 9, "  parent code")],
        )

    def test_nested_quote_list_fence_exits_to_parent_quote(self):
        text = "> - outer\n>   - inner\n>     ```\n>     code\n>   parent prose\noutside"
        body_rows, fences = measure.scan_markdown(measure.split_lines(text))
        self.assertEqual(
            body_rows,
            [(1, "> - outer"), (2, ">   - inner"), (3, None), (5, ">   parent prose"), (6, "outside")],
        )
        self.assertEqual([(f.start_line, f.end_line, f.text) for f in fences], [(3, 5, ">     code")])

    def test_four_space_code_that_looks_like_a_list_does_not_create_a_container(self):
        text = "    - code-like\n    ```\n    code\n    ```\n本文"
        body_rows, fences = measure.scan_markdown(measure.split_lines(text))
        self.assertEqual(
            body_rows,
            [(1, "    - code-like"), (2, "    ```"), (3, "    code"), (4, "    ```"), (5, "本文")],
        )
        self.assertEqual(fences, [])

    def test_fence_marker_inside_html_comment_does_not_open_a_fence(self):
        text = "<!--\n```\ncommented\n-->\n本文の500円。\n"
        body_rows, fences = measure.scan_markdown(measure.split_lines(text))
        self.assertEqual(body_rows, [(1, None), (5, "本文の500円。"), (6, "")])
        self.assertEqual(fences, [])
        self.assertEqual([block.text for block in measure.extract_blocks(text)], ["本文の500円。"])

    def test_comment_end_updates_container_context_before_following_fence(self):
        lines = ["- item", "  <!--", "-->", "  ```", "code", "```", "tail"]
        body_rows, fences = measure.scan_markdown(lines)

        self.assertEqual(body_rows, [(1, "- item"), (2, None), (4, None), (7, "tail")])
        self.assertEqual(
            [(f.start_line, f.end_line, f.text) for f in fences],
            [(4, 7, "code")],
        )

    def test_fullwidth_space_does_not_continue_a_list_fence(self):
        lines = ["- item", "  ```", "  code", "　", "  500円"]
        body_rows, fences = measure.scan_markdown(lines)

        self.assertEqual(body_rows, [(1, "- item"), (2, None), (4, "　"), (5, "  500円")])
        self.assertEqual(
            [(f.start_line, f.end_line, f.text) for f in fences],
            [(2, 4, "  code")],
        )

    def test_empty_list_item_supplies_continuation_indent_to_fence(self):
        for marker, indent in (("-", 2), ("-   ", 2), ("1.", 3), ("1.   ", 3)):
            with self.subTest(marker=marker):
                spaces = " " * indent
                lines = [marker, f"{spaces}~~~", f"{spaces}code", "料金は500円。"]
                body_rows, fences = measure.scan_markdown(lines)

                self.assertEqual(
                    body_rows,
                    [(1, marker), (2, None), (4, "料金は500円。")],
                )
                self.assertEqual(
                    [(f.start_line, f.end_line, f.text) for f in fences],
                    [(2, 4, f"{spaces}code")],
                )

    def test_empty_list_followed_by_blank_does_not_capture_root_fence(self):
        lines = ["-", "", "  ```", "code", "```", "tail"]
        body_rows, fences = measure.scan_markdown(lines)

        self.assertEqual(body_rows[-1], (6, "tail"))
        self.assertEqual(
            [(f.start_line, f.end_line, f.text) for f in fences],
            [(3, 6, "code")],
        )

    def test_empty_list_marker_after_paragraph_does_not_capture_root_fence(self):
        lines = ["見出し", "-", "  ```", "code", "```", "tail"]
        body_rows, fences = measure.scan_markdown(lines)

        self.assertEqual(body_rows[-1], (6, "tail"))
        self.assertEqual(
            [(f.start_line, f.end_line, f.text) for f in fences],
            [(3, 6, "code")],
        )

    def test_empty_list_container_closure_regressions(self):
        cases = [
            (
                "fence followed by blank and another fence",
                ["-", "  ```", "  code", "  ```", "", "  ```", "  second", "outside"],
                [(1, "-"), (2, None), (5, ""), (6, None), (8, "outside")],
                [(2, 5, "  code"), (6, 8, "  second")],
            ),
            (
                "heading and blank inside empty list item",
                ["-", "  # 見出し", "", "  ```", "  code", "outside"],
                [(1, "-"), (2, "  # 見出し"), (3, ""), (4, None), (6, "outside")],
                [(4, 6, "  code")],
            ),
            (
                "empty ordered marker preserves paragraph state",
                ["段落", "1.", "-", "  ```", "code", "```", "tail"],
                [(1, "段落"), (2, "1."), (3, "-"), (4, None), (7, "tail")],
                [(4, 7, "code")],
            ),
            (
                "sibling empty item starts within its continuation",
                ["- item", "-", "  ~~~", "  code", "500円"],
                [(1, "- item"), (2, "-"), (3, None), (5, "500円")],
                [(3, 5, "  code")],
            ),
            (
                "new quote can contain an empty list item",
                ["段落", "> -", ">   ~~~", ">   code", "> 500円"],
                [(1, "段落"), (2, "> -"), (3, None), (5, "> 500円")],
                [(3, 5, ">   code")],
            ),
            (
                "quote-only blank ends empty list item",
                ["> -", ">", ">   ```", "> code", "> ```", "tail"],
                [(1, "> -"), (2, ">"), (3, None), (6, "tail")],
                [(3, 6, "> code")],
            ),
        ]
        for name, lines, expected_rows, expected_fences in cases:
            with self.subTest(name=name):
                body_rows, fences = measure.scan_markdown(lines)
                self.assertEqual(body_rows, expected_rows)
                self.assertEqual(
                    [(f.start_line, f.end_line, f.text) for f in fences],
                    expected_fences,
                )

    def test_empty_list_continuation_requires_marker_width_plus_one(self):
        lines = ["-", " ```", "code", "```", "tail"]
        body_rows, fences = measure.scan_markdown(lines)

        self.assertEqual(body_rows, [(1, "-"), (2, None), (5, "tail")])
        self.assertEqual(
            [(f.start_line, f.end_line, f.text) for f in fences],
            [(2, 5, "code")],
        )

    def test_four_space_and_info_suffix_fences_do_not_close(self):
        lines = ["~~~", "    ~~~", "~~~ info", "  ~~~", "tail"]
        body_rows, fences = measure.scan_markdown(lines)

        self.assertEqual(body_rows, [(1, None), (5, "tail")])
        self.assertEqual(
            [(f.start_line, f.end_line, f.text) for f in fences],
            [(1, 5, "    ~~~\n~~~ info")],
        )

    def test_quote_only_blank_row_stays_inside_list_fence(self):
        text = "> - item\n>   ```\n>\n>   500円\n>   ```\n"
        body_rows, fences = measure.scan_markdown(measure.split_lines(text))
        self.assertEqual(body_rows, [(1, "> - item"), (2, None), (6, "")])
        self.assertEqual([(f.start_line, f.end_line, f.text) for f in fences], [(2, 6, ">\n>   500円")])

    def test_quote_fence_after_quote_list_ends_does_not_reuse_old_list_context(self):
        text = "> - item\n\n>   ```\n> code_at_col0\n> ```\n"
        body_rows, fences = measure.scan_markdown(measure.split_lines(text))
        self.assertEqual(body_rows, [(1, "> - item"), (2, ""), (3, None), (6, "")])
        self.assertEqual([(f.start_line, f.end_line, f.text) for f in fences], [(3, 6, "> code_at_col0")])

    def test_top_level_fence_clears_old_quote_list_context(self):
        text = "> - item\n```\nroot code\n```\n> ```\n> quote code\n> ```\n"
        body_rows, fences = measure.scan_markdown(measure.split_lines(text))
        self.assertEqual(
            body_rows,
            [(1, "> - item"), (2, None), (5, None), (8, "")],
        )
        self.assertEqual(
            [(f.start_line, f.end_line, f.text) for f in fences],
            [(2, 5, "root code"), (5, 8, "> quote code")],
        )

    def test_list_then_quote_fence(self):
        text = "- > ```text\n  > 500円\n600円\n"
        body_rows, fences = measure.scan_markdown(measure.split_lines(text))
        self.assertEqual(body_rows, [(1, None), (3, "600円"), (4, "")])
        self.assertEqual([(f.start_line, f.end_line, f.text) for f in fences], [(1, 3, "  > 500円")])

    def test_ordered_list_then_quote_fence(self):
        text = "10. > ```text\n    > 申し込みを\n申し込みを\n"
        body_rows, fences = measure.scan_markdown(measure.split_lines(text))
        self.assertEqual(body_rows, [(1, None), (3, "申し込みを"), (4, "")])
        self.assertEqual([(f.start_line, f.end_line, f.text) for f in fences], [(1, 3, "    > 申し込みを")])

    def test_five_spaces_after_list_marker_are_not_fence_separator(self):
        text = "-     ```python\n      code\n本文\n"
        body_rows, fences = measure.scan_markdown(measure.split_lines(text))
        self.assertEqual(body_rows, [(1, "-     ```python"), (2, "      code"), (3, "本文"), (4, "")])
        self.assertEqual(fences, [])

    def test_nested_list_quote_fence_at_eof_does_not_loop_when_unwinding_context(self):
        text = "- 項目\n  > ~~~\n"
        body_rows, fences = measure.scan_markdown(measure.split_lines(text))
        self.assertEqual(body_rows, [(1, "- 項目"), (2, None), (3, "")])
        self.assertEqual([(f.start_line, f.end_line, f.text) for f in fences], [(2, 3, "")])

    def test_list_quote_fence_close_uses_list_prefix_indent(self):
        text = "- > ~~~\n  > code\n  > ~~~\n  > 500円\n"
        body_rows, fences = measure.scan_markdown(measure.split_lines(text))
        self.assertEqual(body_rows, [(1, None), (4, "  > 500円"), (5, "")])
        self.assertEqual([(f.start_line, f.end_line, f.text) for f in fences], [(1, 4, "  > code")])

    def test_list_separator_does_not_delete_content_or_miscount_tabs(self):
        prose = "-     x~~~\n  本文500円\n"
        body_rows, fences = measure.scan_markdown(measure.split_lines(prose))
        self.assertEqual(body_rows, [(1, "-     x~~~"), (2, "  本文500円"), (3, "")])
        self.assertEqual(fences, [])

        tabbed = "-\t ~~~\n\t 500円\n\t ~~~\n"
        body_rows, fences = measure.scan_markdown(measure.split_lines(tabbed))
        self.assertEqual(body_rows, [(1, None), (4, "")])
        self.assertEqual([(f.start_line, f.end_line, f.text) for f in fences], [(1, 4, "\t 500円")])

    def test_html_comment_marker_in_fence_info_does_not_hide_following_prose(self):
        text = "~~~text <!--\ncode\n~~~\n本文500円\n"
        body_rows, fences = measure.scan_markdown(measure.split_lines(text))
        self.assertEqual(body_rows, [(1, None), (4, "本文500円"), (5, "")])
        self.assertEqual([(f.start_line, f.end_line, f.text) for f in fences], [(1, 4, "code")])
        self.assertEqual([block.text for block in measure.extract_blocks(text)], ["本文500円"])

    def test_quote_like_code_row_does_not_close_list_fence(self):
        text = "- ~~~\n  > ~~~\n  500円\n  ~~~\n600円\n"
        body_rows, fences = measure.scan_markdown(measure.split_lines(text))
        self.assertEqual(body_rows, [(1, None), (5, "600円"), (6, "")])
        self.assertEqual(
            [(f.start_line, f.end_line, f.text) for f in fences],
            [(1, 5, "  > ~~~\n  500円")],
        )
        self.assertEqual([block.text for block in measure.extract_blocks(text)], ["600円"])
        self.assertEqual(analyze(text).metrics.chars, 4)

    def test_quote_fence_in_list_exits_at_unindented_quote_content(self):
        text = "- 項目\n  > ~~~\n  > code\n> 500円\n"
        body_rows, fences = measure.scan_markdown(measure.split_lines(text))
        self.assertEqual(body_rows, [(1, "- 項目"), (2, None), (4, "> 500円"), (5, "")])
        self.assertEqual([(f.start_line, f.end_line, f.text) for f in fences], [(2, 4, "  > code")])
        self.assertEqual([block.text for block in measure.extract_blocks(text)], ["項目", "500円"])
        self.assertEqual(analyze(text).metrics.chars, 6)

    def test_fence_strips_only_quote_prefixes_established_by_opener(self):
        cases = [
            (
                "root quote-like code",
                "~~~\n> ~~~\n500円\n~~~\n600円\n",
                [(1, 5, "> ~~~\n500円")],
                ["600円"],
            ),
            (
                "quote with nested quote-like code",
                "> ~~~\n> > ~~~\n> 500円\n> ~~~\n600円\n",
                [(1, 5, "> > ~~~\n> 500円")],
                ["600円"],
            ),
            (
                "list with quote-like code",
                "- ~~~\n  > ~~~\n  500円\n  ~~~\n600円\n",
                [(1, 5, "  > ~~~\n  500円")],
                ["600円"],
            ),
            (
                "quote containing list with nested quote-like code",
                "> - ~~~\n>   > ~~~\n>   500円\n>   ~~~\n600円\n",
                [(1, 5, ">   > ~~~\n>   500円")],
                ["600円"],
            ),
            (
                "list containing quote with nested quote-like code",
                "- > ~~~\n  > > ~~~\n  > 500円\n  > ~~~\n600円\n",
                [(1, 5, "  > > ~~~\n  > 500円")],
                ["600円"],
            ),
            (
                "list item continuation containing quote",
                "- 項目\n  > ~~~\n  > > ~~~\n  > 500円\n  > ~~~\n600円\n",
                [(2, 6, "  > > ~~~\n  > 500円")],
                ["項目", "600円"],
            ),
        ]
        for name, text, expected_fences, expected_blocks in cases:
            with self.subTest(name=name):
                _body_rows, fences = measure.scan_markdown(measure.split_lines(text))
                self.assertEqual(
                    [(f.start_line, f.end_line, f.text) for f in fences],
                    expected_fences,
                )
                self.assertEqual(
                    [block.text for block in measure.extract_blocks(text)],
                    expected_blocks,
                )

    def test_quote_then_list_fence_exits_at_list_dedent_inside_quote(self):
        text = "  > - ~~~\n  >   code\n  > 500円\n"
        body_rows, fences = measure.scan_markdown(measure.split_lines(text))
        self.assertEqual(body_rows, [(1, None), (3, "  > 500円"), (4, "")])
        self.assertEqual([(f.start_line, f.end_line, f.text) for f in fences], [(1, 3, "  >   code")])
        self.assertEqual([block.text for block in measure.extract_blocks(text)], ["500円"])

    def test_fence_indent_inside_list_quote_does_not_replace_container_indent(self):
        text = "- >   ~~~\n  > 500円\n  > ~~~\n600円\n"
        body_rows, fences = measure.scan_markdown(measure.split_lines(text))
        self.assertEqual(body_rows, [(1, None), (4, "600円"), (5, "")])
        self.assertEqual([(f.start_line, f.end_line, f.text) for f in fences], [(1, 4, "  > 500円")])
        self.assertEqual([block.text for block in measure.extract_blocks(text)], ["600円"])

    def test_quote_list_quote_fence_exits_at_parent_list_dedent(self):
        text = "> - 項目\n>   > ~~~\n>   > code\n> > 500円\n"
        body_rows, fences = measure.scan_markdown(measure.split_lines(text))
        self.assertEqual(
            body_rows,
            [(1, "> - 項目"), (2, None), (4, "> > 500円"), (5, "")],
        )
        self.assertEqual([(f.start_line, f.end_line, f.text) for f in fences], [(2, 4, ">   > code")])
        self.assertEqual([block.text for block in measure.extract_blocks(text)], ["項目", "500円"])

    def test_quote_list_order_and_quote_indent_columns_zero_through_three(self):
        for quote_indent in range(4):
            quote = " " * quote_indent + "> "
            quote_then_list = (
                f"{quote}- ~~~\n"
                f"{quote}  > ~~~\n"
                f"{quote}  500円\n"
                f"{quote}  ~~~\n"
                "600円\n"
            )
            list_then_quote = (
                f"- {' ' * quote_indent}> ~~~\n"
                f"  {' ' * quote_indent}> > ~~~\n"
                f"  {' ' * quote_indent}> 500円\n"
                f"  {' ' * quote_indent}> ~~~\n"
                "600円\n"
            )
            for name, text, code_rows in (
                ("quote-list", quote_then_list, [f"{quote}  > ~~~", f"{quote}  500円"]),
                ("list-quote", list_then_quote, [f"  {' ' * quote_indent}> > ~~~", f"  {' ' * quote_indent}> 500円"]),
            ):
                with self.subTest(order=name, quote_indent=quote_indent):
                    _body_rows, fences = measure.scan_markdown(measure.split_lines(text))
                    expected_text = "\n".join(code_rows)
                    self.assertEqual(
                        [(f.start_line, f.end_line, f.text) for f in fences],
                        [(1, 5, expected_text)],
                    )
                    self.assertEqual(
                        [block.text for block in measure.extract_blocks(text)],
                        ["600円"],
                    )

    def test_link_keeps_display_text_and_drops_the_url(self):
        blocks = measure.extract_blocks("[説明の文字](https://example.com/a/b?x=1)を読む。")
        self.assertEqual(blocks[0].text, "説明の文字を読む。")

    def test_link_with_parentheses_in_url(self):
        blocks = measure.extract_blocks("[記事](https://example.com/wiki/Foo_(bar))を読む。")
        self.assertEqual(blocks[0].text, "記事を読む。")

    def test_bare_url_is_excluded(self):
        blocks = measure.extract_blocks("詳細は https://example.com/path?q=1 を見る。")
        self.assertNotIn("example", blocks[0].text)
        self.assertNotIn("https", blocks[0].text)

    def test_url_length_does_not_make_a_sentence_long(self):
        url = "https://example.com/" + "a" * 300
        self.assertEqual(analyze(f"詳細は {url} にある。").metrics.long_sentences, 0)

    def test_fenced_code_block_is_excluded(self):
        text = "前の文。\n\n```python\n" + "コード内の日本語。" * 30 + "\n```\n\n後の文。\n"
        metrics = analyze(text).metrics
        self.assertEqual(metrics.paragraphs, 2)
        self.assertEqual(metrics.chars, len("前の文。後の文。"))

    def test_tilde_fence_and_longer_closing_fence(self):
        text = "前。\n\n~~~~\n中の日本語。\n~~~~~\n\n後。\n"
        self.assertEqual(analyze(text).metrics.paragraphs, 2)

    def test_yaml_frontmatter_is_excluded_and_line_numbers_are_kept(self):
        text = "---\ntitle: 数えない\n---\n\n" + ("あ" * 49 + "。") * 4 + "\n"
        result = analyze(text)
        self.assertEqual(result.metrics.paragraphs, 1)
        self.assertEqual(result.long_paragraphs[0].line, 5)

    def test_unclosed_frontmatter_marker_is_treated_as_text(self):
        self.assertEqual(analyze("---\n本文である。\n").metrics.paragraphs, 1)

    def test_headings_tables_and_rules_are_not_paragraphs(self):
        text = "# 見出し\n\n| 列 | 列 |\n|---|---|\n| あ | い |\n\n---\n\n本文。\n"
        self.assertEqual(analyze(text).metrics.paragraphs, 1)

    def test_list_items_are_separate_paragraphs(self):
        metrics = analyze("- 一つ目。\n- 二つ目。\n1. 三つ目。\n").metrics
        self.assertEqual(metrics.paragraphs, 3)

    def test_html_comment_is_excluded(self):
        text = "<!--\n隠れた日本語。\n-->\n\n本文。\n"
        self.assertEqual(analyze(text).metrics.chars, len("本文。"))

    def test_fixture_with_many_markdown_features(self):
        text = (FIXTURES / "markdown_features.md").read_text(encoding="utf-8")
        blocks = measure.extract_blocks(text)
        joined = "".join(b.text for b in blocks)
        self.assertIn("リンクの表示テキスト", joined)
        self.assertIn("箇条書きの項目", joined)
        self.assertIn("引用の中身は数える", joined)
        self.assertNotIn("フロントマター", joined)
        self.assertNotIn("コードブロック", joined)
        self.assertNotIn("example.com", joined)
        self.assertEqual([b.first_line for b in blocks], [8, 14, 15, 21, 25])

    def test_plain_format_does_not_interpret_markdown(self):
        text = "# 見出しのように見える行\n"
        self.assertEqual(analyze(text, markdown=True).metrics.paragraphs, 0)
        self.assertEqual(analyze(text, markdown=False).metrics.paragraphs, 1)

    def test_crlf_and_bom_are_handled(self):
        with temporary_directory() as tmp:
            path = Path(tmp) / "crlf.md"
            path.write_bytes("﻿一つ目。\r\n\r\n二つ目。\r\n".encode("utf-8"))
            code, out, _ = run_script(SCRIPT, "--json", str(path))
            self.assertEqual(code, 0)
            self.assertEqual(json.loads(out)["files"][0]["paragraphs"], 2)


class CommandLineTest(unittest.TestCase):
    def setUp(self):
        self._tmp = temporary_directory()
        self.tmp = Path(self._tmp.name)
        long_paragraph = ("い" * 39 + "。") * 5      # 200字。文は40字ずつ
        long_sentence = "あ" * 89 + "。"            # 90字の1文
        longer_sentence = "う" * 94 + "。"          # 95字の1文
        (self.tmp / "a.md").write_text(
            f"# 題\n\n短い文である。\n\n{long_paragraph}\n\n{long_sentence}\n\n{longer_sentence}\n",
            encoding="utf-8")
        (self.tmp / "b.md").write_text("別のファイルの文である。\n", encoding="utf-8")

    def tearDown(self):
        self._tmp.cleanup()

    def test_single_file_summary(self):
        code, out, _ = run_script(SCRIPT, str(self.tmp / "a.md"))
        self.assertEqual(code, 0)
        self.assertIn("chars:", out)
        self.assertIn("paragraphs: 4", out)
        self.assertIn("sentences: 8", out)
        self.assertIn("runs(<20x3): 0", out)

    def test_locate_reports_file_line_length_and_preview(self):
        code, out, _ = run_script(SCRIPT, "--locate", str(self.tmp / "a.md"))
        self.assertEqual(code, 0)
        self.assertIn(f"{self.tmp / 'a.md'}:5  paragraph  200  ", out)
        self.assertIn(f"{self.tmp / 'a.md'}:7  sentence  90  ", out)
        self.assertIn(f"{self.tmp / 'a.md'}:9  sentence  95  ", out)
        self.assertIn("long paragraphs (>=200 chars): 1", out)
        self.assertIn("long sentences (>=46 chars): 2", out)

    def write_runs(self, name: str, text: str) -> Path:
        path = self.tmp / name
        path.write_text(text, encoding="utf-8")
        return path

    def test_locate_reports_short_runs(self):
        path = self.write_runs("c.md", "# 題\n\nここは短くない長さを超えている文章で書かれています。はい。そう。です。\n")
        code, out, _ = run_script(SCRIPT, "--locate", str(path))
        self.assertEqual(code, 0)
        self.assertIn("short runs (>=3 sentences, each <20 chars): 1", out)
        self.assertIn(f"{path}:3  run  3 sentences, 9 chars  はい。そう。です。", out)

    def test_locate_keeps_the_runs_with_most_sentences_when_limited(self):
        # 1つ目は3文で45字、2つ目は4文で8字。字数の多い順なら1つ目が残る。
        path = self.write_runs("c.md", ("あ" * 14 + "。") * 3 + "\n\nえ。お。か。き。\n\nく。け。こ。\n")
        code, out, _ = run_script(SCRIPT, "--locate", "--max-locate", "1", str(path))
        self.assertEqual(code, 0)
        self.assertIn(f"{path}:3  run  4 sentences, 8 chars", out)
        self.assertNotIn(f"{path}:1  run", out)
        self.assertNotIn(f"{path}:5  run", out)
        self.assertIn("2 more not shown", out)

    def test_short_run_options(self):
        path = self.write_runs("c.md", "あ。い。\n")
        code, out, _ = run_script(SCRIPT, "--json", "--short-run", "2", "--short-threshold", "5", str(path))
        data = json.loads(out)
        self.assertEqual(code, 0)
        self.assertEqual(data["thresholds"]["short_run"], 2)
        self.assertEqual(data["thresholds"]["short_sentence"], 5)
        self.assertEqual(data["files"][0]["short_runs"], 1)

    def test_locate_limits_the_output(self):
        code, out, _ = run_script(SCRIPT, "--locate", "--max-locate", "1", str(self.tmp / "a.md"))
        self.assertEqual(code, 0)
        self.assertIn("1 more not shown", out)
        self.assertIn(":9  sentence  95", out)  # 上限を超えた場合は長い順に残す
        self.assertNotIn(":7  sentence  90", out)

    def test_json_output(self):
        code, out, _ = run_script(SCRIPT, "--json", str(self.tmp / "a.md"))
        data = json.loads(out)
        self.assertEqual(code, 0)
        self.assertEqual(data["thresholds"], {"paragraph": 200, "sentence": 46, "short_sentence": 20, "short_run": 3})
        self.assertEqual(data["files"][0]["long_paragraphs"], 1)
        self.assertEqual(data["files"][0]["long_sentences"], 2)
        self.assertEqual(data["files"][0]["short_runs"], 0)
        self.assertNotIn("long_paragraph_candidates", data["files"][0])

    def test_json_with_locate_includes_candidates(self):
        code, out, _ = run_script(SCRIPT, "--json", "--locate", str(self.tmp / "a.md"))
        entry = json.loads(out)["files"][0]
        self.assertEqual(code, 0)
        self.assertEqual([c["line"] for c in entry["long_paragraph_candidates"]], [5])
        self.assertEqual([c["length"] for c in entry["long_sentence_candidates"]], [90, 95])
        self.assertEqual(entry["short_run_candidates"], [])

    def test_multiple_files_show_a_table_with_totals(self):
        code, out, _ = run_script(SCRIPT, str(self.tmp / "a.md"), str(self.tmp / "b.md"))
        self.assertEqual(code, 0)
        self.assertIn("TOTAL", out)
        self.assertIn("R<20x3", out)
        self.assertEqual(out.count(".md"), 2)

    def test_multiple_files_json_totals_are_sums(self):
        code, out, _ = run_script(SCRIPT, "--json", str(self.tmp / "a.md"), str(self.tmp / "b.md"))
        data = json.loads(out)
        self.assertEqual(code, 0)
        self.assertEqual(data["total"]["chars"], sum(f["chars"] for f in data["files"]))
        self.assertEqual(data["total"]["paragraphs"], sum(f["paragraphs"] for f in data["files"]))

    def test_wildcard_is_expanded_by_the_script(self):
        code, out, _ = run_script(SCRIPT, "--json", str(self.tmp / "*.md"))
        self.assertEqual(code, 0)
        self.assertEqual(len(json.loads(out)["files"]), 2)

    def test_directory_is_searched_recursively(self):
        nested = self.tmp / "sub"
        nested.mkdir()
        (nested / "c.md").write_text("入れ子のファイル。\n", encoding="utf-8")
        code, out, _ = run_script(SCRIPT, "--json", str(self.tmp))
        self.assertEqual(code, 0)
        self.assertEqual(len(json.loads(out)["files"]), 3)

    def test_missing_file_is_an_error(self):
        code, out, err = run_script(SCRIPT, str(self.tmp / "missing.md"))
        self.assertEqual(code, 2)
        self.assertIn("not found", err)

    def test_missing_file_does_not_hide_other_results(self):
        code, out, err = run_script(SCRIPT, str(self.tmp / "b.md"), str(self.tmp / "missing.md"))
        self.assertEqual(code, 2)
        self.assertIn("paragraphs: 1", out)

    def test_stdin(self):
        code, out, _ = run_script(SCRIPT, "--json", "-", stdin="標準入力の文章である。\n")
        self.assertEqual(code, 0)
        self.assertEqual(json.loads(out)["files"][0]["file"], "<stdin>")

    def test_invalid_utf8_is_reported_without_a_traceback(self):
        bad = self.tmp / "bad.md"
        bad.write_bytes(b"\xff\xfe\x00")
        code, _, err = run_script(SCRIPT, str(bad))
        self.assertEqual(code, 2)
        self.assertIn("cannot read", err)
        self.assertNotIn("Traceback", err)

    def test_input_files_are_not_modified(self):
        path = self.tmp / "a.md"
        before = path.read_bytes()
        run_script(SCRIPT, "--locate", str(path))
        self.assertEqual(path.read_bytes(), before)


class ExtrasTest(unittest.TestCase):
    def pointers(self, text: str):
        result = analyze(text, extras=True)
        return {kind: [(c.line, c.length) for c in items] for kind, items in result.extras.items()}

    def test_kanji_run_threshold_is_seven(self):
        self.assertEqual(self.pointers("初回課金転換率を見る。")["kanji-run"], [(1, 7)])
        self.assertEqual(self.pointers("課金転換率を見る。")["kanji-run"], [])  # 6字

    def test_kanji_run_stops_at_kana_and_punctuation(self):
        self.assertEqual(self.pointers("初回課金、転換率の改善を見る。")["kanji-run"], [])

    def test_kanji_run_also_catches_proper_nouns_which_is_a_known_limit(self):
        self.assertEqual(self.pointers("東京地方裁判所で争う。")["kanji-run"], [(1, 7)])

    def test_no_chain_needs_three_no_between_nouns(self):
        self.assertEqual(len(self.pointers("運用コストの削減の実現の効果を測る。")["no-chain"]), 1)
        self.assertEqual(self.pointers("運用コストの削減の実現を測る。")["no-chain"], [])  # 2連

    def test_no_chain_is_not_triggered_by_hiragana_words(self):
        self.assertEqual(self.pointers("私のこのものの話をする。")["no-chain"], [])

    def test_no_chain_accepts_katakana_nouns(self):
        self.assertEqual(len(self.pointers("サーバーのログのエラーの原因を調べる。")["no-chain"]), 1)

    def test_no_chain_accepts_alphanumeric_nouns(self):
        for text in ("APIの仕様の変更の影響を調べる。", "v2の設定の値の上限を変える。", "ＡＰＩの仕様の変更の影響を調べる。"):
            with self.subTest(text=text):
                self.assertEqual(len(self.pointers(text)["no-chain"]), 1)

    def test_double_negative_forms(self):
        for text in ("できないわけではない。", "負荷が増えないとは言えません。", "使えなくはない。",
                     "失敗しないとも限らない。", "失敗率が下がらないとは限らない。", "下がらないとは限りません。",
                     "知らないでもない。", "行かないことはありません。", "使えないわけではなかった。",
                     "使えなくはなかった。", "起きないとは言い切れない。", "気持ちは分からないではない。",
                     "障害の可能性は否定できない。", "影響があることは否めない。", "移行は不可能ではない。",
                     "追加の設定は不要ではない。", "改善の余地はなきにしもあらずだ。"):
            with self.subTest(text=text):
                self.assertEqual(len(self.pointers(text)["double-negative"]), 1)

    def test_conditional_and_obligation_forms_are_not_double_negatives(self):
        for text in ("設定しないと動かない。", "確認しなければならない。", "断らないわけにはいかない。",
                     "行かざるを得ない。", "彼は来ないし、私も行かない。", "成功するとは限らない。",
                     "確認しないではいられない。", "無料ではない。"):
            with self.subTest(text=text):
                self.assertEqual(self.pointers(text)["double-negative"], [])

    def test_paren_sentence_flags_long_parentheses_holding_sentences(self):
        long_paren = "（" + "これは補足の説明である" * 5 + "。" + "続きの注意点もここに書いておく" + "）"
        for text in (f"設定を変える{long_paren}。", f"設定を変える({long_paren[1:-1]})。"):
            with self.subTest(text=text):
                self.assertEqual(len(self.pointers(text)["paren-sentence"]), 1)

    def test_paren_sentence_flags_two_sentences_that_both_end_with_a_terminator(self):
        body = "これは補足の説明である" * 3
        for text in (f"設定を変える（{body}。{body}。）。", f"設定を変える（{body}！{body}？）。"):
            with self.subTest(text=text):
                self.assertEqual(len(self.pointers(text)["paren-sentence"]), 1)

    def test_paren_sentence_length_boundary(self):
        for length, expected in ((59, 0), (60, 1)):
            body = "あ" * (length - 2)
            with self.subTest(length=length):
                self.assertEqual(len(self.pointers(f"設定を変える（{body}。い）。")["paren-sentence"]), expected)

    def test_paren_sentence_ignores_one_quoted_sentence_closed_by_a_bracket(self):
        text = "設定を変える（" + "これは補足の説明である" * 6 + "。」）。"
        self.assertEqual(self.pointers(text)["paren-sentence"], [])

    def test_paren_sentence_ignores_short_or_single_part_parentheses(self):
        for text in ("非対話のため。対話では確かめていません、と書く。",
                     "設定を変える（調整用は未実施。最終評価用は使わない）。",
                     "設定を変える（" + "補足の説明が長く続くが句点は一つもない" * 4 + "）。",
                     "設定を変える（" + "これは補足の説明である" * 6 + "。）。"):
            with self.subTest(text=text):
                self.assertEqual(self.pointers(text)["paren-sentence"], [])

    def test_pointers_report_the_line_of_the_match(self):
        result = self.pointers("一行目である。\n初回課金転換率を見る。\n")
        self.assertEqual(result["kanji-run"], [(2, 7)])

    def test_pointers_are_not_collected_inside_code_blocks(self):
        text = "```\n初回課金転換率\n```\n\n本文である。\n"
        self.assertEqual(self.pointers(text)["kanji-run"], [])

    def test_extras_are_off_by_default(self):
        self.assertEqual(analyze("初回課金転換率を見る。").extras["kanji-run"], [])

    def test_snippet_marks_truncation(self):
        snippet = measure.make_snippet("あ" * 30 + "初回課金転換率" + "い" * 30, 30, 37)
        self.assertTrue(snippet.startswith("…") and snippet.endswith("…"))
        self.assertIn("初回課金転換率", snippet)


class UnrenderedBoldTest(unittest.TestCase):
    """太字が表示されるかどうかは、GitHub の Markdown API と pandoc(gfm) で確かめた。"""

    def lines(self, text: str, **kwargs):
        return [c.line for c in analyze(text, extras=True, **kwargs).extras["unrendered-bold"]]

    def test_symbol_inside_and_letter_outside_is_reported(self):
        for text in ("次に**「文書の立場」**を決めます。", "これは**必須です。**詳しくは下に書きます。",
                     "**`config`**を設定する。", "**注意:**この操作は戻せない。"):
            with self.subTest(text=text):
                self.assertEqual(self.lines(text), [1])

    def test_bold_that_renders_is_not_reported(self):
        for text in ("次に「**文書の立場**」を決めます。", "これは**必須です**。詳しくは下に書きます。",
                     "立場は **「勧め」か「決まり」** で決めます。", "（**重要**）を見る。"):
            with self.subTest(text=text):
                self.assertEqual(self.lines(text), [])

    def test_symbols_count_as_punctuation_for_commonmark_0_31(self):
        # GitHub では表示されるが、CommonMark 0.31 に従う実装では表示されない。
        self.assertEqual(self.lines("これは**★重要**です。"), [1])

    def test_bold_across_lines_reports_the_line_of_the_opening_delimiter(self):
        self.assertEqual(self.lines("一行目である。\nこれは**必須\nです。**詳しくは下に。\n"), [2])

    def test_delimiters_do_not_pair_across_list_items(self):
        self.assertEqual(self.lines("- 項目の**「一つ目\n- 二つ目」**を見る。\n"), [])

    def test_headings_and_table_rows_are_checked(self):
        self.assertEqual(self.lines("## 次に**「立場」**を決める\n\n| **「列」**の値 |\n"), [1, 3])

    def test_code_and_escaped_asterisks_are_not_reported(self):
        text = "`**「a」**を` の書き方。\n\n\\*\\*「b」\\*\\*を見る。\n\n```\n**「c」**を\n```\n"
        self.assertEqual(self.lines(text), [])

    def test_plain_text_is_not_checked(self):
        self.assertEqual(self.lines("次に**「文書の立場」**を決めます。", markdown=False), [])

    def test_bold_is_not_checked_without_extras(self):
        self.assertEqual(analyze("次に**「文書の立場」**を決めます。").extras["unrendered-bold"], [])


class ExtrasCommandLineTest(unittest.TestCase):
    def setUp(self):
        self._tmp = temporary_directory()
        self.path = Path(self._tmp.name) / "a.md"
        self.path.write_text("初回課金転換率を見る。\n\nできないわけではない。\n\n次に**「立場」**を決める。\n\n"
                             "設定を変える（" + "これは補足の説明である" * 5 + "。続きの注意点もある）。\n",
                             encoding="utf-8")

    def tearDown(self):
        self._tmp.cleanup()

    def test_extras_are_listed_as_information_only(self):
        code, out, _ = run_script(SCRIPT, "--extras", str(self.path))
        self.assertEqual(code, 0)
        self.assertIn("pointers (info only, not verdicts)", out)
        self.assertIn("kanji-run (>=7 kanji in a row): 1", out)
        self.assertIn(f"{self.path}:1  kanji-run  7  ", out)
        self.assertIn("double-negative: 1", out)
        self.assertIn(f"{self.path}:3  double-negative  ", out)
        self.assertIn("paren-sentence (parenthesis >=60 chars holding sentences): 1", out)
        self.assertIn(f"{self.path}:7  paren-sentence  ", out)
        self.assertIn("unrendered-bold (** shown as-is): 1", out)
        self.assertIn(f"{self.path}:5  unrendered-bold  ", out)

    def test_default_output_has_no_pointers(self):
        code, out, _ = run_script(SCRIPT, "--locate", str(self.path))
        self.assertEqual(code, 0)
        self.assertNotIn("pointers", out)

    def test_json_includes_pointers_only_when_requested(self):
        _, plain, _ = run_script(SCRIPT, "--json", str(self.path))
        self.assertNotIn("pointers", json.loads(plain)["files"][0])
        code, out, _ = run_script(SCRIPT, "--json", "--extras", str(self.path))
        entry = json.loads(out)["files"][0]
        self.assertEqual(code, 0)
        self.assertEqual(entry["pointers"]["kanji-run"][0]["line"], 1)
        self.assertEqual(entry["pointers"]["no-chain"], [])
        self.assertEqual(entry["pointers"]["unrendered-bold"][0]["line"], 5)

    def test_extras_can_be_combined_with_locate(self):
        code, out, _ = run_script(SCRIPT, "--locate", "--extras", str(self.path))
        self.assertEqual(code, 0)
        self.assertIn("long paragraphs", out)
        self.assertIn("pointers", out)


class IndentedCodeInListTest(unittest.TestCase):
    """リスト項目の中の、空行の直後で4桁以上字下げした行は、コード。ほかは v0.26.0 と同じ扱い。"""

    def scan(self, *lines):
        body, code = measure.scan_markdown(list(lines))
        return [(c.start_line, c.end_line) for c in code], [n for n, row in body if row]

    def test_indented_block_after_a_blank_line_is_code(self):
        cases = {
            "bullet": (["- 手順", "", "      npm install", "      npm test", "", "- 次"], [(3, 5)], [1, 6]),
            "ordered": (["1. 手順", "", "       run"], [(3, 4)], [1]),
            "nested": (["- 親", "  - 子", "", "        run"], [(4, 5)], [1, 2]),
            "quote": (["> - 手順", ">", ">       run"], [(3, 4)], [1, 2]),
            "quote_in_an_item": (["- > 手順", "  >", "  >     run"], [(3, 4)], [1, 2]),
            "interior_blank": (["- a", "", "      x", "", "      y", "", "本文"], [(3, 6)], [1, 7]),
            "tabs": (["- a", "", "\t\tx"], [(3, 4)], [1]),
            "after_a_type6_block": (["- a", "", "  <div>", "", "      x"], [(5, 6)], [1, 3]),
            "after_a_comment_mark": (["<!-- メモ -->", "- a", "", "      x"], [(4, 5)], [1, 2]),
            "after_a_quote_closed_by_a_heading": (["- 手順", "  > 引用", "  ## 見出し", "", "      x"], [(5, 6)], [1, 2, 3]),
            "after_an_autolink_in_a_quote": (["> - <https://example.org>", ">", ">       x"], [(3, 4)], [1, 2]),
            "after_a_nested_quote_closed_by_a_heading": (
                ["> - 手順", ">   > 引用", ">   ## 見出し", ">", ">       x"], [(5, 6)], [1, 2, 3, 4]),
            "after_a_closed_comment_in_a_quote": (["> - 手順", ">   <!-- メモ -->", ">", ">       x"], [(4, 5)], [1, 2, 3]),
            "after_a_tag_inside_a_comment": (["- 手順", "", "  <!--", "  <pre>", "  -->", "", "      x"], [(7, 8)], [1]),
            "a_comment_right_after_html_stops_detection": (
                ["- <div>補足</div>", "<!--", "", "作業メモ", "-->", "> - 手順", ">", ">       x"], [], [1, 6, 7, 8]),
            "a_fence_right_after_html_stops_detection": (
                ["- <div>補足</div>", "- ~~~", "", "  例", "  ~~~", "> - 手順", ">", ">       x"], [(2, 6)], [1, 6, 7, 8]),
            "html_in_a_false_fence_that_hides_a_comment": (
                ["- a", "  <table>", "   ~~~", "", "      x", "    <!--", "  ~~~", "", "      y"], [(3, 8)], [1, 2, 9]),
            "a_comment_after_an_indented_front_matter_marker": (
                ["    ---", "", "<!-- 作業メモ", "---", "- 手順", "", "      30件", "-->"], [], [5, 7, 8]),
            "a_comment_opened_in_front_matter": (["---", "<!--", "---", "- a", "", "      x", "-->"], [], [4, 6, 7]),
            "an_empty_item_that_markdown_opens_after_code": (
                ["* a", "", "      x", "  1.", "     y -->", "", "      x"], [(3, 4)], [1, 4, 5, 7]),
            "an_empty_item_that_markdown_opens_after_a_thematic_break": (
                ["-  ***", "       y", "   -", "     z", "", "       x"], [], [1, 2, 3, 4, 6]),
            "a_comment_after_a_lazy_line_that_holds_pre": (
                ["- a", "  - b", "続き", "  <!--", "<pre>", "-->", "- c", "", "      x"], [], [1, 2, 3, 7, 9]),
            "a_fence_after_a_lazy_line_that_holds_pre": (
                ["- a", "  - b", "続き", "  ~~~", "<pre>", "~~~", "- c", "", "      x"], [(4, 7)], [1, 2, 3, 7, 9]),
            "an_item_after_a_short_comment": (["- a", "", "  <!-->", "  - b -->", "", "      説明"], [], [1, 6]),
            "a_fence_inside_a_comment_in_a_paragraph": (
                ["- a <!--", "  ~~~", "  -->", "  ~~~", "  <pre>", "  ~~~", "", "      x", "  </pre>"], [(4, 7)], [8, 9]),
            "a_fence_after_a_short_comment": (
                ["- a", "", "  <!-->", "  ~~~", "  -->", "  ~~~", "  <pre>", "  ~~~", "", "      x", "  </pre>"],
                [(6, 9)], [1, 10, 11]),
            "a_fence_after_a_comment_whose_item_ends": (
                ["- <!--", "", "~~~", "-->", "~~~", "<pre>", "~~~", "- a", "", "      x", "</pre>"], [(5, 8)], [8, 10, 11]),
            "a_comment_opener_split_across_front_matter_lines": (
                ["---", "examples:", "- <!-", "- note", "---", "- 手順", "", "      echo hello"], [(8, 9)], [6]),
            "a_dash_line_under_item_text_may_open_an_empty_item": (["- 概要", "  -", "", "      command --help"], [], [1, 2, 4]),
            "an_indented_front_matter_marker_without_an_end": (
                ["    ---", "", "- 手順", "", "      料金は30円です。"], [], [1, 3, 5]),
            "an_empty_item_after_a_one_line_comment": (
                ["- a", "", "  <!-- c -->", "  -", "    y", "", "      x"], [], [1, 3, 4, 5, 7]),
            "a_fence_after_a_lazy_line_that_markdown_ends_early": (
                ["- a", "  - b", "続き", "  ~~~", "<!--", "~~~", "- d", "", "      x", "-->"],
                [(4, 7)], [1, 2, 3, 7, 9, 10]),
            "a_fence_after_a_lazy_line_that_holds_another_fence": (
                ["- a", "  - b", "続き", "  ~~~", "```", "~~~", "- d", "  ```", "  <pre>", "  ```", "- c", "", "      x", "</pre>"],
                [(4, 7), (8, 11)], [1, 2, 3, 7, 11, 13, 14]),
            "a_fence_after_a_lazy_line_ends_recognition": (  # 継続行のあとで開くフェンスは、Markdown と対応が取れないことがある
                ["- a", "続き", "  ~~~", "  例", "  ~~~", "- b", "", "      x"], [(3, 6)], [1, 2, 6, 8]),
            "an_empty_item_after_a_comment_in_the_item": (["- <!-- c -->", "  -", "    y", "", "      x"], [], [1, 2, 3, 5]),
            "an_empty_item_after_a_reference_definition": (["- [a]: /x", "  -", "    y", "", "      x"], [], [1, 2, 3, 5]),
            "a_backtick_line_in_a_comment_that_is_not_a_fence": (
                ["- 概要 <!--", "  ```a``` -->", "", "      x"], [(4, 5)], []),
            "an_indented_item_after_a_lazy_line_stays_nested": (
                ["- a", "text", "  - b", "", "   ~~~", "<!--", "~~~", "- d", "", "      x"], [(5, 8)], [1, 2, 3, 8, 10]),
            "a_fence_that_markdown_opens_deeper_after_a_lazy_line": (
                ["- a", "b", "    ```", "  - c", "    ```", "    <pre>", "    ```", "", "        x"], [(5, 8)], [1, 2, 3, 4, 9]),
            "a_quote_that_reopens_after_a_lazy_line": (["- > - a", "  b", "  > c", "  >", "  >      x"], [], [1, 2, 3, 4, 5]),
            "a_marker_after_an_indented_quote_stays_nested": (
                ["- a", "lazy", "  > - c", "  >   ~~~", ">   <pre>", ">   ~~~", "> - d", ">", ">       x", "> </pre>"],
                [(4, 7)], [1, 2, 3, 7, 8, 9, 10]),
            "a_quoted_fence_after_a_lazy_line": (
                ["- a", "lazy", "  > ~~~", "> <pre>", "> ~~~", "> - d", ">", ">       x", "> </pre>"],
                [(3, 6)], [1, 2, 6, 7, 8, 9]),
            "an_indented_quote_after_a_closed_quote": (["- > - a", "  b", "  >   > - c", "  >", "  >      x"], [], [1, 2, 3, 4, 5]),
            "an_indented_quote_before_pre": (
                ["- a", "b", "  > - c", "", "    <pre>", "", "  - d", "", "        x"], [], [1, 2, 3, 5, 7, 9]),
            "an_open_quote_before_a_quoted_marker": (
                ["- a", "b", "  > c", "  > - d", "", "    <pre>", "", "  - e", "", "        x"], [], [1, 2, 3, 4, 6, 8, 10]),
            "an_equals_underline_ends_the_paragraph": (["- a", "  ===", "  -", "    y", "", "      x"], [], [1, 2, 3, 4, 6]),
            "a_dash_underline_ends_the_paragraph": (["- a", "  --", "  -", "    y", "", "      x"], [], [1, 2, 3, 4, 6]),
            "a_comment_opener_inside_code_opens_no_fence": (
                ["- Markdown の書式例", "", "      <!--", "      ```", "      -->", "", "  実行例です。", "", "      echo"],
                [(3, 6), (9, 10)], [1, 7]),
            "a_fence_after_a_blank_line_ends_the_lazy_state": (
                ["1. a", "b", "", "```", "x", "```", "", "- c", "", "      y"], [(4, 7), (10, 11)], [1, 2, 8]),
            "a_fence_that_interrupts_a_paragraph": (["- a", "```", "x", "```", "", "- c", "", "      y"], [(2, 5), (8, 9)], [1, 6]),
            "a_fence_after_a_quote": (["> a", "```", "x", "```", "", "- c", "", "      y"], [(2, 5), (8, 9)], [1, 6]),
            "a_fence_after_a_heading_after_a_list": (["- a", "## h", "```", "x", "```", "- c", "", "      y"], [(3, 6), (8, 9)], [1, 2, 6]),
            "two_blank_lines_do_not_end_the_lazy_state": (["- a", "  - a", "  b", "", "", "      - c"], [], [1, 2, 3, 6]),
            "a_rule_with_ideographic_spaces_is_text": (["- a", "  - b", "  \u3000***", "", "      x"], [], [1, 2, 3, 5]),
            "an_ideographic_rule_after_a_lazy_line_keeps_it_lazy": (
                ["- a", "b", "\u3000***", "", "    <pre>", "", "  - d", "", "        x"], [], [1, 2, 3, 5, 7, 9]),
            "a_long_fence_after_a_lazy_line_ends_the_lazy_state": (
                ["- a", "続き", "````markdown", "# 書式例", "````", "- b", "", "      x"], [(3, 6), (8, 9)], [1, 2, 6]),
            "a_long_fence_right_under_an_item": (["- a", "````", "c", "````", "- b", "", "      x"], [(2, 5), (7, 8)], [1, 5]),
            "an_ordered_sibling_after_a_nested_item": (["1. a", "   - b", "2. c", "", "       x"], [(5, 6)], [1, 2, 3]),
            "a_blank_quote_line_ends_the_lazy_state": (
                ["> - 準備", ">   - 初期設定", ">   設定の補足", ">", "> 実行手順", ">   - 動作確認", ">", ">         make test"],
                [(8, 9)], [1, 2, 3, 4, 5, 6, 7]),
            "two_blank_quote_lines_do_not_end_the_lazy_state": (
                ["> - a", "> b", ">", ">", ">     <pre>", ">", ">   - d", ">", ">         x"], [], [1, 2, 3, 4, 5, 6, 7, 8, 9]),
            "an_item_like_line_inside_a_comment_is_not_item_text": (
                ["- a", "  <!--", "  - x", "  -->", "      z", "  -", "    y", "", "      zz"], [], [1, 5, 6, 7, 9]),
            "an_item_like_line_before_a_comment_end_is_not_item_text": (
                ["- <!--", "  - x -->", "      z", "  -", "    y", "", "      zz"], [], [3, 4, 5, 7]),
            "an_empty_item_inside_a_comment": (["- a <!--", "", "  -", "    b -->", "", "      x"], [], [6]),
            "after_an_indented_tag_in_a_comment_inside_a_paragraph": (
                ["- 手順 <!--", "      <pre>", "  -->", "", "      x"], [(5, 6)], []),
            "after_a_lowercase_cdata": (["<![cdata[", "> - 手順", ">", ">       x"], [(4, 5)], [1, 2, 3]),
            "a_comment_opener_in_the_code_still_starts_a_comment": (
                ["- 書式例", "", "      <!--", "", "  次は別の例です。", "", "      x"], [(3, 4)], [1]),
            "a_tilde_in_html_after_a_comment_opener_stays_hidden": (
                ["- 書式", "", "      <!--", "", "<div>", "~~~", "-->", "</div>", "", "```sh", "x", "```", "", "本文"],
                [(3, 4), (10, 13)], [1, 8, 14]),
            "after_a_path_in_angle_brackets": (["<docs/config.yml>", "> - 手順", ">", ">       x"], [(4, 5)], [1, 2, 3]),
            "a_fence_opened_inside_html_does_not_hide_a_pre_block": (
                ["<div>", "~~~", "</div>", "", "<pre>", "~~~", "- 手順", "", "      x", "</pre>"], [(2, 7)], [1, 7, 9, 10]),
            "a_list_item_inside_a_comment_opened_in_a_paragraph": (["- 手順 <!-- 旧版:", "  - 設定を開く -->", "", "      x"], [], [4]),
            "a_list_item_inside_a_comment_opened_in_the_code": (
                ["- 書式", "", "      <!--", "", "  - 子の説明", "", "        -->", "", "      x"], [(3, 4)], [1, 9]),
            "a_sibling_item_after_a_lazy_line": (["- a", "lazy", "- b", "", "      x"], [(5, 6)], [1, 2, 3]),
            "a_sibling_of_a_nested_item": (["- a", "  * b", "  - c", "", "        x"], [(5, 6)], [1, 2, 3]),
            "a_quote_that_closes_a_nested_item": (["- a", "  - b", "  > - c", "", "  - d", "", "        x"], [(7, 8)], [1, 2, 3, 5]),
            "a_sibling_item_after_a_lazy_line_in_a_quote": (["> - a", "> lazy", "> - b", ">", ">       x"], [(5, 6)], [1, 2, 3, 4]),
            "a_heading_that_closes_a_quote_leaves_nothing_pending": (
                ["- 作業メモ", "  > - 旧手順", "  ## 新手順", "  - 実行例", "    > - 動作確認", "    >", "    >       make test"],
                [(7, 8)], [1, 2, 3, 4, 5, 6]),
        }
        for name, (lines, code, body) in cases.items():
            with self.subTest(name):
                self.assertEqual(self.scan(*lines), (code, body))

    def test_lines_that_do_not_match_the_rule_stay_body(self):
        cases = {
            "outside_a_list": ["本文", "", "    x"],
            "paragraph_continuation": ["- a", "      x"],
            "after_a_lazy_continuation": ["- a", "続き", "", "      x"],
            "after_a_lazy_line_in_a_nested_item": ["- a", "  - b", "  続き", "", "      x"],
            "item_opening_line": ["- a", "", "-     x"],
            "quote_opening_line": ["- a", "", "  >     x"],
            "quote_mark_in_a_paragraph": ["- a", "      >", "      x"],
            "inside_pre": ["- <pre>", "", "      x", "  </pre>"],
            "script_inside_pre": ["- <pre>", "  <script>", "  </script>", "", "      x", "  </pre>"],
            "list_like_lines_inside_pre": ["<pre>", "- a", "- b", "", "      x", "</pre>"],
            "blank_quote_line_inside_a_type6_block": ["<div>", "> - a", "> ", ">       x"],
            "inside_a_processing_instruction": ["- <?x", "", "      y", "  ?>"],
            "inside_a_declaration": ["- <!X", "", "      y", "  >"],
            "inside_cdata": ["- <![CDATA[", "", "      y", "  ]]>"],
            "quote_mark_does_not_close_a_declaration": ["> - <!X", "> ", ">       y"],
            "after_a_pre_block": ["- <pre>", "  </pre>", "", "      x"],
            "after_a_quote_that_resumes_after_a_lazy_line": ["- > - a", "  >   - b", "  lazy", "  >", "  >       x"],
            "after_leaving_a_list_that_holds_html": ["- 入力", "  <div>", "> - 手順", ">", ">       x"],
            "after_a_type6_block_in_a_quote": ["> - 手順", ">   <div>", ">", ">       x"],
            "after_a_paragraph_that_takes_a_number_after_a_lazy_line": [
                "- 親", "  - 子の説明は", "  次の行に続き、全部で", "    10. 件ある。", "", "      x"],
            "after_a_nested_item_after_a_lazy_line": [
                "- 親", "  - 子", "  続き", "    - y", "", "    本文", "", "      w"],
            "after_an_indented_pre_after_a_lazy_line": [
                "- a", "  - b", " text", "    <pre>", "  - <br>", "", "          x"],
        }
        for name, lines in cases.items():
            with self.subTest(name):
                code, body = self.scan(*lines)
                self.assertEqual(code, [])
                self.assertEqual(body, [i for i, line in enumerate(lines, 1) if line.strip()])

    def test_html_inside_a_comment_counts_when_markdown_reads_it_as_html(self):
        cases = {
            "item_ends": ["- <!--", "<pre>", "-->", "- 手順", "", "      x = 30", "</pre>"],
            "comment_inside_a_paragraph": ["- a <!--", "  <pre>", "  -->", "", "      x", "  </pre>"],
        }
        for name, lines in cases.items():
            with self.subTest(name):
                self.assertEqual(self.scan(*lines)[0], [])

    def test_a_full_width_space_line_does_not_end_html(self):
        self.assertEqual(self.scan("- <div>", "  \u3000", "  >", "  >     x")[0], [])

    def test_fences_are_read_as_before(self):
        cases = {
            "empty_item_after_indented_code": (
                ["- 親", "", "      コード", "  -", "  ~~~", "  10回", "  ~~~"], [(3, 4), (5, 8)]),
            "pre_slash": (["<pre/>", "~~~", "x = x + y", "~~~"], [(2, 5)]),
        }
        for name, (lines, code) in cases.items():
            with self.subTest(name):
                self.assertEqual(self.scan(*lines)[0], code)

    def test_a_deep_quote_after_a_lazy_line_is_fast(self):
        start = time.perf_counter()
        measure.scan_markdown(["- a", "b", "> " * 26 + "  - c"])
        self.assertLess(time.perf_counter() - start, 1.0)

    def test_many_markers_in_a_comment_are_fast(self):
        start = time.perf_counter()
        _, code = measure.scan_markdown(["本文 <!-- メモ", "- " * 10_000 + "旧版", "-->", "- a", "", "      x"])
        self.assertLess(time.perf_counter() - start, 0.5)
        self.assertEqual(code, [])  # 解析しない行より後は、認識しない

    def test_indented_code_text_has_no_container_indent(self):
        _, code = measure.scan_markdown(["> - 手順", ">", ">       if x:", ">           y", ""])
        self.assertEqual([c.text for c in code], ["if x:\n    y"])
        _, code = measure.scan_markdown(["- a", "", "      x", "       ", "      y"])
        self.assertEqual([c.text for c in code], ["x\n \ny"])

    def test_blank_lines_in_indented_code_keep_their_own_extra_spaces(self):
        cases = {
            "tabs_only": (["- a", "", "      x", "\t\t", "      y"], "x\n  \ny"),
            "quote_mark_at_the_margin": (["> - 手順", ">", ">       x", ">           ", ">       y"], "x\n    \ny"),
            "quote_mark_indented": (["> - 手順", ">", "  >       x", ">           ", ">       y"], "x\n    \ny"),
        }
        for name, (lines, text) in cases.items():
            with self.subTest(name):
                self.assertEqual([c.text for c in measure.scan_markdown(lines)[1]], [text])

    def test_indented_code_is_not_part_of_the_body_text(self):
        blocks = measure.extract_blocks("- 手順\n\n      申し込みを100件\n\n本文。\n")
        self.assertNotIn("申し込み", "".join(block.text for block in blocks))


if __name__ == "__main__":
    unittest.main()
