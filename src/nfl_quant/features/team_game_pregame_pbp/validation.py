"""Independent SQL checks for persisted pregame PBP provenance."""

from dataclasses import dataclass
from importlib.resources import files

from sqlalchemy import text

from nfl_quant.features.team_game_pbp.definitions import (
    TEAM_GAME_PBP_FEATURE_VERSION,
    normalize_seasons,
)
from nfl_quant.features.team_game_pregame_pbp.definitions import (
    TEAM_GAME_PREGAME_PBP_FEATURE_VERSION,
)

SUMMARY_SQL = text("""
    SELECT count(*) AS feature_rows, max(f.updated_at) AS max_updated_at
    FROM features.team_game_pregame_pbp AS f
    JOIN core.game AS g ON g.game_id = f.game_id
    WHERE g.season = :season AND f.feature_version = :feature_version
""")


@dataclass(frozen=True, slots=True)
class PregameSeasonReport:
    season: int
    feature_rows: int
    max_updated_at: object
    violations: tuple[tuple[tuple[str, object], ...], ...]

    @property
    def violation_count(self):
        return len(self.violations)


@dataclass(frozen=True, slots=True)
class PregameValidationReport:
    seasons: tuple[PregameSeasonReport, ...]

    @property
    def violation_count(self):
        return sum(r.violation_count for r in self.seasons)


def validate_pregame_pbp(engine, seasons):
    requested = normalize_seasons(seasons)
    validation = text(files(__package__).joinpath("validation.sql").read_text(encoding="utf-8"))
    reports = []
    with engine.connect() as connection:
        connection = connection.execution_options(isolation_level="REPEATABLE READ")
        with connection.begin():
            connection.execute(text("SET TRANSACTION READ ONLY"))
            for season in requested:
                parameters = dict(
                    season=season,
                    feature_version=TEAM_GAME_PREGAME_PBP_FEATURE_VERSION,
                    source_feature_version=TEAM_GAME_PBP_FEATURE_VERSION,
                )
                violations = connection.execute(validation, parameters).mappings().all()
                summary = connection.execute(SUMMARY_SQL, parameters).mappings().one()
                reports.append(
                    PregameSeasonReport(
                        season,
                        summary["feature_rows"],
                        summary["max_updated_at"],
                        tuple(tuple(row.items()) for row in violations),
                    )
                )
    return PregameValidationReport(tuple(reports))
