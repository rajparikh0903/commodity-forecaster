import sys
from pathlib import Path
sys.path.insert(0, str(Path(__file__).resolve().parents[1]))  # project folder

from common import DB_PATH, DRIFT_FEATURES
import duckdb
from evidently import Report
from evidently.presets import DataDriftPreset
import yaml 
with open("configs/settings.yaml") as f:
    MAX_SHARE = yaml.safe_load(f)["monitoring"]["drift_share_threshold"]

    
con = duckdb.connect(DB_PATH)
df = con.execute("SELECT * FROM gold_features ORDER BY date").df()

current   = df.tail(30)[DRIFT_FEATURES]        # last ~6 weeks
reference = df.iloc[-280:-30][DRIFT_FEATURES]  # the year before that

report = Report([DataDriftPreset()])
result = report.run(current_data=current, reference_data=reference)
result.save_html("monitoring/reports/drift_latest.html")

share = next(m["value"]["share"] for m in result.dict()["metrics"]
             if isinstance(m.get("value"), dict) and "share" in m["value"])
alarm = share >= MAX_SHARE

con.execute("""CREATE TABLE IF NOT EXISTS drift_log (
    checked_on DATE, drift_share DOUBLE, drift_alarm BOOLEAN)""")
con.execute("INSERT INTO drift_log VALUES (current_date, ?, ?)", [share, alarm])
con.close()

print(f"drifted clues: {share:.0%}")
print("DRIFT ALARM 🚨" if alarm else "drift OK ✅")