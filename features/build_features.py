import duckdb 
con = duckdb.connect("data/duckdb/commodities.duckdb", read_only=True)
df = con.execute("SELECT * FROM gold_daily ORDER BY date").df()

con.close()

df["ret_1d"]  = df["gold_close"].pct_change()        # today's % move
df["ret_5d"]  = df["gold_close"].pct_change(5)       # last week's move
df["ret_20d"] = df["gold_close"].pct_change(20)      # last month's move
df["inr_chg"]    = df["usd_inr"].pct_change()
df["dollar_chg"] = df["dollar_index"].pct_change()
df["yield_chg"]  = df["us_10y_yield"].diff()          # change in % points
df["real_yield_chg"] = df["real_yield_10y"].diff()


df["real_yield"] = df["real_yield_10y"]                                # level, not just change
df["vol_20d"]    = df["ret_1d"].rolling(20).std()                      # how jumpy gold is lately
df["ma_gap"]     = df["gold_close"] / df["gold_close"].rolling(50).mean() - 1  # above/below 50-day average
df["dollar_5d"]  = df["dollar_index"].pct_change(5)
df["ry_5d"]      = df["real_yield_10y"].diff(5)


df["target"] = df["ret_1d"].shift(-1)
df["target_5d"] = df["gold_close"].pct_change(5).shift(-5)   # % move over next 5 days
FEATURES = ["ret_1d", "ret_5d", "ret_20d", "inr_chg", "dollar_chg", "yield_chg",
            "real_yield_chg", "real_yield", "vol_20d", "ma_gap", "dollar_5d", "ry_5d"]

df = df.dropna(subset=FEATURES)
print(df[["date", "ret_1d", "real_yield_chg", "target"]].tail())
print(df.shape)

con = duckdb.connect("data/duckdb/commodities.duckdb")
con.execute("CREATE OR REPLACE TABLE gold_features AS SELECT * FROM df")
con.close()
print("saved gold_features")

