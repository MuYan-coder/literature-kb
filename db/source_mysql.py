from dataclasses import dataclass

from sqlalchemy import create_engine, text
from sqlalchemy.engine import Engine
from sqlalchemy.exc import SQLAlchemyError

from core.config import Settings, get_settings


@dataclass(frozen=True)
class ConnectionStatus:
    ok: bool
    select_one: int | None = None
    current_database: str | None = None
    error_type: str | None = None


def create_source_engine(settings: Settings | None = None) -> Engine:
    active_settings = settings or get_settings()
    return create_engine(
        active_settings.source_database_url,
        pool_pre_ping=True,
        hide_parameters=True,
        connect_args={"connect_timeout": 5},
    )


def check_engine_connection(engine: Engine) -> ConnectionStatus:
    try:
        with engine.connect() as connection:
            select_one = connection.execute(text("SELECT 1")).scalar_one()
            current_database = _read_current_database(connection)
        return ConnectionStatus(ok=True, select_one=select_one, current_database=current_database)
    except SQLAlchemyError as exc:
        return ConnectionStatus(ok=False, error_type=exc.__class__.__name__)


def check_source_connection(settings: Settings | None = None) -> ConnectionStatus:
    engine = create_source_engine(settings)
    try:
        return check_engine_connection(engine)
    finally:
        engine.dispose()


def source_table_exists(settings: Settings | None = None) -> bool:
    active_settings = settings or get_settings()
    engine = create_source_engine(active_settings)
    try:
        with engine.connect() as connection:
            count = connection.execute(
                text(
                    "SELECT COUNT(*) FROM information_schema.tables "
                    "WHERE table_schema = DATABASE() AND table_name = :table_name"
                ),
                {"table_name": active_settings.source_paper_table},
            ).scalar_one()
        return bool(count)
    finally:
        engine.dispose()


def _read_current_database(connection) -> str | None:
    try:
        return connection.execute(text("SELECT DATABASE()")).scalar_one_or_none()
    except SQLAlchemyError:
        return None
