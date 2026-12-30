# Build progress

Read this file first. It is updated in every commit so that work can continue from Git alone.

| | Plan | Branch | Based on | State |
|---|---|---|---|---|
| 1 | `docs/frontend-plan.md` | `build/1-dashboard` | `origin/frontend` | In progress |
| 2 | `docs/genai-assistant-plan.md` | `build/2-assistant` | finished branch 1 | Not started |
| 3 | `docs/more-commodities-plan.md` | `build/3-commodities` | finished branch 2 | Not started |
| 3b | Silver switch-on (`trial: true`) | `build/4-silver-switch-on` | finished branch 3 | Not started |

## Rules for whoever continues

- One plan at a time, in this order. Each is finished, tested and verified before the next begins.
- 100% free: no paid service, trial, credit, card or billing code.
- Commits carry the owner's name and email only, with no other author, tool line or session link.
- Never push to `main` or `frontend`, never force-push, never enable auto-merge, never start a workflow that writes live data, never commit price data.
- Workflow file changes go in their own last commit.
- Where a plan asks the owner to decide, its recommendation is taken and recorded here.

## Now

Plan 1, step 1 (setup).

## Done

- Work branch created from `origin/frontend`.

## Next

- Plan 1, step 1: create the React project, tests and code checks.

## Blocked or left for the owner

Nothing yet.
