# 上流由来の取り込み(2026年12月31日)の作業

現在地: 段階2。テストを書き、Red を確認する。
記録: [作業記録012](../records/012-upstream-intake-20261231.md)、計画: [計画004](../implementation-plan/004-upstream-intake-20261231.md)

## 要点

- `compare_rewrite.py` に5件の取り込みを入れ、0.28.0 として配布する。
- 作業は Task 1〜6 の順に進める。Task 1〜4 は、テストの Red を確認してから実装する。
- 利用者の指示により、この作業の承認は省く。段階ごとに、アドバイザーと外部レビューの合意で次へ進む。

## 目的

意味を変えずに読みやすくする、というスキルの目的に沿って、書き換えの前後の照合で見落としと誤検出を減らす。

## 対象の Issue

| Task | Issue                                                                                                                                                  | 内容                         |
| ---- | ------------------------------------------------------------------------------------------------------------------------------------------------------ | ---------------------------- |
| 1    | [#257](https://github.com/Mr-Kondo/japanese-readability-editor/issues/257)、[#259](https://github.com/Mr-Kondo/japanese-readability-editor/issues/259) | 限定・能力と、依頼の形       |
| 2    | [#260](https://github.com/Mr-Kondo/japanese-readability-editor/issues/260)                                                                             | 打ち消しの形                 |
| 3    | [#255](https://github.com/Mr-Kondo/japanese-readability-editor/issues/255)                                                                             | 数値の境界の語(`bounds`)     |
| 4    | [#256](https://github.com/Mr-Kondo/japanese-readability-editor/issues/256)                                                                             | 値が残る欠落の回数(`counts`) |

[#261](https://github.com/Mr-Kondo/japanese-readability-editor/issues/261)(30日に失敗するテスト)と [#262](https://github.com/Mr-Kondo/japanese-readability-editor/issues/262)(数値の抽出の乗算)は、今回の対象外。

## 変えないこと

- Python の標準ライブラリだけを使う。依存は足さない。
- `numbers` の抽出結果、`missing` の件数と位置、`unwrap_number_emphasis` は現行版と同じにする。
- `make_change_report.py` の出力の形式は変えない。
- `SKILL.md` の行数は増やさない。
- 上流の文章と実装は転載しない。

## Review Focus

テストの少ない入力で、利用者が最も困りそうな形を、次の5つに絞る。それぞれ Task 3 のテストで固定する。

1. 表の中の境界の語は拾い、セルをまたぐ語は拾わない。
2. コードブロックとインラインコードの中の語は、`bounds` に出ない。
3. 全角の数字にそろえる書き換えで、`bounds` に差が出ない。
4. 引用・箇条書き・見出しの行でも、同じ値になる。
5. `--max` で `bounds` の表示も絞られる。

## Task 1: 限定・能力と依頼の形

**ファイル:** `skills/japanese-readability-editor/scripts/compare_rewrite.py`、`tests/test_compare_rewrite.py`

**インターフェース:** `count_markers(text, analyzer)` の形は変えない。`REGEX_MARKERS["request"]` に問いと条件の形を足し、`limit` と `ability` は除く語を空白にしてから数える。

- [ ] テストを書く(`RequestAndLimitTest`)。
  - `test_itadake_and_dekirudake_are_not_limits`: #257 の表の1・2行目。
    - 「いただけない」「いただけましたら」「できる限り」「可能な限り」「出来るだけ」「今後できるだけ」。
  - `test_real_limits_stay`: 表の3・4行目、「予約できるだけで」「作業ができるだけの時間」「閲覧できるだけ、」「となります」「とされ」「とさせて」が続く形。
  - `test_question_and_conditional_requests_are_counted`: 依頼が減る4例と、差がない3例、数えない2例。
- [ ] `python3 -m unittest discover -s tests -p 'test_compare_rewrite.py'` で失敗を確かめる。
- [ ] 実装して、同じコマンドで通ることを確かめる。

## Task 2: 打ち消しの形

**インターフェース:** `RegexAnalyzer.negations(text) -> int`。SudachiPy の経路は「なしで・なしに」を同じ正規表現で数え、重なりは足さない。

- [ ] テストを書く(`NegationFormsTest` と `SudachiTest`)。
  - `test_new_negation_forms_are_counted`: 「確認せず」「承認なしで」「使わずに」「読まずに」「間をおかず」「使わず API」「`sudo` なしで」「VPNなしで」。
  - `test_words_that_only_look_negative_are_not_counted`: 「ゆず果汁」「くず鉄」「当日まず」「必ず」。
  - `test_spelling_changes_do_not_change_the_negation_count`: `かならず→必ず`、`にもかかわらず→のに`、`承認無しで→承認なしで`。
  - `test_nashi_negation_is_counted_once`: 「承認なしで」「承認無しで」「確認することなしに」は1。CI の `core` と `small` で実行する。
- [ ] 失敗を確かめ、実装して通す。

## Task 3: 数値の境界の語

**インターフェース:** `Document.bounds: List[Item]`。`ITEM_KINDS` の末尾に `"bounds"`。`Item.text` は数値と語(空白と強調の記号を除く)、比べるキーは `(数値のキー, 語)`。

- [ ] テストを書く(`BoundsTest`)。
  - `test_swapped_and_dropped_bounds_are_reported`: #255 の表の入れ替えと脱落。
    - レビューで出た見落とし8例、`10%超伸びた`、`10 名超`、`5%超低下`、`3.10 超`。
  - `test_words_that_are_not_bounds`: `超過`、`超小型`、`超軽量`、`からなる`、`から成る`。`からなら` と `から成績` は出る。
  - `test_emphasis_and_multiplication_do_not_change_bounds`: 次の形で差がない。
    - 太字の付け外し(数値だけ、語だけ)と、`2*3万円まで、**税込**`。
    - 全角の `＊`、時刻の単位がある行、URL の中の `*`、`10~17時まで`。
  - `test_rewording_that_keeps_the_bound_is_quiet`: `3件迄`、`午後5時→17時`、分割・結合・語順の変更。
  - Review Focus の5件(表、コード、全角の数字、引用と箇条書きと見出し、`--max`)。
  - `test_cli_shows_bounds_in_text_and_json`: 文字と `--json` の両方。
  - `test_every_item_kind_is_listed`: `compare_documents` の `missing`・`added` の種別と `ITEM_KINDS` が一致する。
  - `tests/test_review_readability.py`: `bounds` の指摘が集計される。
- [ ] 失敗を確かめ、実装して通す。

## Task 4: 値が残る欠落の回数

**インターフェース:** `Item.counts: Optional[Tuple[int, int]]`。文字の出力は `(count 2 -> 1)`、JSON は `counts: {"before": 2, "after": 1}`。

- [ ] テストを書く(`CountsTest`)。
  - `test_kept_values_show_counts`: #256 の表の4例。3例目は午前9時にだけ付く。
  - `test_no_counts_when_the_value_is_gone_or_differs`: 回数が付かない形。
    - `10社`と`10名`(空白ありも)、`10名義`、`10人と10人日`、`10サーバーと10サービス`、`午後9時→9時`。
  - `test_missing_items_are_unchanged`: 件数と位置は現行版と同じ。
- [ ] 失敗を確かめ、実装して通す。

## Task 5: 文書と版

- [ ] 次の文書を直す。行数を増やさない `SKILL.md` を含む。
  - `SKILL.md`、`references/scripts.md`、`references/readability-rules.md`
  - `docs/scripts.md`、`docs/kokugo.md`、`compare_rewrite.py` 冒頭の種別の一覧
- [ ] `VERSION` と `docs/change-report-example.json` を 0.28.0 にし、`docs/release-notes/v0.28.0.md` を書く。
- [ ] `docs/upstream/sources.json` の採否と、設計原則の文書の「参考にしたプロジェクト」を更新する。
- [ ] `python3 tools/check_all.py` が通る。

## Task 6: 検証・配布・後片付け

- [ ] 段階3のレビュー(アドバイザーと外部レビュー)で合意する。
- [ ] 計画004の効果を検証し、結果を作業記録012に残す。中止条件に当たれば直す。
- [ ] 段階4のレビューで合意する。
- [ ] PR を作り、CI を通してマージし、v0.28.0 のリリースを確かめる。
- [ ] この Mac の導入先を更新し、`verify_install.py` で一致を確かめる。
- [ ] 作業ブランチと一時ファイルを片付け、残したものを報告する。

## 担当

- 実装と判断は Claude Code(この作業のセッション)が行う。テストと実装を Haiku に任せない。
- アドバイザーは Opus 5.6・max のサブエージェント。
- 外部レビューは、利用者の指定により Codex(GPT-6.2 Sol・xhigh)。
