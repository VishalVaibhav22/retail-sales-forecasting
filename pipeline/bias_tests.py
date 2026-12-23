"""Forecast bias and fairness tests: each model's forecast is the plan, actual sales are the achievement."""

import pandas as pd
from scipy import stats

from config import EXPORT_DIR, FORECAST_CSV, MODELS, RAW_DIR, get_logger
from extract import extract_sales
from transform import transform_sales

log = get_logger("bias")

# standard SFE benchmark: below this the factor explains too little of PTP to call it bias
R2_THRESHOLD = 0.3

FACTORS = {
    "time_index": "Time index (month 1..n)",
    "yoy_growth_pct": "YoY growth of actual sales (%)",
    "prev_month_yoy_pct": "Previous month's YoY growth (%)",
    "is_q4": "Q4 flag (Oct-Dec = 1)",
    "sales_billions": "Actual sales level (billions)",
}

# same-month YoY shares the actual with PTP, so a sales surprise lifts both; a high R² there
# isn't evidence the plan was unfair (prev_month_yoy_pct is the fair version of this test)
MECHANICAL_FACTORS = {"yoy_growth_pct"}


def load_back_test() -> pd.DataFrame:
    """Read the walk-forward back-test (one row per test month)."""
    df = pd.read_csv(FORECAST_CSV, parse_dates=["date"])
    return df.sort_values("date").reset_index(drop=True)


def load_sales_history() -> pd.Series:
    """Full monthly sales history indexed by month, from the latest raw copy (or a fresh download)."""
    raw_files = sorted(RAW_DIR.glob("example_retail_sales_*.csv"))
    # file names end in YYYYMMDD, so the last one after sorting is the newest
    raw = pd.read_csv(raw_files[-1]) if raw_files else extract_sales()
    sales = transform_sales(raw)
    return sales.set_index("month_start")["sales"]


def build_factors(back_test: pd.DataFrame, history: pd.Series) -> pd.DataFrame:
    """One row per test month with the four candidate bias factors."""
    dates = back_test["date"]
    # look up last year by date, not by shifting 12 rows, so a gap can't misalign it
    current = history.reindex(dates).to_numpy()
    last_year = history.reindex(dates - pd.DateOffset(years=1)).to_numpy()
    # previous month's YoY was already known when the forecast was made, unlike the same month's
    prev_month = dates - pd.DateOffset(months=1)
    prev = history.reindex(prev_month).to_numpy()
    prev_last_year = history.reindex(prev_month - pd.DateOffset(years=1)).to_numpy()

    return pd.DataFrame({
        "time_index": range(1, len(back_test) + 1),
        "yoy_growth_pct": (current / last_year - 1) * 100,
        "prev_month_yoy_pct": (prev / prev_last_year - 1) * 100,
        "is_q4": dates.dt.quarter.eq(4).astype(int).to_numpy(),
        # source values look like millions of dollars, so /1000 gives billions
        "sales_billions": back_test["actual"].to_numpy() / 1000,
    })


def ptp(actual: pd.Series, forecast: pd.Series) -> pd.Series:
    """Performance to plan in %: 100 means the month landed exactly on the forecast."""
    return actual / forecast * 100


def ptp_distribution(ptp_pct: pd.Series) -> dict:
    """Spread of PTP plus the share of months inside the usual SFE tolerance bands."""
    return {
        "ptp_mean": ptp_pct.mean(),
        "ptp_median": ptp_pct.median(),
        "ptp_std": ptp_pct.std(),
        "ptp_min": ptp_pct.min(),
        "ptp_max": ptp_pct.max(),
        "pct_within_97_103": ptp_pct.between(97, 103).mean() * 100,
        "pct_within_95_105": ptp_pct.between(95, 105).mean() * 100,
        "pct_outside_90_110": (~ptp_pct.between(90, 110)).mean() * 100,
    }


def bias_metrics(actual: pd.Series, forecast: pd.Series) -> dict:
    """Mean percentage error and how often the model over- vs under-forecast."""
    pct_error = (actual - forecast) / forecast * 100
    return {
        "mean_bias_pct": pct_error.mean(),
        "pct_over_forecast": (forecast > actual).mean() * 100,
        "pct_under_forecast": (forecast < actual).mean() * 100,
    }


def boom_bust(ptp_pct: pd.Series) -> dict:
    """Count PTP flips across 100% and the longest run of months on one side."""
    # a month exactly on plan is on neither side, so it's skipped rather than breaking a run
    sides = [1 if p > 100 else -1 for p in ptp_pct if p != 100]
    flips = sum(1 for a, b in zip(sides, sides[1:]) if a != b)

    longest = current = 1 if sides else 0
    for a, b in zip(sides, sides[1:]):
        current = current + 1 if a == b else 1
        longest = max(longest, current)

    return {"boom_bust_flips": flips, "longest_same_side_run": longest}


def single_factor_ols(x, y) -> dict:
    """OLS of y on one factor: slope, R² and the p-value of the slope."""
    fit = stats.linregress(x, y)
    return {"slope": fit.slope, "r2": fit.rvalue ** 2, "p_value": fit.pvalue}


def verdict(factor: str, r2: float) -> str:
    """SFE verdict for one factor, with mechanical factors labelled as such."""
    if r2 < R2_THRESHOLD:
        return "No meaningful bias"
    return "Mechanical, not plan bias" if factor in MECHANICAL_FACTORS else "Possible bias"


def run_bias_tests() -> tuple[pd.DataFrame, pd.DataFrame]:
    back_test = load_back_test()
    history = load_sales_history()
    factors = build_factors(back_test, history)

    # the CSV carries its own actuals; flag it if they ever drift from the source history
    mismatches = int((history.reindex(back_test["date"]).to_numpy() != back_test["actual"]).sum())
    if mismatches:
        log.warning("%d test months have actuals that differ from the source history", mismatches)
    log.info("Running bias tests on %d test months x %d models", len(back_test), len(MODELS))

    summary_rows, test_rows = [], []
    for column, (model_name, _) in MODELS.items():
        actual, forecast = back_test["actual"], back_test[column]
        ptp_pct = ptp(actual, forecast)

        summary_rows.append({
            "model": model_name,
            "months": len(ptp_pct),
            **ptp_distribution(ptp_pct),
            **bias_metrics(actual, forecast),
            **boom_bust(ptp_pct),
        })
        for factor in FACTORS:
            fit = single_factor_ols(factors[factor], ptp_pct)
            test_rows.append({
                "model": model_name,
                "factor": factor,
                **fit,
                "verdict": verdict(factor, fit["r2"]),
            })

    return pd.DataFrame(summary_rows), pd.DataFrame(test_rows)


def print_summary(summary: pd.DataFrame, tests: pd.DataFrame) -> None:
    print("\nFORECAST BIAS AND FAIRNESS (forecast = plan, actual = achievement)")
    print("=" * 72)
    for row in summary.itertuples():
        model_tests = tests[tests["model"] == row.model]
        top = model_tests.loc[model_tests["r2"].idxmax()]
        # mechanical flags don't count against the model, only real "Possible bias" ones do
        overall = ("Possible bias" if model_tests["verdict"].eq("Possible bias").any()
                   else "No meaningful bias")
        print(f"{row.model}")
        print(f"  PTP mean {row.ptp_mean:.2f}% | within 95-105%: {row.pct_within_95_105:.1f}% of months"
              f" | mean bias {row.mean_bias_pct:+.2f}%")
        print(f"  Highest R²: {FACTORS[top['factor']]} = {top['r2']:.3f} (p = {top['p_value']:.3f})"
              f" -> {top['verdict']}")
        print(f"  Overall: {overall}")


def main() -> None:
    summary, tests = run_bias_tests()

    EXPORT_DIR.mkdir(parents=True, exist_ok=True)
    summary.to_csv(EXPORT_DIR / "ptp_summary.csv", index=False)
    tests.to_csv(EXPORT_DIR / "bias_test_results.csv", index=False)
    log.info("Exported exports/ptp_summary.csv (%d rows) and exports/bias_test_results.csv (%d rows)",
             len(summary), len(tests))

    print_summary(summary, tests)


if __name__ == "__main__":
    main()
