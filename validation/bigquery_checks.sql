-- Independent recomputation in BigQuery (second engine) over the SAME curated files.
-- Run in the BigQuery console. Replace MY_BUCKET and MY_PROJECT. Scans only a few columns,
-- so it stays far inside the free 1 TB/month.

CREATE SCHEMA IF NOT EXISTS `MY_PROJECT.tlc`;

-- 1. External table over curated Parquet (hive partitions service/year/month)
CREATE OR REPLACE EXTERNAL TABLE `MY_PROJECT.tlc.curated_trips`
WITH PARTITION COLUMNS (service STRING, year INT64, month INT64)
OPTIONS (
  format = 'PARQUET',
  uris = ['gs://MY_BUCKET/curated/trips/*'],
  hive_partition_uri_prefix = 'gs://MY_BUCKET/curated/trips'
);

-- 2. Monthly totals and valid rows  -> compare with results/dq_summary.csv  (must match EXACTLY)
SELECT service, year, month,
       COUNT(*) AS total_rows,
       COUNTIF(dq_reason IS NULL) AS valid_rows
FROM `MY_PROJECT.tlc.curated_trips`
GROUP BY service, year, month
ORDER BY service, year, month;

-- 3. Average fare by service/year/company -> compare with results/monthly_trips.csv (to 0.01)
SELECT service, company, year, month, COUNT(*) AS trips, ROUND(AVG(fare), 4) AS avg_fare
FROM `MY_PROJECT.tlc.curated_trips`
WHERE dq_reason IS NULL
GROUP BY service, company, year, month
ORDER BY service, company, year, month;

-- 4. Top 10 yellow pickup zones for one year -> compare with results/zone_pickups.csv
SELECT pu_zone, COUNT(*) AS trips
FROM `MY_PROJECT.tlc.curated_trips`
WHERE dq_reason IS NULL AND service = 'yellow' AND year = 2023
GROUP BY pu_zone ORDER BY trips DESC LIMIT 10;

-- 5. External reference: Google's public copy of TLC data (older years only).
--    Expect close but not identical counts (different cleaning); explain differences in the report.
SELECT EXTRACT(YEAR FROM pickup_datetime) AS year, EXTRACT(MONTH FROM pickup_datetime) AS month,
       COUNT(*) AS trips
FROM `bigquery-public-data.new_york_taxi_trips.tlc_yellow_trips_2019`
GROUP BY year, month ORDER BY year, month;
