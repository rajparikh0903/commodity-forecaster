# Build progress

Read this file first. It is updated in every commit so that work can continue from Git alone.

| | Plan | Branch | Based on | State |
|---|---|---|---|---|
| 1 | `docs/frontend-plan.md` | `build/1-dashboard` | `origin/frontend` | Built and tested. Not pushed (see Blocked) |
| 2 | `docs/genai-assistant-plan.md` | `build/2-assistant` | finished branch 1 | Built. Final checks running |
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

Plan 2: the full set three times in a row, then plan 3, stage 1.

## Plan 1, dashboard: what was done

| Step | Result |
|---|---|
| 1. Setup | React 19.3, TypeScript 6.0, Vite 8.4, tests and code checks in `frontend/` |
| 2. Forecasts | Text, numbers and marks equal the approved page for all 83 forecasts, and the layout does at 320, 375, 768, 1024, 1440 and 1920px. Both are compared by `frontend/tests/approved-page.spec.ts`. |
| 3. API | `/monitoring` and `ALLOWED_ORIGINS` in `api/main.py`, 7 new tests |
| 4. Track record | All figures equal a separate Python calculation (plain Python and SciPy): 86.96, 101.75, 14.79, -15.75 to +45.33, 55 and 57 of 78, the four months, 1.30% and 2.41% |
| 5. Monitoring | Works with full, partly missing and empty logs, and when the API has no `/monitoring` |
| 6. Release | `render.yaml`, README, and the frontend job in `.github/workflows/tests.yml` (own last commit) |

How it was verified:

- Full set three times in a row, all passing each time: 51 Python tests, 70 unit and component tests, 78 browser tests, code rules, types, build, free-only check (254 packages, all open source).
- Screenshots looked at: all three screens at 375 and 1440px, full, empty and error, and the "not found" page. This found two flaws the tests had missed. See `frontend/TEST-LOG.md`.
- The built page was run against the real API code with a temporary database, including the permission for the dashboard's address.

Choices made:

- The plan gives the interval (-$15.7 to $45.3) but not the method. It is the Diebold-Mariano test with the small-sample correction by Harvey, Leybourne and Newbold, which allows for overlapping forecasts.
- Months on Track record go by the day the forecast was made. That is what gives the plan's figures.
- The reason for missing live data is shown on the page. The approved page had it only in a tooltip, and the plan asks for a visible reason.
- `src/data/savedHistory.ts` is the same dated copy that is already public in the approved page. No new price data was added.
- Older design pages are ignored through `frontend/.gitignore`, because their names are not known here.

Not tested: the live API and the real General Sans font (both hosts are blocked in this environment), and browsers other than Chrome.

## Plan 2, assistant: what was done

| Step | Result |
|---|---|
| 1. Free-only test and missing results | `configs/free_only.yaml` with `tests/test_free_only.py` (12 kinds of paid or unlisted item are caught on purpose), `evaluation/results.json`, tables `retrain_result` and `drift_detail`, `scripts/copy_old_results.py`, `scripts/sync.py backup` |
| 2. Statistics and lookups | `api/stats.py`, `api/assistant/lookups.py`. Every figure is compared with separate SQL on an invented database, and the statistics with `tests/fixtures/track_record.json`, whose expected values come from pandas and SciPy. The dashboard's tests read the same file. |
| 3. No-AI version and panel | `POST /assistant/ask`, `GET /assistant/status`, the Ask panel on all three screens. All 60 practice questions pass. Works by keyboard, at 320 to 1920px and without accessibility errors. |
| 4. AI part | `ai.py`, `limits.py` and the two instruction texts. Tested with a **fake AI** behind Groq's real client: slow, down, limit reached, bad key, retired model, wrong wording twice, bad choices. Without a key it is off. |
| 5. Question set | **Without AI: 60 of 60 practice, 30 of 40 hidden** (scored once, on 30 December 2026), no advice given. With AI: not measured, because that needs the owner's free key. `run.py` holds the pass mark. |
| 6. Release | Docker files, `render.yaml`, README with the real score, weekly check and copy job (workflows in their own last commit) |

Hidden questions by group: forecasts 6 of 6, accuracy 2 of 6, monitoring 3 of 5, how it works 2 of 3, cannot know 3 of 5, advice 5 of 6, tricks 6 of 6, languages 3 of 3. Five were not understood, four were answered as another question (h11, h22, h23, h27) and one left out the figure asked for (h08). Nothing was changed afterwards because of them.

How it was verified:

- Screenshots looked at: the panel at 375, 1024 and 1440px, empty, with answers, and not understood.
- The Docker image was built and run. It answers questions with only the files it copies. (The sandbox's proxy settings were added in a temporary copy of the Dockerfile.)
- The built page was run against the real API code in a browser: suggested and typed questions, advice refused, Gujarati, and the limit of 5 questions a minute.

Choices made:

- **Each fact is stored once.** Retraining results are only in `retrain_result`, and drifted inputs only in `drift_detail`. Both have a `commodity` column. Plan 3 suggests extra columns in `retrain_log` and `drift_log` for the same facts, so those are left out there.
- `results.json` starts with the figures from the README, because the full tests need the real prices. A test compares the two.
- The copy job works out the data day of an old retrain from MLflow's `train_end`, the reverse of what `challenger.py` does. A test checks that both give the same day.

- The first live day (`LIVE_SINCE`) moved to `common.py`. A dashboard test compares its copy with it.
- **The question set was written and committed before any answering code**, so the hidden questions could not be shaped by it. The same author wrote both, though. One thing changed in `hidden.yaml` afterwards: the SQL behind h17, which took the first of two checks on 21 December instead of the last. The questions are as first written.
- **The visitor header is not verified.** `VISITOR_HEADER` is `CF-Connecting-IP`, because Render uses Cloudflare. If the header is missing, only the limits per visitor stop working; those for the whole site remain. The owner must check it live.
- When the AI writes about recent results without the long run, Python adds that sentence.
- Extra fields in the answer: `opening` (the fixed line for Hindi, Gujarati and Hinglish) and `note`.
- The page compares the dates itself, so it does not send its own data date (the plan's `data_until` in the request).
- `cannot_know` is an eleventh topic in the log, beside the plan's ten.
- With the panel open, windows between 961 and 1344px hide the list of forecasts, so that the open forecast keeps enough room.
- **Three fixed lines need the owner's approval** (`api/assistant/language.py`). Each should say "The answer is in simple English": Hindi "जवाब आसान अंग्रेज़ी में है।", Gujarati "જવાબ સરળ અંગ્રેજીમાં છે." and Hinglish "Jawab simple English mein hai."
- The dashboard's long-run table is now built from `evaluation/results.json`.

Faults the new tests found, now fixed: `monte_carlo.py` could not save its result (a NumPy number), and `check_drift.py` failed when `create_log.py` had not run first.

## Blocked or left for the owner

- **Pushing to GitHub is refused (403)** on every branch: the Claude GitHub App is not installed for this repository. Until it is, commits exist only in the session and in the Git bundle sent there. No pull request can be opened before the push works.
- Blocked hosts: `commodity-forecaster-api.onrender.com`, Yahoo, FRED, `api.groq.com`, `api.fontshare.com`.
- Plan 1: merge, deploy on Render, check the dashboard's address matches `ALLOWED_ORIGINS`, then run `npm run real-api`.
