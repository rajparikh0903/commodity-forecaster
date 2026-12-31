# Commodity Forecaster

A **self-monitoring ML system with drift-triggered retraining** for commodity price forecasting.
It currently forecasts the **gold** price 5 trading days ahead. Support for more commodities is planned.

## How it works (the loop)

1. **Ingest**: a Prefect flow pulls daily gold and USD/INR prices (yfinance) and macro data (FRED) into DuckDB.
2. **Forecast**: the current champion model (LightGBM) predicts the price 5 trading days ahead. The forecast is saved in a prediction log, next to a naive "price stays the same" forecast.
   An ensemble (Extra Trees, kNN and half the average move) runs beside it on trial, with a price range that should hold 80% of the time.
3. **Score**: when the real price arrives, the error is computed automatically.
4. **Monitor**: rolling error and data drift (Evidently) are checked on every run.
   The drift check skips three slow inputs (real yield level, 20-day volatility and the gap to the 50-day average), because they look "drifted" almost every day. In a replay from 2007 to 2026 this cut drift alarms from 41% of days to 9%.
5. **Retrain**: when error or drift crosses a threshold, a new challenger model is trained, at most once every 20 trading days. When the flow runs in GitHub Actions with `GITHUB_TOKEN` set, an alarm also opens a GitHub issue.
6. **Promote**: the challenger replaces the champion in the MLflow registry only if it beats both the champion and the naive forecast on days neither model trained on.

A small API serves the forecasts, and a dashboard shows them on three screens: the forecasts, the track record and the monitoring.

## Folders, in simple words

| Folder | What goes here |
|---|---|
| `configs/` | `settings.yaml` holds the monitoring thresholds, the champion/challenger window and the ensemble and range settings. `commodities/` describes each commodity: ticker, unit, main model and limits. `free_only.yaml` lists every package and service in use, all of them free. |
| `data/raw/` | Data as downloaded. |
| `data/processed/` | Reserved for cleaned data files. |
| `data/duckdb/` | The DuckDB database file (prices, features, prediction log). |
| `ingestion/` | Code that downloads data and builds the daily table. |
| `features/` | Code that turns prices and macro data into model inputs (returns, volatility, moving-average gap, yields). |
| `models/` | Saved model files. |
| `training/` | Trains the models (LightGBM, the ensemble and the volatility model that sets the price range), scores the baselines (naive, ARIMA) and runs the champion/challenger comparison. Also deletes old versions of the ensemble. Runs are logged to MLflow. |
| `evaluation/` | The Monte Carlo and sensitivity tests, the retraining experiment and the check of a new commodity, run by hand. They leave the logs alone. The main results are saved in `results.json`. |
| `predictions/` | Makes daily forecasts, writes them to the prediction log and fills in the error once actual prices arrive. |
| `monitoring/` | Rolling error check, Evidently drift check and the rule that decides when to retrain. `reports/` stores the HTML drift report. |
| `registry/` | A helper to set the champion version by hand. |
| `pipelines/` | The Prefect flow that runs the whole daily loop. |
| `api/` | FastAPI app that serves forecasts and history. |
| `frontend/` | React and TypeScript dashboard. See [frontend/README.md](frontend/README.md). |
| `docker/` | Dockerfile and docker-compose for the API. |
| `tests/` | pytest tests, also run by GitHub Actions on each push. |
| `common.py`, `commodities.py` | What is the same for every commodity (horizon, inputs, paths), and what differs. |
| `notebooks/`, `scripts/` | Space for experiments and helper scripts. |

## Setup

```bash
python -m venv .venv
# Windows: .venv\Scripts\activate    macOS/Linux: source .venv/bin/activate
pip install -r requirements.txt
copy .env.example .env    # on macOS/Linux: cp .env.example .env
```

Then put your free FRED API key in `.env` (get one at https://fred.stlouisfed.org/docs/api/api_key.html).

**Windows only:** turn on UTF-8 before running the scripts. Without it, they can crash with `UnicodeEncodeError` when their output is saved to a file or piped.

```powershell
$env:PYTHONUTF8 = "1"    # current PowerShell window only
setx PYTHONUTF8 1        # all new windows from now on
```

## First run

A fresh clone has no data and no model. The daily run below downloads the full history and trains the first models by itself, so there is nothing else to do.

## Daily run

Run the whole flow once:

```bash
python -c "from pipelines.daily_ingest import daily_ingest; daily_ingest()"
```

It goes through every commodity in `configs/settings.yaml`:

- **One that fails does not stop the others.** Its name is reported at the end. If all of them fail, nothing is saved.
- **Missed days are filled in**, up to 10 trading days back, and marked `late`. A model is used only if everything it learned from was known on that day, so some of these days have the naive forecast only.
- **A very big price move must be confirmed** by the fund that follows the same price, such as GLD for gold. Otherwise that commodity stops, because the price may be wrong. If the move is real, add the day to `accepted_moves` in its config file.
- **An alarm opens one GitHub issue**, such as "Model alarm: Gold". It is closed when the alarm ends.

Every step can also be run alone, for example `python monitoring/check_error.py --commodity gold`.

Or keep it scheduled (04:30 UTC, for as long as the process is running):

```bash
python pipelines/daily_ingest.py
```

To compare the ensemble with LightGBM, and see how often the range held:

```bash
python predictions/scoreboard.py --commodity gold
```

LightGBM stays the main forecast until the ensemble has the lower error over 120 scored days. Shorter tests are mostly luck: in past data the ensemble won only 67% of 40-day windows, but 84% of 120-day windows.

To browse the MLflow runs and model versions:

```bash
mlflow ui --backend-store-uri sqlite:///mlflow.db
```

## How good are the models?

Two tests, run by hand, check whether the forecasts beat the naive "price stays the same" forecast for real or by luck. Each takes a few minutes.

```bash
python evaluation/monte_carlo.py --commodity gold     # is the edge real, or luck?
python evaluation/sensitivity.py --commodity gold     # do small changes change the answer?
```

The main results are saved in `evaluation/results.json`, which the dashboard and the assistant read. A test fails if this page says something else.

Results on gold prices up to 18 December 2026. Each year is forecast by models trained only on earlier data. **Edge** is how much smaller the average error is than the naive forecast's.

| | LightGBM | Ensemble |
|---|---|---|
| Edge, 2012 to 2026 | -4.5% | +0.4% |
| Edge, 2024 to 2026 | +2.1% | +1.8% |
| Beats naive in 10,000 redrawn histories, 2012 to 2026 | 0% | 88% |
| Beats naive in 10,000 redrawn histories, 2024 to 2026 | 86% | 97% |
| Chance of an edge this good by luck, 2012 to 2026 | 8% | 3% |
| Chance of an edge this good by luck, 2024 to 2026 | 3% | 2% |

- **LightGBM loses to naive over the full period**, in 12 of 15 years. Its edge moves between -11.1% and -0.4% when its settings change.
- **The ensemble is slightly better than naive and steady**: between +0.3% and +0.5% for every setting and random seed tried. Training on only the last 5 or 10 years makes both models worse.
- More than half of the ensemble's edge since 2024 comes from gold's upward drift, not from its inputs: an ensemble with useless inputs still gets about +1.0%.
- **The 80% price range held 79.6% of the time**. A range from 10,000 simulated price paths held 81.4%, so it is not a clear improvement.
- Yields reach FRED one trading day late and the dollar index once a week, so live inputs differ from backtest inputs. The accuracy of the forecasts barely changes.

Limits: the settings are compared on the same years they are scored on, so the best one is not proven for the future. "Chance of luck" comes from 60 simulated worlds, so it is a rough number.

### Silver

Silver was tested the same way before being added, on prices up to 18 December 2026. It is not on the dashboard yet.

| | Gold | Silver |
|---|---|---|
| LightGBM's edge over naive, 2012 to 2026 | -4.5% | **-8.4%** |
| LightGBM's edge over naive, 2024 to 2026 | +2.1% | **-5.4%** |
| Ensemble's edge over naive, 2012 to 2026 | +0.4% | -0.1% |
| Ensemble's edge over naive, 2024 to 2026 | +1.8% | +0.3% |
| The 80% range held | 79.6% | 78.7% |

- **LightGBM is worse than naive on silver**, in 14 of 15 years. So silver's main forecast is naive, "the price stays the same", shown with its 80% range.
- Retraining does not change that: with the rule in use, silver's edge is still -7.9%.
- The range beats a fixed width by only about 2%.
- Silver mostly moves together with gold, so it shows that the system can hold two commodities, not that it works for any commodity.

## When should the model be retrained?

```bash
python evaluation/retraining.py --commodity gold                      # about 4 minutes
python evaluation/retraining.py --commodity gold --first-year 2016    # another starting year
```

This replays gold day by day from 2012 to 18 December 2026 (3,763 days) and compares five rules for retraining LightGBM. As in the live system, a new model only takes over if it beats the old one and naive over 40 days.

| Rule | Edge over naive | Retrains |
|---|---|---|
| Never | -8.3% | 0 |
| Monthly | -3.1% | 179 |
| On drift, at least 20 trading days apart | -2.8% | 42 |
| On error, at least 20 trading days apart | -2.3% | 145 |
| On drift or error, at least 20 trading days apart (**used now**) | -2.1% | 156 |
| On drift or error, any day (used before) | -2.3% | 2,331 |

- **Retraining helps**: from 2012, every other rule beats "never" in more than 99% of redrawn histories. From 2016 or 2020 the gap is smaller and not certain.
- **No alarm is proven better than a simple schedule.** The rule for winning was fixed before the first run: beat both "never" and "monthly" in 95% of redrawn histories, and beat the same number of retrains moved to other dates. From 2012, no alarm passed both.
- **Without a wait, the alarms retrain far too often**: on 62% of days. Waiting at least 20 trading days cuts 2,331 retrains to 156 with about the same error, so the live system now does that. Nearly all of the retraining comes from the error alarm, which also fires when LightGBM is worse than naive over the last 20 forecasts.
- **Drift alone is the most promising rule.** It passes every check from 2020, but not from 2012 or 2016. These periods overlap and many rules were compared, so this is a hint, not proof.
- **No rule makes LightGBM beat naive** over the full period.

Limits: one commodity, one history and LightGBM only. The ensemble has its own 30-day schedule and ignores the alarms.

## Adding a commodity

No Python has to change. Silver is used as the example:

1. Copy `configs/commodities/silver.yaml.example` to `silver.yaml` and fill in the ticker, the fund and the unit. Set `trial: true`.
2. Test it. This prints its data problems, how good the models are, how often the range held, and which limits fit. It works before the commodity is switched on.

   ```bash
   python evaluation/check_commodity.py --commodity silver
   ```

3. Put the suggested limits in the file, and choose `naive` as `main_model` unless another model is clearly better.
4. Add the name to `active_commodities` in `configs/settings.yaml`. The next daily run trains its first models.
5. Watch the trial for 10 trading days, for example at `/forecast?commodity=silver`. Then remove `trial: true` to make it public.

To stop one, take it off the list. Its history stays readable.

## API

Live at https://commodity-forecaster-api.onrender.com (free plan: after a quiet spell, the first visit can take a minute or more).

```bash
uvicorn api.main:app
```

Then open http://localhost:8000/docs to try it.

| Address | What it returns |
|---|---|
| `/commodities` | What can be asked for: name, unit, currency and main model. `?trial=true` also lists the ones being tried out. |
| `/health` | Date of the newest forecast, marked `stale` if older than 5 days. With several commodities, the one that is furthest behind counts. Also one entry for each. |
| `/forecast` | The newest forecast from each model, and the ensemble's price range. |
| `/history` | Past forecasts and their errors. Accepts `limit` and `model`. |
| `/assistant/ask` | Answers a question. The only address that takes a POST, and it changes nothing. |
| `/assistant/status` | Whether the assistant is on, and whether it uses AI. |
| `/monitoring` | The daily error and drift checks, the last retrain, and how often the price range held. |

`/forecast`, `/history` and `/monitoring` accept `commodity`, such as `/forecast?commodity=gold`. Without it, the first one in `configs/settings.yaml` answers. A trial can be read by name, and the answer says `"trial": true`.

Web pages may read the API only from the addresses in the `ALLOWED_ORIGINS` setting, separated by commas. Without it, none may.

To run it in Docker instead, see [docker/README.md](docker/README.md).

## Dashboard

```bash
cd frontend
npm ci
npm run dev
```

| Screen | Question it answers |
|---|---|
| Forecasts | What does each model expect, and was it right? |
| Track record | Is the model better than assuming no change? |
| Monitoring | Is the system healthy, and will it retrain? |

It shows a saved copy of the forecasts straight away and swaps in live data when the API answers.

## Assistant

The **Ask** button on every screen answers questions about the forecasts, the track record, the daily checks and past prices. It gives no investment advice.

Every figure is looked up in the database by Python and shown with its source. This works without AI: keywords choose one of six lookups, and fixed sentences hold the figures. An AI on Groq's free plan can choose the lookups and write the sentences instead. It may not write any number itself, and an answer that breaks this rule is thrown away.

| Version | Score on the 40 hidden test questions | State |
|---|---|---|
| Without AI | 30 right (75%; the real rate is probably between 60% and 86%) | In use |
| With AI | Not measured yet | Off until it is measured and passes |

- **What it got wrong:** it did not understand five questions, answered four as if they were other questions, and left out the figure asked for in one. It gave no investment advice. Only 12 of the hidden questions test that, so they only show that the rate is probably below 22%.
- **The hidden questions** were written before the code that answers them, though by the same author, and were scored once. They were not used to improve it.

```bash
python evaluation/assistant/run.py practice      # 60 questions to improve it with
```

To switch on the AI: create a key on a free Groq account **without a card**, turn on Zero Data Retention there, and put the key in `.env` as `GROQ_API_KEY`. Then run the scoring described at the top of `evaluation/assistant/run.py`; it takes a few days within the free limits. Enter the key in Render only if `run.py report` says it passed. To switch the AI off again, remove the key. To hide the assistant, set `ASSISTANT_ENABLED` to `false`.

## Deploying on Render

`render.yaml` describes both services, the API and the dashboard. In Render, choose **New > Blueprint**, pick this repository and enter `HF_TOKEN` when asked (a read-only Hugging Face token). The API then reads the data saved by the daily run and checks for newer data once an hour.

- If Render gives the dashboard another address than `https://commodity-forecaster-dashboard.onrender.com`, put that address in the API's `ALLOWED_ORIGINS`.
- If the API gets another address than `https://commodity-forecaster-api.onrender.com`, set `VITE_API_BASE` to it on the dashboard and build again.
- Both are free: 750 hours, 5 GB of traffic and 500 build minutes a month, shared. Keep **no payment card** on the account. With a card, extra traffic is charged; without one, the services pause until the next month.

### The dashboard on Vercel instead

`frontend/vercel.json` holds the settings, so the dashboard can also run on Vercel's free Hobby plan. That plan is for personal, non-commercial use, and pauses at its limits. The API stays on Render.

1. On Vercel, import this repository and set **Root Directory** to `frontend`. Leave the other settings as they are. Do not use the top folder: Vercel would try to run `api/` as well.
2. Put the address Vercel gives you in the API's `ALLOWED_ORIGINS` on Render, with `https://` and no `/` at the end. Separate two addresses with a comma. Until then the dashboard cannot load live data.

## Tests

```bash
pytest
```

The tests use made-up prices in a temporary folder, so they need no internet or API key and do not touch your data. One of them, `tests/test_free_only.py`, fails if anything outside the approved free list is used. The dashboard has its own tests: `npm run check` in `frontend/`.

## Moving to another machine

```bash
python scripts/state.py pack state.zip      # on the old machine
python scripts/state.py unpack state.zip    # on a fresh clone on the new one
```

This carries the data, the database and the models, and fixes the folder paths stored by MLflow.

### The change of the database

Every log has a `commodity` column. `predictions/create_log.py` changes a database from before that by itself, in the daily run, and checks that no row is lost. To try it first on a copy of the live data, download `state.zip` from the Hugging Face dataset page and keep it:

```bash
python scripts/try_migration.py state.zip
```

To go back, switch off the daily workflow and run this in a fresh clone. Gold's new forecasts are kept, and everything the old format cannot hold is saved to a file first:

```bash
python scripts/sync.py download
python predictions/create_log.py --undo
python scripts/sync.py upload
```

Then revert the merge on GitHub before you switch the workflow on again.

### Older retraining results

Retraining results are saved in the database (`retrain_result`), so the API can read them. Earlier ones are only in MLflow. This copies them over, once:

```bash
python scripts/copy_old_results.py
```

## Roadmap

- [x] Phase 1: gold ingestion into DuckDB
- [x] Phase 2: baselines (naive, ARIMA) and LightGBM, tracked in MLflow
- [x] Phase 3: prediction log with automatic error
- [x] Phase 4: Evidently monitoring and threshold-based retraining
- [x] Phase 5: champion/challenger promotion in the MLflow registry

### Phase 6: API, engineering basics and deployment
- [x] Shared place for the feature list and commodity name
- [x] pytest tests and GitHub Actions
- [x] FastAPI endpoints for forecasts, history and health
- [x] Docker, deployed live
- [ ] Daily flow running in the cloud, with a message on failure or alarm

### Phase 7: dashboard and documentation
- [x] React + TypeScript dashboard
- [ ] Dashboard deployed
- [ ] Architecture diagram, screenshots, results and limitations in this README

### Phase 8: more commodities
- [x] Remove hardcoded `gold` from all pipelines
- [ ] Add silver through config only
- [ ] Add crude oil

### Phase 9: stronger ML
- [x] Prediction ranges, and a check of how often the real price falls inside
- [x] Compare LightGBM with other models, tested year by year
- [x] Monte Carlo and sensitivity tests
- [ ] Decide after 120 scored days whether the ensemble replaces LightGBM
- [x] Drift checks without slow-moving inputs

### Phase 10: GenAI layer
- [x] Dashboard assistant that answers questions about accuracy and retraining
- [x] Answers come from the database, never from the AI
- [x] Test question set to measure how often it is correct
- [ ] Score the AI against the pass mark, then decide whether to switch it on

### Phase 11: when to retrain
- [x] Replay the past and compare retraining rules
- [x] Wait 20 trading days between retrains
