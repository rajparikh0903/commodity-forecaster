import sys
from pathlib import Path
sys.path.insert(0, str(Path(__file__).resolve().parents[1]))  # project folder

from commodities import arguments
from common import DB_PATH
import duckdb
import yaml

commodity = arguments("Is the error of the last forecasts too high?").parse_args().commodity
with open("configs/settings.yaml") as f:
    cfg = yaml.safe_load(f)["monitoring"]

WINDOW = cfg["rolling_window_days"]
MAX_MAPE = commodity.retrain_threshold * 100      # 0.03 -> 3%


con = duckdb.connect(DB_PATH)
r = con.execute("""
    WITH recent AS (
        SELECT * FROM prediction_log
        WHERE commodity = ? AND abs_error IS NOT NULL
          -- both are judged on the same days: a missed day can have a naive forecast only
          AND made_on IN (SELECT made_on FROM prediction_log WHERE commodity = ? AND model = 'lgbm')
        QUALIFY ROW_NUMBER() OVER (PARTITION BY model ORDER BY made_on DESC) <= ?
    )
    SELECT
        AVG(CASE WHEN model='lgbm'  THEN abs_error / actual_price END) * 100 AS lgbm_mape,
        AVG(CASE WHEN model='naive' THEN abs_error / actual_price END) * 100 AS naive_mape
    FROM recent
""", [commodity.name, commodity.name, WINDOW]).fetchone()
lgbm_mape, naive_mape = r
no_scores = lgbm_mape is None        # new setup: nothing has been scored yet

too_high = not no_scores and lgbm_mape > MAX_MAPE
loses    = not no_scores and lgbm_mape > naive_mape
alarm    = too_high or loses

con.execute("INSERT INTO monitor_log (commodity, checked_on, lgbm_mape, naive_mape, error_alarm) VALUES (?, current_date, ?, ?, ?)",
            [commodity.name, lgbm_mape, naive_mape, alarm])
con.close()

if no_scores:
    print("no scored forecasts yet, nothing to check")
else:
    print(f"last {WINDOW} days: lgbm {lgbm_mape:.2f}%  naive {naive_mape:.2f}%")
    print("ERROR ALARM 🚨" if alarm else "error OK ✅",
          f"(above {MAX_MAPE:.1f}%)" if too_high else "",
          "(worse than naive)" if loses else "")

    