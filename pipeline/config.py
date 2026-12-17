"""Shared settings for the pipeline: paths, DB url, model names and the logger."""

import logging
import os
from pathlib import Path

from dotenv import load_dotenv

# anchor everything to the repo root so the scripts work no matter where you run them from
PROJECT_ROOT = Path(__file__).resolve().parent.parent

load_dotenv(PROJECT_ROOT / ".env")

SOURCE_URL = (
    "https://raw.githubusercontent.com/facebook/prophet/main/examples/"
    "example_retail_sales.csv"
)

RAW_DIR = PROJECT_ROOT / "data" / "raw"
FORECAST_CSV = PROJECT_ROOT / "forecast_vs_actual.csv"
SQL_DIR = PROJECT_ROOT / "sql"
SCHEMA_SQL = SQL_DIR / "schema.sql"
VIEWS_SQL = SQL_DIR / "views.sql"
EXPORT_DIR = PROJECT_ROOT / "exports"
LOG_DIR = PROJECT_ROOT / "logs"
LOG_FILE = LOG_DIR / "pipeline.log"

# CSV header -> (clean name, type), so the forecasting script's column names don't end up in dim_model
MODELS = {
    "Naive (last month)": ("Naive", "baseline"),
    "Seasonal naive (same month last year)": ("Seasonal Naive", "baseline"),
    "SARIMA(1,1,1)(0,1,1,12)": ("SARIMA(1,1,1)(0,1,1,12)", "advanced"),
    "Gradient boosting (YoY growth)": ("Gradient Boosting (YoY Growth)", "advanced"),
}
SEASONAL_NAIVE_MODEL = "Seasonal Naive"

VIEWS = [
    "vw_monthly_kpis",
    "vw_seasonality",
    "vw_forecast_vs_actual",
    "vw_model_accuracy",
]


def get_database_url() -> str:
    url = os.getenv("DATABASE_URL")
    # catch the untouched .env.example value too, otherwise postgres gives a confusing auth error
    if not url or "YOUR_PASSWORD" in url:
        raise RuntimeError(
            "DATABASE_URL is not set. Copy .env.example to .env and put your "
            "PostgreSQL password in it."
        )
    return url


def get_logger(name: str) -> logging.Logger:
    parent = logging.getLogger("pipeline")

    # every module calls get_logger, so only add handlers once or each line gets printed several times
    if not parent.handlers:
        LOG_DIR.mkdir(parents=True, exist_ok=True)
        formatter = logging.Formatter(
            "%(asctime)s | %(levelname)-7s | %(name)s | %(message)s",
            datefmt="%Y-%m-%d %H:%M:%S",
        )
        console = logging.StreamHandler()
        console.setFormatter(formatter)
        file_handler = logging.FileHandler(LOG_FILE, encoding="utf-8")
        file_handler.setFormatter(formatter)
        parent.addHandler(console)
        parent.addHandler(file_handler)
        parent.setLevel(logging.INFO)

    return logging.getLogger(f"pipeline.{name}")
