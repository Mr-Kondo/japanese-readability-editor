Completed: Issue #233 created; checklist approved.
Next: PR, auto-merge, cleanup.
Open: none.

# Visible Escapes in tools/ Implementation Plan

> Use `superpowers:executing-plans` for this checklist.

**Goal:** Replace invisible characters written literally in `tools/*.py` with visible escapes, and guard against recurrence.

**Architecture:** Three source edits in two files (`validate_skill.py` lines 117 and 119, `upstream_watch.py` line 48). Extend the scan in `tests/test_invisible_chars.py` to `tools/`. Pin the `CONTROL_RE` character set with `chr()` in `tests/test_upstream_watch.py`.

**Tech Stack:** Python standard library and unittest.

**Spec:** [Issue #233](https://github.com/Mr-Kondo/japanese-readability-editor/issues/233). Follow-up of Issue #200 (PR #232, v0.25.3).

## Roles and Approval

Review policy is `both`, from `works/README.md`. Overview and detail go to different agents (Codex and Antigravity); draw the assignment by random number for each request and record it.

| Role | Model | Responsibility |
| ---- | ----- | -------------- |
| main | Sonnet 5.5 | Design decisions, review handling, release |
| tests and implementation | Haiku 5.5 sub-agent | Red tests, the three edits, full test run |
| audit / advisor | Haiku 5.5 / Opus 5.5 | Diff and tests in a throwaway worktree; final integrated diff |

- [x] User approves this checklist, boundaries, and models before implementation.
      Approval: 2026-11-29, 「承認して進める」.

## Boundaries

- Change only `tools/validate_skill.py` (lines 117, 119) and `tools/upstream_watch.py` (line 48), plus tests and docs. The regex and the BOM test must keep the same character set and behavior.
- The literal characters in `CONTROL_RE` are U+2028, U+2029, U+202A..U+202E and U+2066..U+2069. Write them as `\u2028-\u202e\u2066-\u2069` (keep `\x00-\x1f\x7f-\x9f`).
- Scan all `tools/**/*.py` (skip `__pycache__`). Flag Unicode categories `Cf`, `Zl`, `Zp`, and U+200B..U+200D, U+2060, U+FEFF written literally. The allowlist stays empty and is recorded in the test. Adding `Zl`/`Zp` also applies to the distributed sources; the scan there must still pass.
- BOM and control characters used as input data in `tests/` (for example `test_upstream_watch.py`, `test_check_fiction.py`) are out of scope; `tests/` is not scanned.
- `tools/` is not part of the distributed skill (`docs/development.md`), so no `VERSION` bump or release notes. Confirm this against `~/.claude/docs/skill-development.md` and record it; no install update on this Mac is needed because no distributed file changes.
- Do not copy upstream implementation or checks.
- Preserve the user's uncommitted changes in the main checkout; work only in this worktree.
- Store local evidence in Git-ignored `feedback/issue-233/`.

## Task 1: Plan review and Red

- [x] Plan review in both modes (assignment recorded).
- [x] Red 1: the scan test fails on the current source, naming `upstream_watch.py:48`, `validate_skill.py:117` and `validate_skill.py:119`.
- [x] Red 2: a `chr()`-based test of `watch.clean` over U+2028..U+202E and U+2066..U+2069 (and unchanged at U+2027, U+202F, U+2065, U+206A) passes before the edit (it pins existing behavior), so it proves the edit preserves the set.
- [x] Test review in both modes; re-confirm Red if tests change (tests unchanged by review).

## Task 2: Implement

- [x] Edit the three places; the scan test and the pinned-set test pass.
- [x] `python3 tools/validate_skill.py` and `python3 tools/check_all.py` pass.
- [x] `python3 -m unittest discover -s tests` passes (996 run, 983 passed, 13 skipped; move the worktree out of the temp folder if the two `test_input_guard` tests fail there).

## Task 3: Review, release, close

- [x] Implementation review in both modes; fixes re-verified (no findings).
- [ ] PR with auto-merge; CI all green.
- [ ] No version bump; reason recorded in the Issue.
- [ ] Effect check: no real-use effect is claimed; the stripped-literal path is not reproduced (Issue limit).
- [ ] Delete merged branch (remote and local), remove the worktree and temp files, report what was kept.

## Work Log

(newest first)

- 2026-11-29 Implementation review (before merge). Draw: overview = Antigravity, detail = Codex; advisor (Opus 5.5) also read the diff. All three approved with no findings against this change. Advisor notes, outside scope, to track separately: (1) `tools/extract_html_text.py:35` `WIDE` writes unassigned characters (U+3040, U+FF00, U+FFEF; category Cn) literally as range ends; (2) the scan does not cover `evals/**/*.py`; (3) it does not flag Cc other than tab/newline, Cn, Co, other Zs or invisible Mn. Not changed here (Issue #233 scope is the three sites).

- 2026-11-29 Implementation (Haiku 5.5 ran `feedback/issue-233/apply_edits.py`; main re-checked the diff). `CONTROL_RE` is now `[\x00-\x1f\x7f-\x9f\u2028-\u202e\u2066-\u2069]` and `validate_skill.py` uses `"\ufeff"`. Scan of 22 `tools/*.py` files: 0 hits. `check_all.py`: 996 run, 983 passed, 0 failed, 13 skipped. The pattern string is character-for-character the same set as before.

- 2026-11-29 Plan and test review (combined, before implementation). Draw: overview = Antigravity (`gemini-4-hydrogen-medium`), detail = Codex. Both approved with no findings. Unconfirmed by them: `tests/helpers.py` `TOOLS_DIR` (exists; the tests ran), the version-bump source documents (checked by main: `docs/development.md` says `tools/` is outside the distribution), the existing BOM test (`test_validate_skill.py:147`). Red: `ToolsSourceTest` fails naming `upstream_watch.py:48` (U+2028, U+2029, U+202A, U+202E, U+2066, U+2069) and `validate_skill.py:117`, `:119` (U+FEFF); the pinned-set test passes on the current source (by design). The edit is applied by a script that builds the replacement text from `chr()`, because `\u` text typed through the tool channel turned into real characters once already (checklist, repaired).

- 2026-11-29 Issue #233 created with seven checkbox conditions. Scan of `tools/**/*.py` found literals only at the three places above (U+2028 and U+2029 are category Zl/Zp, not Cf, so the scan must include them).
