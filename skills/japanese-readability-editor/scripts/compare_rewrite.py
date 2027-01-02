#!/usr/bin/env python3
# /// script
# requires-python = ">=3.10"
# dependencies = [
#     "sudachipy>=0.6.8",
#     "sudachidict-core>=20240409",
# ]
# ///
"""書き換えの前後を比べ、意味が変わったかもしれない箇所を挙げる。読み取り専用。

    compare_rewrite.py before.md after.md [--json] [--tokenizer auto|sudachi|regex]

SKILL.md の「書き換えた後の照合」を、機械で補助する。挙げる候補は次のとおり。

  numbers    数値(単位を含む)が消えた、または増えた。同じ値が書き換え後にも残る欠落には、
             出現回数を添える(count 2 -> 1)。まとめた表現でも、項目ごとの削除でも付く
  urls       URL が消えた、または増えた
  code       インラインコード、fenced code block、リスト内の字下げコードが消えた、または増えた
  terms      英数字の語とカタカナ語(固有名詞・技術用語の候補)が、文書から消えた、または新しく出た。
             出る回数は比べない(重複を減らす書き換えで、回数は自然に減る)
  roles      担当・役割の語(担当者、管理者など)が、原文になく書き換え後に新しく出た。
             書き換えで足された担当の候補。消えた語は挙げない。--allow-role で語を除ける
  assignments  同じ主題に対応する数値が変わった(「A班は15時、B班は16時」の入れ替え)
  bounds     数値の境界の語(まで・から・以上・超・以下・未満・以内・以降・以前)が消えた、または増えた。
             「14時から」を「14時まで」にした入れ替えと、「3件まで」を「3件」にした脱落の候補
  unmatched  書き換え後の文に、対応する元の文がない(原文にない情報の候補)。
             元の文に、対応する書き換え後の文がない(削除の候補)
  markers    否定、推量、可能、許可、義務、依頼、勧誘、強調、限定、努力の程度、残余の条件、未定の状態、因果の接続の表現が、
             対応する文のあいだで増えた、または減った
  style      敬体と常体のどちらが多いかが変わった

これらは判定ではない。正しい言い換えも拾う。1つずつ元の文と見比べて決める。

SudachiPy と辞書(sudachidict-core など)が入っていれば、形態素解析を使う(--tokenizer auto)。
否定を品詞で数え、文の対応を内容語の重なりで推定し、カタカナ語の表記ゆれ(サーバ/サーバー)を
同じ語とみなす。入っていなければ、標準ライブラリだけで動く。否定は正規表現で数え、文の対応は
漢字・カタカナ・英数字を含む2文字の組の重なりで推定する。どちらも、語順の入れ替えと、
文の分割・統合(2文まで)には対応する。否定以外の表現の検出は、正規表現による近似である。

ネットワーク通信、ファイルの書き込み、外部コマンドの実行は行わない。
"""

from __future__ import annotations

import argparse
import heapq
import json
import math
import re
import sys
import unicodedata
from collections import Counter
from dataclasses import dataclass, field, replace
from pathlib import Path
from typing import Dict, FrozenSet, Iterator, List, Optional, Sequence, Tuple, Union

sys.dont_write_bytecode = True  # measure を読み込むときに、skill の中へ __pycache__ を作らない
sys.path.insert(0, str(Path(__file__).resolve().parent))
import measure  # noqa: E402

UNMATCHED_THRESHOLD = 0.5  # 対応先との重なりがこれ未満なら、対応する文がないとみなす
MAX_WINDOW = 2  # 分割・統合として、連続する何文までを1つの対応先とみなすか
SEED_UNITS = 3  # best_match が、最初に窓を調べるときに使う、出る文が最も少ない単位の数
DEFAULT_MAX_SHOWN = 20

# --- 抜き出す語 -------------------------------------------------------------

# 数値に続ける単位。カタカナの単位は、ミリオン・テラス・メガネのような別の語を取り違えないよう、
# 列挙した接頭辞と単位だけを認め、後ろにカタカナが続くものは除く。「時間」は「時」(時刻)と区別する。
# 「30秒間」「5分間」の「間」は単位に含めない(「30秒」と書き換えても同じ量なので)。
# 「3ヶ所」「3カ月」「3箇所」は、「か」を含む形にそろえて比べる(number_key)。skill が勧める「3か所」への書き換えを、数値の差にしないため。
_SI_PREFIX = "ナノ|マイクロ|ミリ|センチ|キロ|メガ|ギガ|テラ"
_KATAKANA_UNIT = "メートル|グラム|リットル|バイト|ビット|ヘルツ"
_CURRENCY_UNIT = "ドル|ユーロ"
_COUNTER_VARIANT = "ヶヵケカか箇"  # 「○か所」「○か月」の「か」の書き方
# shortcut: 隣接する▲/△は負号とする。箇条書きとの区別が必要になったら文脈を解析する。
NUMBER_RE = re.compile(
    r"(?:[▲△]|(?<![\dA-Za-z.,*●○〇×・°)）」』】一-龥ァ-ヴー])[-−]|(?:午前|午後)(?=(?:0?\d|1[0-2])時(?!間)))?"
    r"\d+(?:[.,]\d+)*[万億兆]?"  # 3万円、1億2000万円(「1億」と「2000万円」に分かれる)の万・億・兆
    r"(?:\s?(?:%|[A-Za-z]+"
    r"|(?:ナノ|マイクロ|ミリ)秒"  # 「ミリ」だけで切れないよう、秒を伴う形を先に試す
    rf"|(?:(?:{_SI_PREFIX})(?:{_KATAKANA_UNIT})?|{_KATAKANA_UNIT}|{_CURRENCY_UNIT}|パーセント)(?![ァ-ヴー])"
    rf"|[{_COUNTER_VARIANT}][所月]"
    r"|時間|年度|[秒分時日週月年件回倍個字行円人台本度点枚つ割歳]))?"
)
COUNTER_VARIANT_RE = re.compile(rf"[{_COUNTER_VARIANT}]([所月])$")
ASCII_TERM_RE = re.compile(r"[A-Za-z][A-Za-z0-9_.+#/-]*[A-Za-z0-9+#]|[A-Za-z]{2,}")
KATAKANA_TERM_RE = re.compile(r"[ァ-ヴ][ァ-ヴー]{2,}")
# 担当・役割の語。固有の役職名や部署名は拾わない小さな一覧で、同義語は見逃す。長い語を先に書く。
ROLE_RE = re.compile(r"システム管理者|管理者|担当者|責任者|運用者|運営者|事務局|部署|チーム")
HEADING_MARK_RE = re.compile(r"^\s{0,3}#{1,6}\s+")
# 数値の直後の漢字・カタカナ。出現回数を数えるときに、「10名」と「10名義」を別の値にする。
NUMBER_TAIL_RE = re.compile(r"\s*([一-龥々ァ-ヴー]*)")
BARE_NUMBER_RE = re.compile(r"-?\d+(?:[.,]\d+)*[万億兆]?")  # 単位のない数値のキー

# 数値の境界の語。「からなる・から成る」(構成)と、「超過」「超小型」の「超」は境界でない。
BOUND_WORDS = "まで|迄|から(?!な(?:る(?!べ)|り)|成(?:る|り(?!行)))|以上|超(?!過|[小大高低短長](?![下減縮騰引])[一-龥ァ-ヴ])|以下|未満|以内|以降|以前"
EMPHASIS_RE = re.compile(r"[*_]+|~~")  # 単位と境界の語を見るときに取り除く記号
MULTIPLY_RE = re.compile(r"(?<=\d)\*(?=\d)")  # 数字にはさまれた「*」は乗算なので残す
# 数値と語の間に、(曜日)と、漢字・カタカナ・英字5字までを許す(「31日(火)まで」「3営業日以内」)。
BOUND_RE = re.compile(
    r"\s*(?:\([月火水木金土日](?:曜日?)?(?:[・,]?祝)?\))?[一-龥ァ-ヴーA-Za-z]{0,5}?\s*(" + BOUND_WORDS + ")")

# --- 表現の種類 -------------------------------------------------------------
# 否定は、解析器ごとに数える(RegexAnalyzer、SudachiAnalyzer)。ほかの表現は正規表現で数える。
# 正規表現の否定は、「少ない」「危ない」「まず」「必ず」のように、否定ではない語を除く。
# 「1ないし3」の「ないし」(接続詞)は除き、「せざるを得ない」の「ざる」は数える。SudachiPy の数え方にそろえる。
# 「承認なしで」のような「なし」は、SudachiAnalyzer でも使う。SudachiPy の core と small の辞書は、これを否定に
# 数えない。数える辞書でも二重にならないよう、SudachiAnalyzer は、形態素で数えた位置に重なるものを足さない。
NASHI_PATTERN = r"(?:(?<=[一-龥々ァ-ヴーA-Za-z0-9`」』）)])|(?<=こと))\s?(?:な|無)し(?=[でに])"
NASHI_RE = re.compile(NASHI_PATTERN)
NEGATION_RE = re.compile(
    r"(?<![少危切])な(?:い(?!し(?:は|[0-9A-Za-z一-龥ァ-ヴ]))|く|かっ|けれ)|ません"
    # 「ず」は、「に・と・も」か句読点が続く形と、漢字・カタカナ・英数字・開きかっこが続く形(確認せず送信)を数える。
    # 後の形は、直前があ段・い段・え段の仮名か「こ」か漢字のときだけ数える(「ゆず果汁」「くず鉄」を除く)。
    # 「まず」は、動詞の漢字+「ま」のあと(読まず・込まず)だけ数える。「当日まず」は打ち消しではない。
    # 「絶えず・残らず」は、後の形でだけ副詞として除く。前の形は、動詞の打ち消し(途絶えずに、ログが残らず、)でもあるので数える。
    r"|(?:(?<![ま必は先])|(?<=[読込飲含組踏頼望拒挟囲編積包進盗悩休住済挿阻詰絡歩澄沈刻噛潜営臨畳止]ま))ず(?:(?=[にとも、。])|(?<=[あかがさざただなはばぱまやらわいきぎしじちぢにひびぴみりえけげせぜてでねへべぺめれこ一-龥々]ず)(?<![絶た]えず)(?<!残らず)(?<!のこらず)(?=\s?[一-龥ァ-ヴA-Za-z0-9「『（(]))"
    r"|" + NASHI_PATTERN
    + r"|(?<=[ぁ-ゖ])(?<![まご])ざる"
)
# 打ち消しではない「ず」の語。表記の違いも並べる(表記をそろえる書き換えで数が変わらないように)。
# 逆接の「にもかかわらず」は「にも」から書く。「誰とも関わらず」は打ち消しなので、除かない。
NOT_NEGATION_ZU = ("思わず", "おもわず", "相変わらず", "相変らず", "あいかわらず", "少なからず", "すくなからず",
                   "かならず", "とりあえず", "取りあえず", "取り敢えず", "にもかかわらず", "にも関わらず", "にも拘らず", "ときわず")
# 問いの形の依頼(送っていただけますか)と、条件の形の依頼(いただければ幸いです)。
# 条件の形は、近くに「幸い」「助かる」などがあるときだけ数える(「素材をいただければ反映します」は依頼でない)。
QUESTION_REQUEST = (r"(?:いただけ|頂け|お願いでき|(?:[てで]|を)(?:もらえ|くれ))"
                    r"(?:(?:ます|ません)(?:か|でしょうか)|ないでしょうか|るでしょうか)")
CONDITIONAL_REQUEST = (r"(?:いただけ|頂け)(?:ますと|ましたら|れば|ると|たら)"
                       r"(?=[^。!?！？\n]{0,6}?(?:幸い|幸甚|助か|ありがた|有り難|うれし|嬉し|存じ|と思))")
# 努力の程度の「できるだけ・できる限り・可能な限り」。限定(limit)と能力(ability)には数えず、effort に数える。
# 「閲覧できるだけで」「作業ができるだけの時間」「閲覧できるだけ、」「閲覧できるだけ(編集は管理者)」のように、
# 続く語や前の語から限定と読める形は含めない。
_POTENTIAL = r"(?:(?:でき|出来)る(?:だけ|限り|かぎり)|可能な(?:限り|かぎり))"
EFFORT_PATTERN = (
    rf"{_POTENTIAL}(?!で|だ|なの|なら|じゃ|に|しか|の|と(?:い[うっ]|さ(?=[れせ])|な(?:る|っ|ら|れ|ろ|り(?=ます|まし|ませ|、|。))|す(?:る|れ)|し(?=ます|まし|ませ|て|た|な|よう))|[、。！？!?」』）)（(]|$)"
    rf"|(?<![一-龥々ァ-ヴーA-Za-z0-9がを]){_POTENTIAL}(?=の)"
    rf"|(?<![一-龥々ァ-ヴーA-Za-z0-9が]){_POTENTIAL}(?=、)"
)
REGEX_MARKERS: Dict[str, re.Pattern] = {
    # 「らしい」は、「素晴らしい」「めずらしい」のような形容詞を除く。「予測可能性」のような複合語も除く。
    "conjecture": re.compile(
        r"でしょう|だろう|かもしれ|と思(?:う|われ|います)|と(?:考え|見)られ|と(?:推測|推定|予想|予測)され|"
        r"よう(?:だ|です|である|でした)|(?<![晴愛ずば])らしい|(?<![一-龥])可能性|はず(?:だ|で|の|が)|おそれ|恐れ(?:が|も|は)|"
        r"おそらく|恐らく|たぶん"
    ),
    "ability": re.compile(r"でき(?:る|ます|ない|ません|た|て|れ|ず)|可能(?:だ|で|な|に|(?=[。、!?！？]))"),
    # 文末の「こと。」は指示として数える。「ということ。」「とのこと。」は除く。「必要に応じて」も数えない。
    "obligation": re.compile(
        r"(?:なければ|なくては)(?:なら|なり|いけ)|ないと(?:いけ|なら)|ねばなら|べき|必須|"
        r"必要(?:が|は|だ|で(?:す|ある|あり)|とな|とさ|にな)|(?<!という)(?<!との)こと(?=[。!])"
    ),
    "request": re.compile(r"ください|下さい|[てで](?:ほしい|欲しい)|願い(?:ます|し)|" + QUESTION_REQUEST + "|" + CONDITIONAL_REQUEST),
    "invitation": re.compile(r"ましょう|しよう(?=[。！!])"),
    "emphasis": re.compile(r"必ず|かならず|絶対|確実に|常に|決して|まったく|全く|一切"),
    # 「しか」は、「しかし」「しかも」「たしか」「難しかった」「しかた」を除く。「だけど」も除く。
    "limit": re.compile(r"のみ|だけ(?!ど|れど)|(?<!た)しか(?![しもるけった])|に限(?:り|って|る|ら|定)"),
    # 努力の程度(できるだけ・なるべく・極力)。落とすと、努力目標が確約に変わる。
    # 「責任者となるべく(なるために)」「異なるべく」「なるべくしてなった」の「なるべく」は、努力の程度でないので除く。
    # 「に」に続く形は、読点が続くとき(「リーダーになるべく、」)だけ除く。「今週中になるべく対応する」を数えるためである。
    "effort": re.compile(
        EFFORT_PATTERN + r"|(?:(?<![とに異])|(?<=に)(?!なるべく、))なるべく(?!して(?:な|成)[っるり])|極力"
    ),
    # 許可(してよい)。能力(ability)とは別に数える。「これでよい」のような判断の「でよい」も数える。
    "permission": re.compile(r"[てで](?:も)?よ[いく]|[てで](?:も)?(?:構|かま)わ|許可(?:さ?れ|す|し)|認められ"),
    # まだ決まっていない・分かっていない状態の語。書き換えで確定した書き方に変わった文を拾う。
    "status": re.compile(
        r"未定|未確認|未確定|未決定|調査中|検討中|確認中|保留|未対応|未実施|"
        r"(?:まだ|いまだ)[^。]{0,12}(?:ない|いません|ていない)|予定はない"
    ),
    # 因果の接続。「こと」に続く「で」「により」「から」のあとが、あ・は・も・す・な(ことである、ことでは、ことでも、
    # ことです)のときは、手段・原因ではないので除く。「ため」は目的の意味でも数える。
    "causal": re.compile(
        r"[たの]結果[、,]|結果として|こと(?:で|により|から)(?![あはもすな])|につなが[りるっ]|"
        r"ため[、,]|ので[、,]|により[、,]|によって[、,]"
    ),
    "residual": re.compile(r"(?:それ|上記|前記)以外|以外(?:の(?:場合|とき)|は)|その他の場合|そうでない場合"),
}
# 限定(limit)と能力(ability)を数える前に、空白に置き換える語。「いただけます」の「だけ」と、努力の程度の語は、
# 限定でも能力でもない。
NOT_MARKER_RE = re.compile(r"いただけ(?=ます|まし|ませ|る|な[いかけく]|れば|ず|た|て|そう)|" + EFFORT_PATTERN)
MARKER_KINDS = ("negation",) + tuple(REGEX_MARKERS)
POLITE_END_RE = re.compile(r"(?:です|ます|ません|でした|ました|でしょう|ください|ましょう)[。！？!?」』）)]*$")
PLAIN_END_RE = re.compile(r"[。！？!?]$")


def normalize(text: str) -> str:
    return unicodedata.normalize("NFKC", text)


def is_assignment_particle(text: str, position: int, code_spans=()) -> bool:
    """「または」「がら」やコード内を除いて、助詞候補かを判定する。"""
    if position <= 0 or text[position:position + 1] not in ("は", "が"):
        return False
    if any(start <= position < end for start, end in code_spans):
        return False
    if text[max(0, position - 2):position + 1] == "または":
        return False
    return not (text[position:position + 1] == "が" and text[position + 1:position + 2] == "ら")


def number_key(text: str) -> str:
    """同じ量の符号・時刻・単位表記をそろえる。表示する原文は変えない。"""
    if text.startswith(("▲", "△", "−")):
        text = "-" + text[1:]
    clock = re.fullmatch(r"(午前|午後)?(0?\d|1\d|2[0-3])時", text)
    if clock:
        period, hour = clock.groups()
        hour = int(hour)
        if period:
            hour = hour % 12 + (12 if period == "午後" else 0)
        return f"{hour}時"
    if text.endswith("パーセント"):
        return text[:-len("パーセント")] + "%"
    return COUNTER_VARIANT_RE.sub(r"か\1", text)


def is_content_char(ch: str) -> bool:
    return ch.isalnum() and not ("ぁ" <= ch <= "ゟ")  # ひらがな以外の文字・数字


# --- 解析器 -----------------------------------------------------------------


class RegexAnalyzer:
    """標準ライブラリだけで動く解析器。"""

    name = "regex"
    min_units = 4  # 2文字の組がこれより少ない文は、対応の有無を判断しない

    def units(self, text: str) -> FrozenSet[str]:
        """文の対応を推定するための単位。漢字・カタカナ・英数字を含む2文字の組。"""
        chars = [ch for ch in normalize(text) if not ch.isspace()]
        return frozenset(a + b for a, b in zip(chars, chars[1:]) if is_content_char(a) or is_content_char(b))

    def negations(self, text: str) -> int:
        return sum(not text.endswith(NOT_NEGATION_ZU, 0, m.end()) for m in NEGATION_RE.finditer(text))

    def term_key(self, term: str) -> str:
        return term


class SudachiAnalyzer:
    """SudachiPy による解析器。辞書は core、full、small の順に探す。"""

    min_units = 2  # 内容語がこれより少ない文は、対応の有無を判断しない
    CONTENT_POS = {"名詞", "動詞", "形容詞", "副詞", "形状詞"}
    LIGHT_WORDS = {"する", "ある", "いる", "なる", "こと", "もの"}
    NEGATIVE_AUXILIARIES = {"ない", "ぬ", "ず", "ん"}

    def __init__(self) -> None:
        from sudachipy import Dictionary, SplitMode  # 入っていなければ ImportError

        dictionary = None
        for dict_name in ("core", "full", "small"):
            try:
                dictionary = Dictionary(dict=dict_name)
                break
            except ImportError:  # その辞書のパッケージ(sudachidict_*)が入っていない
                continue
        if dictionary is None:
            raise ImportError("no Sudachi dictionary package (sudachidict_core, _full or _small) is installed")
        create = getattr(dictionary, "tokenizer", None) or dictionary.create  # 0.6 系は create だけ
        self._tokenizer = create()
        self._mode = SplitMode.C
        self.name = f"sudachi (sudachidict_{dict_name})"

    def _morphemes(self, text: str):
        return self._tokenizer.tokenize(normalize(text), self._mode)

    def units(self, text: str) -> FrozenSet[str]:
        """文の対応を推定するための単位。内容語の正規化形。"""
        words = set()
        for morpheme in self._morphemes(text):
            pos = morpheme.part_of_speech()
            form = morpheme.normalized_form()
            if pos[0] in self.CONTENT_POS and pos[1] not in ("非自立可能", "数詞") and form not in self.LIGHT_WORDS:
                words.add(form)
        return frozenset(words)

    def negations(self, text: str) -> int:
        spans = []
        for morpheme in self._morphemes(text):
            pos = morpheme.part_of_speech()
            form = morpheme.normalized_form()
            if (pos[0] == "助動詞" and form in self.NEGATIVE_AUXILIARIES) or (pos[0] == "形容詞" and form == "無い"):
                spans.append((morpheme.begin(), morpheme.end()))
        # 「承認なしで」の「なし」を足す。形態素で数えた位置に重なるものは、二重になるので足さない。
        nashi = sum(not any(b < m.end() and m.start() < e for b, e in spans) for m in NASHI_RE.finditer(normalize(text)))
        return len(spans) + nashi

    def term_key(self, term: str) -> str:
        """カタカナ語は表記ゆれをそろえる。英数字の語は、カタカナに読み替えずにそのまま比べる。"""
        if not KATAKANA_TERM_RE.fullmatch(term):
            return term
        return "".join(m.normalized_form() for m in self._morphemes(term))


def load_analyzer(choice: str):
    """--tokenizer の指定に合う解析器を返す。sudachi を指定して使えないときは ImportError。"""
    if choice == "regex":
        return RegexAnalyzer()
    try:
        return SudachiAnalyzer()
    except ImportError:
        if choice == "sudachi":
            raise
        return RegexAnalyzer()


# --- 文書の解析 -------------------------------------------------------------


@dataclass
class Item:
    line: int
    text: str
    key: Union[str, Tuple[str, str]] = ""  # 比べるときの値。空なら text で比べる
    tail: str = ""  # 数値の直後の漢字・カタカナ(回数の単位の確認用)
    counts: Optional[Tuple[int, int]] = None

    def __post_init__(self) -> None:
        self.key = self.key or self.text

    def to_dict(self) -> dict:
        data = {"line": self.line, "text": self.text}
        if self.counts:
            data["counts"] = {"before": self.counts[0], "after": self.counts[1]}
        return data


@dataclass
class Sentence:
    line: int
    text: str
    units: FrozenSet[str]
    markers: Counter
    judgeable: bool  # 対応の有無を判断できる長さか


@dataclass
class Document:
    path: str
    numbers: List[Item] = field(default_factory=list)
    urls: List[Item] = field(default_factory=list)
    code: List[Item] = field(default_factory=list)
    terms: List[Item] = field(default_factory=list)
    roles: List[Item] = field(default_factory=list)
    sentences: List[Sentence] = field(default_factory=list)
    assignments: List[Tuple[str, Optional[Item]]] = field(default_factory=list)
    bounds: List[Item] = field(default_factory=list)


def count_markers(text: str, analyzer) -> Counter:
    cleaned = NOT_MARKER_RE.sub(" ", text)
    counts = Counter({kind: len(pattern.findall(cleaned if kind in ("limit", "ability") else text))
                      for kind, pattern in REGEX_MARKERS.items()})
    counts["negation"] = analyzer.negations(text)
    return counts


def collect_code_blocks(fences: Sequence[measure.FencedBlock], doc: Document) -> None:
    """共有Markdown走査が返した囲みを、本文抽出と同じ境界で比較する。"""
    # 字下げコードは、中身が同じでもフェンスやインラインコードと別のものとして比べる(入れ替えを見逃さない)。
    doc.code.extend(Item(f.start_line, f.text, ("indented", f.text) if f.indented else "") for f in fences)


def unwrap_assignment_subject(subject: str, markdown: bool) -> str:
    subject = subject.strip()
    if markdown:
        wrappers = ("***", "___", "**", "__", "~~", "*", "_", chr(96))
        changed = True
        while changed:
            changed = False
            for wrapper in wrappers:
                if (len(subject) > 2 * len(wrapper) and subject.startswith(wrapper) and subject.endswith(wrapper)
                        and subject.count(wrapper) == 2):
                    subject = subject[len(wrapper):-len(wrapper)].strip()
                    changed = True
                    break
    return normalize(subject)


def unwrap_assignment_clause_emphasis(clause: str, markdown: bool) -> str:
    """節の両端が同じ強調記号で囲まれる場合だけ、外側を剥がす。"""
    clause = clause.strip()
    if not markdown:
        return clause
    wrappers = ("***", "___", "**", "__", "~~", "*", "_")
    changed = True
    while changed:
        changed = False
        for wrapper in wrappers:
            if (len(clause) > 2 * len(wrapper) and clause.startswith(wrapper) and clause.endswith(wrapper)
                    and clause.count(wrapper) == 2):
                clause = clause[len(wrapper):-len(wrapper)].strip()
                changed = True
                break
    return clause


def replace_outside_code_spans(line: str, pattern: re.Pattern, replacement) -> str:
    """Inline code 内を残し、外側だけを正規表現で置き換える。"""
    spans = [match.span() for match in measure.CODE_SPAN_RE.finditer(line)]
    output: List[str] = []
    cursor = 0
    for match in pattern.finditer(line):
        if any(start < match.end() and match.start() < end for start, end in spans):
            continue
        output.append(line[cursor:match.start()])
        output.append(replacement(match) if callable(replacement) else replacement)
        cursor = match.end()
    output.append(line[cursor:])
    return "".join(output)


def build_url_patterns() -> Tuple[str, re.Pattern]:
    """数値抽出と assignments で共有する URL 本体・日本語パスの認識。"""
    url_delimiters = r"\s<>`\"「」『』()\[\]{}。、，．！？：；（）［］｛｝〈〉《》【】〔〕…‥“”‘’|"
    url_tail = "[^" + url_delimiters + "]"
    url_pattern = "(?:" + measure.URL_RE.pattern + r")(?<=/)(?=[^\x00-\x7F])(?=" + url_tail + "*/)" + url_tail + "*"
    return url_pattern, re.compile(url_pattern + "|(?:" + measure.URL_RE.pattern + ")", measure.URL_RE.flags)


def prepare_assignment_line(raw_line: str, markdown: bool) -> str:
    """主題と値を探す前に、通常の数値比較と同じURL・Markdown外装を除く。"""
    line = raw_line
    if markdown:
        line = replace_outside_code_spans(line, measure.IMAGE_RE, " ")
        line = replace_outside_code_spans(line, measure.LINK_RE, lambda match: match.group(1))
        line = replace_outside_code_spans(line, measure.HTML_TAG_RE, " ")
    _, url_re = build_url_patterns()
    if markdown:
        line = replace_outside_code_spans(line, url_re, " ")
    else:
        line = url_re.sub(" ", line)
    return line


def unwrap_number_emphasis(number_line: str, url_re: re.Pattern, url_pattern: str,
                           markdown: bool) -> str:
    """数値比較と assignments で共有する、数値文脈のMarkdown強調解除。"""
    if not markdown or sum(number_line.count(char) for char in "*_~\\") > 256:
        return number_line
    emphasis = (r"(?<![\\*])(?P<escapes>(?:\\\\)*)(?P<marker>(?P<star>(?P<nested>\*{3})|\*+)|(?P<underscore>(?<!\w)_{1,3})|~~)"
                r"(?(star)(?!\*))(?(underscore)(?!_))(?=\S)(?P<body>(?:\\.|(?!(?(underscore)(?<!\w))(?P=marker))[^\\])*?)(?<!\\)(?P<end_escapes>(?:\\\\)*)(?<!\s)"
                r"(?(star)(?<!\*))(?(nested)\*{1,3}|(?P=marker))(?(underscore)(?![^\W_]))")

    def unwrap(match):
        if any(start <= match.start() < end for start, end in url_spans):
            return match.group(0)
        body = match.group("body")
        normalized_body = normalize(re.sub(r"\\([\\-])", r"\1", body))
        preceding = normalize(re.sub(r"\\([\\-])", r"\1", number_line[max(0, match.start() - 260):match.start()]))
        following = normalize(re.sub(r"\\([\\-])", r"\1", number_line[match.end():match.end() + 260]))
        clock_context = (re.sub(r"[*_~]", "", preceding)[-4:] +
                         re.sub(r"[*_~]", "", normalized_body) +
                         re.sub(r"[*_~]", "", following)[:4])
        has_url = re.search(url_pattern, body, measure.URL_RE.flags)
        # shortcut: 単一の * は残す。年度の途中の斜体を扱うときは乗算と区別する。
        fiscal_year_split = match.group("marker") != "*" and (
            (re.search(r"\d\s?年$", normalized_body) and following.startswith("度")) or
            (re.search(r"\d\s?年$", preceding) and normalized_body.startswith("度"))
        )
        if not (has_url or fiscal_year_split or re.search(r"(?:午前|午後)\d+時(?!間)|\d+時間", clock_context) or (
            preceding.endswith(("-", "−", "▲", "△")) and
            NUMBER_RE.match(preceding + re.sub(r"[*_~]", "", normalized_body), len(preceding) - 1)
        ) or (
            number_line[max(0, match.start() - 1):match.start()] not in ("-", "−") and
            (following.startswith(("-", "−")) or
             re.search(r"(?:^|\*{1,3})[-−▲△]\d", normalized_body))
        )):
            return match.group(0)
        gap = " " if has_url and number_line[match.end():match.end() + 1] not in ("*", "_", "~") else ""
        return match.group("escapes") + body + match.group("end_escapes") + gap

    while True:
        url_spans = [(match.start(), match.end()) for match in url_re.finditer(number_line)]
        unwrapped = re.sub(emphasis, unwrap, number_line)
        if unwrapped == number_line:
            return number_line
        number_line = unwrapped


def collect_assignment_mentions(source_lines: Sequence[Tuple[int, str]], markdown: bool) -> List[Tuple[str, Optional[Item]]]:
    """一節に主題と値が一意にある場合だけ、比較用の主題・値を抜き出す。"""
    mentions: List[Tuple[str, Optional[Item]]] = []
    eligible_subjects = set()
    ambiguous_clauses: List[str] = []
    boundaries = re.compile(r"[。！？、，；;]")
    for line_number, raw_line in source_lines:
        line = prepare_assignment_line(raw_line, markdown)
        if markdown:
            for pattern in (measure.QUOTE_RE, HEADING_MARK_RE, measure.LIST_ITEM_RE):
                line = pattern.sub("", line)
        code_spans = [match.span() for match in measure.CODE_SPAN_RE.finditer(line)] if markdown else []
        delimiters = [match for match in boundaries.finditer(line)
                      if not any(start <= match.start() < end for start, end in code_spans)]
        start = 0
        for delimiter in (*delimiters, None):
            end = delimiter.start() if delimiter else len(line)
            clause = line[start:end].strip()
            start = delimiter.end() if delimiter else len(line)
            if not clause:
                continue
            normalized = normalize(unwrap_assignment_clause_emphasis(clause, markdown))
            normalized_code_spans = [match.span() for match in measure.CODE_SPAN_RE.finditer(normalized)] if markdown else []
            particles = []
            for match in re.finditer(r"[はが]", normalized):
                position = match.start()
                if is_assignment_particle(normalized, position, normalized_code_spans):
                    particles.append(position)
            if len(particles) > 1:
                ambiguous_clauses.append(normalized)
                continue
            if not particles:
                continue
            particle = particles[0]
            # Slice the normalized clause with the normalized particle offset.
            subject = unwrap_assignment_subject(normalized[:particle], markdown)
            if not subject:
                continue
            eligible_subjects.add(subject)

            value_start = particle + 1
            value_text = normalized[value_start:]
            if markdown:
                value_text = measure.CODE_SPAN_RE.sub(lambda match: " " * len(match.group(0)), value_text)
            url_pattern, url_re = build_url_patterns()
            value_text = unwrap_number_emphasis(value_text, url_re, url_pattern, markdown)
            if markdown:
                value_text = re.sub(r"\\([\\-])", r"\1", value_text)
            value_code_spans = ([match.span() for match in measure.CODE_SPAN_RE.finditer(value_text)]
                                if markdown else [])
            values = []
            for number in NUMBER_RE.finditer(value_text):
                if any(left < number.end() and number.start() < right for left, right in value_code_spans):
                    continue
                value = number.group(0).replace(" ", "")
                key = number_key(value)
                if value.endswith("時") and value_text[max(0, number.start() - 2):number.start()] in ("午前", "午後"):
                    key = "invalid-clock:" + key
                values.append((value, key))
            if len(values) == 1:
                value, key = values[0]
                item = Item(line_number, f"{subject}: {value}", key)
            else:
                item = None
            # Retain ambiguous-value mentions so repeated subjects remain excluded.
            mentions.append((subject, item))
    # An ambiguous clause can suppress only subjects already found in a clear
    # clause. Search their exact spelling followed by a particle, without parsing
    # the surrounding Japanese phrase or creating another assignment.
    wrappers = ("***", "___", "**", "__", "~~", "*", "_", chr(96)) if markdown else ()
    for clause in ambiguous_clauses:
        code_spans = [match.span() for match in measure.CODE_SPAN_RE.finditer(clause)] if markdown else []
        for subject in eligible_subjects:
            for match in re.finditer(re.escape(subject), clause):
                # Peel only wrappers found on both sides of this subject.
                # Unmatched closing markup (for example, a bold word before
                # a bare subject) must not be skipped as if it wrapped it.
                left = match.start()
                right = match.end()
                while True:
                    while left and clause[left - 1].isspace():
                        left -= 1
                    while right < len(clause) and clause[right].isspace():
                        right += 1
                    wrapper = next((candidate for candidate in wrappers
                                    if left >= len(candidate)
                                    and clause[left - len(candidate):left] == candidate
                                    and clause.startswith(candidate, right)), None)
                    if wrapper is None:
                        break
                    left -= len(wrapper)
                    right += len(wrapper)
                particle_position = right
                while particle_position < len(clause) and clause[particle_position].isspace():
                    particle_position += 1
                if is_assignment_particle(clause, particle_position, code_spans):
                    mentions.append((subject, None))
    return mentions


def split_link(match: re.Match) -> str:
    """Markdown のリンクを、表示テキストとリンク先に分ける。リンク先の URL も比べるため。"""
    text = match.group(1)
    target = match.group(0)[len(text) + 3:-1]  # "[" + text + "](" の後ろから ")" の手前まで
    return f"{text} {target} "


def number_matches(line: str):
    """行の数値を (一致, 原文, 比較キー) で返す。numbers と bounds で切り方をそろえる。"""
    previous_end = -1
    for m in NUMBER_RE.finditer(line):
        text = m.group(0).replace(" ", "")
        # 単位付きや空白を挟む「9時 -17時」も、従来どおり範囲として扱う。
        if text.startswith(("-", "−")) and previous_end >= 0 and (
            m.start() == previous_end or line[previous_end:m.start()].isspace()
        ):
            text = text[1:]
        previous_end = m.end()
        key = number_key(text)
        # 抽出されなかった無効な午前・午後を、有効な24時制と同値にしない。
        if text.endswith("時") and line[max(0, m.start() - 2):m.start()] in ("午前", "午後"):
            key = "invalid-clock:" + key
        yield m, text, key


def collect_line_items(number: int, line: str, doc: Document, markdown: bool, analyzer) -> None:
    """1行から、インラインコード、URL、数値、語を抜き出す。"""
    if markdown:
        for match in measure.CODE_SPAN_RE.finditer(line):
            doc.code.append(Item(number, match.group(0)))
        line = measure.CODE_SPAN_RE.sub(" ", line)
        line = measure.IMAGE_RE.sub(" ", line)
        line = measure.LINK_RE.sub(split_link, line)
        line = measure.HTML_TAG_RE.sub(" ", line)
    # 非ASCIIパスの差はURLとして報告し、数値として重複検出しない。
    # shortcut: 区切りのない後続文もURLパスとする。区別が必要ならURL構文を明示させる。
    url_pattern, url_re = build_url_patterns()
    # 境界の語用の行。乗算の「*」を、本文に出ない「\0」に退避してから numbers と同じ処理をし、残った強調の記号を取り除く。
    url_spans = [m.span() for m in url_re.finditer(line)]  # URL の中の「*」は退避しない(URL ごと除くため)
    protected = MULTIPLY_RE.sub(lambda m: m[0] if any(a <= m.start() < b for a, b in url_spans) else "\0", line)
    bound_line = url_re.sub(" ", unwrap_number_emphasis(protected, url_re, url_pattern, markdown))
    number_line = unwrap_number_emphasis(line, url_re, url_pattern, markdown)
    for match in url_re.finditer(number_line):
        doc.urls.append(Item(number, match.group(0).rstrip(".,)")))
    number_line = url_re.sub(" ", number_line)
    line = measure.URL_RE.sub(" ", line)
    if markdown:
        for pattern in (measure.QUOTE_RE, HEADING_MARK_RE, measure.LIST_ITEM_RE):
            line = pattern.sub("", line)
            number_line = pattern.sub("", number_line)
            bound_line = pattern.sub("", bound_line)
        number_line = re.sub(r"\\([\\-])", r"\1", number_line)
        bound_line = re.sub(r"\\([\\-])", r"\1", bound_line)
    # 正規化の前に取り除く。全角の「＊」は強調記号でない。
    plain = normalize((EMPHASIS_RE.sub("", bound_line) if markdown else bound_line).replace("\0", "*"))
    line = normalize(line)
    number_line = normalize(number_line)
    for m, text, key in number_matches(number_line):
        # 直後の80字だけを見る(数値の多い長い行で遅くしない)
        tail = NUMBER_TAIL_RE.match(EMPHASIS_RE.sub("", number_line[m.end():m.end() + 80])).group(1)
        doc.numbers.append(Item(number, text, key, tail))
    # 境界の語は、強調を外した行で拾う。数値だけの太字(「**3**件まで」)でも同じ値になる。
    for m, text, key in number_matches(plain):
        bound = BOUND_RE.match(plain, m.end())
        # 空白のあとで漢字が続く「超」は、次の語の接頭語とみなす(「5台 超軽量」)
        if bound and not (bound.group(1) == "超" and re.search(r"\s超$", bound.group(0))
                          and re.match(r"[一-龥々]", plain[bound.end():])):
            word = bound.group(1).replace("迄", "まで")  # 表記の違いは同じ語とする
            doc.bounds.append(Item(number, text + re.sub(r"\s", "", bound.group(0)), (key, word)))
    doc.roles += [Item(number, m.group(0)) for m in ROLE_RE.finditer(line)]
    for pattern in (ASCII_TERM_RE, KATAKANA_TERM_RE):
        doc.terms += [Item(number, m.group(0), analyzer.term_key(m.group(0))) for m in pattern.finditer(line)]


def collect_sentences(text: str, doc: Document, markdown: bool, analyzer) -> None:
    for block in measure.extract_blocks(text, markdown=markdown, indented_as_body=True):
        for offset, sentence in measure.split_sentences(block.text):
            units = analyzer.units(sentence)
            doc.sentences.append(Sentence(block.line_at(offset), sentence, units,
                                          count_markers(sentence, analyzer), len(units) >= analyzer.min_units))


def parse_document(text: str, path: str, markdown: bool = True, analyzer=None) -> Document:
    analyzer = analyzer or RegexAnalyzer()
    doc = Document(path)
    lines = measure.split_lines(text)
    if markdown:
        # 字下げコードは code でも比べるが、本文の項目と文は v0.26.0 と同じに集める。片方の入力だけで
        # コードと認識しても、数値の増減が打ち消されないようにする。
        body_rows, fences = measure.scan_markdown(lines, indented_as_body=True)
        collect_code_blocks(fences, doc)
        source_lines = [(number, raw) for number, raw in body_rows if raw is not None]
    else:
        source_lines = list(enumerate(lines, start=1))
    for number, raw in source_lines:
        collect_line_items(number, raw, doc, markdown, analyzer)
    doc.assignments = collect_assignment_mentions(source_lines, markdown)
    doc.code.sort(key=lambda item: item.line)  # fenced code block を先に集めたので、行の順に並べ直す
    collect_sentences(text, doc, markdown, analyzer)
    return doc


# --- 比較 -------------------------------------------------------------------


@dataclass
class Match:
    coverage: float
    start: int  # 対応先の最初の文の位置
    end: int  # 対応先の最後の文の次の位置


def unit_index(sentences: Sequence[Sentence]) -> Dict[str, List[int]]:
    """単位から、その単位を含む文の位置(昇順)を引く索引。best_match の探索範囲を絞るために、相手側ごとに1回だけ作る。"""
    index: Dict[str, List[int]] = {}
    for position, sentence in enumerate(sentences):
        for unit in sentence.units:
            index.setdefault(unit, []).append(position)
    return index


def window_starts(postings: Sequence[Sequence[int]]) -> Iterator[int]:
    """postings(昇順の文の位置の一覧)のどれかの文を含みうる窓の開始位置を、昇順に、重複なく返す。"""
    last = -1
    for spot in heapq.merge(*postings):
        yield from range(max(last + 1, spot - MAX_WINDOW + 1), spot + 1)
        last = max(last, spot)


def best_match(sentence: Sentence, others: Sequence[Sentence],
               index: Optional[Dict[str, List[int]]] = None) -> Optional[Match]:
    """sentence の単位が、others の連続する1〜MAX_WINDOW 文に最も多く含まれる位置を返す。

    被覆率が同じ窓が複数あるときは、開始位置、終了位置の小さいものを選ぶ。すべての窓を順に調べる素朴な実装と同じ答えで、
    素朴な実装は文数の2乗に比例して遅いので、調べる窓を減らす。減らし方は次のとおり。
      1. 相手側に1つも無い単位は、どの窓にも含まれない。被覆率の上限は (相手側にある単位の数) / (単位の数)。
      2. 最も少ない文にしか出ない単位を含む窓を調べ、よい下限を得る(種)。
      3. 下限以上の被覆率の窓は、単位を need 個以上含む。単位の数 - need + 1 個の単位を選べば、その窓は選んだ
         どれかを含む。少ない文にしか出ない単位から選び、それを含む窓だけ調べる。
      4. 上限に達した窓が見つかったら、それ以降は同点にしかならないので、そこで止める。
    """
    if not sentence.units or not others:
        return None
    index = unit_index(others) if index is None else index
    wanted = sentence.units
    ranked = sorted((len(index.get(unit, ())), unit) for unit in wanted)
    present = [unit for count, unit in ranked if count]
    if not present:
        return Match(0.0, 0, 1)  # 重なる窓がない。素朴な実装が最初に選ぶ窓
    ceiling = len(present) / len(wanted)

    def scan(postings: Sequence[Sequence[int]]) -> Match:
        best: Optional[Match] = None
        for start in window_starts(postings):
            window: FrozenSet[str] = frozenset()
            for end in range(start + 1, min(start + MAX_WINDOW, len(others)) + 1):
                window = window | others[end - 1].units
                coverage = len(wanted & window) / len(wanted)
                if best is None or coverage > best.coverage + 1e-9:
                    best = Match(coverage, start, end)
                    if coverage >= ceiling - 1e-9:
                        return best
        return best

    seed = scan([index[unit] for unit in present[:SEED_UNITS]])
    need = math.ceil((seed.coverage - 1e-9) * len(wanted))
    probes = [unit for _, unit in ranked][:len(wanted) - need + 1]
    return scan([index.get(unit, ()) for unit in probes])


def with_counts(missing: List[Item], before: List[Item], after: List[Item]) -> List[Item]:
    """同じ値と単位が書き換え後にも残る欠落に、出現回数を添えて返す。単位が無ければ添えない。"""
    was = Counter((item.key, item.tail) for item in before)
    now = Counter((item.key, item.tail) for item in after)

    def counted(item: Item) -> Item:
        unit = (item.key, item.tail)
        kept = 0 < now[unit] < was[unit] and (item.tail or not BARE_NUMBER_RE.fullmatch(item.key))
        return replace(item, counts=(was[unit], now[unit])) if kept else item

    return [counted(item) for item in missing]


def take_surplus(items: List[Item], surplus: Counter) -> List[Item]:
    """surplus の回数だけ、items を後ろから選ぶ(増えた・消えたのは、後に出たほうとみなす)。"""
    chosen: List[Item] = []
    remaining = Counter(surplus)
    for item in reversed(items):
        if remaining[item.key] > 0:
            remaining[item.key] -= 1
            chosen.append(item)
    return list(reversed(chosen))


def compare_items(before: List[Item], after: List[Item]) -> Dict[str, List[Item]]:
    """出現回数の差で、消えたものと増えたものを返す。"""
    before_counts = Counter(item.key for item in before)
    after_counts = Counter(item.key for item in after)
    return {"missing": take_surplus(before, before_counts - after_counts),
            "added": take_surplus(after, after_counts - before_counts)}


def first_occurrences(items: List[Item], keys: set) -> List[Item]:
    """keys に含まれるものを、それぞれ最初に出た1回だけ選ぶ。"""
    seen: set = set()
    chosen: List[Item] = []
    for item in items:
        if item.key in keys and item.key not in seen:
            seen.add(item.key)
            chosen.append(item)
    return chosen


def compare_presence(before: List[Item], after: List[Item]) -> Dict[str, List[Item]]:
    """文書に一度も出なくなったものと、新しく出たものを返す。出る回数の増減は挙げない。"""
    before_keys = {item.key for item in before}
    after_keys = {item.key for item in after}
    return {"missing": first_occurrences(before, before_keys - after_keys),
            "added": first_occurrences(after, after_keys - before_keys)}


def compare_sentences(before: Document, after: Document) -> Tuple[Dict[str, List[Item]], Dict[str, dict]]:
    unmatched: Dict[str, List[Item]] = {"after": [], "before": []}
    markers = {kind: {"before": sum(s.markers[kind] for s in before.sentences),
                      "after": sum(s.markers[kind] for s in after.sentences),
                      "removed": [], "added": []}
               for kind in MARKER_KINDS}
    for side, own, others in (("after", after.sentences, before.sentences), ("before", before.sentences, after.sentences)):
        direction = "added" if side == "after" else "removed"
        index = unit_index(others)
        for sentence in own:
            match = best_match(sentence, others, index)
            if sentence.judgeable and (match is None or match.coverage < UNMATCHED_THRESHOLD):
                unmatched[side].append(Item(sentence.line, sentence.text))
                continue  # 対応先が分からない文では、表現の増減を比べない
            counterpart: Counter = Counter()
            if match is not None:
                for other in others[match.start:match.end]:
                    counterpart.update(other.markers)
            for kind in MARKER_KINDS:
                if sentence.markers[kind] > counterpart[kind]:
                    markers[kind][direction].append(Item(sentence.line, sentence.text))
    return unmatched, markers


def style_counts(doc: Document) -> Dict[str, int]:
    polite = sum(1 for s in doc.sentences if POLITE_END_RE.search(s.text))
    plain = sum(1 for s in doc.sentences if PLAIN_END_RE.search(s.text) and not POLITE_END_RE.search(s.text))
    return {"polite": polite, "plain": plain}


def majority_style(counts: Dict[str, int]) -> Optional[str]:
    if counts["polite"] + counts["plain"] == 0:
        return None
    return "polite" if counts["polite"] > counts["plain"] else "plain"


def compare_roles(before: List[Item], after: List[Item], allowed: Sequence[str]) -> Dict[str, List[Item]]:
    """書き換え後に新しく出た担当・役割の語だけを返す。原文にある語と、除く指定の語は挙げない。"""
    added = compare_presence(before, after)["added"]
    return {"missing": [], "added": [item for item in added if item.text not in allowed]}


def compare_assignments(before: List[Tuple[str, Optional[Item]]],
                        after: List[Tuple[str, Optional[Item]]],
                        numbers: Dict[str, List[Item]]) -> Dict[str, List[Item]]:
    """同じ主題に結び付く値の変更を返し、単純な数値差との重複だけを抑える。"""
    before_by_subject: Dict[str, List[Optional[Item]]] = {}
    after_by_subject: Dict[str, List[Optional[Item]]] = {}
    for subject, item in before:
        before_by_subject.setdefault(subject, []).append(item)
    for subject, item in after:
        after_by_subject.setdefault(subject, []).append(item)

    changes: List[Tuple[Item, Item]] = []
    for subject, old_items in before_by_subject.items():
        new_items = after_by_subject.get(subject, [])
        if len(old_items) != 1 or len(new_items) != 1:
            continue
        old, new = old_items[0], new_items[0]
        if old is not None and new is not None and old.key != new.key:
            changes.append((old, new))

    if (len(changes) == 1 and len(numbers["missing"]) == 1 and len(numbers["added"]) == 1
            and numbers["missing"][0].key == changes[0][0].key
            and numbers["added"][0].key == changes[0][1].key):
        return {"missing": [], "added": []}
    return {"missing": [old for old, _ in changes],
            "added": [new for _, new in changes]}


def compare_documents(before: Document, after: Document, tokenizer: str = RegexAnalyzer.name,
                      allow_roles: Sequence[str] = ()) -> dict:
    unmatched, markers = compare_sentences(before, after)
    numbers = compare_items(before.numbers, after.numbers)
    numbers["missing"] = with_counts(numbers["missing"], before.numbers, after.numbers)
    style_before, style_after = style_counts(before), style_counts(after)
    majorities = (majority_style(style_before), majority_style(style_after))
    return {
        "tokenizer": tokenizer,
        "numbers": numbers,
        "assignments": compare_assignments(before.assignments, after.assignments, numbers),
        "bounds": compare_items(before.bounds, after.bounds),
        "urls": compare_items(before.urls, after.urls),
        "code": compare_items(before.code, after.code),
        "terms": compare_presence(before.terms, after.terms),
        "roles": compare_roles(before.roles, after.roles, allow_roles),
        "unmatched": unmatched,
        "markers": markers,
        "style": {"before": style_before, "after": style_after,
                  "changed": None not in majorities and majorities[0] != majorities[1]},
    }


# --- 出力 -------------------------------------------------------------------

ITEM_KINDS = ("numbers", "urls", "code", "terms", "roles", "assignments", "bounds")


def format_list(lines: List[str], items: List[Item], path: str, label: str, limit: int) -> None:
    visible = items if limit <= 0 else items[:limit]
    for item in visible:
        note = f"  (count {item.counts[0]} -> {item.counts[1]})" if item.counts else ""
        lines.append(f"  {path}:{item.line}  {label}  {measure.make_preview(item.text)}{note}")
    if len(items) > len(visible):
        lines.append(f"  ... {len(items) - len(visible)} more not shown (use --max 0 for all)")


def format_text(result: dict, before_path: str, after_path: str, limit: int) -> str:
    lines = [f"before: {before_path}", f"after:  {after_path}", f"tokenizer: {result['tokenizer']}",
             "pointers (info only, not verdicts):"]
    for kind in ITEM_KINDS:
        pair = result[kind]
        lines.append(f"{kind}: {len(pair['missing'])} missing, {len(pair['added'])} added")
        format_list(lines, pair["missing"], before_path, "missing", limit)
        format_list(lines, pair["added"], after_path, "added  ", limit)
    unmatched = result["unmatched"]
    lines.append(f"unmatched sentences: {len(unmatched['after'])} in after, {len(unmatched['before'])} in before")
    format_list(lines, unmatched["after"], after_path, "no source ", limit)
    format_list(lines, unmatched["before"], before_path, "no rewrite", limit)
    lines.append("markers (before -> after):")
    for kind, data in result["markers"].items():
        if data["removed"] or data["added"] or data["before"] != data["after"]:
            lines.append(f"  {kind}: {data['before']} -> {data['after']}")
            format_list(lines, data["removed"], before_path, "removed", limit)
            format_list(lines, data["added"], after_path, "added  ", limit)
    style = result["style"]
    lines.append(
        f"style: polite {style['before']['polite']} / plain {style['before']['plain']} -> "
        f"polite {style['after']['polite']} / plain {style['after']['plain']}"
        + ("  (majority changed)" if style["changed"] else "")
    )
    return "\n".join(lines)


def to_json(result: dict, before_path: str, after_path: str) -> dict:
    def items(values: List[Item]) -> List[dict]:
        return [item.to_dict() for item in values]

    payload: dict = {"before": before_path, "after": after_path, "tokenizer": result["tokenizer"]}
    for kind in ITEM_KINDS:
        payload[kind] = {key: items(values) for key, values in result[kind].items()}
    payload["unmatched"] = {key: items(values) for key, values in result["unmatched"].items()}
    payload["markers"] = {
        kind: {"before": data["before"], "after": data["after"],
               "removed": items(data["removed"]), "added": items(data["added"])}
        for kind, data in result["markers"].items()
    }
    payload["style"] = result["style"]
    return payload


# --- CLI --------------------------------------------------------------------


def build_parser() -> argparse.ArgumentParser:
    parser = argparse.ArgumentParser(
        prog="compare_rewrite.py",
        description="書き換えの前後を比べ、意味が変わったかもしれない箇所を挙げる(読み取り専用)。判定ではない。",
    )
    parser.add_argument("before", help="書き換える前のファイル")
    parser.add_argument("after", help="書き換えた後のファイル")
    parser.add_argument("--json", action="store_true", help="JSON で出力する(候補は全件)")
    parser.add_argument("--max", type=int, default=DEFAULT_MAX_SHOWN, metavar="N",
                        help=f"種類ごとに表示する件数の上限。0 で無制限。既定 {DEFAULT_MAX_SHOWN}")
    parser.add_argument("--format", choices=("auto", "markdown", "plain"), default="auto",
                        help="Markdown として解析するか。auto は before の拡張子で判断する。既定 auto")
    parser.add_argument("--allow-role", action="append", default=[], metavar="WORD",
                        help="roles として挙げない語(原文以外の資料にある担当など)。繰り返して指定できる")
    parser.add_argument("--tokenizer", choices=("auto", "sudachi", "regex"), default="auto",
                        help="auto は SudachiPy が入っていれば使い、なければ regex。既定 auto")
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
    try:
        before_text = measure.read_text(args.before)
        after_text = measure.read_text(args.after)
    except (OSError, UnicodeDecodeError) as exc:
        print(f"error: cannot read: {exc}", file=sys.stderr)
        return 2
    try:
        analyzer = load_analyzer(args.tokenizer)
    except ImportError as exc:
        print(f"error: SudachiPy is not available ({exc}). "
              "Install it with: pip install sudachipy sudachidict-core", file=sys.stderr)
        return 2
    markdown = measure.is_markdown_path(args.before, args.format)
    result = compare_documents(parse_document(before_text, args.before, markdown, analyzer),
                               parse_document(after_text, args.after, markdown, analyzer), analyzer.name,
                               allow_roles=args.allow_role)
    if args.json:
        print(json.dumps(to_json(result, args.before, args.after), ensure_ascii=False, indent=2))
    else:
        print(format_text(result, args.before, args.after, args.max))
    return 0


if __name__ == "__main__":
    sys.exit(main())
