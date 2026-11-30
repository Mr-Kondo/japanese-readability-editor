# Wide Escape and Wider Invisible-Character Scan Implementation Plan

> Use `superpowers:executing-plans` for this checklist.

**Goal:** Write the range ends of `WIDE` in `tools/extract_html_text.py` as visible escapes, and widen the invisible-character scan (more files, more categories) without false positives.

**Architecture:** One source edit (`extract_html_text.py` line 35). Pin the `WIDE` character set in `tests/test_extract_html_text.py`. In `tests/test_invisible_chars.py`, scan `evals/**/*.py` too, and flag `Cc` (except tab and newline) and `Cn` in addition to `Cf`, `Zl`, `Zp` and zero-width characters.

**Tech Stack:** Python standard library and unittest.

**Spec:** [Issue #235](https://github.com/Mr-Kondo/japanese-readability-editor/issues/235). Follow-up of Issue #233 (PR #234) and Issue #200 (PR #232).

## Roles and Approval

Review policy is `both`, from `works/README.md`. Overview and detail go to different agents (Codex and Antigravity); draw the assignment by random number for each request and record it.

| Role | Model | Responsibility |
| ---- | ----- | -------------- |
| main | Sonnet 5.5 | Design decisions, review handling, release |
| tests and implementation | Haiku 5.5 sub-agent | Red tests, the edit, full test run |
| audit / advisor | Haiku 5.5 / Opus 5.5 | Diff and tests in a throwaway worktree; final integrated diff |

- [x] User approves this checklist, boundaries, and models before implementation.
      Approval: 2026-11-29, 「承認して進める」.

## Boundaries

- Change only `tools/extract_html_text.py` (line 35), `tests/test_extract_html_text.py`, `tests/test_invisible_chars.py`, and docs. The character set of `WIDE` must not change.
- `WIDE` today is four ranges: U+3040..U+30FF, U+3400..U+9FFF, U+FF00..U+FFEF, U+3000..U+303F. U+3040, U+FF00 and U+FFEF are unassigned (category Cn) and are written literally. Write the pattern as `r"[\u3040-\u30ff\u3400-\u9fff\uff00-\uffef\u3000-\u303f]"` (the `re` module reads `\uXXXX` in a raw string). Keep the order and the trailing comment.
- Pin the set in the test: the match count over U+0000..U+FFFF is 28144 (256 + 27648 + 240), both ends of each range match, and the code point just outside each range does not (U+2FFF, U+3100, U+33FF, U+A000, U+FEFF, U+FFF0). The set test must pass before the edit (it pins existing behavior).
- Scan roots: the distributed skill, `tools/`, and `evals/` (all `**/*.py`, skipping `__pycache__`). `tests/` is not scanned: it holds BOM and control characters as input data.
- Flagged: categories `Cf`, `Zl`, `Zp`, `Cn`, and `Cc` except tab (U+0009) and newline (U+000A); also U+200B..U+200D, U+2060, U+FEFF. `ALLOWED` holds the tab only; the newline is handled apart, to count lines. There is no range allowance. The test records both as named constants and comments.
- Not added (outside the Issue): `Co`, `Cs`, other `Zs`, invisible `Mn`. A bare carriage return is not seen, because `read_text` converts line endings.
- Check against the current sources first (done, Task 1): 0 hits in the skill and `evals/` (19 files); `tools/` has only the three `Cn` characters. `tests/` has 8 literal `Cf` characters (U+FEFF, U+202E, U+2066 in `test_kokugo_cli.py`, `test_measure.py`, `test_upstream_watch.py`) used as input data, which is why `tests/` stays out of the scan. Evidence: `feedback/issue-235/probe-before.txt` (Git-ignored).
- `Cn` depends on the Unicode database of the Python that runs the test (3.15 locally, `3.x` in CI). A character that is assigned only in a newer Unicode version would be reported on an older Python. CI uses the latest 3.x, and the sources have none today; if one appears, write it as an escape or add it to the named exceptions with a reason.
- `tools/`, `tests/` and `evals/` are not part of the distributed skill, so no `VERSION` bump or release notes. Confirm this against `~/.claude/docs/skill-development.md` and `docs/development.md` and record it; no install update on this Mac is needed.
- Do not copy upstream implementation or checks.
- Preserve the user's uncommitted changes in the main checkout; work only in this worktree.
- Store local evidence in Git-ignored `feedback/issue-235/`.
- Do not type invisible characters through the tool channel. Write `\uXXXX` text, and check the written files for `Cf`, `Zl`, `Zp`, `Cc` and `Cn` before committing.

## Task 1: Check, plan review and Red

- [x] Probe the current sources for `Cc`, `Cn`, `Co`, `Cs` and `Cf`/`Zl`/`Zp`: only `extract_html_text.py:35` (U+3040, U+FF00, U+FFEF) is hit. No false positives expected from the widened scan.
- [x] Plan review in both modes (assignment recorded).
- [x] Red 1: the widened scan test fails on the current source, naming `extract_html_text.py:35` for U+3040, U+FF00 and U+FFEF only.
- [x] Red 2: the `WIDE` set test passes before the edit (it pins existing behavior).
- [x] Red 3: self-check tests for the new detections (U+0001, U+000C, U+3040, U+FFEF detected; tab and newline not) pass against the new `find_invisible`.
- [x] Test review in both modes; re-confirm Red if tests change.

## Task 2: Implement

- [x] Edit line 35; the scan test and the set test pass.
- [x] `python3 tools/validate_skill.py` and `python3 tools/check_all.py` pass.
- [x] `python3 -m unittest discover -s tests` passes (move the worktree out of the temp folder if the two `test_input_guard` tests fail there). Result: 1003 run, 990 passed, 0 failed, 13 skipped.

## Task 3: Review, release, close

- [x] Implementation review in both modes; fixes re-verified.
- [ ] PR with auto-merge; CI all green.
- [ ] No version bump; reason recorded in the Issue.
- [ ] Effect check: no real-use effect is claimed; the stripped-literal path is not reproduced (Issue limit).
- [ ] Delete merged branch (remote and local), remove the worktree and temp files, report what was kept.

## Work Log

(newest first)

- 2026-11-29 Implementation review (before merge). Draw: overview = Antigravity, detail = Codex; advisor (Opus 5.5) also read the integrated diff. All three approved. Advisor re-checked the old and new `WIDE` over U+0000..U+10FFFF (same set) and found two minor wording points, both fixed: the allowlist wording above, and the test name `test_the_only_allowed_characters_are_tab_and_newline` (now `test_the_only_allowed_character_is_the_tab`). Codex noted that the set test is not a full per-code-point comparison; not changed, because both ends of each range, six outside points and the total count already pin a range-syntax pattern, and a swap of inside characters cannot occur in it. Unchecked by the reviewers: CI on Windows. Advisor also saw U+3000 (Zs) in `tools/update_kokugo_sources.py`; Zs is out of scope here.

- 2026-11-29 Implementation. `apply_edit.py` (Git-ignored, in `feedback/issue-235/`) rewrote the `WIDE` pattern to `[\u3040-\u30ff\u3400-\u9fff\uff00-\uffef\u3000-\u303f]`; the set test (28144 code points, both ends, six outside points) passes before and after, and the scan test now passes. `tools/extract_html_text.py` has no Cf, Zl, Zp, Cn or Cc characters left. `check_all.py`: 1003 run, 990 passed, 0 failed, 13 skipped.

- 2026-11-29 Plan and test review (combined, before implementation). Draw: overview = Codex, detail = Antigravity (`gemini-4-hydrogen-medium`). Both approved with no findings. Codex worked from the supplied material only (no independent run); Antigravity re-derived 28144 and the six outside points, and noted that Issue #235's checkboxes must be updated after implementation. Red: only `ToolsSourceTest` fails, naming `extract_html_text.py:35` for U+3040, U+FF00, U+FFEF; the `WIDE` set test, the `evals/` scan and the new self-checks pass.

- 2026-11-29 Issue #235 created with seven checkbox conditions. Probe of `**/*.py` under the skill, `tools/`, `evals/` and `tests/` for `Cc` (except tab), `Cn`, `Co`, `Cs`, `Cf`, `Zl`, `Zp`: 3 hits, all `Cn` at `tools/extract_html_text.py:35`.
