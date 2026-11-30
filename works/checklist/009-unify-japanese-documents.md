現在地: 文書の移行と参照更新を完了し、原文との照合と検査を実施済み。
次の項目: mainへのコミットとプッシュを実施する。
未解決: 既存テスト1件と原文由来の校正指摘が残る。理由と検証結果は作業記録を参照。

# 開発文書の日本語への統一計画

## 要点と目的

人間用とAI用のフォルダ分割を廃止し、開発文書を `works/` 直下で共有する。
英訳された15文書は日本語原文に戻し、重複する日本語要約19ファイルを削除する。
読み手別の分割を廃止する依頼と、2026-11-30改定の共通ルールに従う。
文書の分類と一時ファイルの扱いは、以下の2026-11-30の追加依頼を優先する。

## 文書と補助ファイルの配置

方針書、計画書、作業書、チェックリスト、記録はそれぞれ `works/` 直下の専用フォルダに置く。
フォルダ名は次の案とし、要求定義と設計の既存分類も維持する。

| 配置                                     | 内容                                         |
| ---------------------------------------- | -------------------------------------------- |
| `works/policy/`                          | 方針書。目的、原則、判断基準                 |
| `works/implementation-plan/`             | 計画書。実施する内容、順序、依存関係         |
| `works/procedure/`                       | 作業書。実行する手順、前提条件、確認方法     |
| `works/checklist/`                       | チェックリスト。承認条件、実施状況、確認事項 |
| `works/records/`                         | 記録。実施結果、判断の根拠、未解決事項       |
| `works/requirement-definition-document/` | 既存の要求定義                               |
| `works/design-document/`                 | 既存の設計文書とADR                          |
| `works/tmp/`                             | 一時的に作成するファイルやスクリプト         |
| `works/tools/`                           | 都度の判断で再利用を決めたスクリプトなど     |

- 作業書は実行手順、チェックリストは実施状況、記録は結果と根拠を扱い、同じ内容を重複して保存しない。
- 作業記録の本文は `works/records/` に置く。チェックリストには現在地と記録へのリンクを残す。
- この分離では共通ルールの「作業ログをチェックリストの末尾に置く」規定より今回の依頼を優先する。
- `works/tmp/` はGitの追跡対象から除外する。一時物は作業終了時に整理する。
- 一時スクリプトは自動で恒久化しない。再利用を都度判断し、決めたものだけ `works/tools/` に移す。
- 実行結果と検証用ファイルは、既存ルールどおりGit管理対象外の `feedback/` に保存する。
- この追加依頼は今回の作業計画に反映する。グローバルな共通ルールは変更しない。

## 範囲と維持する内容

- `works/for-agent/` の要求定義、計画、設計、チェックリストを `works/` 直下へ移す。
- 15文書の日本語原文はコミット `07b5c6dd68f12b745d3a5a6e5b177c6c28696498` から復元する。
- 復元後もコミット `f148906` による参照リンクの修正と、出典の制約に関する追記を維持する。
- `works/for-human/` の15要約、3索引、READMEを削除する。原文にない追記があれば削除前に確認する。
- チェックリスト001〜008は作業履歴として残す。後から英語で作成された履歴は翻訳や削除の対象に含めない。
- README、索引、AGENTS.md、docs、evalsにある現行文書への参照を更新する。
- 過去コミットを指す固定リンクと、過去の操作を記録した文章は履歴として残す。
- 作業開始前から変更されている `works/README.md` の日本語に統一する方針を引き継ぐ。
- ソースコード、評価ランナー、固定済み評価データ、スキルの版と配布先は変更しない。
- 当初はローカル整理だけを対象にした。追加依頼により、検証と完成差分レビュー後に `main` へコミットして `origin/main` にプッシュする。
- スキルのリリースと配布先の更新は対象外とする。

## 移動と復元の対応

旧パスは `works/for-agent/`、新パスは `works/` を起点とし、以下の相対パスを維持する。
「原文復元」は英訳前コミットから戻す。「索引更新」は移動先と現行の項目を日本語で案内する。

| 相対パス                                                                   | 処理               |
| -------------------------------------------------------------------------- | ------------------ |
| `checklist/001-works-migration.md`                                         | 履歴保持           |
| `checklist/002-agent-documents-translation.md`                             | 履歴保持           |
| `checklist/003-for-human-summaries.md`                                     | 履歴保持           |
| `checklist/004-assignment-swap-evaluation.md`                              | 履歴保持           |
| `checklist/005-signed-clock-number-evaluation.md`                          | 履歴保持           |
| `checklist/006-visible-bom-escape.md`                                      | 履歴保持           |
| `checklist/007-tools-visible-escapes.md`                                   | 履歴保持           |
| `checklist/008-wide-escape-and-wider-scan.md`                              | 履歴保持           |
| `checklist/index.md`                                                       | 索引更新           |
| `design-document/001-knowledge-index/conclude-pilot-adr.md`                | 原文復元           |
| `design-document/001-knowledge-index/pilot-plan-adr.md`                    | 原文復元           |
| `design-document/002-installer/remove-install-py-adr.md`                   | 原文復元           |
| `design-document/003-structure-rules/opq-analysis-adr.md`                  | 原文復元           |
| `design-document/003-structure-rules/opq-reeval-adr.md`                    | 原文復元           |
| `design-document/003-structure-rules/section-single-message-adr.md`        | 原文復元           |
| `design-document/004-human-review-tooling/design-survey-document.md`       | 原文復元と参照修正 |
| `design-document/004-human-review-tooling/integration-document.md`         | 原文復元と参照修正 |
| `design-document/005-readability-principles/design-principles-document.md` | 原文復元           |
| `design-document/006-fiction-mode/design-references-document.md`           | 原文復元           |
| `design-document/index.md`                                                 | 索引更新           |
| `implementation-plan/001-next-improvement-plan.md`                         | 原文復元           |
| `implementation-plan/002-public-document-corpus.md`                        | 原文復元           |
| `implementation-plan/003-concretization-example-plan.md`                   | 原文復元           |
| `implementation-plan/index.md`                                             | 索引更新           |
| `requirement-definition-document/001-evaluation-tool-selection.md`         | 原文復元と参照修正 |
| `requirement-definition-document/002-human-evaluation-methods.md`          | 原文復元           |
| `requirement-definition-document/index.md`                                 | 索引更新           |

## 検証する条件

- 参照修正はMarkdownのリンク先に限定し、本文の判断と数値、引用、過去のコマンドを維持する。
- 復元した15文書と原文との差分は、移動に伴うリンク修正、`f148906` の参照修正、日本語の出典注記、書式に限定する。
- `f148906` が変更した本文は対応表の3文書。英語版の追加・置換リンクを日本語原文へ対応させる。
- 日本語要約は復元原文と現行英語版に照合する。固有の根拠や留保があれば、削除せず記録へ引き継ぐ。
- `evals/` の変更は直下のMarkdownにある参照だけとする。`*-run/` 以下、JSON、Python、入力や採点結果は変更しない。
- 履歴チェックリストは現行ファイルを指すMarkdownリンクだけを修正する。固定コミットへの参照は変更しない。
- Prettier、markdownlint-cli2、textlintの対象は今回復元・作成・更新する日本語Markdownとする。英語の履歴本文は自動整形しない。
- 指定した各フォルダと索引が存在し、索引の相対リンクが存在することを確認する。本文のない分類は索引だけを置く。
- ルートの `.gitignore` に `/works/tmp/` を追加する。完了後も除外設定と空のディレクトリを残す。
- 作業前のREADMEを `feedback/works-unification-20261130/README.before.md` に退避し、元の日本語に統一する方針を維持する。
- 本プロジェクトのREADMEに、今回の分類と記録の分離を共通ルールより優先する旨を明記する。

## 担当とレビュー

- 判断と作業管理: Codex `gpt-6.1-sol`、推論強度 `high`。
- 確定した移動・復元と検証: Codex `gpt-6-luna`。承認後に委任する。
- レビュー: Claude Code Sonnet 5.5 Medium、Antigravity Gemini 4 Hydrogen Medium。
- `works/README.md` の `both` に従い、計画と完成差分を俯瞰・詳細の2モードで確認する。
- 担当の割当は `review_assign.py` で抽選して記録する。利用できない担当は共通ルールに従って扱う。
- 文書整理なのでTDD用テストの作成は省略し、原文との比較、リンク検査、Markdownの検査で確認する。

## 作業チェックリスト

- [x] ユーザーが対象範囲と使用モデルを承認する。2026-11-30「では、実装をすすめてほしい」。
- [x] 計画を俯瞰・詳細の2モードでレビューし、必要な修正を確定する。
- [x] 日本語原文15文書を復元し、後続の参照修正を引き継ぐ。
- [x] チェックリストを含む開発文書を `works/` 直下へ移し、重複要約と旧フォルダを削除する。
- [x] 方針書、計画書、作業書、チェックリスト、記録を専用フォルダに配置し、索引で案内する。
- [x] `works/tmp/` を用意してGitの追跡対象から除外し、再利用を決めた補助物だけを `works/tools/` に置く。
- [x] 日本語のREADMEと索引、および参照元のリンクを新配置に合わせる。
- [x] 原文との比較と後続差分の確認で、根拠・数値・判断・未確認事項の保持を確かめる。
- [x] 現行文書の相対リンクと、索引に載るファイルの存在を確認する。
- [x] Prettier、markdownlint-cli2、textlintと日本語プリセットを順番に実行する。原文由来の指摘は記録を参照。
- [x] `git diff --check` と差分確認で、対象外のソースや評価データに変更がないことを確かめる。
- [x] 完成差分を俯瞰・詳細の2モードでレビューし、必要な修正と再検証を終える。
- [ ] `main` へのコミットと `origin/main` へのプッシュを確認し、作業ブランチを整理する。
- [ ] 作成した一時物を片付け、変更内容と残した履歴、未実施の確認を報告する。

## 作業記録の参照

実作業の経緯と検証結果は[文書統一の記録](../records/009-unify-japanese-documents.md)に残す。
