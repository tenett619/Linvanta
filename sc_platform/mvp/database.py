import logging
import sqlite3
from contextlib import closing
from datetime import datetime, timezone
from pathlib import Path
from tempfile import mkstemp
from os import close

from sqlalchemy import create_engine, event, inspect
from sqlalchemy.orm import Session

from .demo_fixtures import DEMO_DATE, demand_history, seed, v2_demand_history
from .models import Base, Demand

DEFAULT_PATH = Path(__file__).resolve().parents[2] / "data" / "simulation.sqlite3"
FIXTURE_VERSION = 3
logger = logging.getLogger(__name__)


def open_database(path: Path):
    path.parent.mkdir(parents=True, exist_ok=True)
    engine = create_engine(f"sqlite:///{path}")

    @event.listens_for(engine, "connect")
    def enable_integrity(connection, _):
        connection.execute("PRAGMA foreign_keys = ON")

    return engine


def _version(connection):
    return connection.exec_driver_sql("PRAGMA user_version").scalar_one()


def _load_fixtures(connection):
    with Session(bind=connection) as session:
        seed(session)
        session.flush()
    connection.exec_driver_sql(f"PRAGMA user_version = {FIXTURE_VERSION}")


def migrate(engine):
    with engine.begin() as connection:
        connection.exec_driver_sql("BEGIN IMMEDIATE")
        version = _version(connection)
        if version in (1, 2, FIXTURE_VERSION):
            if version == 2:
                logger.info("Keeping Demo fixtures v2. Stop Linvanta and run python -m sc_platform.mvp.database --refresh to update synthetic demand.")
            return
        if version != 0 or inspect(connection).get_table_names():
            raise RuntimeError(f"Refusing to initialize an unrecognized Demo database (version {version})")
        Base.metadata.create_all(connection)
        _load_fixtures(connection)
        logger.info("Initialized Demo fixtures v%s", FIXTURE_VERSION)


def refresh_demo(path: Path) -> Path | None:
    """Replace unchanged v2 demand fixtures after a validated SQLite backup."""
    if not path.is_file() or path.is_symlink() or path.stat().st_nlink != 1:
        raise ValueError("Refresh requires an existing regular Demo database")
    engine = open_database(path)
    try:
        with engine.begin() as connection:
            connection.exec_driver_sql("BEGIN IMMEDIATE")
            version = _version(connection)
            schema = inspect(connection)
            if version not in (1, 2, FIXTURE_VERSION) or set(schema.get_table_names()) != set(Base.metadata.tables):
                raise ValueError("Not a recognized Demo fixture database")
            for table in Base.metadata.tables.values():
                if {col["name"] for col in schema.get_columns(table.name)} != set(table.columns.keys()):
                    raise ValueError(f"Unexpected Demo table layout: {table.name}")
            if version == FIXTURE_VERSION:
                return None
            if version == 1:
                raise ValueError("Demo v1 is preserved. Use an isolated fresh Demo to run v3.")
            if connection.exec_driver_sql("SELECT name FROM sqlite_schema WHERE type IN ('view', 'trigger')").first():
                raise ValueError("Unexpected Demo views or triggers; no fixture rows changed")

            demand = Demand.__table__
            existing = connection.execute(
                demand.select().with_only_columns(demand.c.sku, demand.c.day, demand.c.units)
                .order_by(demand.c.sku, demand.c.day)
            ).all()
            if existing != sorted(v2_demand_history()):
                raise ValueError("Demo demand has local changes or differs from v2 fixtures; no rows changed")

            timestamp = datetime.now(timezone.utc).strftime("%Y%m%dT%H%M%SZ")
            fd, name = mkstemp(prefix=f"{path.name}.backup-{timestamp}-", dir=path.parent)
            close(fd)
            backup = Path(name)
            try:
                # The write lock prevents concurrent changes; the second connection reads
                # the last committed state, including data in SQLite's WAL if present.
                with closing(sqlite3.connect(path.resolve().as_uri() + "?mode=ro", uri=True)) as source, \
                        closing(sqlite3.connect(backup)) as destination:
                    source.backup(destination)
                    if destination.execute("PRAGMA integrity_check").fetchall() != [("ok",)]:
                        raise RuntimeError("Demo backup failed SQLite integrity check")
            except Exception:
                backup.unlink(missing_ok=True)
                raise

            connection.execute(demand.delete())
            connection.execute(demand.insert(), [
                {"sku": sku, "day": day, "units": units} for sku, day, units in demand_history()
            ])
            connection.exec_driver_sql(f"PRAGMA user_version = {FIXTURE_VERSION}")
        return backup
    finally:
        engine.dispose()


def main():
    import argparse

    parser = argparse.ArgumentParser(description="Back up and upgrade the standalone Demo fixture database")
    parser.add_argument("--refresh", action="store_true", required=True)
    parser.parse_args()
    try:
        backup = refresh_demo(DEFAULT_PATH)
    except (ValueError, sqlite3.Error) as error:
        parser.exit(1, f"{error}\n")
    print(f"Demo fixtures upgraded. Backup: {backup}" if backup else "Demo fixtures already current.")


if __name__ == "__main__":
    main()
