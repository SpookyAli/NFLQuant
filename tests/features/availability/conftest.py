"""Self-contained injury fixtures; no database or source downloads."""

from datetime import UTC, datetime, timedelta

import pytest

from nfl_quant.ingestion.nflverse.injury_contract import adapt_injury, expected_schema


@pytest.fixture
def corpus():
    def make(
        season=2024,
        *,
        report="Out",
        practice="Limited Participation in Practice",
        modified=-2,
        observed=-1,
        team="HOU",
        gsis="00-0039359",
    ):
        kickoff = datetime(season, 12, 15, 18, tzinfo=UTC)
        game = dict(
            game_id=1,
            season=season,
            week=15,
            season_phase="regular",
            round_code=None,
            kickoff_at=kickoff,
            home_team_id=10,
            away_team_id=20,
        )
        payload = dict.fromkeys(expected_schema(season))
        payload.update(
            season=float(season) if season <= 2020 else season,
            week=15.0 if season <= 2020 else 15,
            game_type="REG",
            team=team,
            gsis_id=gsis,
            full_name="Cade Stover",
            first_name="Cade",
            last_name="Stover",
            position="TE",
            report_status=report,
            practice_status=practice,
        )
        if season <= 2024:
            payload["date_modified"] = kickoff + timedelta(hours=modified)
        else:
            payload["season_type"] = "REG"
        raw = adapt_injury(payload, season=season, observed_at=kickoff + timedelta(hours=observed))
        raw["source_id"] = 1
        mappings = [
            dict(source_id=1, external_id="HOU", team_id=10, valid_from=None, valid_to=None)
        ]
        ids = [dict(namespace="gsis", external_id=gsis, player_id=100)]
        return [game], [raw], mappings, ids, {100}

    return make
