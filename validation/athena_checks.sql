-- Independent recomputation in Athena (second engine) over the SAME curated Parquet files.
-- Run in the Athena console with workgroup "tlc" and database "tlc". The table curated_trips is
-- created by tools/load_athena.py (partition projection over curated/trips/service=/year=/month=).
-- Each query scans only a few columns; the workgroup refuses any query over 25 GB.

-- 1. Monthly totals and valid rows  -> compare with results/dq_summary.csv  (must match EXACTLY)
SELECT service, year, month,
       COUNT(*) AS total_rows,
       COUNT_IF(dq_reason IS NULL) AS valid_rows
FROM curated_trips
GROUP BY service, year, month
ORDER BY service, year, month;

-- 2. Average fare by service/company/month -> compare with results/monthly_trips.csv (to 0.01)
SELECT service, company, year, month, COUNT(*) AS trips, ROUND(AVG(fare), 4) AS avg_fare
FROM curated_trips
WHERE dq_reason IS NULL
GROUP BY service, company, year, month
ORDER BY service, company, year, month;

-- 3. Top 10 yellow pickup zones for one year -> compare with results/zone_pickups.csv
SELECT pu_zone, COUNT(*) AS trips
FROM curated_trips
WHERE dq_reason IS NULL AND service = 'yellow' AND year = 2023
GROUP BY pu_zone ORDER BY trips DESC LIMIT 10;

-- 4. The dashboard's own tables are queryable too (this is exactly what the API runs):
SELECT * FROM dq_summary ORDER BY service, year, month LIMIT 20;
