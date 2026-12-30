"""The long-run results, kept once in evaluation/results.json.

The test scripts write them. The assistant and the dashboard read the file, and a test
compares the tables in the README with it.
"""
import json
from datetime import date
from pathlib import Path

PATH = Path(__file__).with_name("results.json")


def save(commodity, section, df, results):
    """Replace one section. df is the data the test ran on, so its last day can be noted."""
    everything = json.loads(PATH.read_text(encoding="utf-8")) if PATH.exists() else {}
    everything.setdefault(commodity.name, {})[section] = {
        "data_until": str(df["date"].max().date()), "written_on": str(date.today()), **results}
    PATH.write_text(json.dumps(everything, indent=2) + "\n", encoding="utf-8")
    print(f"\nsaved to {PATH.name}: {commodity.name}, {section}. Update the README if its table changed.")
