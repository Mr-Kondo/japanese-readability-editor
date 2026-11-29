Completed: checklist approved.
Next: write Red tests (Haiku sub-agent), then plan and test review in both modes.
Open: release version number; reviewer assignment is drawn at each request.

# Visible BOM Escape Implementation Plan

> Use `superpowers:executing-plans` for this checklist.

**Goal:** Replace the literal U+FEFF in a distributed Python source with the visible escape `﻿`, and guard against recurrence.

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

- [ ] Plan review in both modes (assignment recorded).
- [ ] Red 1: the scan test fails on the current source, naming `kokugo_engine.py` line 201.
- [ ] Red 2: with the literal U+FEFF removed in memory, BOM glossary cases (`use:`, `protect:`, comment) fail with the classification in the Issue.
- [ ] Test review in both modes; re-confirm Red if tests change.

## Task 2: Implement

- [ ] Replace the literal with `"﻿"`; the BOM glossary test (escaped input) and the scan test pass.
- [ ] `python3 tools/validate_skill.py` and `python3 tools/check_all.py` pass.
- [ ] `python3 -m unittest discover -s tests` passes.

## Task 3: Review, release, close

- [ ] Implementation review in both modes; fixes re-verified.
- [ ] PR with auto-merge; CI all green.
- [ ] Version bump and release; update and verify Codex, Claude Code, and Antigravity installs and registered plugins.
- [ ] Effect check: no real-use effect is claimed; the stripped-literal path is not reproduced in the distribution route (Issue limit).
- [ ] Delete merged branch (remote and local), remove the worktree and temp files, report what was kept.

## Work Log

(newest first)
