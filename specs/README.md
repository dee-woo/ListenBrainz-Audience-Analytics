# Specifications

This repository was designed for agentic development: we wrote the specification first, and a coding agent built the app from it.

| File | What it defines |
|---|---|
| [00-vision.md](00-vision.md) | The user, the decision, and why the tool is useful |
| [01-design.md](01-design.md) | The pieces, how they connect, and shared metric definitions |
| [02-data.md](02-data.md) | Raw fields, cleaning rules, and the Parquet data contract |
| [03-loader.md](03-loader.md) | The DuckDB query, request checks, and error cases |
| [04-analysis.md](04-analysis.md) | Every first-version metric, tie rules, and hand-worked test values |
| [05-views.md](05-views.md) | Labels, display rules, and empty states |
| [06-dashboard.md](06-dashboard.md) | Controls, session state, and the order of calls |
| [one-shot-prompt.md](one-shot-prompt.md) | All of the above combined into one build prompt |

## What happened with the prompt

On October 19, 2026, a coding agent (Codex GPT-6.1) built the first version from `one-shot-prompt.md` in one session without asking a question. All four use cases worked, and 22 automated tests passed. We then audited that version, added features and fixed errors. The suite now has 73 tests.

## These files are historical

They describe the plan at the time, so some details differ from the current app:

- Test numbers and row counts from the September data were replaced by the October 19 data.
- The specs allow usernames as optional labels. This public version removes them and shows account IDs only.
- Credit groups, period comparison, daily activity and audience patterns were added later.
