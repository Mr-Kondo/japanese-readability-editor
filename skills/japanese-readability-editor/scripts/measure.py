#!/usr/bin/env python3
"""日本語文章の長さに関する指標を測り、修正候補の位置を示す。読み取り専用。

段落は200字以上、文は46字以上(30〜45字の目安を超える文)を「修正候補」として数える。
細切れの手がかりとして、20字未満の文が同じ段落の中で3文以上続く箇所も数える。句点・
感嘆符・疑問符で終わらない断片(句点のない箇条書きなど)は短い文に含めず、連続を切る。
箇条書きの項目は別の段落として扱うので、項目をまたいで数えない。
この数値は合否の基準ではなく、候補を見つけるための目安である。技術仕様や引用など、
長いほうが正確な文章もある。短い文も、緩急のために残してよい。数値を満たすためだけの
機械的な分割や連結はしない。

解析から可能な範囲で除くもの: fenced code block、リスト内の字下げコード、YAML frontmatter、URL、Markdown の記号。
Markdown のリンクは表示テキストだけを残す。見出し・表・水平線も文章ではないので除く。
Markdown として扱うのは既定で拡張子が .md .markdown .mdx .mkd のファイルと標準入力である。

文の区切りは、句点・感嘆符・疑問符と括弧の対応から推定する。ASCII のピリオドでは区切らない。

--extras を付けると、長さとは別に、読み流すと見落としやすい5種類の箇所を「指摘」として挙げる。
  kanji-run        漢字が7字以上続く箇所(造語の圧縮漢語など。固有名詞・法令用語も拾う)
  no-chain         名詞と「の」が3回以上つながる箇所
  double-negative  「ないわけではない」のような二重否定
  paren-sentence   長い括弧(60字以上)の中に、句点で終わる文と続きが入っている箇所
  unrendered-bold  太字にならず `**` がそのまま表示される箇所(Markdown のみ)
これらは判定ではない。読んで引っかからなければ直さない。

ネットワーク通信、ファイルの書き込み、外部コマンドの実行は行わない。
"""

from __future__ import annotations

import argparse
import bisect
import glob
import itertools
import json
import os
import re
import sys
import unicodedata
from dataclasses import dataclass, field
from typing import Callable, Dict, Iterable, Iterator, List, NamedTuple, Optional, Tuple

sys.path.insert(0, os.path.dirname(os.path.abspath(__file__)))  # 同じフォルダの input_guard を読む
from input_guard import check_readable  # noqa: E402

PARAGRAPH_THRESHOLD = 200
SENTENCE_THRESHOLD = 46
SHORT_SENTENCE_THRESHOLD = 20
SHORT_RUN_LENGTH = 3
DEFAULT_MAX_LOCATE = 20
PREVIEW_LENGTH = 30
KANJI_RUN_THRESHOLD = 7
NO_CHAIN_COUNT = 3
PAREN_SENTENCE_LENGTH = 60
SNIPPET_MARGIN = 10

MARKDOWN_SUFFIXES = (".md", ".markdown", ".mdx", ".mkd")
DIRECTORY_SUFFIXES = MARKDOWN_SUFFIXES + (".txt",)
SKIPPED_DIRECTORIES = {".git", "node_modules", "__pycache__", ".venv", "venv"}

# --- 文字種 ---------------------------------------------------------------


def is_kanji(ch: str) -> bool:
    o = ord(ch)
    return (
        0x4E00 <= o <= 0x9FFF
        or 0x3400 <= o <= 0x4DBF
        or 0xF900 <= o <= 0xFAFF
        or 0x20000 <= o <= 0x2FA1F
        or o == 0x3005  # 々
    )


def is_hiragana(ch: str) -> bool:
    o = ord(ch)
    return 0x3041 <= o <= 0x3096 or 0x309D <= o <= 0x309F


def is_cjk(ch: str) -> bool:
    return ord(ch) >= 0x2E80


def visible_length(text: str) -> int:
    """空白(改行・全角空白を含む)を除いた文字数。"""
    return sum(1 for ch in text if not ch.isspace())


# --- --extras の指摘 --------------------------------------------------------

_KANJI_CLASS = "\u4e00-\u9fff\u3400-\u4dbf\u3005"
# 漢字、カタカナ、英数字(全角を含む)。「APIの仕様」「v2の設定」の英数字も名詞として数える。
_NOUN_CLASS = _KANJI_CLASS + "\u30a1-\u30f6\u30fc" + "A-Za-z0-9\uff10-\uff19\uff21-\uff3a\uff41-\uff5a"

KANJI_RUN_RE = re.compile("[" + _KANJI_CLASS + "]{" + str(KANJI_RUN_THRESHOLD) + ",}")
NO_CHAIN_RE = re.compile("(?:[" + _NOUN_CLASS + "]+の){" + str(NO_CHAIN_COUNT) + "}[" + _NOUN_CLASS + "]+")
# 「〜ないと動かない」「〜なければならない」「〜ざるを得ない」「〜ないわけにはいかない」は、
# 必要条件や義務の定型で、符号の反転を計算させないので拾わない。
# 「否定できない」「不可能ではない」のように、漢語の否定に「ない」が重なるものは拾う。過去形も拾う。
_NEGATIVE_END = "(?:な(?:い|かっ)|ありません)"
DOUBLE_NEGATIVE_RE = re.compile(
    "|".join(
        (
            "ない(?:わけ|こと)(?:では|でも|は|も)" + _NEGATIVE_END,
            "な(?:く|いで)(?:は|も)" + _NEGATIVE_END,
            "ないとは(?:言え|いえ|言い切れ|いいきれ)(?:な(?:い|かっ)|ません)",
            "ないと(?:は|も)限(?:らな(?:い|かっ)|りません)",
            "(?:不可能|不要|不必要|無関係|無理)(?:では|でも)" + _NEGATIVE_END,
            "否定(?:でき|し(?:え|得))(?:な(?:い|かっ)|ません)",
            "否め(?:な(?:い|かっ)|ません)",
            "なきにしもあらず",
        )
    )
)
# 括弧の内側が長く、句点などで終わる文のあとに、さらに続きがあるもの(複数の文を括弧に詰めた箇所)。
# 入れ子の括弧は対象外。短い補足や、文が1つだけの括弧は拾わない。
PAREN_SENTENCE_RE = re.compile(
    "[（(](?=[^（）()]{" + str(PAREN_SENTENCE_LENGTH) + ",}[）)])"
    "[^（）()]*?[。！？](?=[^（）()]*[^（）()。！？」』\\s])[^（）()]*[）)]"
)
EXTRA_PATTERNS = (
    ("kanji-run", KANJI_RUN_RE),
    ("no-chain", NO_CHAIN_RE),
    ("double-negative", DOUBLE_NEGATIVE_RE),
    ("paren-sentence", PAREN_SENTENCE_RE),
)
UNRENDERED_BOLD = "unrendered-bold"
EXTRA_KINDS = tuple(kind for kind, _ in EXTRA_PATTERNS) + (UNRENDERED_BOLD,)
EXTRA_LABELS = {
    "kanji-run": f"kanji-run (>={KANJI_RUN_THRESHOLD} kanji in a row)",
    "no-chain": f"no-chain (noun + の x{NO_CHAIN_COUNT}+)",
    "double-negative": "double-negative",
    "paren-sentence": f"paren-sentence (parenthesis >={PAREN_SENTENCE_LENGTH} chars holding sentences)",
    UNRENDERED_BOLD: "unrendered-bold (** shown as-is)",
}


def make_snippet(text: str, start: int, end: int) -> str:
    """指摘した箇所とその前後を、短く切り出す。"""
    left = max(0, start - SNIPPET_MARGIN)
    right = min(len(text), end + SNIPPET_MARGIN)
    return ("…" if left > 0 else "") + text[left:right] + ("…" if right < len(text) else "")


# --- Markdown の前処理 ------------------------------------------------------

HEADING_RE = re.compile(r"^\s{0,3}#{1,6}(\s|$)")
RULE_RE = re.compile(r"^\s{0,3}([-*_])(\s*\1){2,}\s*$")
SETEXT_RE = re.compile(r"^\s{0,3}(=+|-+)\s*$")
TABLE_ROW_RE = re.compile(r"^\s*\|")
COMMENT_LINE_RE = re.compile(r"^\s*<!--.*-->\s*$")
LINK_DEFINITION_RE = re.compile(r"^\s{0,3}\[[^\]]+\]:\s*\S+")
LIST_ITEM_RE = re.compile(r"^\s*(?:[-*+]|\d{1,9}[.)])\s+")
TASK_BOX_RE = re.compile(r"^\[[ xX]\]\s+")
QUOTE_RE = re.compile(r"^\s{0,3}(?:>\s?)+")

IMAGE_RE = re.compile(r"!\[[^\]]*\]\((?:[^()]|\([^()]*\))*\)")
LINK_RE = re.compile(r"\[([^\]]*)\]\((?:[^()]|\([^()]*\))*\)")
REFERENCE_LINK_RE = re.compile(r"\[([^\]]+)\]\[[^\]]*\]")
AUTOLINK_RE = re.compile(r"<(?:https?|ftp|mailto):[^>\s]+>")
URL_RE = re.compile(r"(?:https?|ftp)://[A-Za-z0-9\-._~:/?#\[\]@!$&'*+,;=%]+")
HTML_TAG_RE = re.compile(r"</?[A-Za-z][^>]*>")
EMPHASIS_RE = re.compile(r"\*+|__|~~")


def clean_inline(line: str) -> str:
    """1行分のインライン Markdown 記法と URL を取り除く。"""
    line = IMAGE_RE.sub("", line)
    line = LINK_RE.sub(r"\1", line)
    line = REFERENCE_LINK_RE.sub(r"\1", line)
    line = AUTOLINK_RE.sub("", line)
    line = URL_RE.sub("", line)
    line = HTML_TAG_RE.sub("", line)
    line = EMPHASIS_RE.sub("", line)
    line = line.replace("`", "")
    return line.strip()


@dataclass
class Block:
    """段落として数える連続した文章。"""

    text: str
    line_starts: List[Tuple[int, int]]  # (text 内の開始位置, 元ファイルの行番号)

    @property
    def first_line(self) -> int:
        return self.line_starts[0][1]

    def line_at(self, offset: int) -> int:
        offsets = [o for o, _ in self.line_starts]
        index = max(bisect.bisect_right(offsets, offset) - 1, 0)
        return self.line_starts[index][1]


class _BlockBuilder:
    def __init__(self) -> None:
        self.blocks: List[Block] = []
        self._text = ""
        self._starts: List[Tuple[int, int]] = []

    def add(self, line_number: int, part: str) -> None:
        if not part:
            return
        separator = ""
        if self._text and not (is_cjk(self._text[-1]) or is_cjk(part[0])):
            separator = " "
        self._starts.append((len(self._text) + len(separator), line_number))
        self._text += separator + part

    def flush(self) -> None:
        if self._text and visible_length(self._text) > 0:
            self.blocks.append(Block(self._text, self._starts))
        self._text = ""
        self._starts = []


def _skip_frontmatter(lines: List[str]) -> int:
    """YAML frontmatter の直後の行番号(0始まり)を返す。なければ 0。"""
    if not lines or lines[0].strip() != "---":
        return 0
    for index in range(1, len(lines)):
        if lines[index].strip() in ("---", "..."):
            return index + 1
    return 0


def split_lines(text: str) -> List[str]:
    return text.replace("\r\n", "\n").replace("\r", "\n").split("\n")


@dataclass
class FencedBlock:
    start_line: int
    end_line: int
    text: str
    indented: bool = False  # フェンスではなく、字下げのコード


def _columns(prefix: str) -> int:
    column = 0
    for char in prefix:
        column = (column // 4 + 1) * 4 if char == "\t" else column + 1
    return column


def _list_item_details(line: str) -> Optional[Tuple[int, str]]:
    match = re.match(r"^([ \t]*)([-+*]|[0-9]{1,9}[.)])([ \t]+)(.*)$", line)
    if not match:
        empty_item = re.fullmatch(r"([ \t]*)([-+*]|[0-9]{1,9}[.)])", line)
        if empty_item is None:
            return None
        leading, marker = empty_item.groups()
        if _columns(leading) > 3:
            return None
        return _columns(leading + marker) + 1, ""
    leading, marker, spacing, content = match.groups()
    marker_indent = _columns(leading)
    if marker_indent > 3:
        return None
    marker_end = _columns(leading + marker)
    spacing_columns = _columns(leading + marker + spacing) - marker_end
    if not content:
        spacing_columns = 1
    elif spacing_columns > 4:
        content = " " * (spacing_columns - 1) + content
        spacing_columns = 1
    content_indent = marker_end + spacing_columns
    return content_indent, content


def _consume_container_prefix(
    line: str, container: Tuple[str, int]
) -> Optional[str]:
    kind, indent = container
    if kind == "quote":
        match = re.match(r"^ {0,3}> ?", line)
        return None if match is None else line[match.end():]
    if not line.strip(" \t"):
        return ""
    if len(line) - len(line.lstrip(" ")) < indent:
        return None
    return line[indent:]


def _match_containers(
    line: str, containers: List[Tuple[str, int]]
) -> Tuple[int, str]:
    remainder = line
    for index, container in enumerate(containers):
        if container[0] == "empty-list" and not remainder.strip(" \t"):
            return index, remainder
        consumed = _consume_container_prefix(remainder, container)
        if consumed is None:
            return index, remainder
        remainder = consumed
    return len(containers), remainder


def _parse_new_containers(
    line: str, containers: List[Tuple[str, int]], allow_empty_list: bool = True
) -> Tuple[str, Optional[Tuple[str, str, int]]]:
    """Consume newly opened quote/list prefixes and return a fence candidate."""
    remainder = line
    opened_context = False
    while True:
        quote = re.match(r"^ {0,3}> ?", remainder)
        if quote:
            containers.append(("quote", 0))
            remainder = remainder[quote.end():]
            opened_context = True
            continue
        if RULE_RE.match(remainder):
            break
        list_item = _list_item_details(remainder)
        if list_item:
            content_indent, item_content = list_item
            is_empty = not item_content.strip(" \t")
            if is_empty and not (allow_empty_list or opened_context):
                break
            if is_empty:
                containers.append(("empty-list", content_indent))
            else:
                containers.append(("list", content_indent))
                opened_context = True
            remainder = item_content
            continue
        break
    fence = re.match(r"^( {0,3})(`{3,}|~{3,})(.*)$", remainder)
    if fence is None:
        return remainder, None
    indent, marker, info = fence.groups()
    if marker[0] == "`" and "`" in info:
        return remainder, None
    return remainder, (marker, info, len(indent))


# HTML タグの行。コメントと自動リンクは含めない
_HTML_LINE_RE = re.compile(r"^ {0,3}</?[A-Za-z][A-Za-z0-9-]*(?=[\s>]|/>|$)")  # <docs/x> はタグではない
_HTML_REST_RE = re.compile(  # 空行をまたいで続きうる HTML。終わりは追わず、そこから後は字下げコードと判定しない
    r"^ {0,3}<(?:(?i:pre|script|style|textarea)(?=[ \t>]|$)|\?|!\[CDATA\[|![A-Za-z])"  # CDATA は大文字だけ
)


_EMPTY_ITEM_RE = re.compile(r"^ {0,3}(?:[-+*]|[0-9]{1,9}[.)])[ \t]*$")
_BLOCK_START_RE = re.compile(  # 区切り線の間は、半角の空白とタブだけ(RULE_RE の \s は全角空白にも一致する)
    r" {0,3}(?:>|#{1,6}(?:[ \t]|$)|~~~|`{3,}[^`]*$|([-*_])(?:[ \t]*\1){2,}[ \t]*$)"
)
_OUTER_MARKER_RE = re.compile(r" ?(?:> {0,2})*(?![ >])")  # 引用記号を除いて、行頭から1字以内で始まる
_QUOTE_BLANK_RE = re.compile(r"(?: ?>(?: {0,2}>)*)?[ \t]*")  # 空行と、引用の記号だけの行(字下げは1字まで)
_FENCE_START_RE = re.compile(r"[ \t]*(?:~~~|`{3,}[^`]*$)")  # 深さを問わず、フェンスの開始になりうる行
_MANY_MARKERS_RE = re.compile(r"[ \t]*(?:(?:>|(?:[-+*]|[0-9]{1,9}[.)])(?=[ \t]))[ \t]*){32}")  # 記号を1つ読むごとに行全体を照合するので、二次の時間になる


def _starts_block(remainder: str) -> bool:
    """段落を中断して囲みを閉じる行(引用、項目、見出し、区切り線、フェンス)か。"""
    if _BLOCK_START_RE.match(remainder):
        return True
    return _list_item_details(remainder) is not None


def _blank_before(lines: List[str], index: int, containers: List[Tuple[str, int]]) -> bool:
    """直前の行が、同じ囲みの中の空行か(引用の「>」だけの行も含む)。"""
    if index == 0:
        return False
    matched, remainder = _match_containers(lines[index - 1].expandtabs(4), containers)
    return matched == len(containers) and not remainder.strip(" \t")


def _after_columns(line: str, columns: int) -> str:
    """タブを4桁の位置まで広げて数えた、先頭の columns 桁を取り除く。中のタブは、そのまま残す。"""
    if "\t" not in line:
        return line[columns:]
    width = 0
    for index, char in enumerate(line):
        if width >= columns:
            return " " * (width - columns) + line[index:]
        width += 4 - width % 4 if char == "\t" else 1
    return " " * max(0, width - columns)


def _prefix_columns(expanded: str, containers: List[Tuple[str, int]]) -> int:
    """その行で、囲みの記号と字下げが占める桁数。空行は、足りない字下げを数えない。"""
    rest = expanded
    for kind, indent in containers:
        if kind == "quote":
            rest = _consume_container_prefix(rest, (kind, indent)) or ""
        else:
            rest = rest[indent:]
    return len(expanded) - len(rest)


def _indented_code(lines: List[str], start: int, containers: List[Tuple[str, int]]) -> Tuple[int, str]:
    """字下げコードの終わり(排他)と中身。途中の空行は含め、末尾の空行は含めない。

    中身は、囲みの記号と4桁の字下げを除く。リストの記号の幅が違うだけなら、同じ中身になる。
    """
    content: List[str] = []
    end = start
    for index in range(start, len(lines)):
        expanded = lines[index].expandtabs(4)
        matched, remainder = _match_containers(expanded, containers)
        if matched < len(containers):
            break
        if remainder.strip(" \t"):
            if not remainder.startswith("    "):
                break
            end = index + 1
        # 空行の、字下げより後の空白も中身。囲みの幅は行ごとに違うので、行ごとに数える。
        content.append(_after_columns(lines[index], _prefix_columns(expanded, containers) + 4))
    return end, "\n".join(content[: end - start])


def scan_markdown(
    lines: List[str], indented_as_body: bool = False
) -> Tuple[List[Tuple[int, Optional[str]]], List[FencedBlock]]:
    """Return visible source rows and code blocks (fences and list-indented code) with 1-based, end-exclusive lines.

    indented_as_body は、字下げコードの行を本文の行にも残す(比較が、本文の数値を打ち消さないため)。
    """
    body_rows: List[Tuple[int, Optional[str]]] = []
    fences: List[FencedBlock] = []
    start = _skip_frontmatter(lines)
    comment = False
    comment_depth = 0  # 開いたコメントが行頭から始まるとき、この深さの囲みが残る限り、中の行は HTML や項目に数えない
    containers: List[Tuple[str, int]] = []
    paragraph_open = False
    # HTML の中は字下げコードにしない。走査の囲みは Markdown と一致しないので、開いているかもしれない HTML は長めに数える。
    html_rest = False  # <pre> などの行があったら、そこから後は判定しない
    html_blank = False  # 次の空行(空白だけの行)まで続く HTML。引用の > だけの行は数えない
    lazy = False  # 字下げを省いた継続行のあと。走査は囲みを閉じるが Markdown では開いたままなので、Markdown も必ず閉じる行まで認識しない
    quote_lazy = 0  # 同じく、引用を閉じた場合の、閉じた引用の深さ(いちばん浅いもの)。それより浅い空行まで認識しない
    indented: List[Tuple[int, int, str]] = []  # 字下げコードの開始・終了・中身。走査の状態は変えず、最後に本文から移す
    index = start
    indented_marker = bool(lines) and lines[0].strip() == "---" and not lines[0].startswith("---")
    if indented_marker or any("<!--" in line for line in lines[:start]):
        html_rest = True  # 字下げした --- は frontmatter ではなく、読み飛ばした範囲の <!-- は後ろへ続きうる

    def note_html(text: str) -> None:
        nonlocal html_rest, html_blank
        if lazy or quote_lazy:
            text = text.lstrip(" \t")  # 遅れて続く行のあとは、走査の囲みが浅く、字下げが Markdown より深く見える
        html_rest = html_rest or bool(_HTML_REST_RE.match(text))
        html_blank = html_blank or bool(_HTML_LINE_RE.match(text))

    while index < len(lines):
        raw = lines[index]
        number = index + 1
        expanded = raw.expandtabs(4)
        matched, remainder = _match_containers(expanded, containers)
        if not raw.strip(" \t"):
            html_blank = False
        if matched < len(containers):
            if (remainder.strip(" \t") and not _blank_before(lines, index, containers)
                    and not _starts_block(remainder)):  # 段落を中断する行は、Markdown でも必ず囲みを閉じる
                if containers[matched][0] == "quote":
                    closed = sum(kind == "quote" for kind, _ in containers[: matched + 1])
                    quote_lazy = min(quote_lazy or closed, closed)
                else:
                    lazy = True
            del containers[matched:]
            paragraph_open = False
        else:
            containers[:matched] = [
                ("list" if kind == "empty-list" else kind, indent)
                for kind, indent in containers[:matched]
            ]
        if comment:
            in_code = indented and index < indented[-1][1]  # 字下げコードの中の行は、何も開かない
            if len(containers) < comment_depth and not in_code:  # 項目や引用が終われば、Markdown では中の行が HTML や項目になる
                if _MANY_MARKERS_RE.match(remainder):
                    html_rest = True  # 記号が32個以上並ぶ行は解析せず、以後は判定しない
                else:
                    nested = list(containers)
                    inner = _parse_new_containers(remainder, nested, allow_empty_list=True)[0]
                    lazy = lazy or len(nested) > len(containers)  # 走査は中で開く項目や引用を追わないので、次の項目まで認識しない
                    note_html(inner)
                    if _FENCE_START_RE.match(inner):
                        html_rest = True  # Markdown はここでフェンスを開きうる。走査は追わないので、以後は判定しない
            if "-->" in raw:
                comment = False
            index += 1
            continue
        # 字下げ1字以内の行が、空行(引用の中の空行を含む)の直後にあるか段落を中断するなら、Markdown でも古い囲みはすべて閉じている
        if lazy or quote_lazy:
            outer = _OUTER_MARKER_RE.match(expanded)
            rest = expanded[outer.end():] if outer else ""
            if rest.strip(" \t") and (_QUOTE_BLANK_RE.fullmatch(lines[index - 1].expandtabs(4)) or _starts_block(rest)):
                lazy, quote_lazy = False, 0
        # 閉じた引用より浅い空行で、引用は Markdown でも閉じる。同じ深さの > の行は、再開した同じ引用かもしれない
        if not remainder.strip(" \t") and raw.count(">") < quote_lazy:
            quote_lazy = 0
        # 項目の中の、空行の直後の、項目の本文の位置から4桁以上字下げした行はコード(囲みを開く行と、段落の継続行は対象外)。
        if (not html_rest and not html_blank and not lazy and not quote_lazy
                and remainder.startswith("    ") and remainder.strip(" \t")
                and any(kind == "list" for kind, _ in containers)
                and (not indented or index >= indented[-1][1])
                and _blank_before(lines, index, containers)):
            indented.append((index, *_indented_code(lines, index, containers)))
        remainder, candidate = _parse_new_containers(
            remainder, containers, allow_empty_list=not paragraph_open
        )
        # 開かなかった空の項目は、Markdown では開きうる(見出しの下線の場合も区別せず、安全側に倒す)
        if _EMPTY_ITEM_RE.match(remainder):
            lazy = True
        if "<" in remainder:
            note_html(remainder)
        opens_comment = candidate is None and "<!--" in raw and "-->" not in raw.split("<!--", 1)[1]
        if (html_blank or lazy or quote_lazy) and (opens_comment or candidate is not None):
            html_rest = True  # HTML の中や継続行のあとで開くコメントやフェンスは、Markdown と対応が取れない
        if opens_comment:
            comment = True
            # 段落の途中のコメントは、中を Markdown が読むので、HTML と項目に数える。遅れて続く行のあとと、
            # 1行で閉じる <!--> も同じ。
            real = not (lazy or quote_lazy or "<!-->" in raw or "<!--->" in raw)
            comment_depth = len(containers) + (0 if real and re.match(r" {0,3}<!--", remainder) else 1)
            paragraph_open = False
            body_rows.append((number, None))
            index += 1
            continue
        if candidate is not None:
            paragraph_open = False
            marker, _info, _fence_indent = candidate
            close_re = re.compile(
                r"^ {0,3}" + re.escape(marker[0]) + "{" + str(len(marker)) + r",}[ \t]*$"
            )
            body_rows.append((number, None))
            code_lines: List[str] = []
            index += 1
            while index < len(lines):
                raw_code = lines[index]
                code_expanded = raw_code.expandtabs(4)
                code_matched, fence_content = _match_containers(code_expanded, containers)
                if code_matched < len(containers):
                    break
                if close_re.match(fence_content):
                    index += 1
                    break
                code_lines.append(raw_code)
                index += 1
            fences.append(
                FencedBlock(number, index + 1, "\n".join(code_lines).rstrip("\n"))
            )
            continue
        body_rows.append((number, raw))
        setext_or_rule = bool(
            RULE_RE.match(remainder)
            or re.match(r"^ {0,3}(?:=+|-+)[ \t]*$", remainder)
            or re.match(r"^ {0,3}#{1,6}(?:[ \t]|$)", remainder)
        )
        paragraph_open = bool(remainder.strip(" \t")) and not setext_or_rule
        if paragraph_open:
            containers[:] = [
                ("list" if kind == "empty-list" else kind, indent)
                for kind, indent in containers
            ]
        index += 1

    if indented:
        if not indented_as_body:
            starts = {first + 1 for first, _, _ in indented}
            covered = {number for first, end, _ in indented for number in range(first + 2, end + 1)}
            body_rows = [(number, None if number in starts else row) for number, row in body_rows if number not in covered]
        fences += [FencedBlock(first + 1, end + 1, text, indented=True) for first, end, text in indented]
        fences.sort(key=lambda fence: fence.start_line)
    return body_rows, fences


def markdown_lines(lines: List[str]) -> Iterator[Tuple[int, Optional[str]]]:
    """YAML frontmatter より後の本文行を、従来の形式で返す。"""
    body_rows, _ = scan_markdown(lines)
    yield from body_rows


def is_boundary_line(line: str) -> bool:
    """空行・水平線・コメント・リンク定義のように、文章を含まず段落を区切る行か。"""
    return bool(
        not line.strip()
        or RULE_RE.match(line)
        or SETEXT_RE.match(line)
        or COMMENT_LINE_RE.match(line)
        or LINK_DEFINITION_RE.match(line)
    )


def extract_blocks(text: str, markdown: bool = True, indented_as_body: bool = False) -> List[Block]:
    lines = split_lines(text)
    builder = _BlockBuilder()

    if not markdown:
        for index in range(_skip_frontmatter(lines), len(lines)):
            raw = lines[index]
            if not raw.strip():
                builder.flush()
            else:
                builder.add(index + 1, URL_RE.sub("", raw).strip())
        builder.flush()
        return builder.blocks

    for number, raw in scan_markdown(lines, indented_as_body)[0]:
        if raw is None:
            builder.flush()
            continue

        line = QUOTE_RE.sub("", raw)
        if is_boundary_line(line) or HEADING_RE.match(line) or TABLE_ROW_RE.match(line):
            builder.flush()
            continue

        item = LIST_ITEM_RE.match(line)
        if item:
            builder.flush()
            line = TASK_BOX_RE.sub("", line[item.end():])
        builder.add(number, clean_inline(line))

    builder.flush()
    return builder.blocks


# --- 表示されない太字 -------------------------------------------------------
#
# CommonMark では、`**` のすぐ内側が記号で、すぐ外側が文字だと、`**` は太字の区切りに
# ならず、そのまま表示される。日本語では「**「用語」**を」「**必須です。**次に」で起きやすい。
# 何を記号とみなすかは実装で違う。GitHub(cmark-gfm)は Unicode の P(句読点)だけを、
# CommonMark 0.31 に従う実装(pandoc など)は S(★ などの記号)も記号とみなす。
# どちらか一方でも表示されないものを拾う。

_ASCII_PUNCTUATION = frozenset("!\"#$%&'()*+,-./:;<=>?@[\\]^_`{|}~")
_PUNCTUATION_CATEGORIES = ("P", "PS")  # 記号とみなす Unicode の大分類。GitHub、CommonMark 0.31 の順
CODE_SPAN_RE = re.compile(r"(`+)(.+?)(?<!`)\1(?!`)", re.S)
STRONG_DELIMITER_RE = re.compile(r"(?<!\*)\*\*(?!\*)")


def _is_space(ch: str) -> bool:
    return ch in "\t\n\f\r" or unicodedata.category(ch) == "Zs"


def _is_punctuation(ch: str, categories: str) -> bool:
    return ch in _ASCII_PUNCTUATION or unicodedata.category(ch)[0] in categories


def _can_open(before: str, after: str, categories: str) -> bool:
    """CommonMark の left-flanking。"""
    if _is_space(after):
        return False
    return (not _is_punctuation(after, categories)
            or _is_space(before) or _is_punctuation(before, categories))


def _can_close(before: str, after: str, categories: str) -> bool:
    """CommonMark の right-flanking。"""
    if _is_space(before):
        return False
    return (not _is_punctuation(before, categories)
            or _is_space(after) or _is_punctuation(after, categories))


def _strong_renders(text: str, opener: int, closer: int) -> bool:
    def char(index: int) -> str:
        return text[index] if 0 <= index < len(text) else " "  # 行の端は空白とみなす

    return all(
        _can_open(char(opener - 1), char(opener + 2), categories)
        and _can_close(char(closer - 1), char(closer + 2), categories)
        for categories in _PUNCTUATION_CATEGORIES
    )


def _inline_units(lines: List[str]) -> Iterator[List[Tuple[int, str]]]:
    """太字が続きうる範囲(段落、リストの1項目、見出し、表の1行)ごとに、(行番号, 行) の一覧を返す。"""
    unit: List[Tuple[int, str]] = []
    for number, raw in markdown_lines(lines):
        line = None if raw is None else QUOTE_RE.sub("", raw)
        if line is None or is_boundary_line(line):
            if unit:
                yield unit
            unit = []
            continue
        single_line = bool(HEADING_RE.match(line) or TABLE_ROW_RE.match(line))
        if single_line or LIST_ITEM_RE.match(line):
            if unit:
                yield unit
            unit = []
        if single_line:
            yield [(number, line)]
        else:
            unit.append((number, line))
    if unit:
        yield unit


def find_unrendered_bold(text: str) -> List[Tuple[int, int, str]]:
    """太字にならず `**` がそのまま表示される箇所を、(行番号, 長さ, 切り出し) の一覧で返す。

    `**` を出現順に2つずつ対にして調べる。対にならない最後の `**` と、`*` の個数が2でない
    区切り(`*` や `***`)は調べない。インラインコードの中は除く。
    """
    found: List[Tuple[int, int, str]] = []
    for unit in _inline_units(split_lines(text)):
        text_of_unit = "\n".join(line for _, line in unit)
        line_offsets = list(itertools.accumulate(len(line) + 1 for _, line in unit))
        # 長さを変えずに、コードの中身とエスケープした `*` を区切りの判定から外す。
        masked = CODE_SPAN_RE.sub(lambda m: m.group(1) + "0" * len(m.group(2)) + m.group(1), text_of_unit)
        masked = masked.replace("\\*", "\\\\")
        delimiters = [m.start() for m in STRONG_DELIMITER_RE.finditer(masked)]
        for opener, closer in zip(delimiters[0::2], delimiters[1::2]):
            if _strong_renders(masked, opener, closer):
                continue
            line = unit[bisect.bisect_right(line_offsets, opener)][0]
            snippet = make_snippet(text_of_unit.replace("\n", " "), opener, closer + 2)
            found.append((line, closer + 2 - opener, snippet))
    return found


# --- 文の分割 ---------------------------------------------------------------

_OPENERS = "「『（(【〈《［["
_CLOSERS = "」』）)】〉》］]"
_TERMINATORS = "。！？．"
_ASCII_TERMINATORS = "!?"


def split_sentences(text: str) -> List[Tuple[int, str]]:
    """(開始位置, 文) の一覧を返す。括弧や引用の内側の句点では区切らない。"""
    sentences: List[Tuple[int, str]] = []
    length = len(text)
    start = 0
    depth = 0
    i = 0

    def emit(end: int) -> None:
        chunk = text[start:end]
        stripped = chunk.strip()
        if visible_length(stripped) > 0:
            sentences.append((start + (len(chunk) - len(chunk.lstrip())), stripped))

    while i < length:
        ch = text[i]
        ends_sentence = False
        if ch in _OPENERS:
            depth += 1
        elif ch in _CLOSERS:
            depth = max(0, depth - 1)
            # 「（…する。）」のように括弧の中で文が終わっている場合は、括弧の直後で区切る。
            if depth == 0 and ch in "）)" and i > start and text[i - 1] in _TERMINATORS:
                ends_sentence = True
        elif depth == 0:
            if ch in _TERMINATORS:
                ends_sentence = True
            elif ch in _ASCII_TERMINATORS and (i + 1 == length or text[i + 1].isspace()):
                ends_sentence = True
            elif ch == "." and i + 1 == length:
                ends_sentence = True
        if ends_sentence:
            j = i + 1
            while j < length and (text[j] in _TERMINATORS + _ASCII_TERMINATORS or text[j] in _CLOSERS):
                j += 1
            emit(j)
            start = j
            i = j
            depth = 0
            continue
        i += 1
    emit(length)
    return sentences


def ends_with_terminator(sentence: str) -> bool:
    """句点・感嘆符・疑問符で終わる文か。末尾の閉じ括弧は無視する。"""
    body = sentence.rstrip(_CLOSERS)
    return bool(body) and body[-1] in _TERMINATORS + _ASCII_TERMINATORS


def find_short_runs(sentences: List[Tuple[int, str]], threshold: int,
                    min_length: int) -> List[List[Tuple[int, str]]]:
    """threshold 字未満の文が min_length 文以上続く部分を返す。

    短い文は、句点・感嘆符・疑問符で終わるものだけである。そうでない断片は連続を切る。
    """
    min_length = max(min_length, 1)
    runs: List[List[Tuple[int, str]]] = []
    current: List[Tuple[int, str]] = []
    for item in sentences:
        if visible_length(item[1]) < threshold and ends_with_terminator(item[1]):
            current.append(item)
            continue
        if len(current) >= min_length:
            runs.append(current)
        current = []
    if len(current) >= min_length:
        runs.append(current)
    return runs


# --- 集計 -------------------------------------------------------------------


@dataclass
class Candidate:
    path: str
    line: int
    length: int
    preview: str
    sentences: int = 0  # 短い文の連続のときだけ、連なった文の数

    def to_dict(self) -> dict:
        data = {"file": self.path, "line": self.line, "length": self.length, "preview": self.preview}
        if self.sentences:
            data["sentences"] = self.sentences
        return data


@dataclass
class Metrics:
    chars: int = 0
    kanji: int = 0
    hiragana: int = 0
    paragraphs: int = 0
    long_paragraphs: int = 0
    sentences: int = 0
    sentence_chars: int = 0
    long_sentences: int = 0
    short_runs: int = 0
    commas: int = 0

    def add(self, other: "Metrics") -> None:
        for name in self.__dataclass_fields__:
            setattr(self, name, getattr(self, name) + getattr(other, name))

    def to_dict(self) -> dict:
        def ratio(numerator: float, denominator: float, digits: int) -> float:
            return round(numerator / denominator, digits) if denominator else 0.0

        return {
            "chars": self.chars,
            "kanji_ratio": ratio(self.kanji, self.chars, 4),
            "hiragana_ratio": ratio(self.hiragana, self.chars, 4),
            "paragraphs": self.paragraphs,
            "avg_paragraph_length": ratio(self.chars, self.paragraphs, 1),
            "long_paragraphs": self.long_paragraphs,
            "sentences": self.sentences,
            "avg_sentence_length": ratio(self.sentence_chars, self.sentences, 1),
            "long_sentences": self.long_sentences,
            "short_runs": self.short_runs,
            "commas_per_sentence": ratio(self.commas, self.sentences, 2),
        }


@dataclass
class FileResult:
    path: str
    metrics: Metrics = field(default_factory=Metrics)
    long_paragraphs: List[Candidate] = field(default_factory=list)
    long_sentences: List[Candidate] = field(default_factory=list)
    short_runs: List[Candidate] = field(default_factory=list)
    extras: Dict[str, List[Candidate]] = field(
        default_factory=lambda: {kind: [] for kind in EXTRA_KINDS}
    )


def make_preview(text: str) -> str:
    collapsed = " ".join(text.split())
    if len(collapsed) > PREVIEW_LENGTH:
        return collapsed[:PREVIEW_LENGTH] + "…"
    return collapsed


def analyze_text(
    text: str,
    path: str = "<text>",
    markdown: bool = True,
    paragraph_threshold: int = PARAGRAPH_THRESHOLD,
    sentence_threshold: int = SENTENCE_THRESHOLD,
    extras: bool = False,
    short_sentence_threshold: int = SHORT_SENTENCE_THRESHOLD,
    short_run_length: int = SHORT_RUN_LENGTH,
) -> FileResult:
    result = FileResult(path=path)
    metrics = result.metrics
    for block in extract_blocks(text, markdown=markdown):
        length = visible_length(block.text)
        metrics.paragraphs += 1
        metrics.chars += length
        metrics.kanji += sum(1 for ch in block.text if is_kanji(ch))
        metrics.hiragana += sum(1 for ch in block.text if is_hiragana(ch))
        if length >= paragraph_threshold:
            metrics.long_paragraphs += 1
            result.long_paragraphs.append(
                Candidate(path, block.first_line, length, make_preview(block.text))
            )
        sentences = split_sentences(block.text)
        for offset, sentence in sentences:
            sentence_length = visible_length(sentence)
            metrics.sentences += 1
            metrics.sentence_chars += sentence_length
            metrics.commas += sentence.count("、") + sentence.count("，")
            if sentence_length >= sentence_threshold:
                metrics.long_sentences += 1
                result.long_sentences.append(
                    Candidate(path, block.line_at(offset), sentence_length, make_preview(sentence))
                )
            if extras:
                for kind, pattern in EXTRA_PATTERNS:
                    for match in pattern.finditer(sentence):
                        result.extras[kind].append(
                            Candidate(path, block.line_at(offset + match.start()), len(match.group()),
                                      make_snippet(sentence, match.start(), match.end()))
                        )
        for run in find_short_runs(sentences, short_sentence_threshold, short_run_length):
            start = run[0][0]
            run_text = block.text[start:run[-1][0] + len(run[-1][1])]
            metrics.short_runs += 1
            result.short_runs.append(
                Candidate(path, block.line_at(start), visible_length(run_text), make_preview(run_text),
                          sentences=len(run))
            )
    if extras and markdown:
        result.extras[UNRENDERED_BOLD] = [
            Candidate(path, line, length, snippet) for line, length, snippet in find_unrendered_bold(text)
        ]
    return result


# --- 入力 -------------------------------------------------------------------


def expand_inputs(arguments: Iterable[str]) -> Tuple[List[str], List[str]]:
    """引数を、ファイルの一覧とエラーの一覧へ展開する。"""
    paths: List[str] = []
    errors: List[str] = []
    seen = set()

    def add(path: str) -> None:
        if path not in seen:
            seen.add(path)
            paths.append(path)

    for argument in arguments:
        if argument == "-":
            add(argument)
        elif os.path.isdir(argument):
            try:
                check_readable(argument)
            except PermissionError as exc:
                errors.append(str(exc))
                continue
            for found in _walk_directory(argument):
                add(found)
        elif os.path.exists(argument):
            add(argument)
        elif any(char in argument for char in "*?["):
            matches = sorted(glob.glob(argument, recursive=True))
            files = [m for m in matches if os.path.isfile(m)]
            if not files:
                errors.append(f"no files match: {argument}")
            for match in files:
                add(match)
        else:
            errors.append(f"not found: {argument}")
    return paths, errors


def _walk_directory(root: str) -> Iterator[str]:
    for current, directories, files in os.walk(root):
        directories[:] = sorted(d for d in directories if d not in SKIPPED_DIRECTORIES and not d.startswith("."))
        for name in sorted(files):
            if name.lower().endswith(DIRECTORY_SUFFIXES) and not name.startswith("."):
                yield os.path.join(current, name)


def read_text(path: str) -> str:
    if path == "-":
        return sys.stdin.buffer.read().decode("utf-8-sig")
    check_readable(path)
    with open(path, "rb") as handle:
        return handle.read().decode("utf-8-sig")


def is_markdown_path(path: str, mode: str) -> bool:
    if mode == "markdown":
        return True
    if mode == "plain":
        return False
    return path == "-" or path.lower().endswith(MARKDOWN_SUFFIXES)


# --- 出力 -------------------------------------------------------------------


def format_percent(value: float) -> str:
    return f"{value * 100:.1f}"


class Thresholds(NamedTuple):
    paragraph: int
    sentence: int
    short_sentence: int
    short_run: int


def format_single(result: FileResult, thresholds: Thresholds) -> str:
    m = result.metrics.to_dict()
    return "\n".join(
        [
            result.path,
            f"  chars: {m['chars']}  kanji: {format_percent(m['kanji_ratio'])}%  "
            f"hiragana: {format_percent(m['hiragana_ratio'])}%",
            f"  paragraphs: {m['paragraphs']}  avg-length: {m['avg_paragraph_length']}  "
            f">={thresholds.paragraph}: {m['long_paragraphs']}",
            f"  sentences: {m['sentences']}  avg-length: {m['avg_sentence_length']}  "
            f">={thresholds.sentence}: {m['long_sentences']}  "
            f"runs(<{thresholds.short_sentence}x{thresholds.short_run}): {m['short_runs']}  "
            f"commas/sentence: {m['commas_per_sentence']}",
        ]
    )


def format_table(results: List[FileResult], total: FileResult, thresholds: Thresholds) -> str:
    header = ["file", "chars", "kanji%", "hira%", "para", "avgP", f"P>={thresholds.paragraph}",
              "sent", "avgS", f"S>={thresholds.sentence}",
              f"R<{thresholds.short_sentence}x{thresholds.short_run}", "comma/s"]
    rows = [header]
    for result in results + [total]:
        m = result.metrics.to_dict()
        rows.append(
            [
                result.path,
                str(m["chars"]),
                format_percent(m["kanji_ratio"]),
                format_percent(m["hiragana_ratio"]),
                str(m["paragraphs"]),
                str(m["avg_paragraph_length"]),
                str(m["long_paragraphs"]),
                str(m["sentences"]),
                str(m["avg_sentence_length"]),
                str(m["long_sentences"]),
                str(m["short_runs"]),
                str(m["commas_per_sentence"]),
            ]
        )
    widths = [max(len(row[i]) for row in rows) for i in range(len(header))]
    lines = []
    for row in rows:
        cells = [row[0].ljust(widths[0])] + [row[i].rjust(widths[i]) for i in range(1, len(row))]
        lines.append("  ".join(cells))
    return "\n".join(lines)


def longest_first(candidate: Candidate) -> Tuple[int, int]:
    return (-candidate.length, 0)


def most_sentences_first(candidate: Candidate) -> Tuple[int, int]:
    return (-candidate.sentences, -candidate.length)


def select_candidates(candidates: List[Candidate], limit: int,
                      rank: Callable[[Candidate], Tuple[int, int]] = longest_first
                      ) -> Tuple[List[Candidate], int]:
    """rank の小さい順(既定は長い順)に limit 件を選び、ファイル・行の順に並べ直す。省いた件数も返す。"""
    if limit <= 0 or len(candidates) <= limit:
        return sorted(candidates, key=lambda c: (c.path, c.line)), 0
    ranked = sorted(candidates, key=rank)[:limit]
    return sorted(ranked, key=lambda c: (c.path, c.line)), len(candidates) - limit


def format_locate(results: List[FileResult], limit: int, thresholds: Thresholds) -> str:
    lines: List[str] = []
    for label, kind, bound, pick, rank in (
        ("long paragraphs", "paragraph", f">={thresholds.paragraph} chars",
         lambda r: r.long_paragraphs, longest_first),
        ("long sentences", "sentence", f">={thresholds.sentence} chars",
         lambda r: r.long_sentences, longest_first),
        ("short runs", "run", f">={thresholds.short_run} sentences, each <{thresholds.short_sentence} chars",
         lambda r: r.short_runs, most_sentences_first),
    ):
        candidates = [c for r in results for c in pick(r)]
        shown, omitted = select_candidates(candidates, limit, rank)
        lines.append(f"{label} ({bound}): {len(candidates)}")
        for c in shown:
            detail = f"{c.sentences} sentences, {c.length} chars" if c.sentences else str(c.length)
            lines.append(f"  {c.path}:{c.line}  {kind}  {detail}  {c.preview}")
        if omitted:
            lines.append(f"  ... {omitted} more not shown (use --max-locate 0 for all)")
    return "\n".join(lines)


def format_extras(results: List[FileResult], limit: int) -> str:
    lines = ["pointers (info only, not verdicts):"]
    for kind in EXTRA_KINDS:
        candidates = [c for r in results for c in r.extras[kind]]
        shown, omitted = select_candidates(candidates, limit)
        lines.append(f"{EXTRA_LABELS[kind]}: {len(candidates)}")
        for c in shown:
            lines.append(f"  {c.path}:{c.line}  {kind}  {c.length}  {c.preview}")
        if omitted:
            lines.append(f"  ... {omitted} more not shown (use --max-locate 0 for all)")
    return "\n".join(lines)


def build_json(results: List[FileResult], total: FileResult, locate: bool,
               paragraph_threshold: int, sentence_threshold: int, extras: bool = False,
               short_sentence_threshold: int = SHORT_SENTENCE_THRESHOLD,
               short_run_length: int = SHORT_RUN_LENGTH) -> dict:
    files = []
    for result in results:
        entry = {"file": result.path, **result.metrics.to_dict()}
        if locate:
            entry["long_paragraph_candidates"] = [c.to_dict() for c in result.long_paragraphs]
            entry["long_sentence_candidates"] = [c.to_dict() for c in result.long_sentences]
            entry["short_run_candidates"] = [c.to_dict() for c in result.short_runs]
        if extras:
            entry["pointers"] = {kind: [c.to_dict() for c in items] for kind, items in result.extras.items()}
        files.append(entry)
    return {
        "thresholds": {"paragraph": paragraph_threshold, "sentence": sentence_threshold,
                       "short_sentence": short_sentence_threshold, "short_run": short_run_length},
        "files": files,
        "total": total.metrics.to_dict(),
    }


# --- CLI --------------------------------------------------------------------


def build_parser() -> argparse.ArgumentParser:
    parser = argparse.ArgumentParser(
        prog="measure.py",
        description=(
            "日本語文章の長さの指標を測り、長い段落と長い文の位置を示す(読み取り専用)。"
            f"{PARAGRAPH_THRESHOLD}字以上の段落と{SENTENCE_THRESHOLD}字以上の文、"
            f"{SHORT_SENTENCE_THRESHOLD}字未満の文が{SHORT_RUN_LENGTH}文以上続く箇所は、"
            "合否の基準ではなく修正候補の目安である。"
        ),
        epilog="例: measure.py --locate docs/*.md / measure.py --json README.md / cat a.md | measure.py -",
    )
    parser.add_argument("paths", nargs="+", metavar="PATH",
                        help="ファイル、ディレクトリ(.md/.markdown/.txt を再帰的に探す)、ワイルドカード、標準入力の -")
    parser.add_argument("--locate", action="store_true",
                        help="長い段落、長い文、短い文の連続の位置(ファイル名・行番号・長さ・冒頭)を示す")
    parser.add_argument("--extras", action="store_true",
                        help=f"連続漢字({KANJI_RUN_THRESHOLD}字以上)、名詞+「の」の{NO_CHAIN_COUNT}連、二重否定、"
                             "長い括弧に詰めた文、表示されない太字を指摘として挙げる。判定ではない")
    parser.add_argument("--json", action="store_true", help="JSON で出力する(--locate と --extras の候補は全件)")
    parser.add_argument("--max-locate", type=int, default=DEFAULT_MAX_LOCATE, metavar="N",
                        help=f"--locate で表示する件数の上限(段落・文それぞれ)。0 で無制限。既定 {DEFAULT_MAX_LOCATE}")
    parser.add_argument("--para-threshold", type=int, default=PARAGRAPH_THRESHOLD, metavar="N",
                        help=f"長い段落の閾値(字)。既定 {PARAGRAPH_THRESHOLD}")
    parser.add_argument("--sent-threshold", type=int, default=SENTENCE_THRESHOLD, metavar="N",
                        help=f"長い文の閾値(字)。既定 {SENTENCE_THRESHOLD}")
    parser.add_argument("--short-threshold", type=int, default=SHORT_SENTENCE_THRESHOLD, metavar="N",
                        help="短い文の閾値(字)。N字未満で、句点・感嘆符・疑問符で終わる文を短い文とする。"
                             f"既定 {SHORT_SENTENCE_THRESHOLD}")
    parser.add_argument("--short-run", type=int, default=SHORT_RUN_LENGTH, metavar="N",
                        help=f"短い文が同じ段落でN文以上続く箇所を、細切れの手がかりとして数える。既定 {SHORT_RUN_LENGTH}")
    parser.add_argument("--format", choices=("auto", "markdown", "plain"), default="auto",
                        help="Markdown として解析するか。auto は拡張子で判断する。既定 auto")
    return parser


def use_utf8_output() -> None:
    """標準出力と標準エラーを UTF-8 にする。cp932 の Windows で、日本語や絵文字を含む出力が文字化け・異常終了しないようにする。"""
    for stream in (sys.stdout, sys.stderr):
        reconfigure = getattr(stream, "reconfigure", None)  # IDLE や閉じた標準出力には無い、または失敗する。そのときは何もしない
        if reconfigure is not None:
            try:
                reconfigure(encoding="utf-8", errors="backslashreplace")
            except (ValueError, OSError):
                pass


def main(argv: Optional[List[str]] = None) -> int:
    use_utf8_output()
    args = build_parser().parse_args(argv)
    thresholds = Thresholds(args.para_threshold, args.sent_threshold, args.short_threshold, args.short_run)

    paths, errors = expand_inputs(args.paths)
    results: List[FileResult] = []
    for path in paths:
        try:
            text = read_text(path)
        except (OSError, UnicodeDecodeError) as exc:
            errors.append(f"cannot read {path}: {exc}")
            continue
        display = "<stdin>" if path == "-" else path
        results.append(
            analyze_text(text, display, is_markdown_path(path, args.format),
                         args.para_threshold, args.sent_threshold, extras=args.extras,
                         short_sentence_threshold=args.short_threshold, short_run_length=args.short_run)
        )

    for message in errors:
        print(f"error: {message}", file=sys.stderr)

    total = FileResult(path="TOTAL")
    for result in results:
        total.metrics.add(result.metrics)

    if results:
        if args.json:
            payload = build_json(results, total, args.locate, args.para_threshold, args.sent_threshold,
                                 extras=args.extras, short_sentence_threshold=args.short_threshold,
                                 short_run_length=args.short_run)
            print(json.dumps(payload, ensure_ascii=False, indent=2))
        else:
            if len(results) == 1:
                print(format_single(results[0], thresholds))
            else:
                print(format_table(results, total, thresholds))
            if args.locate:
                print(format_locate(results, args.max_locate, thresholds))
            if args.extras:
                print(format_extras(results, args.max_locate))
    return 2 if errors else 0


if __name__ == "__main__":
    sys.exit(main())
