"""Small SQL-boundary fixtures run through the REAL accepted discovery functions."""

from contextlib import contextmanager
from datetime import UTC, datetime, timedelta
from hashlib import sha256

from sqlalchemy.dialects import postgresql

from .artifacts import write_json
from .sql import RLS, SafetyViolation, normalized

NOW = datetime(2030, 1, 1, tzinfo=UTC)
GSIS = "00-9999999"


def evidence(output):
    from nfl_quant.core.players.remediation.contracts import MANIFEST, SURFACES, digest

    record = dict(gsis_id=GSIS, espn_id="9999999")
    content = b'[{"gsis_id":"00-9999999","espn_id":"9999999"}]'
    (output / "synthetic_evidence.dat").write_bytes(content)
    manifest = dict(
        contract_version=MANIFEST,
        review_reference="SYNTHETIC-PROFILING-ONLY",
        artifacts=[
            dict(
                artifact_id="fixture",
                evidence_category="E4",
                provider="synthetic",
                source_locator="https://example.invalid/not-retrieved",
                retrieved_at_utc=NOW.isoformat(),
                relative_path="synthetic_evidence.dat",
                sha256=sha256(content).hexdigest(),
                media_type="application/json",
            )
        ],
        claims=[
            dict(
                claim_id="fixture",
                claim_type="GSIS_ESPN_PAIR",
                applicable_identifiers=dict(gsis=[GSIS], espn=["9999999"]),
                evidence_refs=[
                    dict(
                        artifact_id="fixture",
                        record_locator="/0",
                        selected_fields=record,
                        record_fingerprint=digest(record),
                    )
                ],
                review_reference="SYNTHETIC-PROFILING-ONLY",
                review_status="reviewed",
                limitations=[],
            )
        ],
        dependency_review=[
            dict(
                surface=s,
                scope="synthetic only",
                review_reference="fixture",
                status="not_applicable",
                limitations=[],
            )
            for s in sorted(SURFACES)
        ],
    )
    path = output / "synthetic_manifest.json"
    write_json(path, manifest)
    return path


class Rows:
    def __init__(self, rows=(), scalar=None):
        self.rows, self.scalar = list(rows), scalar

    def mappings(self):
        return self

    def all(self):
        return self.rows

    def one_or_none(self):
        return self.rows[0] if self.rows else None

    def one(self):
        if len(self.rows) != 1:
            raise ValueError("SYNTHETIC_CARDINALITY")
        return self.rows[0]

    def scalar_one(self):
        return self.scalar

    def fetchmany(self, count):
        return self.rows[:count]

    def __iter__(self):
        return iter(self.rows)


def fk(table, schema="core", column="player_id"):
    return dict(
        referencing_schema=schema,
        referencing_table=table,
        referencing_columns=[column],
        referenced_schema="core",
        referenced_table="player",
        referenced_columns=["player_id"],
        constraint_name="fk_" + table,
        constraint_definition="SYNTHETIC FK",
        constraint_validated=True,
    )


class SyntheticEngine:
    """No driver/engine construction, no resolver duplication, no production mutation API."""

    dialect = postgresql.dialect()

    def __init__(self):
        from nfl_quant.ingestion.nflverse.player_stats_contract import STATS, adapt_player_stats

        payload = dict(
            player_id=GSIS,
            season=2030,
            season_type="REG",
            week=1,
            game_id="2030_01_A_B",
            team="A",
            **dict.fromkeys(STATS, 0),
        )
        self.row = dict(
            adapt_player_stats(payload, source_partition_season=2030, observed_at=NOW),
            raw_player_stats_id=1,
            source_id=99,
            ingestion_run_id=9001,
            observation_run_id=9001,
            observed_at=NOW,
        )
        self.closed = True

    def connect(self):
        return self

    def __enter__(self):
        self.closed = False
        return self

    def __exit__(self, *args):
        self.closed = True

    def execution_options(self, **options):
        if options != dict(isolation_level="REPEATABLE READ"):
            raise SafetyViolation("SYNTHETIC_ISOLATION")
        return self

    @contextmanager
    def begin(self):
        yield self

    @contextmanager
    def begin_nested(self):
        yield self

    def execute(self, statement, parameters=None):
        from nfl_quant.core.players.remediation import dependencies, pbp_references, repository
        from nfl_quant.core.players.synchronization import source
        from nfl_quant.ingestion.nflverse.pbp_identity_contract import FIELDS

        sql = normalized(statement)
        params = parameters or {}
        if sql.startswith("SET "):
            return Rows()
        if sql == "SHOW transaction_read_only":
            return Rows(scalar="on")
        if sql == "SHOW transaction_isolation":
            return Rows(scalar="repeatable read")
        if statement is source.RUN_SQL:
            return Rows(
                [
                    dict(
                        ingestion_run_id=9001,
                        source_id=99,
                        source_code="nflverse",
                        dataset_name="player_stats_weekly",
                        status="succeeded",
                        records_extracted=1,
                        started_at=NOW - timedelta(hours=1),
                        finished_at=NOW + timedelta(hours=1),
                        parameters=dict(seasons=[2030]),
                    )
                ]
            )
        if statement is source.ROWS_SQL:
            return Rows([self.row])
        if any(
            statement is s
            for s in (
                source.MAPPINGS_SQL,
                source.PLAYERS_SQL,
                *source.DEPTH_SQL,
                repository.ALIASES,
                repository.PLAYERS,
            )
        ):
            return Rows()
        if statement is source.GAMES_SQL:
            return Rows(
                [
                    dict(
                        external_id="2030_01_A_B",
                        game_id=1,
                        season=2030,
                        week=1,
                        season_phase="regular",
                        kickoff_at=NOW,
                        home_team_id=1,
                        away_team_id=2,
                    )
                ]
            )
        if statement is source.TEAMS_SQL:
            return Rows([dict(external_id="A", team_id=1, valid_from=None, valid_to=None)])
        if statement is dependencies.CATALOG:
            return Rows(
                [fk("player_external_id")]
                + [
                    fk(
                        t,
                        s,
                        "qb1_player_id" if "qb" in t or "pregame_context" in t else "player_id",
                    )
                    for s, t in sorted(dependencies.FUNCTIONAL)
                ]
            )
        if sql == RLS:
            return Rows(scalar=0)
        if "AS target_id" in sql:
            return Rows()
        if "AS eligible_evidence_rows" in sql:
            return Rows([dict(matching_rows=0, applicable_seasons=[], eligible_evidence_rows=0)])
        if statement is pbp_references.SCAN_SQL:
            # Real accepted batch size: 2000, then one row, then the terminal empty batch.
            return Rows(
                [
                    dict(
                        raw_pbp_id=i,
                        source_record_hash=f"{i:064x}",
                        ingestion_run_id=9002,
                        source_game_id="2030_01_A_B",
                        source_play_id=i,
                        season=2030,
                        week=1,
                        observed_at=NOW,
                        payload_type="object",
                        identifier_values=dict(
                            dict.fromkeys(FIELDS), passer_player_id=GSIS if i == 1 else None
                        ),
                        top_level_keys=list(FIELDS),
                        complex_keys=[],
                        eligible_run=i != 2001,
                    )
                    for i in range(
                        params["after"] + 1, min(params["after"] + params["batch_size"], 2001) + 1
                    )
                ]
            )
        raise SafetyViolation("SYNTHETIC_UNEXPECTED_QUERY")


def run(engine, manifest):
    from nfl_quant.core.players.remediation.discovery import discover

    return discover(
        engine,
        source_id=99,
        selections=[dict(season=2030, ingestion_run_id=9001)],
        candidate_ids=[GSIS],
        evidence_manifest=manifest,
    )
