from nfl_quant.config.settings import Settings


def test_settings_accept_explicit_database_url() -> None:
    settings = Settings(
        _env_file=None,
        database_url="sqlite+pysqlite:///:memory:",
    )

    assert settings.environment == "development"
    assert settings.sql_echo is False
    assert (
        settings.database_url.get_secret_value()
        == "sqlite+pysqlite:///:memory:"
    )