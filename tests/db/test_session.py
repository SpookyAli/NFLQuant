from nfl_quant.config.settings import Settings
from nfl_quant.db.engine import build_engine
from nfl_quant.db.session import build_session_factory


def test_session_factory_binds_to_engine() -> None:
    settings = Settings(
        _env_file=None,
        database_url="sqlite+pysqlite:///:memory:",
    )

    engine = build_engine(settings)
    session_factory = build_session_factory(engine)

    try:
        with session_factory() as session:
            assert session.bind is engine
    finally:
        engine.dispose()