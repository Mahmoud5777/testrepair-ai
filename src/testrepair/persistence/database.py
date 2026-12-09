"""Resolve the local storage directory and apply packaged Alembic revisions."""

import os
from pathlib import Path
from threading import Lock

from alembic import command
from alembic.config import Config
from sqlalchemy import URL, Connection, Engine, create_engine, event

from testrepair.local_config import load_runtime_settings

_MIGRATION_LOCK = Lock()


def storage_directory(path: Path | str | None) -> Path:
    configured = path if path is not None else os.getenv("TESTREPAIR_STORAGE_DIR")
    if not configured:
        configured = load_runtime_settings().storage_path
    return (Path(configured).expanduser() if configured else Path.home() / ".testrepair-ai").resolve()


def migration_config(connection: Connection) -> Config:
    config = Config()
    location = Path(__file__).with_name("migrations")
    config.set_main_option("script_location", location.as_posix().replace("%", "%%"))
    config.attributes["connection"] = connection
    return config


def open_database(root: Path) -> Engine:
    root.mkdir(mode=0o700, parents=True, exist_ok=True)
    database = root / "testrepair.db"
    if database.resolve() != database:
        raise ValueError("The database must be a regular file in the storage directory")
    engine = create_engine(
        URL.create("sqlite", database=str(database)), connect_args={"timeout": 30},
        hide_parameters=True,
    )

    @event.listens_for(engine, "connect")
    def enable_foreign_keys(dbapi_connection, _):
        cursor = dbapi_connection.cursor()
        try:
            cursor.execute("PRAGMA foreign_keys = ON")
        finally:
            cursor.close()

    try:
        with _MIGRATION_LOCK, engine.connect() as connection:
            # Serialize upgrades when two commands open a new store at once.
            connection.exec_driver_sql("BEGIN IMMEDIATE")
            command.upgrade(migration_config(connection), "head")
            connection.commit()
    except BaseException:
        engine.dispose()
        raise
    return engine
