# Phase 8 plan: remove hardcoded gold, add silver through config

**Status:** version 2, waiting for approval. No project code has been changed.
**Date:** 30 December 2026
**Covers:** the first two items of Phase 8 in the README. Crude oil is only prepared for (section 13).
**New in version 2:** the flaws found in version 1 are fixed, and the recommended additions are in. Section 16 lists each one.

> **Strict requirement: this project must be 100% free.** Do not use or implement any paid feature, service, API, model, tool or integration, even when the paid option is better. No paid dependencies, subscriptions, pay-as-you-go services or hidden costs. Every feature must work with free resources only. Section 17 has the details, and it overrides everything else in this plan.

## 1. Summary

**The goal:** adding a commodity is one new file in `configs/commodities/`, plus one line in `configs/settings.yaml`. No Python file changes in that commit.

**What I found:**

1. **Silver already runs through today's code.** I put silver prices into a scratch copy of the project and every step worked. The work is separating the two commodities safely, not building new models.
2. **LightGBM is bad at silver.** From 2012 to 2026 its error is 8.4% larger than "the price stays the same", and it won only 1 of 15 years. It should not be silver's main forecast.
3. **The 80% price range works for silver.** It held 78.7% of the time and beats simpler ranges, though not by much. This is the useful part of a silver forecast.
4. **Gold's limits do not fit silver.** The 3% error limit would be broken on 49% of days, and the 10% daily jump check would have stopped silver on 74 days since 2012.
5. **Extra inputs do not help.** Gold's moves, the gold/silver ratio and copper were all tested, and none is proven better.
6. **The biggest risk is silent mixing, not crashes.** Five log tables and several queries have no idea which commodity a row belongs to. The live API would show silver's price as gold's.

**The approach:** seven stages. Gold is the only commodity until stage 6. Silver then runs as a hidden trial, and becomes public in stage 7 when you approve it.

## 2. How this was checked

| Check | How |
|---|---|
| Where gold is hardcoded | Read every Python, YAML and Docker file, then searched for `gold` |
| Does silver run? | Unchanged scratch copy of the pipeline, with silver prices in place of `gold.csv` |
| Accuracy and range | Same yearly walk-forward as `evaluation/`, 2012 to 18 December 2026 |
| When to retrain silver | The project's own `evaluation/retraining.py`, run on silver |
| Is the test setup right? | It gives the README's gold numbers again: LightGBM -4.5%, ensemble +0.4%, range 79.6% |
| Database change and undo | Run on a copy of your local database and on one built by the current code |
| Deleting old models | Run in a scratch copy, then forecast again there and in a moved folder |
| Live API | Read `/openapi.json`, `/forecast`, `/history` and `/health` on Render |

**Edge** below means how much smaller the average error is than the naive forecast's. Above 0 is better than naive.

**Not tested yet:** the change on the live cloud data (stage 4 does this first), late forecasts, and the new alarm messages.

## 3. What the silver tests showed

### Accuracy

| | Gold | Silver |
|---|---|---|
| LightGBM edge, 2012 to 2026 | -4.5% | **-8.4%** |
| LightGBM edge, 2024 to 2026 | +2.1% | **-5.4%** |
| LightGBM, years won | 3 of 15 | **1 of 15** |
| Ensemble edge, 2012 to 2026 | +0.4% | -0.1% |
| Ensemble edge, 2024 to 2026 | +1.8% | +0.3% |
| Ensemble beats naive in redrawn histories, 2012 to 2026 | 88% | 33% |

The ensemble's +0.3% on silver since 2024 is the same as a model that only knows the average past move. It comes from the rising price, not from the inputs.

This fits the research. Escribano and Granger (1998) could beat a random walk for silver only on the data used to build the model, not on later data.

### Is the 80% range better than something simpler?

The score counts both the width and the misses, so lower is better. The last column is the share of redrawn histories where the range in use beats that row.

| Silver range | Held | Average width | Score | Range in use is better in |
|---|---|---|---|---|
| **In use** (ensemble, volatility model) | 78.7% | ±4.95% | 15.62 | |
| Same width, centred on today's price | 78.6% | ±4.96% | 15.64 | 69% |
| Fixed width | 78.8% | ±4.88% | 15.98 | 96% |
| Width from 60-day volatility | 78.7% | ±5.34% | 16.09 | 100% |
| Width from 20-day volatility | 79.4% | ±5.45% | 16.21 | 100% |

- The range is worth keeping, but it beats a fixed width by only about 2%.
- Centring it on today's price is about as good, so it fits next to a naive main forecast.
- On gold it beats a fixed width in 85% of redrawn histories, which is not proof.

### Would silver need its own inputs?

Each row adds inputs to the current 12. "Better than now" is the share of 10,000 redrawn histories where the new set wins. The project's own bar for proof is 95%.

| Inputs | Ensemble edge | Better than now | LightGBM edge | Better than now |
|---|---|---|---|---|
| **The 12 used now** | -0.11% | | -8.4% | |
| + gold's 1, 5 and 20-day moves | -0.23% | 8% | -8.9% | 25% |
| + gold/silver ratio | +0.06% | 89% | -9.6% | 16% |
| + copper's moves | -0.12% | 45% | -9.6% | 5% |
| + all of these | -0.18% | 33% | -9.4% | 19% |
| without USD/INR | -0.11% | 47% | -8.4% | 46% |

The ratio comes closest, but it gains 0.17 points, makes LightGBM worse, and was the best of five tries. **Keep the same 12 inputs for both.**

### When should silver retrain?

`evaluation/retraining.py` on silver, with the 6% error limit from below. A new model only takes over if it beats the old one and naive, as in the live system.

| Rule | Edge over naive | Retrains |
|---|---|---|
| Never | -33.8% | 0 |
| Monthly | -8.0% | 179 |
| On drift, at least 20 trading days apart | **-12.3%** | 38 |
| On error, at least 20 trading days apart | -8.2% | 151 |
| On drift or error, at least 20 trading days apart (**used for gold now**) | -7.9% | 159 |

- **Keep today's rule for silver.** It is as good as monthly, and no alarm is proven better.
- **Do not switch to drift alone.** The README calls it the most promising rule for gold. On silver it beats monthly in only 1% of redrawn histories.
- Retraining matters more for silver than for gold, but no rule makes LightGBM beat naive.

### Which limits does silver need?

Silver moves about twice as much as gold: its average 5-day move since 2012 is 3.2%, against 1.8%.

**Error limit** (`retrain_threshold`), share of days LightGBM's 20-day error is above it:

| Limit | Gold | Silver |
|---|---|---|
| 3% (now) | 7.7% | 48.7% |
| 5% | 1.2% | 12.0% |
| **6%** | 0.5% | **8.2%** |
| 7% | 0.1% | 5.6% |

6% gives silver about the same rate that 3% gives gold. The other half of the alarm, "worse than naive", is on for 64% of silver days whatever the limit. Section 8 deals with that.

**Jump check** (stops the run when a price in the newest 10 rows moved too much):

| Limit | Silver days over it since 2012 | Days the run would be stopped |
|---|---|---|
| 10% (now) | 8 | 74 |
| 15% | 1 | 10 |
| **20%** | 1 | 10 |
| 30% | 1 | 10 |

The last one is real: on 30 January 2026 silver fell 31%. Gold fell 10.8% the same day, so **today's check would have stopped gold too, for 10 trading days**.

**Can a second price confirm a real move?** I compared big futures moves with the matching fund, SLV for silver and GLD for gold. A move counts as confirmed when the fund went the same way by at least half as much.

| | Moves checked | Confirmed |
|---|---|---|
| Silver, above 10%, since 2006 | 15 | 12 |
| Gold, above 7%, since 2004 | 5 | 4 |
| 30 January 2026, both metals | 2 | 2 |

With the 20% and 10% limits, every stop since 2012 would have been cleared automatically.

**Drift limit:** no change. The drift alarm is on for 7.4% of silver days and 6.7% of gold days.

## 4. What to add and what to leave out

### Add: needed for two commodities

| What | Why |
|---|---|
| `commodities.py`, which reads and checks the config files | One place that knows every name, table and limit |
| `--commodity` on every script that works on one commodity, with no default | Forgetting it gives an error, not a silent gold run |
| `commodity` column in the five log tables | Needed to keep both histories apart |
| Per-commodity limits: `max_daily_move`, `retrain_threshold` | Section 3 |
| `main_model` | Silver's main forecast should not be LightGBM |
| `commodities` table in the database | The API learns names and units without config files in its image |
| Automatic first model | Today a new commodity crashes, because no champion exists |
| One failing commodity does not stop the other | A bad silver price must not cost gold a day |

### Add: improvements

| What | Why |
|---|---|
| Live or backtest, and model version, for every forecast | The dashboard guesses "live" from a fixed date, which would be wrong for silver |
| Drifted inputs and champion/challenger errors in the logs | `frontend-plan.md` says they cannot be shown because they are not saved |
| Big moves checked against a fund | A real crash no longer stops forecasts |
| Late forecasts for missed days | A stopped day no longer leaves a hole |
| Alarm messages only when an alarm starts or ends | An alarm that is always on is ignored |
| Forecast age in `/forecast` | An old silver forecast must not look current |
| Hidden trial for a new commodity | Problems are found before visitors see them |
| `evaluation/check_commodity.py` | Repeats section 3's tests for any commodity and suggests its limits |
| Old ensemble versions deleted | Saved data stops growing without limit |

### Leave out

| What | Why not |
|---|---|
| Gold, ratio or copper inputs for silver | Tested, not proven |
| Solar and industrial demand | The World Silver Survey is yearly. A 5-day forecast cannot use it. |
| A different feature list per commodity | Nothing needs it yet, and it doubles the testing |
| One model trained on both metals | Not tested. It would tie the two together, so a silver problem could change gold's forecast. |
| News sentiment, deep learning, new model types | None fixes a known problem, and other models gave no gain on gold |
| A database file per commodity | More files to move and sync, and comparing commodities gets harder |
| Classes or plugins for each commodity | Config values are enough for two similar metals |
| Made-up past forecasts for silver in `prediction_log` | They would look like live results. Silver starts empty and says so. |
| Running commodities in parallel | DuckDB allows one writing process, and the whole flow takes 39 seconds today |
| Prices in rupees, dashboard commodity picker | Dashboard work. This plan only gives it the data. |
| Any paid price data, storage, hosting, AI model or alert service | Forbidden by section 17, even as a fallback |

### Remove

| What | Why |
|---|---|
| `models:` in the commodity files | No code reads it |
| `forecast.horizon_days` in `settings.yaml` | No code reads it. The real value is in `common.py`. |
| `predictions/backfill.py`, `predictions/fill_missing.py` | One-time gold scripts with fixed dates. Remove them **after** stage 4, because their dates say which old forecasts are backtests. Git keeps them. |
| `COMMODITY`, `MODEL_NAME`, `ENSEMBLE_NAME`, `VOLATILITY_NAME` in `common.py` | They are the hardcoded gold |

## 5. Where gold is hardcoded today

| Kind | Where | Fix |
|---|---|---|
| Name and model names | `common.py`, used by 6 scripts and the API | `commodities.py` |
| Ticker and file | `ingestion/fetch_gold.py` | Becomes `fetch_prices.py` |
| Column `gold_close` | 11 scripts and 3 test files | Becomes `close` |
| Tables `gold_daily`, `gold_features` | 11 scripts and 3 test files | Name comes from the commodity |
| 10% jump limit | `build_dataset.py` | Commodity config |
| 3% error limit | `settings.yaml`, read by `check_error.py`, `evaluation/retraining.py` and `tests/test_retraining.py` | Commodity config |
| Logs without a commodity | `prediction_log`, `forecast_range`, `retrain_log`, `monitor_log`, `drift_log` | New column |
| Report file | `monitoring/reports/drift_latest.html` | `drift_gold.html`, `drift_silver.html` |
| Flow | `daily_ingest.py`: one gold path | Loop over the active commodities |

### Places that would mix data without any error

These matter most. Each one keeps working with two commodities and gives a wrong answer:

| Where | What would happen |
|---|---|
| `prediction_log` key is `(made_on, model)` | Silver's forecast **replaces** gold's for the same day |
| `make_forecast.py`, past errors for the range | Silver's range is calculated from gold's errors |
| `fill_actuals.py` | Gold forecasts are scored with silver prices |
| `check_error.py` | The 20-day error averages both metals |
| `retrain_if_needed.py`, last retrain | A gold retrain blocks silver for 20 days |
| `train_ensemble.py`, row count | Gold's rows make silver look ready |
| `scoreboard.py` | Dollar errors on $3,500 gold and $40 silver are averaged |
| `/forecast` | One metal's price overwrites the other's |
| `/history` | The approved Forecasts page would draw both metals as one line |

## 6. Design

### Config

`configs/commodities/silver.yaml`:

```yaml
name: silver
display_name: Silver
ticker: "SI=F"             # COMDEX silver futures on Yahoo Finance
check_ticker: "SLV"        # fund used to confirm a very big move
currency: USD
unit: troy ounce
main_model: naive          # LightGBM lost to naive in 14 of 15 years
max_daily_move: 0.20       # a bigger move must be confirmed
retrain_threshold: 0.06    # alarm when the 20-day error goes above 6%
accepted_moves: []         # days approved by hand, e.g. [2026-01-30]
trial: true                # runs every day, but hidden. Remove to make it public.
```

`gold.yaml` gets the same fields with today's values: `lgbm`, `0.10`, `0.03`, `GLD`, and no `trial`.

`settings.yaml` keeps everything shared (windows, drift limit, 20-day wait, ensemble settings). `active_commodities` is finally read, and lists what runs each day. The first name in it is the API's default.

### `commodities.py`

```python
@dataclass(frozen=True)
class Commodity:
    name: str
    display_name: str
    ticker: str
    check_ticker: str
    currency: str
    unit: str
    main_model: str
    max_daily_move: float
    retrain_threshold: float
    accepted_moves: tuple = ()
    trial: bool = False

    # built from the name: daily_table, features_table, raw_path,
    # model_name, ensemble_name, volatility_name

def load(name): ...       # read and check one file
def active(): ...         # every commodity in settings.yaml, in order
def arguments(text): ...  # command line parser with a required --commodity
```

- **Checks on loading:** a missing or unknown field, a limit outside 0 to 1, a `main_model` that does not exist, or a name that differs from the file name stops with a clear message.
- **Names:** only `a-z`, `0-9` and `_`, because the name becomes a table name. `usdinr` and `fred` are refused, because those files already exist in `data/raw/`.
- **`common.py` stays** for what is the same everywhere: horizon, input lists, paths. It must not read config files, because the API image contains only `common.py` and `api/`.

Gold's model names come out exactly as now (`gold_5d`, `gold_5d_ensemble`, `gold_5d_volatility`), so its trained models keep working.

### Database

Two kinds of tables, handled differently:

| Tables | Choice | Why |
|---|---|---|
| Prices and features | One pair per commodity: `gold_daily`, `silver_daily` | They are rebuilt every day. A failed silver build cannot touch gold, and no query can forget a filter. |
| Logs | One shared table with a `commodity` column | They grow over time, and the API and the assistant need to compare commodities |

`gold_close` becomes `close`. That needs no migration, because both tables are rebuilt on each run.

**The logs do need one.** The tables are rebuilt anyway to change their key, so all new columns go in at the same time:

| Table | Key | New columns |
|---|---|---|
| `prediction_log` | commodity, made_on, model | `source` (`live`, `late` or `backtest`), `model_version` |
| `forecast_range` | commodity, made_on, model | none (it already has `source`) |
| `retrain_log` | none | `outcome`, `new_error`, `old_error`, `naive_error` |
| `monitor_log` | none | none |
| `drift_log` | none | `drifted_inputs` (list of names) |

- **Old rows:** the commodity is `gold`. Forecasts made before 18 December 2026 are `backtest`, the same date the dashboard uses. What was never saved stays empty.
- **How:** for each table, in one transaction, create the new one, copy the rows, compare the counts, then swap. A second run changes nothing.
- **All five tables move into `predictions/create_log.py`,** and every `INSERT` names its columns, so a later column cannot shift the values.
- **`challenger.py` writes `retrain_log` itself,** because it knows the errors. A challenger you run by hand then also starts the 20-day wait.

**Undo.** `create_log.py --undo` turns the tables back into the old format and keeps every gold forecast, including new ones. It first saves the other commodities' rows and the extra columns to a file.

I tested both directions. All rows matched, the undo gave the old format back exactly, a gold forecast added in between was kept, and an old-style `INSERT` worked again.

The word `gold` stays in this one place, because every old row is gold.

The same script updates the `commodities` table from the config: name, display name, unit, currency, main model, order, `trial` and `active`. A commodity taken off the list becomes inactive and is not deleted, so its history can still be read.

### Daily flow

```
USD/INR and FRED, once            a failure here stops everything, as today
create_log                        logs and commodities table
for each active commodity:        a failure here skips to the next commodity
    fetch_prices -> build_dataset -> build_features
    challenger --if-missing       first model, only when there is none
    train_ensemble                only when missing or out of date
    make_forecast -> fill_actuals
    check_error -> check_drift -> retrain_if_needed -> notify
delete old ensemble versions
```

**When silver fails and gold works,** gold must be saved and you must still get an email:

- The flow notes the failed names in `$GITHUB_OUTPUT` and finishes normally.
- "Save the data" runs.
- A last step fails the job if any name was noted, so GitHub emails you.
- If **every** commodity fails, the run fails before saving, as today.

**First model.** `challenger.py` needs an existing champion today. With none, it will train one, make it champion and write the day to `retrain_log`, so a drift alarm cannot retrain it the same day.

**Download window.** `fetch_gold.py` downloads the last 5 days again, but the jump check looks at 10 trading days. A wrong Yahoo price could be corrected at the source and still block the run. The window becomes 20 calendar days.

**Big moves.** When a price in the newest 10 rows moved more than `max_daily_move`:

1. `fetch_prices.py` also downloads the fund for those days.
2. If the fund moved the same way by at least half as much, the move is accepted and printed in the log.
3. If not, the commodity stops, unless the date is in `accepted_moves`.

Both prices come from Yahoo, so this catches a wrong price for one ticker, not a fault at Yahoo itself.

**Missed days.** `make_forecast.py` also looks for days in the last 10 without a forecast and fills them, with three rules:

- A model is used only if everything it learned from was known on that day. Its `train_end` tag shows this. Otherwise only the naive forecast is saved.
- They are marked `late`, and have no price range.
- They are shown and scored, but do not count for the ensemble's 120-day trial.

**Old models.** Each ensemble training adds about 23 MB on disk and 3.4 MB to the uploaded archive. Keep the newest 3 versions of each ensemble and volatility model. Deleting a version in MLflow does not delete its files, so the script removes those too. In the test, forecasts were the same afterwards.

### API

| Address | Change |
|---|---|
| `/commodities` | **New.** Name, display name, unit, currency and main model. Leaves out trials unless `?trial=true`. |
| `/forecast?commodity=silver` | Without `commodity` it returns the first active one, so today's page keeps working. Adds `main_model`, `unit`, `currency`, `days_old`, `stale` and `trial`. |
| `/history?commodity=silver` | Same rule. Never mixes two commodities. Adds `source`. |
| `/health` | Keeps its fields for the oldest public commodity and adds one entry per commodity. A trial or inactive commodity never makes it `stale`. |

An unknown name returns 404 with the valid names. An inactive commodity still answers, marked `stale`. `/monitoring`, planned in `frontend-plan.md`, takes `commodity` from the start and can now include the drifted inputs and the retraining results.

"Hidden" means not listed. Anyone who types `commodity=silver` can read the trial, and the answer says `"trial": true`.

### Checking a new commodity

`python evaluation/check_commodity.py --commodity silver` repeats section 3 and prints:

1. **Data:** first day, gaps, prices at or below zero, and the biggest moves with the fund's move beside them.
2. **Accuracy:** each model against naive, by year and in redrawn histories.
3. **Range:** how often it held, against a fixed width.
4. **Suggested limits,** with the table behind them:
   - `retrain_threshold`: the lowest whole percent that is exceeded on at most 10% of days.
   - `max_daily_move`: the lowest of 10, 15, 20 and 30% exceeded on at most one day since 2006. If none fits, it says so and suggests nothing.

These rules give 3% and 10% for gold, and 6% and 20% for silver. The script needs only a config file, so it runs **before** a commodity is switched on, and it never writes to the logs.

## 7. Order of release

The API and the daily run are deployed separately, so for a while they will not match:

| API | Database | Result |
|---|---|---|
| Old | New, gold only | Works |
| Old | New, with silver | **Wrong:** silver's price can be shown as gold's |
| New | Old | **Error 500:** the missing column raises an error `api/main.py` does not catch |

So the new API must read both database versions, and it must be live **before** silver is switched on.

**Render is behind.** The live API does not return the price range or accept `model=ensemble`, although that code has been on `main` since 29 December. Find out why before stage 3: automatic deploys may be off, or a deploy may have failed.

## 8. Alarm messages

`notify.py` opens an issue only if no issue labelled `alarm` is open. One has been open since 21 December, so **any alarm since then was only printed in the log, not sent**, and a silver alarm would be hidden too.

An alarm is on for 64% of gold days and 68% of silver days. Asking for a 10% worse error than naive still leaves silver's error alarm on for 38% of days. So the change is in the message, not the rule:

| Situation | What happens |
|---|---|
| Alarm on, no open issue for this commodity | Open "Model alarm: Silver" |
| Alarm on, issue already open | Nothing |
| Alarm off, issue open | Add a comment that it ended, and close the issue |

In the past this would have been about 9 issues a year for each metal. The title names the commodity, so gold and silver never hide each other. When the retraining rule fires, the message says whether a new model took over.

Close the current "Model alarm" issue by hand after stage 5.

## 9. Stages

You make every commit and push. Each stage is its own commit and leaves the project working. **No stage is finished if it adds any cost** (section 17).

**The gold check, after every stage from 1 to 6:** run the old and the new code on the same saved data and compare gold's features, forecasts, range and alarms. They must match to the last digit. Where a stage changes something on purpose, the difference is listed and nothing else may differ.

### Stage 1: rename

- `gold_close` becomes `close`, and `fetch_gold.py` becomes `fetch_prices.py`.
- Add `tests/test_free_only.py` (section 17), so every later stage is checked.
- No other change. Table names stay.

**Done when:** all tests and the gold check pass, including the free-only test.

### Stage 2: config

- Add `commodities.py`, the new fields in `gold.yaml`, and `--commodity`.
- Take table names, model names and both limits from the commodity, including in `evaluation/retraining.py` and its test.
- Remove the unused settings. `COMMODITY` stays in `common.py` until stage 3, because the API uses it.
- In `frontend-plan.md`, test L13 compares the dashboard's settings with `settings.yaml`. The 3% limit must now be compared with `gold.yaml`.

**Done when:** all tests and the gold check pass.

### Stage 3: API that reads both databases

- Everything in section 6 under API. New fields stay empty when the database does not have them yet.
- With an old database, treat every row as gold.
- Fix the Render deploy problem and release.

**Done when:** the live API returns the price range, and the approved Forecasts page works against it.

### Stage 4: database change

1. Write the change, the undo, and `scripts/try_migration.py`.
2. **Download `state.zip` from the Hugging Face dataset page and keep it.** It holds the live forecasts. The database on your PC stops at 18 December.
3. Run `python scripts/try_migration.py state.zip`. It works on a temporary copy, does the change and the undo, and prints the row counts and any difference.
4. Only if that is clean: commit, push and run the daily workflow once.
5. Remove `backfill.py` and `fill_missing.py`.

**Done when:** gold's row count is the old number plus that day's, and the live API shows the same history as before.

### Stage 5: flow for several commodities

- Loop, separate failures, first model, alarm messages, big moves, missed days, 20-day window, old models.
- Change `daily.yml` as described in section 6.

**Done when:** tests with two made-up commodities pass, and a cloud run with gold only is green.

### Stage 6: silver as a hidden trial

1. Add `evaluation/check_commodity.py` and run it for silver. It must agree with section 3. Commit it.
2. In a **separate** commit, add `silver.yaml` with `trial: true`, and add `silver` to `active_commodities`.
3. Let it run for 10 trading days.

**Done when:** the second commit has no Python file, and all of these hold after 10 trading days:

- No failed run caused by silver
- A forecast and a range for every trading day
- The first forecasts are scored with the right silver price, checked by hand
- Gold passes the gold check with silver switched on

Accuracy is **not** on this list. Ten days cannot show it.

### Stage 7: silver public, and the README

- Remove `trial: true`, after your approval.
- README: silver results beside gold, the retraining result on silver, new commands, "how to add a commodity", Phase 8 ticks.
- Remove the old-database support from the API.

**Done when:** a reader can see that silver's LightGBM is worse than naive without looking for it.

## 10. File by file

| File | Stage | Change |
|---|---|---|
| `commodities.py` | 2 | New |
| `common.py` | 2, 3 | Lose the four gold names |
| `configs/settings.yaml` | 2, 6 | Remove `horizon_days` and `retrain_threshold`, then add silver |
| `configs/commodities/gold.yaml` | 2 | New fields, remove `models` |
| `configs/commodities/silver.yaml` | 6, 7 | From the example file, then lose `trial` |
| `ingestion/fetch_gold.py` to `fetch_prices.py` | 1, 2, 5 | Rename, config, then the 20-day window and the fund |
| `ingestion/build_dataset.py` | 1, 2, 5 | `close`, names and limit, then the big-move rule |
| `features/build_features.py` | 1, 2 | `close`, names |
| `training/train_lgbm.py`, `train_baselines.py` | 1, 2 | `close`, names |
| `training/challenger.py` | 1, 2, 4, 5 | `close`, names, writes `retrain_log`, then the first model |
| `training/train_ensemble.py` | 1, 2, 4 | `close`, names, then the filter on the row count and the insert |
| `training/ensemble.py` | 1 | One comment |
| `training/delete_old_models.py` | 5 | New |
| `predictions/create_log.py` | 4 | All log tables, change, undo, `commodities` table |
| `predictions/make_forecast.py` | 1, 2, 4, 5 | `close`, names, filters and new columns, then missed days |
| `predictions/fill_actuals.py` | 1, 2, 4 | `close`, names, filters |
| `predictions/scoreboard.py` | 2, 4 | One commodity, live rows for the trial, ensemble compared with `main_model` |
| `predictions/backfill.py`, `fill_missing.py` | 1, 4 | `close`, then delete |
| `monitoring/check_error.py`, `retrain_if_needed.py` | 2, 4 | Names and limits, then filters |
| `monitoring/check_drift.py` | 2, 4 | Names, then the drifted inputs, which Evidently already reports |
| `monitoring/notify.py` | 2, 4, 5 | Names, filters, then the rules in section 8 |
| `registry/set_champion.py` | 2 | `--commodity` |
| `evaluation/walk_forward.py`, `monte_carlo.py`, `sensitivity.py` | 1, 2 | `close`, `--commodity` through the shared options |
| `evaluation/retraining.py` | 1, 2 | The same, plus the error limit |
| `evaluation/check_commodity.py` | 6 | New |
| `scripts/try_migration.py` | 4 | New |
| `pipelines/daily_ingest.py` | 1, 2, 5 | New script name, pass the commodity, then the loop |
| `.github/workflows/daily.yml` | 5 | Final step that reports failures |
| `api/main.py` | 3, 7 | Section 6, then lose the old-database support |
| `docs/frontend-plan.md` | 2, 4 | L13, then use `source` instead of the fixed date |
| `tests/test_free_only.py` | 1 | New, section 17 |
| `tests/` | all | Section 11 |
| `README.md` | 1, 2, 7 | Commands, then results |

No change: `fetch_usdinr.py`, `fetch_fred.py`, `splits.py`, `scripts/state.py`, `scripts/sync.py`, `api/cloud.py`, Docker and `render.yaml`. `scripts/state.py` already packs whole folders, so silver's data and models are included.

## 11. Tests

There are 45 tests now. `conftest.py` copies the project's code by a fixed list, so `commodities.py` must be added there. It also gets a second made-up commodity with clearly different prices.

| New test | Protects against |
|---|---|
| Full loop for two commodities. Gold's rows are identical with and without silver. | Any mixing |
| Same day and model saved for both | The old key |
| Database change: rows kept, second run changes nothing, missing tables are fine | Losing live history |
| Undo: old format back, new gold forecasts kept, other rows saved to a file | An undo that loses data |
| Silver's range uses only silver's past errors | Wrong range |
| A gold retrain does not start silver's 20-day wait | Shared `retrain_log` |
| Silver fails: gold's forecast is saved and the failure is reported | One bad price costing both |
| No champion: the first model is trained and used | Crash on a new commodity |
| Big move: fund agrees, fund disagrees, fund has no data, date approved by hand | The 30 January case, and a wrong price getting through |
| Missed day: filled as `late`, and a model that knew later prices is not used | Forecasts that saw the future |
| Alarm messages: starts, stays on, ends, and two commodities at once | The 21 December case |
| Old models: newest 3 and the champion stay, forecasts are unchanged | Deleting a model in use |
| Bad config: unknown field, wrong name, bad limit | Typing mistakes |
| Leaving out `--commodity` is an error | Silent gold runs |
| API: default, silver, trial, inactive, stale, unknown name, old database | Section 7 |
| `check_commodity.py` leaves the database alone and suggests limits | Trust in the suggested limits |
| No `"gold"` as a value in Python code outside the database change and tests | Gold coming back |
| Free-only: hosting plan, runners, packages and outside addresses | Paid services getting in |

Only the full-loop test trains models for two commodities. The rest use small tables. Alarm tests replace the GitHub call, so no test can open a real issue.

## 12. How this can go wrong

| Risk | What we do about it |
|---|---|
| Live forecast history is lost in the database change | Trial run on the real `state.zip`, one transaction, counts compared, a tested undo and a saved copy |
| Gold's forecasts change by accident | The gold check after every stage |
| Data is mixed without an error | Section 5 list, plus the "with and without silver" test |
| Old API shows silver as gold | Stage 3 is live before stage 6 |
| Yahoo has a wrong silver price | Jump check, fund check, 20-day window |
| A fault at Yahoo changes both the futures and the fund | Not covered. No free source outside Yahoo was tested. |
| `SI=F` joins one futures contract to the next | Same as gold today. How much this affects silver was not measured. |
| People read silver's forecast as useful | `main_model: naive`, the range shown first, and the results in the README |
| A free service ends or starts charging | The feature stops and is reported. It never moves to a paid plan (section 17). |
| The plan grows too big | Stages 1 to 4 are useful alone. Every improvement in stage 5 can be left out without breaking the rest. |
| The cloud run takes too long | The flow takes 39 seconds today, and the limit is 30 minutes |

**To undo:**

| When | How |
|---|---|
| Stages 1 to 3 | Revert the commit |
| Stage 4 or 5 | Switch off the daily workflow. In a fresh clone, run `scripts/sync.py download`, `create_log.py --undo` and `scripts/sync.py upload`. Revert the commit and switch the workflow on. Gold's new forecasts are kept. |
| Stage 6 or 7 | Remove silver from `active_commodities`. Its history stays readable. |

## 13. What silver proves, and crude oil

**Silver is weak proof that the system works for any commodity.** Its daily moves have a correlation of 0.79 with gold's, and it trades on the same exchange, days and currency. It tests the plumbing, not the idea. The README should say this.

Crude oil is the real test, and it is not part of this plan:

- **Crude closed below zero once** (April 2020). The price check would stop the run, and percentage moves make no sense there. It will need a start date or a special rule.
- It moved more than 10% on 46 other days since 2000, and more than 30% on two, so no limit in the list fits it.
- Its drivers differ more from gold's, so the "same 12 inputs" choice must be tested again.

Nothing should be built for crude now. Running `check_commodity.py` on it at the end of stage 6 is a cheap way to see how far the design reaches.

## 14. Limits of these tests

- One price history per metal, and the input sets were compared on the same years they are scored on.
- The 6% and 20% limits, and the rules that suggest them, were chosen from the past. Silver was much calmer before 2025 than in 2026.
- The fund check was tried on 20 big moves, and its "half as much" rule was not fixed beforehand.
- The backtests use final FRED values. Live values arrive late, as the README explains for gold.
- Silver has no live record yet. Its first scored forecast comes 5 trading days after the start, and its 120-day ensemble trial takes about six months.

## 15. Decisions for you

| # | Question | Recommendation |
|---|---|---|
| 1 | When to do this? Your order puts the dashboard and assistant first. | **Stages 1 to 4 before the `/monitoring` address and the assistant.** Both read the log tables, so they would otherwise be written twice. The rest can wait. |
| 2 | Silver's main forecast? | **Naive, shown with the 80% range.** LightGBM still runs, so the monitoring loop has something to watch. |
| 3 | Silver's limits? | **6% error and 20% daily move** |
| 4 | Delete the two one-time scripts? | **Yes,** after stage 4. Git keeps them. |
| 5 | Fill in past silver forecasts? | **No.** Start with an empty, honest record. |
| 6 | Accept a big move without asking you when the fund confirms it? | **Yes.** Otherwise a real crash stops forecasts on the days people care about most. |

## 16. What changed from version 1

| Flaw in version 1 | Fix | Where |
|---|---|---|
| The database change was never tried on the live data | `try_migration.py` on the real `state.zip` first | Stage 4 |
| Undoing it lost new forecasts | `--undo`, tested | Sections 6 and 12 |
| Silver's alarm would be on two days in three | Messages only when an alarm starts or ends | Section 8 |
| A real crash stopped forecasts until you acted | Fund check, and late forecasts for missed days | Section 6 |
| Two files that use the 3% limit were missed, and a planned dashboard test | Added | Section 5, stage 2 |
| Switching silver off hid its history | Inactive commodities still answer | Section 6 |
| Saved models grow without limit | Keep the newest 3 | Section 6 |
| Retraining was not tested on silver | Tested: today's rule fits, drift alone does not | Section 3 |
| Stage 1 was too big | Split into rename and config | Section 9 |
| Silver was treated as proof that any commodity works | Said plainly, crude oil is the real test | Section 13 |
| The range was called useful without a comparison | Tested against four simpler ranges | Section 3 |
| Nothing said the project must stay free | Strict requirement, with a test | Section 17 |

Added: live or backtest and model version for every forecast, drifted inputs, retraining results, the fund check, `check_commodity.py`, the hidden trial, the forecast's age, and deleting old models.

## 17. Strict requirement: 100% free

This is a hard rule for the whole project, not a preference. It is the same rule as in section 12 of `frontend-plan.md`.

### Never allowed

- Paid services, APIs, AI models, tools, data, templates or integrations
- Subscriptions, pay-as-you-go plans and paid upgrades
- Free trials, or free credits that run out and then charge
- Any service that needs a payment card, even if it says it is free
- Billing or payment code of any kind

**If something cannot be done for free, it is left out and reported.** It is never built with a paid service "for now", and a paid option being better is not a reason to use it.

### Is everything free today? Yes

Checked on 30 December 2026. Nothing has to be replaced.

| Part | Why it is free | When the free limit is reached |
|---|---|---|
| All 271 installed Python packages | Open-source licences | No limit |
| MLflow, Prefect, Evidently, DuckDB | Run by us, not on their paid clouds | No limit |
| Prices for gold, silver, SLV and GLD (`yfinance`) | No fee and no account | Requests are refused, and the saved data stays |
| FRED data | Free key | The same |
| GitHub, GitHub Actions and alarm issues | Free for public repositories on standard runners | No minute limit |
| Hugging Face dataset | 100 GB of private storage on a free account | About 8 GB a year at most, so over ten years away |
| Render API | 750 hours, 5 GB of traffic a month | The API pauses until the next month |

Everything this plan adds uses only these. It needs no new service, account, key or package.

### Hidden costs to avoid

- **Render bills extra traffic if a payment card is on the account.** Without a card it pauses the free services instead. You confirmed on 30 December 2026 that no card has been added anywhere. Never add one.
- **The GitHub repository must stay public.** Private repositories have limited free minutes, and extra ones cost money. Larger runners cost money even in public repositories.
- **Hugging Face:** stay on the free account. Keeping only 3 old ensemble versions (section 6) also keeps the daily upload small.
- **Prefect, MLflow and Evidently also sell cloud versions.** Never connect the project to them.

### Free, but not guaranteed

- **`yfinance` is not an official Yahoo product.** It is meant for research and personal use, and it can stop working. Then the forecasts stop and the saved history stays. The project does not buy data instead.
- **GitHub switches off scheduled runs** in a public repository after 60 days without activity. Any commit, or switching the workflow on again, fixes it.
- **Free limits can change.** Check them again before stage 7.

### How it is enforced

`tests/test_free_only.py` runs with the other tests, on every pull request and every push to `main`. It fails if:

| ID | Check |
|---|---|
| F1 | `render.yaml` has any plan other than `free`, or adds a database or disk |
| F2 | A workflow uses a runner other than `ubuntu-latest` |
| F3 | A package in the requirements files is not on the approved list in the test. A package is added to that list only after checking its licence and price. |
| F4 | The code contacts an outside address that is not on the approved list |

One check stays with you, because code cannot see it: **no payment card on Render, GitHub or Hugging Face.** Look again before stages 3 and 7.

## Sources

- Free limits: [Render](https://render.com/docs/free), [Hugging Face](https://huggingface.co/docs/hub/storage-limits), [GitHub Actions](https://docs.github.com/en/billing/concepts/product-billing/github-actions)
- Silver's fall on 30 January 2026: [Business Today](https://www.businesstoday.in/personal-finance/investment/story/silver-tumbles-30-below-80-after-worst-ever-sell-off-triggered-by-liquidity-wipeout-513793-2026-01-31), and the same day in the Yahoo data
- Gold and silver forecasting: [Escribano and Granger, 1998](https://econpapers.repec.org/RePEc:cte:wsrepe:4517) (summary read, not the full paper)
- What drives silver against gold: [CME Group](https://www.cmegroup.com/insights/economic-research/2022/what-makes-silver-prices-outperform-or-trail-gold.html)
- Silver demand: [pv magazine on the World Silver Survey 2026](https://www.pv-magazine.com/2026/04/15/silver-demand-from-pv-industry-expected-to-drop-19-this-year/)
- Changing keys in DuckDB: [ALTER TABLE](https://duckdb.org/docs/current/sql/statements/alter_table)
