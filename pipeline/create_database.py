"""One-time setup: creates the database from DATABASE_URL, so the password stays in .env."""

import psycopg
from psycopg import sql
from psycopg.conninfo import conninfo_to_dict

from config import get_database_url


def main() -> None:
    url = get_database_url()
    target_db = conninfo_to_dict(url)["dbname"]

    # retail doesn't exist yet, so connect to the default postgres db.
    # CREATE DATABASE can't run inside a transaction, hence autocommit
    with psycopg.connect(url, dbname="postgres", autocommit=True) as conn:
        exists = conn.execute(
            "SELECT 1 FROM pg_database WHERE datname = %s", (target_db,)
        ).fetchone()
        if exists:
            print(f'Database "{target_db}" already exists.')
        else:
            conn.execute(sql.SQL("CREATE DATABASE {}").format(sql.Identifier(target_db)))
            print(f'Created database "{target_db}".')


if __name__ == "__main__":
    main()
