# US Retail Sales Forecasting & Analytics Pipeline

An end-to-end analytics project on monthly US retail sales: a time-series forecasting study comparing statistical and machine learning approaches using walk-forward validation, plus a Python ETL pipeline that loads the data and forecasts into a PostgreSQL star schema, validates it with automated data-quality checks, computes KPIs in SQL views and exports them for a Tableau dashboard.

**Architecture:** Source CSV → Python ETL → PostgreSQL star schema → Quality checks → SQL KPI views → CSV exports → Tableau dashboard

## Overview

This project implements and evaluates four forecasting methods:

- Naive Forecasting
- Seasonal Naive Forecasting
- SARIMA
- Gradient Boosting Regression

The objective is to compare simple forecasting baselines with advanced statistical and machine learning models on historical US retail sales data.

On top of the forecasting study, the analytics pipeline covers:

- **ETL:** extract, clean and reshape the source data and model forecasts with pandas
- **Data warehousing:** a PostgreSQL star schema with date and model dimensions
- **Data quality:** nine automated SQL checks that stop the pipeline on bad data
- **SQL analytics:** KPI views built with window functions, CTEs and aggregations
- **Reporting:** CSV exports that feed a Tableau dashboard

## Dataset

- **Source:** [Facebook Prophet GitHub Repository](https://raw.githubusercontent.com/facebook/prophet/main/examples/example_retail_sales.csv)
- **Frequency:** Monthly
- **Period:** January 1992 – May 2016
- **Observations:** 293
- **Target Variable:** Retail Sales

## Methodology

Used one-month-ahead walk-forward validation over the final 36 months (June 2013 – May 2016).

For each test month, models were trained using only historical observations available before that month to prevent data leakage.

### Models Implemented

1. **Naive Forecasting:** Uses the previous month's sales as the next month's prediction.
2. **Seasonal Naive Forecasting:** Uses sales from the same month in the previous year.
3. **SARIMA:** Seasonal ARIMA model with parameters SARIMA(1,1,1)(0,1,1,12).
4. **Gradient Boosting:** Predicts year-over-year log growth using engineered historical features and converts predicted growth back into sales values.

## Model Performance

Models were evaluated using Mean Absolute Percentage Error (MAPE) and Root Mean Squared Error (RMSE).

| Model | MAPE (%) | RMSE |
|---|---:|---:|
| SARIMA(1,1,1)(0,1,1,12) | 1.30 | 6,944 |
| Gradient Boosting (YoY Growth) | 1.44 | 7,575 |
| Seasonal Naive | 3.23 | 15,522 |
| Naive | 6.70 | 41,451 |

SARIMA achieved the lowest forecasting error, with Gradient Boosting performing closely. Both advanced models outperformed the seasonal naive baseline.

These metrics are recomputed independently in SQL by the `vw_model_accuracy` view, and the warehouse results match the Python results exactly for all four models (36 months tested each).

## Data Pipeline & Warehouse

The pipeline (`pipeline/`) rebuilds the warehouse from scratch on every run. The schema rebuild and all inserts run in a single transaction, so a failed load leaves the previous warehouse untouched.

### Star Schema (`sql/schema.sql`)

| Table | Type | Grain | Columns |
|---|---|---|---|
| `dim_date` | Dimension | One row per calendar month | `date_key` (PK, YYYYMM), `month_start`, `year`, `quarter`, `month`, `month_name`, `is_q4` |
| `dim_model` | Dimension | One row per forecasting model | `model_key` (PK, SERIAL), `model_name` (unique), `model_type` (`baseline` / `advanced`) |
| `fact_sales` | Fact | One row per month | `date_key` (PK, FK → `dim_date`), `sales` |
| `fact_forecast` | Fact | One row per month per model | `date_key` (FK → `dim_date`), `model_key` (FK → `dim_model`), `forecast`; PK (`date_key`, `model_key`) |

Naive and Seasonal Naive are `baseline` models; SARIMA and Gradient Boosting are `advanced`. Forecast errors are not stored: they are derived from forecast and actual in the views, so they can never go out of sync with the data.

### Pipeline Steps

| Step | Module | What it does |
|---|---|---|
| Configure | `config.py` | Paths, `DATABASE_URL` (from `.env`), model-name mapping, logging to the console and `logs/pipeline.log` |
| Extract | `extract.py` | Downloads the source CSV, saves a dated raw copy in `data/raw/`, reads `forecast_vs_actual.csv` |
| Transform | `transform.py` | Renames to `month_start`/`sales`, casts types, drops nulls/duplicates, sorts, builds `date_key`; builds `dim_date` for every month in range; reshapes forecasts wide → long (one row per month × model) |
| Load | `load.py` | Runs `schema.sql` and inserts all tables in one transaction, looking up `model_key` from `dim_model`; separately creates the views |
| Validate | `quality_checks.py` | Runs nine SQL checks against the loaded warehouse; logs PASS/FAIL and stops the pipeline if any fail |
| Publish | `load.py` → `views.sql` | Creates the KPI views (only after every check passes) |
| Export | `export_for_tableau.py` | Writes each view to `exports/<view>.csv` |
| Orchestrate | `run_pipeline.py` | Runs every step in order with timing and error logging; exits with a non-zero code on failure |
| Report | `insights.py` | Prints the key insights, queried from the views |

A full run loads 293 months into `fact_sales`, 293 months into `dim_date`, 4 models into `dim_model` and 144 rows (36 months × 4 models) into `fact_forecast`, and finishes in about one second.

## Data Quality Checks

Each check is a SQL query that counts bad rows: 0 means PASS. They run after loading, so they test what the dashboard will actually read.

| Check | Fails when |
|---|---|
| No null sales | a month has no sales value |
| No negative sales | a sales value is below zero |
| No duplicate months | a month appears more than once in `fact_sales` |
| No missing months | a month in `dim_date` has no row in `fact_sales` (a gap would break the 12-month `LAG`) |
| Every forecast month has an actual | a forecast has no matching actual sales value |
| Every model has the same number of forecasts | a model has fewer forecasts than the others |
| No null or negative forecasts | a forecast is missing or below zero |
| Sales row count matches extracted data | `fact_sales` rows ≠ rows extracted from the source |
| Forecast row count matches extracted data | `fact_forecast` rows ≠ extracted months × number of models |

If any check fails, the pipeline logs every failure, stops before the views and exports are refreshed (so the dashboard keeps the last good data) and exits with code 1.

**Tested:** making one sales value negative directly in the database (December 2015: 518253 → -518253) and re-running with `--skip-load` produced `FAIL  No negative sales  bad rows: 1`. The pipeline stopped with exit code 1 and left the exports unchanged. A normal re-run reloaded the warehouse and all nine checks passed.

## KPI Views

Defined in `sql/views.sql` and exported to `exports/`.

| View | Rows | Contents |
|---|---:|---|
| `vw_monthly_kpis` | 293 | Monthly sales, `sales_last_year` (`LAG` 12), `yoy_growth_pct`, `rolling_3m_avg` (`AVG` over `ROWS BETWEEN 2 PRECEDING AND CURRENT ROW`), `rank_in_year` (`RANK() OVER (PARTITION BY year ORDER BY sales DESC)`) |
| `vw_seasonality` | 12 | For complete years only, each calendar month's average % above/below its year's average month |
| `vw_forecast_vs_actual` | 144 | Month, model, actual, forecast, error (forecast − actual) and absolute % error |
| `vw_model_accuracy` | 4 | Per model: months tested, MAPE % and RMSE, computed in SQL |

## Key Insights

Generated by `python pipeline/insights.py` from the KPI views:

1. **Strong holiday seasonality:** across 24 complete years (1992–2015), December sales are on average **18.4% above** an average month of the same year, while February is the lowest at **12.3% below** (January is close behind at 12.1% below).
2. **Steady long-term growth:** annual sales grew from 2,014,102 (1992) to 5,330,044 (2015), a **compound annual growth rate of 4.32%** over 23 years.
3. **Recession impact:** the worst year-over-year change was **2009, at -7.44%** (4,391,778 → 4,064,965).
4. **Forecasting value:** the best model, SARIMA(1,1,1)(0,1,1,12), achieved **1.30% MAPE** against **3.23%** for the seasonal naive baseline, **59.8% lower forecast error**.

## Forecast Bias and Fairness Testing

This borrows the way Sales Force Excellence teams test whether sales targets are fair: each model's forecast is treated as the plan and actual sales as the achievement. For every test month, performance to plan (PTP = actual / forecast) is calculated. Each model is then summarised by its PTP distribution, its mean bias ((actual - forecast) / forecast, so positive means under-forecast) and its boom-bust pattern (how often PTP crosses 100%). Finally, PTP is regressed separately on five factors: a time trend, year-over-year growth of actual sales in the same month, year-over-year growth in the previous month (both from the full history), a Q4 flag and the sales level. Following the usual SFE benchmark, R² < 0.3 counts as no meaningful bias.

Same-month YoY growth gets the verdict "Mechanical, not plan bias" rather than "Possible bias": it is computed from the same month's actual sales that sit in PTP, so any sales surprise raises both, while previous-month YoY growth (already known when the forecast was made) is the fair test of the plan.

| Model | PTP mean | Months within 95–105% | Mean bias | Boom-bust flips | Previous-month YoY R² | Same-month YoY R² | Overall verdict |
|---|---:|---:|---:|---:|---:|---:|---|
| Naive | 100.63% | 55.6% | +0.63% | 25 | 0.015 | 0.033 | Possible bias (sales level R² 0.502) |
| Seasonal Naive | 103.36% | 83.3% | +3.36% | 0 | 0.073 | 1.000 (mechanical) | No meaningful bias |
| SARIMA(1,1,1)(0,1,1,12) | 99.88% | 100.0% | -0.12% | 22 | 0.062 | 0.486 (mechanical) | No meaningful bias |
| Gradient Boosting (YoY Growth) | 99.50% | 100.0% | -0.50% | 13 | 0.008 | 0.588 (mechanical) | No meaningful bias |

SARIMA's R² for the other factors: time trend 0.000, Q4 flag 0.006, sales level 0.155.

```powershell
python pipeline/bias_tests.py
```

It reads `forecast_vs_actual.csv` and the raw sales history directly, so no database is needed; scipy comes with `requirements-pipeline.txt`. It writes `exports/ptp_summary.csv` and `exports/bias_test_results.csv`.

**What it means for SARIMA:** on average it is close to plan (PTP mean 99.88%, every month within 95–105%), and none of the factors known at forecast time explains its PTP (all R² ≤ 0.155). This back-test therefore shows no evidence of plan bias, though it is a limited check rather than proof.

Caveats:
- 36 test months is a small sample, so these results point to patterns worth monitoring rather than proven bias.
- The sales-level factor also uses the same month's actual sales, so part of its correlation can be mechanical too. It is kept as the standard SFE factor and labelled with the normal verdict.
- For Seasonal Naive the same-month YoY result is true by construction: its forecast is last year's sales, so PTP equals 1 + YoY growth and R² is exactly 1.
- Naive's sales-level flag reflects seasonality it can't follow: big months such as December beat the previous month's value.

## Visualizations

### Historical US Retail Sales (1992–2016)

![Historical Retail Sales](sales_history.png)

### Actual vs Forecasted Sales

![Forecast Comparison](forecast_comparison.png)

### Tableau Dashboard

**[View the interactive Tableau dashboard](https://public.tableau.com/app/profile/vishal.vaibhav7197/viz/USRetailSalesForecastingDashboard/Dashboard)**

[![US Retail Sales Tableau Dashboard](Dashboard.png)](https://public.tableau.com/app/profile/vishal.vaibhav7197/viz/USRetailSalesForecastingDashboard/Dashboard)

## Technologies Used

- **Language:** Python
- **Data Processing:** Pandas, NumPy
- **Machine Learning:** Scikit-learn
- **Statistical Forecasting:** Statsmodels
- **Visualization:** Matplotlib
- **Development Environment:** Jupyter Notebook
- **Database / Data Warehouse:** PostgreSQL (psycopg 3)
- **Query Language:** SQL (window functions, CTEs, views)
- **Dashboarding:** Tableau

## Project Structure

```text
retail-sales-forecasting/
│
├── forecast_retail_sales.py
├── forecast_retail_sales.ipynb
├── forecast_vs_actual.csv
├── model_metrics.csv
├── sales_history.png
├── forecast_comparison.png
├── dashboard.png
├── requirements.txt
├── requirements-pipeline.txt
├── pipeline/
│   ├── config.py
│   ├── create_database.py
│   ├── extract.py
│   ├── transform.py
│   ├── load.py
│   ├── quality_checks.py
│   ├── export_for_tableau.py
│   ├── run_pipeline.py
│   ├── insights.py
│   └── bias_tests.py
├── sql/
│   ├── schema.sql
│   └── views.sql
├── exports/
│   ├── vw_monthly_kpis.csv
│   ├── vw_seasonality.csv
│   ├── vw_forecast_vs_actual.csv
│   ├── vw_model_accuracy.csv
│   ├── ptp_summary.csv
│   └── bias_test_results.csv
├── docker-compose.yml
├── .env.example
├── README.md
└── .gitignore
```

`data/raw/` (dated raw downloads), `logs/` and `.env` are created locally and git-ignored.

## How to Run

All commands are for Windows PowerShell, run from the project root.

### 1. Forecasting

```powershell
pip install -r requirements.txt
python forecast_retail_sales.py
```

This regenerates `forecast_vs_actual.csv`, `model_metrics.csv` and the two charts. The notebook `forecast_retail_sales.ipynb` contains the same analysis.

### 2. Analytics pipeline with native PostgreSQL (Windows)

1. Install the pipeline dependencies:

   ```powershell
   pip install -r requirements-pipeline.txt
   ```

2. Create `.env` from the template and replace `YOUR_PASSWORD` with your PostgreSQL password. `.env` is git-ignored. If the password contains `@ : / # %`, URL-encode them (for example `@` → `%40`, `%` → `%25`).

   ```powershell
   Copy-Item .env.example .env
   code .env
   ```

3. Create the `retail` database (one time). This script reuses the credentials in `.env`:

   ```powershell
   python pipeline/create_database.py
   ```

   Alternatively use psql (prompts for the password):

   ```powershell
   & "C:\Program Files\PostgreSQL\18\bin\psql.exe" -U postgres -c "CREATE DATABASE retail;"
   ```

   or, in pgAdmin, right-click **Databases → Create → Database…** and name it `retail`. Adjust the version folder (`18`) to match your installation.

4. Run the pipeline and print the insights:

   ```powershell
   python pipeline/run_pipeline.py
   python pipeline/insights.py
   ```

   `python pipeline/run_pipeline.py --skip-load` re-checks and re-exports the warehouse as it currently is, without reloading it.

### 3. Optional: PostgreSQL in Docker

If you use Docker instead of a native install, `docker-compose.yml` starts PostgreSQL 16 with user, password and database all set to `retail`:

```powershell
docker compose up -d
```

Set this in `.env`, then run steps 3–4 above (the database already exists, so `create_database.py` just confirms it):

```text
DATABASE_URL=postgresql://retail:retail@localhost:5432/retail
```

The container uses port 5432, so stop any native PostgreSQL service on that port first.

## Limitations

- Uses one aggregate national sales series rather than store-level or product-category data.
- Evaluation covers only one 36-month test window.
- Model parameters were selected once and not tuned.
- Only one-month-ahead forecasting was evaluated.
- Results may not generalize to other retailers or markets.
- The pipeline does a full reload each run, which suits this small dataset; larger data would need incremental loads.

## Future Improvements

- Incorporate promotional, pricing, and holiday-related variables.
- Evaluate longer forecasting horizons.
- Experiment with additional forecasting models.
- Extend the analysis to individual retail categories and markets.
- Schedule the pipeline (e.g. Airflow) and model the transformations in dbt

## Author

**Vishal Vaibhav**
