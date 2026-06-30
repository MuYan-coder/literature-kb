from sqlalchemy import create_engine
from sqlalchemy.engine import Engine

from core.config import Settings, get_settings
from db.models import render_all_create_table_sql
from db.source_mysql import ConnectionStatus, check_engine_connection


def create_app_engine(settings: Settings | None = None) -> Engine:
    active_settings = settings or get_settings()
    return create_engine(
        active_settings.app_database_url,
        pool_pre_ping=True,
        hide_parameters=True,
        connect_args={"connect_timeout": 5},
    )


def check_app_connection(settings: Settings | None = None) -> ConnectionStatus:
    engine = create_app_engine(settings)
    try:
        return check_engine_connection(engine)
    finally:
        engine.dispose()


def render_app_table_sql(table_prefix: str | None = None, settings: Settings | None = None) -> list[str]:
    active_settings = settings or get_settings()
    prefix = table_prefix if table_prefix is not None else active_settings.app_table_prefix
    return render_all_create_table_sql(prefix)
