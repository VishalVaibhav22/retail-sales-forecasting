"""Quality checks on the loaded warehouse. Each query counts bad rows, 0 = pass."""

import psycopg

from config import get_logger

log = get_logger("quality")


class DataQualityError(Exception):
    pass


def build_checks(expected_sales_rows: int, expected_forecast_rows: int) -> list[tuple]:
    return [
        ("No null sales",
         "SELECT COUNT(*) FROM fact_sales WHERE sales IS NULL", None),

        ("No negative sales",
         "SELECT COUNT(*) FROM fact_sales WHERE sales < 0", None),

        # the PK already blocks this, but it's cheap and still catches it if the key ever gets dropped
        ("No duplicate months",
         """SELECT COUNT(*) FROM (
                SELECT date_key FROM fact_sales
                GROUP BY date_key HAVING COUNT(*) > 1
            ) AS dupes""", None),

        # a gap here would quietly break LAG(12) in vw_monthly_kpis
        ("No missing months (dim_date vs fact_sales)",
         """SELECT COUNT(*) FROM dim_date d
            LEFT JOIN fact_sales s ON s.date_key = d.date_key
            WHERE s.date_key IS NULL""", None),

        ("Every forecast month has an actual",
         """SELECT COUNT(*) FROM fact_forecast f
            LEFT JOIN fact_sales s ON s.date_key = f.date_key
            WHERE s.sales IS NULL""", None),

        # otherwise MAPE would be comparing models over different months
        ("Every model has the same number of forecasts",
         """WITH counts AS (
                SELECT m.model_key, COUNT(f.date_key) AS n
                FROM dim_model m
                LEFT JOIN fact_forecast f ON f.model_key = m.model_key
                GROUP BY m.model_key
            )
            SELECT COUNT(*) FROM counts WHERE n <> (SELECT MAX(n) FROM counts)""", None),

        ("No null or negative forecasts",
         "SELECT COUNT(*) FROM fact_forecast WHERE forecast IS NULL OR forecast < 0", None),

        # the difference counts as "bad rows" so these fit the same 0 = pass rule
        ("Sales row count matches extracted data",
         "SELECT ABS(COUNT(*) - %s) FROM fact_sales", (expected_sales_rows,)),

        ("Forecast row count matches extracted data",
         "SELECT ABS(COUNT(*) - %s) FROM fact_forecast", (expected_forecast_rows,)),
    ]


def run_quality_checks(
    database_url: str, expected_sales_rows: int, expected_forecast_rows: int
) -> None:
    failures = []
    checks = build_checks(expected_sales_rows, expected_forecast_rows)

    with psycopg.connect(database_url) as conn:
        for name, sql, params in checks:
            bad_rows = conn.execute(sql, params).fetchone()[0]
            if bad_rows == 0:
                log.info("PASS  %-46s bad rows: 0", name)
            else:
                log.error("FAIL  %-46s bad rows: %d", name, bad_rows)
                failures.append(name)

    # raise only after every check has run, so one run shows all the problems at once
    if failures:
        raise DataQualityError(
            f"{len(failures)} of {len(checks)} quality checks failed: {', '.join(failures)}"
        )
    log.info("All %d quality checks passed", len(checks))
