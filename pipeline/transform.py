"""Transform: clean the raw data and reshape it to fit the star schema."""

import pandas as pd

from config import MODELS, get_logger

log = get_logger("transform")


def _require_columns(df: pd.DataFrame, columns: list[str], source: str) -> None:
    # fail early if the source layout changes, rename() would otherwise just silently do nothing
    missing = [c for c in columns if c not in df.columns]
    if missing:
        raise ValueError(f"{source} is missing expected columns: {missing}")


def _date_key(month_start: pd.Series) -> pd.Series:
    # YYYYMM int like 201512: joins faster than a date and you can still read it at a glance
    return month_start.dt.year * 100 + month_start.dt.month


def transform_sales(raw: pd.DataFrame) -> pd.DataFrame:
    _require_columns(raw, ["ds", "y"], "Source sales CSV")
    df = raw.rename(columns={"ds": "month_start", "y": "sales"})

    # coerce turns bad values into NaN/NaT so dropna removes them instead of the run crashing
    df["month_start"] = pd.to_datetime(df["month_start"], errors="coerce")
    df["sales"] = pd.to_numeric(df["sales"], errors="coerce")

    rows_in = len(df)
    df = (
        df.dropna(subset=["month_start", "sales"])
        .drop_duplicates(subset="month_start", keep="first")
        .sort_values("month_start")
        .reset_index(drop=True)
    )
    dropped = rows_in - len(df)
    if dropped:
        # just a warning here, the row count check after loading will fail the run anyway
        log.warning("Dropped %d null or duplicate sales rows", dropped)

    df["date_key"] = _date_key(df["month_start"])
    log.info(
        "Transformed %d sales rows (%s to %s)",
        len(df), f"{df['month_start'].min():%Y-%m}", f"{df['month_start'].max():%Y-%m}",
    )
    return df[["date_key", "month_start", "sales"]]


def build_dim_date(sales: pd.DataFrame, forecasts: pd.DataFrame) -> pd.DataFrame:
    start = min(sales["month_start"].min(), forecasts["month_start"].min())
    end = max(sales["month_start"].max(), forecasts["month_start"].max())

    # full calendar instead of the months in the data, so a missing month shows up as a gap the checks can find
    months = pd.Series(pd.date_range(start, end, freq="MS"))
    dim = pd.DataFrame({
        "date_key": _date_key(months),
        "month_start": months,
        "year": months.dt.year,
        "quarter": months.dt.quarter,
        "month": months.dt.month,
        "month_name": months.dt.month_name(),
        "is_q4": months.dt.quarter == 4,
    })
    log.info("Built dim_date with %d months", len(dim))
    return dim


def transform_forecasts(raw: pd.DataFrame) -> pd.DataFrame:
    _require_columns(raw, ["date", *MODELS], "forecast_vs_actual.csv")
    df = raw.rename(columns={"date": "month_start"})
    df["month_start"] = pd.to_datetime(df["month_start"], errors="coerce")

    # long format (one row per month x model) so adding a model later doesn't need a new column.
    # the CSV's "actual" column is skipped on purpose, actuals only come from fact_sales
    long = df.melt(
        id_vars="month_start",
        value_vars=list(MODELS),
        var_name="source_column",
        value_name="forecast",
    )
    long["model_name"] = long["source_column"].map(lambda c: MODELS[c][0])
    long["forecast"] = pd.to_numeric(long["forecast"], errors="coerce")

    rows_in = len(long)
    long = long.dropna(subset=["month_start", "forecast"])
    if rows_in - len(long):
        log.warning("Dropped %d forecast rows with null values", rows_in - len(long))

    long["date_key"] = _date_key(long["month_start"])
    log.info(
        "Reshaped forecasts: %d months x %d models = %d rows",
        len(df), len(MODELS), len(long),
    )
    return long[["date_key", "month_start", "model_name", "forecast"]]
