"""Extract: download the source CSV and read the forecasts, no cleaning here."""

from datetime import date
from urllib.request import urlopen

import pandas as pd

from config import FORECAST_CSV, PROJECT_ROOT, RAW_DIR, SOURCE_URL, get_logger

log = get_logger("extract")


def extract_sales() -> pd.DataFrame:
    RAW_DIR.mkdir(parents=True, exist_ok=True)
    raw_path = RAW_DIR / f"example_retail_sales_{date.today():%Y%m%d}.csv"

    # save the raw bytes with a date first, so if the source ever changes we can see what an old run loaded
    with urlopen(SOURCE_URL, timeout=30) as response:
        raw_path.write_bytes(response.read())
    log.info("Downloaded source CSV to %s", raw_path.relative_to(PROJECT_ROOT))

    raw = pd.read_csv(raw_path)
    log.info("Extracted %d sales rows", len(raw))
    return raw


def extract_forecasts() -> pd.DataFrame:
    forecasts = pd.read_csv(FORECAST_CSV)
    log.info("Extracted %d forecast months from %s", len(forecasts), FORECAST_CSV.name)
    return forecasts
