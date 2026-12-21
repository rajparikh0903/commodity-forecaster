import duckdb

con = duckdb.connect("data/duckdb/commodities.duckdb")
con.execute("""
UPDATE prediction_log AS p
SET actual_price = f.actual,
    abs_error    = ABS(f.actual - p.pred_price)
FROM (
    SELECT date, LEAD(gold_close, 5) OVER (ORDER BY date) AS actual
    FROM gold_daily
) AS f
WHERE p.made_on = f.date
  AND p.actual_price IS NULL
  AND f.actual IS NOT NULL
""")
print(con.execute("SELECT * FROM prediction_log ORDER BY made_on, model").df())
con.close()