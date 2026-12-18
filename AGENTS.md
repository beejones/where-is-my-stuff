# Agent Instructions

These instructions apply to all work in this repository. Follow user requests
within the non-negotiable rules below. If instructions conflict or a required
local file is missing, state the issue and ask before making a material
assumption.

## Non-Negotiable Rules

- **Secrets:** Agents must never open, read, print, copy, search, modify, source,
  or load `.env.secrets` or `.env.deploy.secrets` directly. Secret values must
  never appear in commands, environment dumps, logs, diagnostics, commits, or
  agent  responses.

  Agents may use secrets only indirectly through an existing, documented
  repository command that loads the required secret internally and exposes only
  a safe, non-secret result. Agents must not create ad-hoc scripts, shell
  commands, or code paths to extract, forward, or inspect secret values.
  Treat all tokens and credentials as sensitive.
- **Commits:** Do not create commits, branches, tags, or pull requests unless
  the user explicitly requests them.
- **Temporary files:** Keep generated diagnostics and scratch output in `out/`
  only; use `out/PR/` for pull-request reports. Do not add temporary files to
  source, test, or repository-root directories. Remove disposable output when
  it is no longer needed.
- **Virtual environment:** Run Python commands with the repository virtual
  environment, never a system interpreter:
  - POSIX: `source .venv/bin/activate && python <command>`
  - PowerShell: `& .venv\Scripts\python.exe <command>`
- **Application startup:** Use the dedicated command so logging is configured:
  - POSIX: `source .venv/bin/activate && python run.py`
  - PowerShell: `& .venv\Scripts\python.exe run.py`
  - For user-requested manual testing without login, activate the venv and
    run `STOCK_DASHBOARD_NO_AUTH_MODE=true python run.py`. This is the
    production-mode app on loopback. Use the isolated runner for automated
    UI tests. See [the test runbook](docs/codex/TEST_ENVIRONMENT.md).

## Working Practices

1. Inspect the relevant module, tests, and nearby patterns before a
   non-trivial change. Read [AGENT_APP_SPECIFIC.md](AGENT_APP_SPECIFIC.md)
   for application contracts and trading safeguards.
2. Keep changes narrowly scoped. Reuse utilities from `src/common/` before
   adding new helpers, and delete code made obsolete by the change.
3. For changed modules, review `docs/<module>/` for missing behavior,
   duplicated content, and broken internal links; update it when needed. Each
   substantive document should open with the principles its code protects.
4. Follow the phase and full-suite validation policy below.
   Do not trigger remote CI as routine validation; use it only after Copilot PR
   review or when the user asks.
5. Report what changed, what was validated, and any remaining risk. Do not
   conceal failures or substitute unrelated fixes.
6. Document new environment variables in the applicable `.example` files.
   Explain their purpose and default behavior.

## Python Standards

- Follow PEP 8, use f-strings, and give every definition explicit types.
- Use the `logging` module for diagnostics. Keep established component prefixes
  such as `[STORE]:`, `[COLLECTOR]:`, and `[TRADER]:`; reserve `DEBUG` for
  detailed diagnostic output.
- Validate nullable and untyped inputs at boundaries. Use domain types in
  core logic, keep required parameters non-optional, and confine loose
  types (`Any`, `object`, untyped dicts) and JSON payloads to serialization
  adapters. Reuse typed models before introducing new ones.
- Handle expected failures explicitly and fail gracefully. Add fallback or retry
  behavior only for transient operations such as network calls and timeouts.
- Follow [typed-code-generation](.github/skills/typed-code-generation/SKILL.md)
  before editing Python production or test code when the skill is available.

## Tests and Bug Fixes

- Use `pytest` for backend tests and Playwright for UI tests.
- At the end of each planned phase, validate the code changed in that phase
  with focused existing or new tests before moving on.
- Run the full suite only after completing all planned phases:
  ```bash
  source .venv/bin/activate && python scripts/run_tests.py
  ```
- Codex-specific environment setup, isolation, and test-command guidance is in
  [`docs/codex/TEST_ENVIRONMENT.md`](docs/codex/TEST_ENVIRONMENT.md).
- Use explicit pytest selectors or the runner's targeted modes for phase
  validation. Adding `--priority-tests` to the canonical command runs the full
  suite with selected tests first, so that invocation belongs to final
  validation.
- Every bug fix requires a regression test: form a hypothesis, add a test that
  fails on the current behavior, make the smallest correct fix, then verify it.
  Follow `.github/skills/bug-fix/SKILL.md` when available.
- You may run tests without requesting permission. Do not claim success unless
  the relevant command completed successfully.

## Skill Routing

For non-trivial work, use the applicable skills listed in the
[skill router](.github/skills/using-agent-skills/SKILL.md). If a skill is
unavailable, use the closest documented project convention.

## Project Map

**Stock Dashboard** is a Flask + Socket.IO application in threaded mode for
stock and crypto market collection, technical analysis, and strategy execution.

- Use `analysis/` for durable evidence and `out/analysis/` for disposable
  exploration. Archive completed studies in `archive/analysis/<topic>/`.
  Preserve frozen files and provenance, and update links and verification
  commands on moves.
- Use `debug/` for one-off scripts, `scripts/` for supported utilities,
  `logs/` for app logs, and `docs/` for human-readable documentation.
- Use `tests/pytests/test_<module>*.py` and `tests/UI/test_ui_<module>*.py`.
- Use the [plan skill](.github/skills/plan/SKILL.md) for phase criteria, cleanup,
  UI mockups, and archiving completed plans with the `_ARCHIVED` suffix.

## Domain Conventions

- CSV exports use semicolons (`;`) as delimiters and commas (`,`) as decimal
  separators for Excel compatibility.
- PR reviews are raw Markdown files, normally `out/PR/Review.md`.
- Every version bump requires a `CHANGELOG.md` entry with
  `Pull Request: [#<number>](<PR URL>)` and `git commit: <full source commit SHA>`.
  Finalize the actual PR reference immediately after PR creation; follow
  `.github/skills/changelog/SKILL.md` for reference selection and validation.
- The project supports current behavior only; do not preserve legacy paths
  unless the user specifically requests compatibility.

## Trading and Background Work

Follow [the application safeguards](AGENT_APP_SPECIFIC.md) and
[TaskManager contract](docs/common/TASK_MANAGER.md) for trading, replay,
concurrency, memory, and bounded background work.
