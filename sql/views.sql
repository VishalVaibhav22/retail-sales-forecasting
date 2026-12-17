-- drop + create instead of CREATE OR REPLACE, which errors out if a column changes
DROP VIEW IF EXISTS vw_model_accuracy, vw_forecast_vs_actual,
                    vw_seasonality, vw_monthly_kpis;


-- one row per month with the growth/trend KPIs for the dashboard
CREATE VIEW vw_monthly_kpis AS
SELECT
    d.date_key,
    d.month_start,
    d.year,
    d.quarter,
    d.month,
    d.month_name,
    d.is_q4,
    s.sales,
    -- LAG counts rows, not months, so this breaks if a month is missing (hence the check)
    LAG(s.sales, 12) OVER by_month AS sales_last_year,
    ROUND(100.0 * (s.sales - LAG(s.sales, 12) OVER by_month)
          / NULLIF(LAG(s.sales, 12) OVER by_month, 0), 2) AS yoy_growth_pct,
    ROUND(AVG(s.sales) OVER (ORDER BY d.month_start
                             ROWS BETWEEN 2 PRECEDING AND CURRENT ROW), 2) AS rolling_3m_avg,
    -- PARTITION BY restarts the ranking every year
    RANK() OVER (PARTITION BY d.year ORDER BY s.sales DESC) AS rank_in_year
FROM fact_sales s
JOIN dim_date d ON d.date_key = s.date_key
WINDOW by_month AS (ORDER BY d.month_start);


-- each month vs its own year's average, so 24 years of growth doesn't drown out the seasonal pattern.
-- complete years only, 2016 has just 5 months and would skew its yearly average
CREATE VIEW vw_seasonality AS
WITH complete_years AS (
    SELECT d.year
    FROM fact_sales s
    JOIN dim_date d ON d.date_key = s.date_key
    GROUP BY d.year
    HAVING COUNT(*) = 12
),
monthly AS (
    SELECT
        d.year,
        d.month,
        d.month_name,
        s.sales,
        -- window AVG keeps every month's row and just adds the year's average next to it
        AVG(s.sales) OVER (PARTITION BY d.year) AS year_avg_month
    FROM fact_sales s
    JOIN dim_date d ON d.date_key = s.date_key
    WHERE d.year IN (SELECT year FROM complete_years)
)
SELECT
    month,
    month_name,
    COUNT(*) AS years_included,
    ROUND(AVG(100.0 * (sales - year_avg_month) / year_avg_month), 2) AS avg_pct_vs_year_avg
FROM monthly
GROUP BY month, month_name
ORDER BY month;


-- error = forecast - actual, so positive means the model over-forecast
CREATE VIEW vw_forecast_vs_actual AS
SELECT
    d.date_key,
    d.month_start,
    m.model_name,
    m.model_type,
    s.sales AS actual,
    ROUND(f.forecast, 2) AS forecast,
    ROUND(f.forecast - s.sales, 2) AS error,
    ROUND(100.0 * ABS(f.forecast - s.sales) / s.sales, 4) AS abs_pct_error
FROM fact_forecast f
JOIN fact_sales s ON s.date_key = f.date_key
JOIN dim_date d   ON d.date_key = f.date_key
JOIN dim_model m  ON m.model_key = f.model_key;


-- reads the fact tables, not the rounded view above: round once at the end,
-- rounding before averaging would add error and the numbers wouldn't match the README
CREATE VIEW vw_model_accuracy AS
WITH errors AS (
    SELECT
        f.model_key,
        s.sales AS actual,
        f.forecast - s.sales AS error
    FROM fact_forecast f
    JOIN fact_sales s ON s.date_key = f.date_key
)
SELECT
    m.model_name,
    m.model_type,
    COUNT(*) AS months_tested,
    ROUND(100 * AVG(ABS(e.error) / e.actual), 2) AS mape_pct,
    ROUND(SQRT(AVG(e.error * e.error)), 0) AS rmse
FROM errors e
JOIN dim_model m ON m.model_key = e.model_key
GROUP BY m.model_name, m.model_type
ORDER BY mape_pct;
