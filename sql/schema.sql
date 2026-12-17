-- full rebuild every run, the data is tiny so this is simpler than incremental loads.
-- CASCADE also drops the views, views.sql recreates them once the checks pass
DROP TABLE IF EXISTS fact_forecast, fact_sales, dim_model, dim_date CASCADE;

CREATE TABLE dim_date (
    date_key    INT PRIMARY KEY,            -- YYYYMM, e.g. 201512
    month_start DATE NOT NULL UNIQUE,
    year        INT NOT NULL,
    quarter     INT NOT NULL,
    month       INT NOT NULL,
    month_name  VARCHAR(9) NOT NULL,
    is_q4       BOOLEAN NOT NULL            -- quick holiday-quarter filter for Tableau
);

CREATE TABLE dim_model (
    model_key  SERIAL PRIMARY KEY,
    model_name TEXT NOT NULL UNIQUE,
    model_type TEXT NOT NULL CHECK (model_type IN ('baseline', 'advanced'))
);

-- no NOT NULL / CHECK on sales on purpose: quality_checks.py counts bad values
-- instead of the insert dying on the first one
CREATE TABLE fact_sales (
    date_key INT PRIMARY KEY REFERENCES dim_date (date_key),
    sales    NUMERIC
);

-- no error column, errors are worked out in the views so they can't go stale
CREATE TABLE fact_forecast (
    date_key  INT NOT NULL REFERENCES dim_date (date_key),
    model_key INT NOT NULL REFERENCES dim_model (model_key),
    forecast  NUMERIC,
    PRIMARY KEY (date_key, model_key)
);
