import duckdb

con = duckdb.connect("data/duckdb/commodities.duckdb", read_only=True)
print(con.execute("""
SELECT model,
       COUNT(abs_error)                                AS scored_days,
       ROUND(AVG(abs_error), 2)                        AS mae,
       ROUND(AVG(abs_error / actual_price) * 100, 2)   AS mape_pct
FROM prediction_log
WHERE abs_error IS NOT NULL
GROUP BY model
ORDER BY mae
""").df())
con.close()