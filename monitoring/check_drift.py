import duckdb
from evidently import Report
from evidently.presets import DataDriftPreset
import yaml 
FEATURES = ["ret_1d", "ret_5d", "ret_20d", "inr_chg", "dollar_chg", "yield_chg",
            "real_yield_chg", "real_yield", "vol_20d", "ma_gap", "dollar_5d", "ry_5d"]
with open("configs/settings.yaml") as f:
    MAX_SHARE = yaml.safe_load(f)["monitoring"]["drift_share_threshold"]

    
con = duckdb.connect("data/duckdb/commodities.duckdb")
df = con.execute("SELECT * FROM gold_features ORDER BY date").df()

current   = df.tail(30)[FEATURES]              # last ~6 weeks
reference = df.iloc[-280:-30][FEATURES]        # the year before that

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