# Commodity Forecaster

A **self-monitoring ML system with drift-triggered retraining** for commodity price forecasting.
It currently forecasts the **gold** price 5 trading days ahead. Support for more commodities is planned.

## How it works (the loop)

1. **Ingest**: a Prefect flow pulls daily gold and USD/INR prices (yfinance) and macro data (FRED) into DuckDB.
2. **Forecast**: the current champion model (LightGBM) predicts the price 5 trading days ahead. The forecast is saved in a prediction log, next to a naive "price stays the same" forecast.
3. **Score**: when the real price arrives, the error is computed automatically.
4. **Monitor**: rolling error and data drift (Evidently) are checked on every run.
5. **Retrain**: when error or drift crosses a threshold, a new challenger model is trained.
6. **Promote**: the challenger replaces the champion in the MLflow registry only if it beats both the champion and the naive forecast on days neither model trained on.

Serving the forecasts through an API and a dashboard is planned (see the roadmap).

## Folders, in simple words

| Folder | What goes here |
|---|---|
| `configs/` | `settings.yaml` holds the monitoring thresholds and the champion/challenger window. `commodities/` describes each commodity (not read by the code yet). |
| `data/raw/` | Data as downloaded. |
| `data/processed/` | Reserved for cleaned data files. |
| `data/duckdb/` | The DuckDB database file (prices, features, prediction log). |
| `ingestion/` | Code that downloads data and builds the daily table. |
| `features/` | Code that turns prices and macro data into model inputs (returns, volatility, moving-average gap, yields). |
| `models/` | Saved model files. |
| `training/` | Trains the models, scores the baselines (naive, ARIMA) and runs the champion/challenger comparison. Runs are logged to MLflow. |
| `predictions/` | Makes daily forecasts, writes them to the prediction log and fills in the error once actual prices arrive. |
| `monitoring/` | Rolling error check, Evidently drift check and the rule that decides when to retrain. `reports/` stores the HTML drift report. |
| `registry/` | A helper to set the champion version by hand. |
| `pipelines/` | The Prefect flow that runs the whole daily loop. |
| `api/` | Planned: FastAPI app. |
| `frontend/` | Planned: React + TypeScript dashboard. |
| `docker/` | Planned: Dockerfiles and docker-compose. |
| `tests/` | Planned: pytest tests. |
| `notebooks/`, `scripts/` | Space for experiments and helper scripts. |

## Setup

```bash
python -m venv .venv
# Windows: .venv\Scripts\activate    macOS/Linux: source .venv/bin/activate
pip install -r requirements.txt
copy .env.example .env    # on macOS/Linux: cp .env.example .env
```

Then put your free FRED API key in `.env` (get one at https://fred.stlouisfed.org/docs/api/api_key.html).

## First run

A fresh clone has no data and no model. Run these once, from the project folder, with the virtual environment active:

```bash
python ingestion/fetch_gold.py
python ingestion/fetch_usdinr.py
python ingestion/fetch_fred.py
python ingestion/build_dataset.py
python features/build_features.py
python predictions/create_log.py
python training/train_lgbm.py        # registers version 1
python registry/set_champion.py 1
python training/challenger.py        # replaces it with a version that can be tested fairly
```

These steps are for a new copy only.

## Daily run

Run the whole flow once:

```bash
python -c "from pipelines.daily_ingest import daily_ingest; daily_ingest()"
```

Or keep it scheduled (04:30 UTC, for as long as the process is running):

```bash
python pipelines/daily_ingest.py
```

To browse the MLflow runs and model versions:

```bash
mlflow ui --backend-store-uri sqlite:///mlflow.db
```

## Roadmap

- [x] Phase 1: gold ingestion into DuckDB
- [x] Phase 2: baselines (naive, ARIMA) and LightGBM, tracked in MLflow
- [x] Phase 3: prediction log with automatic error
- [x] Phase 4: Evidently monitoring and threshold-based retraining
- [x] Phase 5: champion/challenger promotion in the MLflow registry

### Phase 6: API, engineering basics and deployment
- [ ] Shared place for the feature list and commodity name
- [ ] pytest tests and GitHub Actions
- [ ] FastAPI endpoints for forecasts, history and health
- [ ] Docker, deployed live
- [ ] Daily flow running in the cloud, with a message on failure or alarm

### Phase 7: dashboard and documentation
- [ ] React + TypeScript dashboard, deployed
- [ ] Architecture diagram, screenshots, results and limitations in this README

### Phase 8: more commodities
- [ ] Remove hardcoded `gold` from all pipelines
- [ ] Add silver through config only
- [ ] Add crude oil

### Phase 9: stronger ML
- [ ] Prediction ranges, and a check of how often the real price falls inside
- [ ] Compare LightGBM with one more model, tested year by year
- [ ] Drift checks without price-level features

### Phase 10: GenAI layer
- [ ] Dashboard assistant that answers questions about accuracy and retraining
- [ ] Answers come from the database through tool calls
- [ ] Test question set to measure how often it is correct
