from nfl_quant.config.settings import Settings
from nfl_quant.db.engine import build_engine


def test_build_engine_uses_configured_database_url() -> None:
    settings = Settings(
        _env_file=None,
        database_url="sqlite+pysqlite:///:memory:",
    )

    engine = build_engine(settings)

    try:
        assert engine.url.drivername == "sqlite+pysqlite"
        assert engine.pool is not None
    finally:
        engine.dispose()