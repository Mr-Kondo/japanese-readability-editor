Completed: Red, plan/test review, one-line fix, full checks (993 run, 0 failed).
Next: PR, CI, release v0.25.3, install update, cleanup.
Open: none.

# Visible BOM Escape Implementation Plan

> Use `superpowers:executing-plans` for this checklist.

**Goal:** Replace the literal U+FEFF in a distributed Python source with the visible escape `\ufeff`, and guard against recurrence.

**Architecture:** Change one expression in `parse_glossary`. Add one scan test for distributed `.py` files. Pin BOM glossary behavior with escaped test input.

**Tech Stack:** Python standard library and unittest.

**Spec:** [Issue #200](https://github.com/Mr-Kondo/japanese-readability-editor/issues/200).

## Roles and Approval

Review policy is `both`, from `works/README.md`. Overview and detail go to different agents (Codex and Antigravity); draw the assignment by random number for each request and record it.

| Role | Model | Responsibility |
| ---- | ----- | -------------- |
| main | Sonnet 5.5 | Design decisions, review handling, release |
| tests and implementation | Haiku 5.5 sub-agent | Red tests, the one-line fix, full test run |
| audit / advisor | Haiku 5.5 / Opus 5.5 | Diff and tests in a throwaway worktree; final integrated diff |

- [x] User approves this checklist, boundaries, and models before implementation.
      Approval: 2026-11-29, 「承認して進める」.

## Boundaries

- Change only `skills/japanese-readability-editor/scripts/kokugo_engine.py` line 201, plus tests, docs, and the release version.
- Keep UTF-8 BOM glossary input accepted. Do not change glossary syntax or classification.
- Scan only distributed Python sources (`skills/japanese-readability-editor/**/*.py`). Flag Unicode category `Cf` characters and U+200B..U+200D, U+2060, U+FEFF written literally. Allow nothing in the list, and record that empty allowlist in the test.
- Tabs, newlines, and BOM used as input data in tests or tools are out of scope.
- Do not copy upstream implementation or checks.
- Preserve the user's uncommitted changes in the main checkout; work only in this worktree.
- Store local evidence in Git-ignored `feedback/issue-200/`.

## Task 1: Plan review and Red

- [x] Plan review in both modes (assignment recorded).
- [x] Red 1: the scan test fails on the current source, naming `kokugo_engine.py` line 201.
- [x] Red 2: with the literal U+FEFF removed in memory, BOM glossary cases (`use:`, `protect:`, comment) fail with the classification in the Issue.
- [x] Test review in both modes; re-confirm Red if tests change.

## Task 2: Implement

- [x] Replace the literal with `"\ufeff"`; the BOM glossary test (escaped input) and the scan test pass.
- [x] `python3 tools/validate_skill.py` and `python3 tools/check_all.py` pass.
- [x] `python3 -m unittest discover -s tests` passes.

## Task 3: Review, release, close

- [x] Implementation review in both modes; fixes re-verified.
- [ ] PR with auto-merge; CI all green.
- [ ] Version bump and release; update and verify Codex, Claude Code, and Antigravity installs and registered plugins.
- [ ] Effect check: no real-use effect is claimed; the stripped-literal path is not reproduced in the distribution route (Issue limit).
- [ ] Delete merged branch (remote and local), remove the worktree and temp files, report what was kept.

## Work Log

(newest first)

- 2026-11-29 Implementation review (before merge). Draw: overview = Codex, detail = Antigravity; advisor (Opus 5.5) also read the diff. All three found the release notes and this checklist contained literal U+FEFF where the escape text `\ufeff` was meant; fixed (0 literal BOMs remain in tracked docs). Codex: the notes' scan description was wider than the check; narrowed to Cf. Advisor, not in scope: `tools/validate_skill.py` and `tools/upstream_watch.py` also write invisible characters literally (the latter weakens input checks if stripped); propose a separate Issue.

- 2026-11-29 Implementation: line 201 now uses `"\ufeff"`; `validate_skill.py` and `check_all.py` pass (993 run, 13 skipped). Two `test_input_guard` tests fail only when the repo lives under the temp folder (they assume the repo is outside it); the worktree was moved out of `/tmp` and they pass.
- 2026-11-29 Plan and test review, draw: overview = Codex, detail = Antigravity (`gemini-4-hydrogen-medium`). Both conditional approval. Accepted: add BOM-before-`protect:` case (both); make Red2 assertion-based (Codex); align scan existence check with the `__pycache__` filter (Antigravity). Not changed: the `<U+FEFF>` placeholder Codex saw came from the review material, not the checklist, which already writes `"\ufeff"`.
- 2026-11-29 Red: scan test fails at `kokugo_engine.py:201:U+FEFF`; with the literal removed in memory, all 3 BOM glossary cases misclassify (`feedback/issue-200/red2.txt`).
