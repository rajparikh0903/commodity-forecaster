import sys
from pathlib import Path
sys.path.insert(0, str(Path(__file__).resolve().parents[1]))  # project folder

from commodities import arguments
from common import DB_PATH, DRIFT_FEATURES
import duckdb
from evidently import Report
from evidently.presets import DataDriftPreset
import yaml

commodity = arguments("Do the newest inputs look different from the year before?").parse_args().commodity
with open("configs/settings.yaml") as f:
    MAX_SHARE = yaml.safe_load(f)["monitoring"]["drift_share_threshold"]

    
con = duckdb.connect(DB_PATH)
df = con.execute(f"SELECT * FROM {commodity.features_table} ORDER BY date").df()

current   = df.tail(30)[DRIFT_FEATURES]        # last ~6 weeks
reference = df.iloc[-280:-30][DRIFT_FEATURES]  # the year before that

report = Report([DataDriftPreset()])
result = report.run(current_data=current, reference_data=reference)
result.save_html(f"monitoring/reports/drift_{commodity.name}.html")

share = next(m["value"]["share"] for m in result.dict()["metrics"]
             if isinstance(m.get("value"), dict) and "share" in m["value"])
alarm = share >= MAX_SHARE

# the same report also has a result for each input
drifted = {}
for metric in result.dict()["metrics"]:
    config = metric["config"]
    if config["type"].endswith(":ValueDrift"):
        # a p-value signals drift when it is low, a distance when it is high
        low_is_drift = "p_value" in config["method"]
        drifted[config["column"]] = bool((metric["value"] < config["threshold"]) == low_is_drift)
if round(share * len(DRIFT_FEATURES)) != sum(drifted.values()) or set(drifted) != set(DRIFT_FEATURES):
    raise RuntimeError(f"the drift report does not add up: {share:.0%} of inputs, but {drifted}")

con.execute("""CREATE TABLE IF NOT EXISTS drift_log (
    checked_on DATE, drift_share DOUBLE, drift_alarm BOOLEAN)""")
con.execute("INSERT INTO drift_log VALUES (current_date, ?, ?)", [share, alarm])
con.execute("""CREATE TABLE IF NOT EXISTS drift_detail (
    commodity VARCHAR, checked_on DATE,
    input VARCHAR,       -- one row for each input that was checked
    drifted BOOLEAN,
    PRIMARY KEY (commodity, checked_on, input))""")
# a second check on the same day replaces the first
con.execute("DELETE FROM drift_detail WHERE commodity = ? AND checked_on = current_date", [commodity.name])
con.executemany("INSERT INTO drift_detail VALUES (?, current_date, ?, ?)",
                [[commodity.name, name, is_drifted] for name, is_drifted in drifted.items()])
con.close()

print(f"drifted clues: {share:.0%}")
print("DRIFT ALARM 🚨" if alarm else "drift OK ✅")
