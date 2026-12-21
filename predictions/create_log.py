import sys
from pathlib import Path
sys.path.insert(0, str(Path(__file__).resolve().parents[1]))  # project folder

from common import DB_PATH
import duckdb

con = duckdb.connect(DB_PATH)
con.execute("""
CREATE TABLE IF NOT EXISTS prediction_log (
    made_on      DATE,     -- day the forecast was made
    model        VARCHAR,  -- 'naive' or 'lgbm'
    horizon      INTEGER,  -- 5 (trading days ahead)
    base_price   DOUBLE,   -- gold price on made_on
    pred_price   DOUBLE,   -- the guess
    actual_price DOUBLE,   -- filled in later
    abs_error    DOUBLE,   -- filled in later
    PRIMARY KEY (made_on, model)
)
""")
con.close()
print("prediction_log ready")

