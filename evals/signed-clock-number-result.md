# Signed and clock number comparison

## Decision

Adopt the scoped comparison fix for v0.25.2, with the lexical limits below.
This record concerns Issue #219.
No upstream implementation was read or copied.

## Fixed comparison

The user approved the checklist on 2026-11-29.
The same 58 locally authored cases are used for the old and candidate implementations.
They were authored independently of upstream implementation, by the implementer.
Expectations were frozen before candidate execution.
The fixture is `tests/fixtures/signed-clock-numbers.json`.

| Category               | Cases | Old implementation                 | Candidate result                |
| ---------------------- | ----: | ---------------------------------- | ------------------------------- |
| Meaning changes        |    14 | 3 flagged; 1 exact expected result | 14 flagged; all 14 exact        |
| Equivalent expressions |    20 | 10 false alarms                    | Zero false alarms; all 20 exact |
| Legacy controls        |    24 | Zero alarms                        | Zero alarms; all 24 exact       |

The implementer reused these authored cases during tuning. They are not held out.
The 14 exact results concern these authored contexts, not all adjacent minus signs.
Kanji/katakana labels can still hide a lost minus; for example, `前年比-3.2%` to `前年比3.2%`.
The 24 controls preserve prior behavior, including known misses on separated or invalid qualifiers.

An exact result matches both complete missing and added lists.
A flagged case has at least one missing or added item.
For example, the old implementation flags a seconds change but also flags equivalent hour notation.
Detection alone therefore does not establish correct extraction.

The old runtime source SHA-256 is `1fb00e93da2d43365db007362d8ebce9b4fd54c8a020e48648ed87319213df07`.
The fixture SHA-256 is `336580d14c0bcb703fad5af29e302f0d53b78596b60176c920fc7d62b4f0d3bf`.
The base commit is `460b8bd8245dd44d7a8e596645890c4887d00a2c`.
Final candidate SHA-256:
`590bb83c4958d2ec6db627f3ea91d1e0d09a5d0322cd81de43333919f915256b`.
The fixture, 78-pair screen and 208-document screen were rerun against this candidate.

## Boundaries

- Adjacent `▲` and `△` mean negative. ASCII and Unicode minus notation compare equally.
- Only adjacent valid `午前` or `午後` hours ending in `時` are clock qualifiers.
- `午前0時` and `午前12時` mean midnight; `午後0時` and `午後12時` mean noon.
- Durations ending in `時間` and separated qualifiers keep prior behavior.
- Invalid qualified hours differ from valid clocks. Their numeric text remains displayed.
  Removing an invalid qualifier can therefore raise an alarm, such as `午後15時` to `15時`.
- The frozen date, range, list, protected-code and URL cases retain their expected results.
- Existing percent and counter normalization stays in effect.
- Valid clock hours normalize padding; other padded numbers and durations keep prior behavior.
- Minus signs after numeric items remain range separators, including whitespace-only gaps.
  Kanji and katakana labels also block minus interpretation, preserving unrecognized-counter ranges.
- Displayed items retain normalized source notation and source line numbers.

## Validation and reviews

The frozen tests produced 24 assertion failures in 63 comparison tests.
Four optional-analyzer tests were skipped.
The failures include missing sign/period changes and false alarms on equivalent clocks.
Red logs, frozen source, hashes and review responses are private under `feedback/issue-219/`.
Planning and Red-test reviews preceded the runtime change.
Three supplementary methods were added after the 63-test frozen Red run.
Audit follow-ups added eighteen more methods; the final comparison suite has 84 tests.
The clean release source passes 986 tests with 13 optional-dependency skips.
The original checkout has two additional pre-existing user tests, excluded from the release.
Implementation and effect reviews follow validation.

Before candidate execution, 78 existing OPQ3 rewrite pairs were frozen as a regression screen.
Six pairs contain target notation; 23 already have numeric alarms under the old implementation.
The screen rejects newly introduced alarms unless independently confirmed as scoped true changes.
Another screen freezes 208 tracked Markdown documents under `docs`, `evals` and the skill.
It rejects unexplained extraction changes or extra or lost numeric items.
Every changed item must be an adjacent sign or valid clock normalization.

The candidate changed no numeric alarms in the 78 existing rewrite pairs.
URL alarms also remained unchanged on those same pairs.
Extended non-ASCII path shapes occur in 0 of 78 pairs and 0 of 208 documents.
Those screens do not validate the new URL/emphasis paths.
Supplementary synthetic regressions cover them.
The 208-document screen found 29 extraction differences.
All 29 match the predeclared sign or clock patterns; no numeric items were added or lost.
The screen compares ordered occurrences, including repeated values on the same source line.
The private adjudication record contains each before/after item and source location.
Pattern categories contain 19 negatives and 10 qualified clocks.
The main agent checked all 29 occurrences against their frozen source lines and adjacent context.
These implementer judgments are not independent validation or held-out evidence.
An earlier 31st change incorrectly treated a masked phone-number separator as a minus sign.
A failing regression test reproduced that case.
The fix excludes asterisks before minus signs.
Preserving legacy unit-bearing and spaced ranges removed one further difference, reducing 30 to 29.
These are extraction checks.
The ratio of changed items does not estimate a real-world false-alarm rate.
Parenthesized telephone prefixes retain unsigned separators, including `(03)-1234-5678`.
The supplementary Red run retained both ASCII and full-width parenthesis failures before correction.
Hiragana-ending ranges remain an accepted regression, such as `3回ほど-5回ほど`.
Adding hiragana to the guard would also suppress ordinary negative amounts such as `差額は-120円`.
The main agent retains this documented tradeoff rather than add semantic range parsing.
The 208 raw sources contain one kanji-adjacent `-`/`−` plus digit, and none after hiragana.
The kanji occurrence is `第1版−1` in `docs/human-evaluation.md`, line 243.
These are raw text counts, not annotated negatives or a recall estimate.
Sixteen of the 19 negative extraction changes occur in one token-usage document.
The 29 context checks are not independent documents and do not measure missed negatives.

The first candidate exposed a protected-URL failure for non-ASCII paths.
The fix masks extended URL paths only for number extraction.
It extends ASCII matches ending in `/` before non-ASCII path text that contains another `/`.
ASCII paths followed by Japanese prose retain their prior URL boundary.
The complete extended path is recorded in the existing URL-report fields.
Thus `https://example.com/第3版/案内` to `https://example.com/第4版/案内` raises a URL-change alarm.
The failing test for that URL report was retained before the correction.
Term and role extraction retain their old URL masking.
The same 208 frozen documents show no changes in terms, roles or URL extraction.
The advisor also reproduced a URL mask swallowing a following Markdown table cell.
A failing test was retained before treating `|` as a path delimiter.
Another failing test covered following numbers after Markdown emphasis.
Matched surrounding Markdown emphasis delimits the path; internal path characters remain intact.
URL reports now omit matched outer emphasis. Formatting-only URL edits can stop raising URL alarms.
ASCII punctuation such as `,`, `!` and `:` can still attach following prose or numbers to a URL.
Underscore closers cannot split an internal word.
Unwrap complete emphasis before masking URLs, so multiple enclosed URLs remain separate.
Matched asterisk emphasis around negative numbers retains the sign and identifier protection.
A further failing test pinned the boundary between URLs and subsequent prose numbers.
The audit added full-width exclamation marks, question marks, colons and semicolons to this check.
Both failures were retained before correction; the final focused tests pass.
The table above measures only numeric alarms; changing protected paths can still raise a URL alarm.
The final URL narrowing and escaped-wrapper correction have retained failing tests.
Further Red tests cover nested emphasis and invalid-to-valid clock comparisons.
The advisor's bold-label example has retained Red evidence before the emphasis correction.
Escaped markers inside emphasis have a retained failing regression before correction too.
The final review found ambiguous escape alternatives that timed out on an unclosed emphasis body.
A subprocess test retained the five-second timeout before making the alternatives disjoint.
Formatting-only identifier cases also retained a failure before reusing NUMBER_RE's prefix guard.
Adjudication identifies the runtime hash. Pattern checks do not replace manual context judgments.

## Limits

These are synthetic regression cases, also used by the focused unittest.
They provide no independent held-out estimate of accuracy.
The existing-pair screen is historical model output, not live user evidence.
They do not measure real-world frequency, generalization or reader benefit.
Separated qualifiers and triangle signs remain outside this change.
Spaces between an hour and its unit (`午後3 時`) also remain outside qualified-clock handling.
They can cause missed AM/PM changes and formatting-only alarms.
An adjacent triangle used as a bullet can still be interpreted as a negative sign.
Inherited qualifiers (`午後1時から5時`) are not propagated to later hours.
Word-form negatives (`マイナス3.2%`) are not equated with triangle signs.
Minus signs after kanji or katakana labels are not recognized as negative signs.
Whitespace-separated numbers retain unsigned range interpretation, including signed lists.
Mask tests cover `*` / `●` / `○` / `〇` / `×` / `・`.
Other symbols can still be read as negative values.
After code/link preprocessing, count `*`, `_`, `~` and backslash characters per line.
Over 256 skips emphasis unwrapping. Numeric and URL comparison still run.
Formatted negative values can lose their sign in that fallback.
Formatted clocks can lose their qualifier, causing missed changes or formatting-only alarms.
This bounds the regex work on unmatched-marker families; it is not complete Markdown parsing.
The stress tests do not establish a latency bound for longer lines with at most 256 markers.
Supplementary failing tests preserved `3名-5名`, `第3章-2節` and `3人 -5人` without new alarms.
Supplementary tests pin these limits and padding differences for durations and counts.
These limits are outside the 20 frozen equivalent cases.
Zero alarms in that group is a bounded result.
Markdown numeric comparison decodes only escaped hyphens and paired backslashes.
Other escapes remain literal and can still cause formatting-only alarms.
Neither form occurs in the raw 78-pair or 208-document screens: both counts are zero.
Escape behavior is therefore supported by synthetic regression tests only.
This remains a lexical comparison aid; it does not prove that the complete text preserves meaning.
An invalid-clock alarm can display `15時` on both sides; the qualifier is outside the legacy match.
Check the referenced source lines to distinguish `午後15時` from `15時` in that case.
Bare clock hours are unqualified morning values for equality: `3時` equals `午前3時`.
Adding `午前` to a bare hour therefore produces no alarm, even if it changes the intended meaning.
Adding `午後` to `3時` therefore raises an alarm, even if the writer intended clarification.
A recognized non-ASCII URL path ends at whitespace or the enumerated punctuation delimiters.
Unpunctuated prose attached to that URL is ambiguous and is masked as part of the path.
Editing that attached prose can therefore also raise a URL-change alarm on an unchanged URL.
For example, `https://example.com/で午後5時に/配信` hides the trailing clock.
Separate prose from a URL with whitespace or punctuation before relying on number comparison.
This local path-mask extension is an explicit compatibility limit, not complete URL parsing.
Curly quotes and full-width comma or period delimit the extended path.
Mixed ASCII/non-ASCII path segments that do not follow this boundary keep the old ASCII-only mask.
Single non-ASCII path segments also retain the old mask; their numbers can raise numeric alarms.
The cost of URL-attached-prose ambiguity has not been measured in real-world use.
Comma-adjacent signed lists can lose a minus sign. So can emphasis after preceding numbers.
Adjacent formatted runs remain a known limit, beyond the tested nested wrappers.
For example, `**https://example.com/案内/入口***120円*` followed by a price edit has no numeric alarm.
It instead reports the price as part of a changed URL. A direct probe reproduced this result.
The main agent accepts this limitation rather than extend this change into general Markdown parsing.
Separate the URL and following formatted amount with whitespace before using number comparison.
Hyphens after hiragana can be read as signs, including ranges such as `3回ほど-5回ほど`.
Repeated hyphens and underscore-adjacent values are also ambiguous (`3--5`, `item_-5`).
Their hyphens can be interpreted as negative signs, causing formatting-only alarms.
Optional Sudachi tests were skipped; the extraction evidence uses the regex analyzer.

## References

- [Issue #219](https://github.com/Mr-Kondo/japanese-readability-editor/issues/219)
- [Approved checklist](../works/for-agent/checklist/005-signed-clock-number-evaluation.md)
