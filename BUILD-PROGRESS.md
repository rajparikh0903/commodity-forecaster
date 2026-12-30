# Build progress

Read this file first. It is updated in every commit so that work can continue from Git alone.

| | Plan | Branch | Based on | State |
|---|---|---|---|---|
| 1 | `docs/frontend-plan.md` | `build/1-dashboard` | `origin/frontend` | Built, tested, pushed. [Draft pull request 2](https://github.com/rajparikh0903/commodity-forecaster/pull/2) |
| 2 | `docs/genai-assistant-plan.md` | `build/2-assistant` | finished branch 1 | Built, tested, pushed. [Draft pull request 3](https://github.com/rajparikh0903/commodity-forecaster/pull/3). AI scoring waits for the owner's key |
| 3 | `docs/more-commodities-plan.md` | `build/3-commodities` | finished branch 2 | Built, tested, pushed. [Draft pull request 4](https://github.com/rajparikh0903/commodity-forecaster/pull/4). Live checks, silver's trial and making it public wait for the owner |
| 3b | Silver switch-on (`trial: true`) | `build/4-silver-switch-on` | finished branch 3 | Built, tested with made-up prices. The trial itself waits for the owner |

## Rules for whoever continues

- One plan at a time, in this order. Each is finished, tested and verified before the next begins.
- 100% free: no paid service, trial, credit, card or billing code.
- Commits carry the owner's name and email only, with no other author, tool line or session link.
- Never push to `main` or `frontend`, never force-push, never enable auto-merge, never start a workflow that writes live data, never commit price data.
- Workflow file changes go in their own last commit.
- Where a plan asks the owner to decide, its recommendation is taken and recorded here.

## Now

`build/4-silver-switch-on`: the config commit, its checks and its draft pull request.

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

- Full set three times in a row, all passing each time: 378 Python, 84 unit and component, 98 browser tests, code rules, types, build and licences.
- Compared with the plan section by section. Open: 10 real AI questions with measured tokens, the AI scores, and the live checks of step 6. All need the owner.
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

## Plan 3, more commodities: what was done

| Stage | Result | Gold check |
|---|---|---|
| 1. Rename | `gold_close` is now `close`, `fetch_gold.py` is `fetch_prices.py`. The API also reads a database from before the rename. | Identical |
| 2. Config | `commodities.py` reads and checks `configs/commodities/*.yaml`. Every script needs `--commodity`; leaving it out is an error. The Docker image now also holds `commodities.py` and `configs/`, because the assistant needs the error limit. | Identical |
| 3. API | `/commodities`, and `commodity=` on `/forecast`, `/history` and `/monitoring`. Reads old and new databases. An unknown name is a 404 with the valid names. The assistant gives the same answers with silver in the database. | Identical |
| 4. Database | `predictions/create_log.py` brings all five log tables to the new format in one step, checks the row counts, and does nothing on a second run. `--undo` goes back. `scripts/try_migration.py state.zip` tries both on a copy. `backfill.py` and `fill_missing.py` are deleted, as the plan says. The dashboard and the assistant use `source` when the data has it. | Identical, also when the change comes after 5 days with the old code, and when it is undone again after 2 more days |
| 5. Daily run | Each commodity runs on its own: one that fails does not stop the others, and if all fail nothing is saved. First model by itself, days from the last 10 that were missed filled in as `late`, big moves confirmed by the fund, one issue per commodity that closes when the alarm ends, old ensemble files deleted. `tests/test_daily_run.py` runs the real flow three times for gold and a made-up silver. The change to `daily.yml` is in the branch's last commit. | Identical |
| 6. New commodity | `evaluation/check_commodity.py`: data, accuracy, range and suggested limits, before a commodity is switched on. Tested with made-up prices. **Not checked: that it gives section 3's figures for silver**, because Yahoo is blocked here. Switching silver on is in its own branch. | Not affected: no script of the daily run changed |
| 7. README | Silver's results beside gold's (figures from section 3 of the plan, not measured again), how to add a commodity, the change of the database and how to go back. Making silver public and removing the support for old databases wait for the trial. | Not affected |

**The gold check:** the code from before plan 3 (commit `8a7e15e`) and the new code run 8 daily runs in a row on the same prices, in throwaway folders: first model, ensemble, forecasts, scoring, both checks, a retrain. Every row of every table is then compared exactly. It uses the **made-up prices from `tests/conftest.py`**, because Yahoo is blocked here.

Choices made:

- **The plan's decisions follow its recommendations:** silver's main forecast is naive with the 80% range, limits 6% and 20%, the two one-time scripts are deleted, no past forecasts are made up for silver, and a big move that the fund confirms is accepted.
- `retrain_log` and `drift_log` get only the `commodity` column. The results and drifted inputs that the plan puts there are already in `retrain_result` and `drift_detail`, and each fact is stored once.
- When an alarm ends, one comment is added and the issue is closed. If nothing was checked that day, the issue stays open.
- The error alarm compares LightGBM and naive on the same days only, because a missed day can have a naive forecast alone.
- `late` days are not counted as live on the dashboard or by the assistant. Without `source` in the data, the date decides as before.
- `reset` now means an old model that could not be compared. A commodity's first model is saved as `first`.
- A first run on a fresh clone is now the daily flow itself, so the README's long list of steps is gone. `train_lgbm.py` and `set_champion.py` still work.
- The tests always start with gold alone, so they pass whatever runs live.
- The assistant still answers about gold only.

How it was verified:

- Full set three times in a row, all passing each time: 511 Python tests, 85 unit and component tests, 98 browser tests, plus code rules, types, build and the free-only check.
- Gold check after every stage, and once more with a made-up silver running beside gold: gold is identical.
- The live change was rehearsed: 5 days with the old code, then the new code; and once more with the undo and the old code again after it. Both identical to never having changed.
- All four combinations of API (`main` and this branch) and database (before and after the change) give the same forecasts, history and health. The only difference is the new `source` field.
- The built page was run against the real API code on a changed database: questions, advice refused, Gujarati, the limit of 5 a minute, no browser errors. All three screens looked at, at 375 and 1440px. Nothing visible changed.
- Compared with the plan line by line. Open points are the live checks listed below, and silver's figures from `check_commodity.py`.

Not tested: the live database, real prices, real GitHub issues, and the change to `daily.yml` in a real cloud run.

## Blocked or left for the owner

- Pushing works since 30 December 2026, about 19:45 UTC. Before that GitHub refused it (403).
- Blocked hosts: `commodity-forecaster-api.onrender.com`, Yahoo, FRED, `api.groq.com`, `api.fontshare.com`.

Plan 1:

1. Merge, and create the two services on Render from `render.yaml`. No payment card.
2. Check that the dashboard's address is the one in `ALLOWED_ORIGINS`, then run `npm run real-api` in `frontend/`.

Plan 2:

1. Read the three fixed lines in Hindi, Gujarati and Hinglish (see the choices above).
2. Read the 40 hidden answers once: `python evaluation/assistant/run.py hidden --answers`.
3. Merge. After the next daily run, start **copy old results** once: GitHub > Actions > copy old results > Run workflow. It saves a backup first.
4. On the live site, check the visitor header: ask six questions within a minute from one network. The sixth must be refused, and a phone on mobile data must still be answered.
5. Optional, for AI: a free Groq account **without a card**, Zero Data Retention on, the key in `.env`, then the scoring in `evaluation/assistant/run.py` (at least 3 days). Only if `run.py report` passes, put the key in Render and in GitHub's secrets as `GROQ_API_KEY`.

Plan 3:

1. After plans 1 and 2 are merged and one daily run is green: download `state.zip` from the Hugging Face dataset page and keep it.
2. On `build/3-commodities`, run `python scripts/try_migration.py state.zip`. Merge only if it ends with "All rows matched".
3. Merge, and start the daily run or wait for it. Gold's history must be the same as before, plus the new day.
4. Close the old "Model alarm" issue by hand. New ones name the commodity.

Silver:

1. On `build/4-silver-switch-on`, run `python evaluation/check_commodity.py --commodity silver`. The figures should be close to section 3 of the plan.
2. Merge only when the new API is live on Render and a daily run with plan 3 was green. The old API would show silver's price as gold's.
3. After 10 trading days: no failed run because of silver, a forecast and a range every day, and the first scored prices checked by hand. Then remove `trial: true` to make it public.
4. When the live database has been in the new format for a while, the API's support for old databases can be removed.

## Pull requests

Drafts, to `main`, in this order. Each one contains the one before it, so merge them in order.

1. `build/1-dashboard`: [pull request 2](https://github.com/rajparikh0903/commodity-forecaster/pull/2), open as a draft.

2. `build/2-assistant`: [pull request 3](https://github.com/rajparikh0903/commodity-forecaster/pull/3), open as a draft.

3. `build/3-commodities`: [pull request 4](https://github.com/rajparikh0903/commodity-forecaster/pull/4), open as a draft. **Merging it changes the live database at the next daily run.** Do the plan 3 steps above first.
