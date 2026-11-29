"""Integration tests run in a separate, throwaway database (<name>_test).

The real database holds the append-only ledger and audit log. Test rows written there could
never be removed, so the tests must never touch it.
"""

import os

import pytest
from sqlalchemy import create_engine, text
from sqlalchemy.engine import make_url


@pytest.fixture(scope="session", autouse=True)
def isolated_test_database():
    if "DATABASE_URL" not in os.environ:
        yield
        return

    real = make_url(os.environ["DATABASE_URL"])
    test_url = real.set(database=f"{real.database}_test")
    admin = create_engine(real.set(database="postgres"), isolation_level="AUTOCOMMIT")
    with admin.connect() as c:
        c.execute(text(f'DROP DATABASE IF EXISTS "{test_url.database}" WITH (FORCE)'))
        c.execute(text(f'CREATE DATABASE "{test_url.database}"'))

    os.environ["DATABASE_URL"] = test_url.render_as_string(hide_password=False)
    from app.core.config import get_settings
    from app.db import get_engine

    get_settings.cache_clear()
    get_engine.cache_clear()

    from alembic import command
    from alembic.config import Config

    cfg = Config(os.path.join(os.path.dirname(__file__), "..", "..", "alembic.ini"))
    cfg.set_main_option("script_location", os.path.join(os.path.dirname(__file__), "..", "..", "migrations"))
    command.upgrade(cfg, "head")

    yield

    get_engine().dispose()
    get_settings.cache_clear()
    get_engine.cache_clear()
    with admin.connect() as c:
        c.execute(text(f'DROP DATABASE IF EXISTS "{test_url.database}" WITH (FORCE)'))
    admin.dispose()
    os.environ["DATABASE_URL"] = real.render_as_string(hide_password=False)
