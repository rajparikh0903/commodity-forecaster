import os
import pandas as pd
from dotenv import load_dotenv
from fredapi import Fred

load_dotenv()                      # reads your .env file
key = os.getenv("FRED_API_KEY")
if not key:
    raise ValueError("FRED_API_KEY not found in .env")
fred = Fred(api_key=key)

series = {
    "DGS10": "us_10y_yield",       # 10-year bond yield (daily)
    "DFII10": "real_yield_10y",    # rate after inflation (daily)
    "DTWEXBGS": "dollar_index",    # dollar strength (daily)
    "T10YIE": "inflation_expect",  # expected inflation (daily)
    "CPIAUCSL": "cpi",             # actual inflation (monthly)
}

data = {}
for code, name in series.items():
    data[name] = fred.get_series(code, observation_start="2000-01-01")

df = pd.DataFrame(data)
print(df.tail(10))
print(df.isna().sum())
df.to_csv("data/raw/fred.csv")        # in fetch_fred.py
