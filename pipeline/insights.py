"""Prints the key insights for the README, all queried from the KPI views."""

import psycopg

from config import SEASONAL_NAIVE_MODEL, get_database_url

# complete years only, otherwise the 5 months of 2016 look like a huge drop
ANNUAL_CTE = """
WITH annual AS (
    SELECT year, SUM(sales) AS total_sales
    FROM vw_monthly_kpis
    GROUP BY year
    HAVING COUNT(*) = 12
)
"""

SEASONALITY_SQL = """
SELECT month_name, avg_pct_vs_year_avg, years_included
FROM vw_seasonality
ORDER BY avg_pct_vs_year_avg DESC
"""

# CAGR = (last / first) ^ (1 / years between them) - 1
CAGR_SQL = ANNUAL_CTE + """
, bounds AS (
    SELECT MIN(year) AS first_year, MAX(year) AS last_year FROM annual
)
SELECT b.first_year, b.last_year, f.total_sales, l.total_sales,
       100 * (POWER(l.total_sales / f.total_sales,
                    1.0 / (b.last_year - b.first_year)) - 1) AS cagr_pct
FROM bounds b
JOIN annual f ON f.year = b.first_year
JOIN annual l ON l.year = b.last_year
"""

WORST_YOY_SQL = ANNUAL_CTE + """
, changes AS (
    SELECT year, total_sales,
           LAG(total_sales) OVER (ORDER BY year) AS prev_total
    FROM annual
)
SELECT year, total_sales, prev_total,
       100 * (total_sales - prev_total) / prev_total AS pct_change
FROM changes
WHERE prev_total IS NOT NULL
ORDER BY pct_change
LIMIT 1
"""

BEST_MODEL_SQL = """
SELECT model_name, mape_pct, rmse FROM vw_model_accuracy ORDER BY mape_pct LIMIT 1
"""

MODEL_MAPE_SQL = "SELECT mape_pct FROM vw_model_accuracy WHERE model_name = %s"


def main() -> None:
    with psycopg.connect(get_database_url()) as conn:
        seasonality = conn.execute(SEASONALITY_SQL).fetchall()
        first_year, last_year, first_total, last_total, cagr = conn.execute(CAGR_SQL).fetchone()
        worst_year, worst_total, prev_total, worst_change = conn.execute(WORST_YOY_SQL).fetchone()
        best_model, best_mape, best_rmse = conn.execute(BEST_MODEL_SQL).fetchone()
        snaive_mape = conn.execute(MODEL_MAPE_SQL, (SEASONAL_NAIVE_MODEL,)).fetchone()[0]

    peak_month, peak_pct, years = seasonality[0]
    low_month, low_pct, _ = seasonality[-1]
    # uses the rounded MAPEs from the view, same numbers that are in the README table
    improvement = 100 * (snaive_mape - best_mape) / snaive_mape

    print("KEY INSIGHTS")
    print("=" * 60)
    print(f"1. Seasonality ({years} complete years):")
    print(f"   Peak month:   {peak_month:<9} {peak_pct:+.1f}% vs an average month")
    print(f"   Lowest month: {low_month:<9} {low_pct:+.1f}% vs an average month")
    print(f"2. Growth: annual sales grew from {first_total:,.0f} ({first_year}) to "
          f"{last_total:,.0f} ({last_year}),")
    print(f"   a CAGR of {cagr:.2f}% per year over {last_year - first_year} years.")
    print(f"3. Worst year-over-year change: {worst_year}, {worst_change:+.2f}% "
          f"({prev_total:,.0f} -> {worst_total:,.0f}).")
    print(f"4. Best model: {best_model}, MAPE {best_mape:.2f}% (RMSE {best_rmse:,.0f})")
    print(f"   vs Seasonal Naive MAPE {snaive_mape:.2f}%: "
          f"{improvement:.1f}% lower forecast error.")


if __name__ == "__main__":
    main()
