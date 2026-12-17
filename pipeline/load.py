"""Load: rebuild the star schema and insert everything, plus create the views."""

import pandas as pd
import psycopg

from config import MODELS, SCHEMA_SQL, VIEWS_SQL, get_logger

log = get_logger("load")


def _rows(df: pd.DataFrame, columns: list[str]) -> list[tuple]:
    # psycopg can't adapt numpy types, .tolist() gives plain python ints/floats/bools
    return list(zip(*(df[c].tolist() for c in columns)))


def load_warehouse(
    database_url: str,
    sales: pd.DataFrame,
    dim_date: pd.DataFrame,
    forecasts: pd.DataFrame,
) -> None:
    # plain dates instead of pandas Timestamps, the column is DATE not TIMESTAMP
    dim_date = dim_date.assign(month_start=dim_date["month_start"].dt.date)

    # one transaction for schema + inserts: commits only if everything works.
    # postgres can roll back DROP/CREATE too, so a failed run leaves the old tables as they were
    with psycopg.connect(database_url) as conn, conn.cursor() as cur:
        cur.execute(SCHEMA_SQL.read_text(encoding="utf-8"))
        log.info("Recreated star schema from %s", SCHEMA_SQL.name)

        cur.executemany(
            """INSERT INTO dim_date
                   (date_key, month_start, year, quarter, month, month_name, is_q4)
               VALUES (%s, %s, %s, %s, %s, %s, %s)""",
            _rows(dim_date, ["date_key", "month_start", "year", "quarter",
                             "month", "month_name", "is_q4"]),
        )
        log.info("Loaded dim_date: %d rows", len(dim_date))

        cur.executemany(
            "INSERT INTO dim_model (model_name, model_type) VALUES (%s, %s)",
            list(MODELS.values()),
        )
        # SERIAL generates the keys, so read them back instead of assuming 1-4
        cur.execute("SELECT model_name, model_key FROM dim_model")
        model_keys = dict(cur.fetchall())
        log.info("Loaded dim_model: %d rows", len(model_keys))

        cur.executemany(
            "INSERT INTO fact_sales (date_key, sales) VALUES (%s, %s)",
            _rows(sales, ["date_key", "sales"]),
        )
        log.info("Loaded fact_sales: %d rows", len(sales))

        forecasts = forecasts.assign(model_key=forecasts["model_name"].map(model_keys))
        cur.executemany(
            "INSERT INTO fact_forecast (date_key, model_key, forecast) VALUES (%s, %s, %s)",
            _rows(forecasts, ["date_key", "model_key", "forecast"]),
        )
        log.info("Loaded fact_forecast: %d rows", len(forecasts))

    log.info("Load committed")


# kept separate from the load so the views only get built after the quality checks pass
def create_views(database_url: str) -> None:
    with psycopg.connect(database_url) as conn:
        conn.execute(VIEWS_SQL.read_text(encoding="utf-8"))
    log.info("Created KPI views from %s", VIEWS_SQL.name)
