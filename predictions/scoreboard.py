import sys
from pathlib import Path
sys.path.insert(0, str(Path(__file__).resolve().parents[1]))  # project folder

from commodities import arguments
from common import DB_PATH
import duckdb
import yaml

commodity = arguments("How good are the saved forecasts?").parse_args().commodity
with open("configs/settings.yaml") as f:
    cfg = yaml.safe_load(f)["ensemble"]

con = duckdb.connect(DB_PATH, read_only=True)
print(con.execute("""
SELECT model,
       COUNT(abs_error)                                AS scored_days,
       ROUND(AVG(abs_error), 2)                        AS mae,
       ROUND(AVG(abs_error / actual_price) * 100, 2)   AS mape_pct
FROM prediction_log
WHERE commodity = ? AND abs_error IS NOT NULL
GROUP BY model
ORDER BY mae
""", [commodity.name]).df())

# fair comparison: only days that all three models forecast live
days, *errors = con.execute("""
WITH days AS (
    SELECT MAX(abs_error / actual_price) FILTER (model = 'lgbm')     AS lgbm,
           MAX(abs_error / actual_price) FILTER (model = 'ensemble') AS ensemble,
           MAX(abs_error / actual_price) FILTER (model = 'naive')    AS naive
    FROM prediction_log WHERE commodity = ? AND source = 'live' AND abs_error IS NOT NULL
    GROUP BY made_on HAVING COUNT(DISTINCT model) = 3
)
SELECT COUNT(*), AVG(ensemble) * 100, AVG(lgbm) * 100, AVG(naive) * 100 FROM days
""", [commodity.name]).fetchone()
error, main = dict(zip(["ensemble", "lgbm", "naive"], errors)), commodity.main_model
print(f"\nensemble trial: {days} of {cfg['takeover_days']} scored days")
if days:
    print("same days:", "  ".join(f"{name} {value:.2f}%" for name, value in error.items()))
if days >= cfg["takeover_days"] and main != "ensemble":
    print(f"ensemble may replace {main}" if error["ensemble"] < error[main] else f"{main} stays")

ranges, inside = con.execute("""
SELECT COUNT(inside), AVG(inside::INT) * 100 FROM forecast_range WHERE commodity = ? AND source = 'live'
""", [commodity.name]).fetchone()
if ranges:
    print(f"price landed inside the range {inside:.0f}% of {ranges} days "
          f"(aim: {cfg['range_level']:.0%})")
con.close()
