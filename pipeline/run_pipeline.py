"""Runs the whole pipeline. Exits with 1 on failure so a scheduler can tell it failed."""

import argparse
import sys
import time

from config import MODELS, get_database_url, get_logger
from export_for_tableau import export_views
from extract import extract_forecasts, extract_sales
from load import create_views, load_warehouse
from quality_checks import DataQualityError, run_quality_checks
from transform import build_dim_date, transform_forecasts, transform_sales

log = get_logger("run")


def run_step(name, func, *args):
    log.info("-- %s: started", name)
    start = time.perf_counter()
    result = func(*args)
    log.info("-- %s: done in %.2fs", name, time.perf_counter() - start)
    return result


def main(skip_load: bool = False) -> int:
    started = time.perf_counter()
    log.info("========== Pipeline run started ==========")
    try:
        database_url = get_database_url()

        raw_sales = run_step("Extract sales", extract_sales)
        raw_forecasts = run_step("Extract forecasts", extract_forecasts)

        sales = run_step("Transform sales", transform_sales, raw_sales)
        forecasts = run_step("Transform forecasts", transform_forecasts, raw_forecasts)
        dim_date = run_step("Build dim_date", build_dim_date, sales, forecasts)

        # --skip-load checks the warehouse as it is, useful for testing the checks on data broken by hand
        if skip_load:
            log.warning("-- Load: skipped (--skip-load); checking the warehouse as it is")
        else:
            run_step("Load warehouse", load_warehouse, database_url, sales, dim_date, forecasts)

        # expected counts come from the raw extract, so rows lost in transform get caught too
        run_step(
            "Quality checks", run_quality_checks, database_url,
            len(raw_sales), len(raw_forecasts) * len(MODELS),
        )
        run_step("Create views", create_views, database_url)
        run_step("Export for Tableau", export_views, database_url)

    except DataQualityError as exc:
        # stops before views/exports, so the dashboard keeps the last good data
        log.error("Pipeline stopped: %s", exc)
        log.error("========== Pipeline FAILED after %.2fs ==========",
                  time.perf_counter() - started)
        return 1
    except Exception:
        log.exception("Pipeline stopped by an unexpected error")
        log.error("========== Pipeline FAILED after %.2fs ==========",
                  time.perf_counter() - started)
        return 1

    log.info("========== Pipeline finished OK in %.2fs ==========",
             time.perf_counter() - started)
    return 0


if __name__ == "__main__":
    parser = argparse.ArgumentParser(description="US retail sales ETL pipeline")
    parser.add_argument(
        "--skip-load", action="store_true",
        help="skip the load step and validate/export the existing warehouse",
    )
    args = parser.parse_args()
    sys.exit(main(skip_load=args.skip_load))
