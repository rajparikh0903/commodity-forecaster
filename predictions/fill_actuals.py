import sys
from pathlib import Path
sys.path.insert(0, str(Path(__file__).resolve().parents[1]))  # project folder

from commodities import arguments
from common import DB_PATH, HORIZON
import duckdb

commodity = arguments("Score the forecasts whose real price is known now.").parse_args().commodity
con = duckdb.connect(DB_PATH)
con.execute(f"""
UPDATE prediction_log AS p
SET actual_price = f.actual,
    abs_error    = ABS(f.actual - p.pred_price)
FROM (
    SELECT date, LEAD(close, {HORIZON}) OVER (ORDER BY date) AS actual
    FROM {commodity.daily_table}
) AS f
WHERE p.commodity = ?
  AND p.made_on = f.date
  AND p.actual_price IS NULL
  AND f.actual IS NOT NULL
""", [commodity.name])
con.execute(f"""
UPDATE forecast_range AS r
SET actual_price = f.actual,
    inside       = f.actual BETWEEN r.low AND r.high    -- stays empty without a range
FROM (
    SELECT date, LEAD(close, {HORIZON}) OVER (ORDER BY date) AS actual
    FROM {commodity.daily_table}
) AS f
WHERE r.commodity = ?
  AND r.made_on = f.date
  AND r.actual_price IS NULL
  AND f.actual IS NOT NULL
""", [commodity.name])
print(con.execute("SELECT * EXCLUDE (commodity, source, model_version) FROM prediction_log WHERE commodity = ? ORDER BY made_on, model", [commodity.name]).df())
con.close()