import sys
from pathlib import Path
sys.path.insert(0, str(Path(__file__).resolve().parents[1]))  # project folder

from common import DB_PATH
import duckdb

con = duckdb.connect(DB_PATH)
con.execute("""
CREATE TABLE IF NOT EXISTS prediction_log (
    made_on      DATE,     -- day the forecast was made
    model        VARCHAR,  -- 'naive', 'lgbm' or 'ensemble'
    horizon      INTEGER,  -- 5 (trading days ahead)
    base_price   DOUBLE,   -- gold price on made_on
    pred_price   DOUBLE,   -- the guess
    actual_price DOUBLE,   -- filled in later
    abs_error    DOUBLE,   -- filled in later
    PRIMARY KEY (made_on, model)
)
""")
con.execute("""
CREATE TABLE IF NOT EXISTS forecast_range (
    made_on      DATE,     -- day the forecast was made
    model        VARCHAR,  -- 'ensemble'
    source       VARCHAR,  -- 'live', or 'backtest' for days filled in by train_ensemble.py
    base_price   DOUBLE,   -- gold price on made_on
    pred_price   DOUBLE,   -- the guess, middle of the range
    pred_vol     DOUBLE,   -- how jumpy the next days should be
    level        DOUBLE,   -- 0.8 = the price should land inside 80% of the time
    low          DOUBLE,   -- the range; empty for 'backtest'
    high         DOUBLE,
    actual_price DOUBLE,   -- filled in later
    inside       BOOLEAN,  -- filled in later
    PRIMARY KEY (made_on, model)
)
""")
con.execute("""
CREATE TABLE IF NOT EXISTS retrain_log (
    data_day     DATE      -- newest day in the data when a challenger was trained
)
""")
con.close()
print("prediction_log, forecast_range and retrain_log ready")

