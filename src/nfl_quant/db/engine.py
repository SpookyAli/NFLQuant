"""SQLAlchemy engine construction."""

from sqlalchemy import create_engine
from sqlalchemy.engine import Engine

from nfl_quant.config.settings import Settings, get_settings


def build_engine(settings: Settings | None = None) -> Engine:
    """Build the SQLAlchemy engine for the configured database."""

    config = settings or get_settings()

    return create_engine(
        config.database_url.get_secret_value(),
        echo=config.sql_echo,
        pool_pre_ping=True,
    )