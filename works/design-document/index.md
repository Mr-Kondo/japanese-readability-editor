# 設計判断の索引

## 番号付きフォルダ

| 番号 | 名称                                                                         | 何について書かれているか                                                                           |
| ---- | ---------------------------------------------------------------------------- | -------------------------------------------------------------------------------------------------- |
| 001  | knowledge-index                                                              | 開発時の知見を次の更新に使う知識索引の試行（試行計画と終了の判断）                                 |
| 002  | installer                                                                    | 導入スクリプト `install.py` と `uninstall.py` の廃止                                               |
| 003  | structure-rules                                                              | 文書構造の規則（OPQ 分析と再評価、節を一つのメッセージに絞る規則）の評価                           |
| 004  | [人手評価の調査](004-human-review-tooling/design-survey-document.md)         | 日本語文章の人手評価ツールの設計調査と[連携方針](004-human-review-tooling/integration-document.md) |
| 005  | [可読性の設計原則](005-readability-principles/design-principles-document.md) | 日本語可読性の設計原則と、参考にした記事・プロジェクト                                             |
| 006  | [小説モードの設計](006-fiction-mode/design-references-document.md)           | 小説モードの設計参考と限界                                                                         |

## 判断記録（ADR）

過去の判断を確認するときは、テーマから該当する ADR を開きます。`status` は ADR 自体の状態で、規則や提案の採否は「判断」に記載しています。

| 日付       | ADR                                                                                     | `status`     | 判断                                                                                                                            |
| ---------- | --------------------------------------------------------------------------------------- | ------------ | ------------------------------------------------------------------------------------------------------------------------------- |
| 2026-11-11 | [OPQ の規則の再評価（実験3）](003-structure-rules/opq-reeval-adr.md)                    | `accepted`   | 見送り。順序変更を許す採点基準で冒頭配置は改善したが、制約違反ゼロの基準を満たさなかった。                                      |
| 2026-11-11 | [OPQ に基づく結論の冒頭配置（実験1・2）](003-structure-rules/opq-analysis-adr.md)       | `accepted`   | 見送り。冒頭配置は増えたが、意味保持の基準を満たさなかった。後続の確認は[実験3](003-structure-rules/opq-reeval-adr.md)を参照。  |
| 2026-11-11 | [節・項を一つのメッセージに絞る規則](003-structure-rules/section-single-message-adr.md) | `accepted`   | 見送り。主ケースで見出し分割の改善が見られず、候補版の意味保持も全件合格に届かなかった。                                        |
| 2026-11-10 | [導入スクリプトの廃止](002-installer/remove-install-py-adr.md)                          | `accepted`   | `install.py` と `uninstall.py` を廃止。`npx skills add` を基本とし、一部の配置先には手動コピーの手順を残す。                    |
| 2026-11-02 | [知識索引の試行終了](001-knowledge-index/conclude-pilot-adr.md)                         | `accepted`   | 試作索引を手動参照用に残し、改良提案機能への自動接続は見送る。                                                                  |
| 2026-11-02 | [知識索引の試行計画](001-knowledge-index/pilot-plan-adr.md)                             | `superseded` | スキル更新の知見を少数のページにまとめて試す計画。最終判断は[試行終了の ADR](001-knowledge-index/conclude-pilot-adr.md)を参照。 |

ADR を追加したときや、状態・後継が変わったときは、この表も更新します。

知識索引の試行終了ADRにある2組の作業量は、索引の有無との対応が原文に明記されていません。数値の並びから条件を推定しないでください。

## 移行元と評価記録の根拠

この索引と文書本文は、翻訳前の日本語原文をコミット [`07b5c6d`](https://github.com/Mr-Kondo/japanese-readability-editor/blob/07b5c6dd68f12b745d3a5a6e5b177c6c28696498/works/for-agent/design-document/index.md) から復元しました。原文の相対リンクの一部は旧配置を指す履歴上の文字列であり、現在の本文は現配置のリンクを使います。旧パスを参照する固定記録は変更していません。

OPQ実験の英訳前の日本語ADRは次の固定コミットリンクとSHA-256で特定できます。

| 英訳前の原文                                                                                                                                                                                     | SHA-256                                                            |
| ------------------------------------------------------------------------------------------------------------------------------------------------------------------------------------------------ | ------------------------------------------------------------------ |
| [OPQ実験1・2 ADR](https://github.com/Mr-Kondo/japanese-readability-editor/blob/07b5c6dd68f12b745d3a5a6e5b177c6c28696498/works/for-agent/design-document/003-structure-rules/opq-analysis-adr.md) | `4bfee46da6a3da7c3bf50597bf31bc67153d5c5c4645d8d1da04da5f15c3b283` |
| [OPQ実験3 ADR](https://github.com/Mr-Kondo/japanese-readability-editor/blob/07b5c6dd68f12b745d3a5a6e5b177c6c28696498/works/for-agent/design-document/003-structure-rules/opq-reeval-adr.md)      | `b68792fba170fe30878228152b0a16c03d73f26272f3a9fac30f8d88e9665aa3` |

これらは翻訳前原文の識別情報であり、評価時点のADR本文を証明するものではありません。
`run.json` に記録された `adr_sha256` は上記の原文ハッシュと一致しません。
この差異は翻訳によって生じたものではなく、評価記録も変更していません。
各runnerの `check_frozen()` が比較する対象はrunnerとhelperで、ADR本文のハッシュではありません。
現在の日本語本文のハッシュを評価当時のハッシュと同一視しないでください。

`evals/opq-run`・`opq2-run`・`opq3-run` の `runner.py` と実行記録は変更していません。`prepare()` が読むADRの旧パスは完了済み実験を再実行するための現行手順ではありません。再現する場合は、履歴上のパスに対応するADRを用意するか、新しい記録を作ってください。

`evals/no-skill-comparison.md`（計画書）も`evals/no-skill-run/run.json` の `plan_sha256` で凍結しているため書き換えていません。本文中の `docs/design.md` は当時の参照文字列です。現在の設計原則は[こちら](005-readability-principles/design-principles-document.md)です。
