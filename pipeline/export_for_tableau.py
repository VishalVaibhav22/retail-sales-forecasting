"""Export each KPI view to exports/<view>.csv for the Tableau dashboard."""

import pandas as pd
import psycopg
from psycopg import sql

from config import EXPORT_DIR, VIEWS, get_database_url, get_logger

log = get_logger("export")


def export_views(database_url: str) -> None:
    EXPORT_DIR.mkdir(parents=True, exist_ok=True)

    with psycopg.connect(database_url) as conn:
        for view in VIEWS:
            # sql.Identifier quotes the view name properly instead of f-stringing it into the query
            query = sql.SQL("SELECT * FROM {}").format(sql.Identifier(view))
            cur = conn.execute(query)
            columns = [col.name for col in cur.description]
            df = pd.DataFrame(cur.fetchall(), columns=columns)

            # CSVs rather than a live connection, Tableau Public can't reach a local database
            path = EXPORT_DIR / f"{view}.csv"
            df.to_csv(path, index=False)
            log.info("Exported %-22s %4d rows -> exports/%s", view, len(df), path.name)


if __name__ == "__main__":
    export_views(get_database_url())
