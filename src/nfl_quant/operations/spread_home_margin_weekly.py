"""Manual-policy weekly preparation and explicitly authorized champion publication."""

from dataclasses import dataclass
from datetime import UTC, datetime
from pathlib import Path

from sqlalchemy import text

from nfl_quant.core.games.publisher import publish_core_games
from nfl_quant.core.play_events import publish_core_play_events
from nfl_quant.diagnostics.pbp_game_coverage import validate_pbp_game_coverage
from nfl_quant.features.team_game_elo_context.publisher import publish_elo_context
from nfl_quant.features.team_game_elo_context.validation import validate_elo_context
from nfl_quant.features.team_game_elo_prospective.publisher import publish_elo_prospective
from nfl_quant.features.team_game_elo_prospective.validation import validate_elo_prospective
from nfl_quant.features.team_game_pbp.publisher import publish_team_game_pbp_features
from nfl_quant.features.team_game_pregame_pbp.publisher import (
    publish_team_game_pregame_pbp_features,
)
from nfl_quant.features.team_game_pregame_pbp.validation import validate_pregame_pbp
from nfl_quant.ingestion.nflverse.pbp import ingest_pbp
from nfl_quant.ingestion.nflverse.schedules import ingest_schedules
from nfl_quant.models.game_feature_matrix.publisher import publish_game_model_matrix
from nfl_quant.models.game_feature_matrix.repository import load_matrix_sources, load_stored_matrix
from nfl_quant.models.game_feature_matrix.validation import validate_matrix
from nfl_quant.models.spread_home_margin_champion.definitions import (
    ACTIVE_MODEL_VERSION,
    CHAMPION_CONTRACT_VERSION,
    ROLLBACK_MODEL_VERSION,
)
from nfl_quant.models.spread_home_margin_champion.prospective import run_spread_home_margin_champion
from nfl_quant.models.spread_home_margin_champion.readiness import validate_readiness
from nfl_quant.models.spread_home_margin_elo_v1.dataset import normalize_target
from nfl_quant.operations.weekly_support import (
    json_safe,
    repository_state,
    verify_outputs,
    write_evidence,
)

WEEKLY_RUNNER_VERSION = "spread_home_margin_weekly_champion_runner_v1"
DEFAULT_EVIDENCE_DIR = Path("outputs/operations/spread_home_margin_weekly_champion_v1")
PREPARE_PASS = "PREPARE_PASS"
PUBLICATION_NOT_AUTHORIZED = "PUBLICATION_NOT_AUTHORIZED"
PUBLICATION_PASS = "PUBLICATION_PASS"
FAILED = "FAILED"
CONFIRMATION = "FINAL PUBLICATION READY"


@dataclass(frozen=True, slots=True)
class MatrixReport:
    target_games: int
    matrix_rows: int
    violations: tuple

    @property
    def violation_count(self):
        return len(self.violations)


@dataclass(frozen=True, slots=True)
class PriorWeekState:
    prior_week: int | None
    total_games: int
    final_games: int
    scheduled_games: int
    other_status_games: int


@dataclass(frozen=True, slots=True)
class WeeklyChampionResult:
    final_status: str
    exit_code: int
    evidence_path: Path | None
    evidence: dict


def validate_weekly_matrix(engine, seasons):
    if len(seasons) != 1:
        raise ValueError("Weekly matrix validation requires one season")
    with engine.connect() as connection:
        connection = connection.execution_options(isolation_level="REPEATABLE READ")
        with connection.begin():
            connection.execute(text("SET TRANSACTION READ ONLY"))
            sources = load_matrix_sources(connection, season=seasons[0])
            stored = load_stored_matrix(connection, season=seasons[0])
            violations = validate_matrix(sources, stored)
    return MatrixReport(len(sources), len(stored), tuple(violations))


def load_prior_week_state(engine, season, week):
    if week <= 1:
        return PriorWeekState(None, 0, 0, 0, 0)
    with engine.connect() as connection:
        connection = connection.execution_options(isolation_level="REPEATABLE READ")
        with connection.begin():
            connection.execute(text("SET TRANSACTION READ ONLY"))
            rows = (
                connection.execute(
                    text(
                        "SELECT game_status, count(*) AS games FROM core.game "
                        "WHERE season = :season AND week = :week "
                        "GROUP BY game_status ORDER BY game_status"
                    ),
                    dict(season=season, week=week - 1),
                )
                .mappings()
                .all()
            )
    counts = {row["game_status"]: int(row["games"]) for row in rows}
    return PriorWeekState(
        week - 1,
        sum(counts.values()),
        counts.get("final", 0),
        counts.get("scheduled", 0),
        sum(v for k, v in counts.items() if k not in ("final", "scheduled")),
    )


def _clean(report):
    return report.violation_count == 0


def _elo_clean(report):
    return (
        report["violation_count"] == 0
        and report["actual_team_rows"] == report["expected_team_rows"]
    )


def preparation_summary(evidence):
    phases = {p["name"]: p for p in evidence["phases"]}
    ready = evidence["readiness"]
    prior = evidence["prior_week_state"]
    coverage = phases["pbp_coverage"]["result"]
    core = dict(coverage["core_by_status"])
    lines = [
        "WEEKLY SPREAD CHAMPION RUNNER V1",
        f"Runner version: {WEEKLY_RUNNER_VERSION}",
        f"Season: {evidence['season']}",
        f"Target week: {evidence['target_week']}",
        f"Prior week: {prior['prior_week']}",
        "Repository: PASS",
        f"Core games: {sum(core.values())}",
        f"Core final: {core.get('final', 0)}",
        f"Core scheduled: {core.get('scheduled', 0)}",
        f"Prior week total: {prior['total_games']}",
        f"Prior week final: {prior['final_games']}",
        f"Prior week scheduled: {prior['scheduled_games']}",
        f"Prior week other: {prior['other_status_games']}",
    ]
    if prior["prior_week"] is None:
        lines.append(
            "No simple arithmetic prior-week policy can be inferred for this boundary week."
        )
    for name in (
        "pbp_coverage",
        "pregame_validation",
        "matrix_validation",
        "historical_elo_validation",
        "prospective_elo_validation",
    ):
        lines.append(f"{name}: PASS")
    lines += [
        f"Cutoff: {ready['cutoff_at']}",
        f"Training games: {ready['training_games']}",
        f"Targets: {ready['scheduled_targets']}",
        f"Violations: {ready['violation_count']}",
        "READINESS: PASS",
    ]
    return "\n".join(lines)


class GateFailure(ValueError):
    """A controlled failure with a fixed message safe for evidence."""


def run_weekly_champion(
    engine,
    season,
    week,
    *,
    publish=False,
    confirm=None,
    emit=print,
    evidence_dir=DEFAULT_EVIDENCE_DIR,
    repository_provider=None,
):
    """Always prepare from scratch; an exact callback response alone authorizes inference."""
    season, week = normalize_target(season, week)
    evidence = dict(
        runner_version=WEEKLY_RUNNER_VERSION,
        run_started_at=datetime.now(UTC).isoformat(),
        run_completed_at=None,
        mode="publish" if publish else "prepare",
        season=season,
        target_week=week,
        prior_week=week - 1 if week > 1 else None,
        repository=None,
        phases=[],
        prior_week_state=None,
        readiness=None,
        publication_requested=bool(publish),
        publication_authorized=False,
        champion=None,
        output_verification=None,
        hashes=None,
        rollback_used=False,
        final_status=FAILED,
        error_stage=None,
        error_message=None,
    )
    stage = "repository"

    def phase(name, function, *args, gate=None):
        nonlocal stage
        stage = name
        entry = dict(name=name, status="FAILED", result=None)
        evidence["phases"].append(entry)
        result = function(*args)
        entry["result"] = json_safe(result)
        if gate is not None and not gate(result):
            raise GateFailure(f"{name} gate failed")
        entry["status"] = "PASS"
        return result

    try:
        state = phase(
            "repository",
            repository_provider or repository_state,
            gate=lambda s: (
                s.branch == "main"
                and s.working_tree_clean is True
                and s.commit == s.origin_main_commit
                and bool(s.commit)
            ),
        )
        evidence["repository"] = json_safe(state)
        seasons = [season]
        phase("schedule_ingestion", ingest_schedules, engine, seasons)
        phase("core_publication", publish_core_games, engine, seasons)
        prior = phase("prior_week_evidence", load_prior_week_state, engine, season, week)
        evidence["prior_week_state"] = json_safe(prior)
        phase("pbp_ingestion", ingest_pbp, engine, seasons)
        phase("pbp_coverage", validate_pbp_game_coverage, engine, seasons, gate=_clean)
        phase("core_play_events", publish_core_play_events, engine, seasons)
        phase("team_game_pbp", publish_team_game_pbp_features, engine, seasons)
        phase("pregame_publication", publish_team_game_pregame_pbp_features, engine, seasons)
        phase("pregame_validation", validate_pregame_pbp, engine, seasons, gate=_clean)
        phase("matrix_publication", publish_game_model_matrix, engine, seasons)
        phase(
            "matrix_validation",
            validate_weekly_matrix,
            engine,
            seasons,
            gate=lambda r: _clean(r) and r.target_games == r.matrix_rows,
        )
        phase("historical_elo_publication", publish_elo_context, engine, seasons)
        phase("historical_elo_validation", validate_elo_context, engine, seasons, gate=_elo_clean)
        phase("prospective_elo_publication", publish_elo_prospective, engine, seasons)
        phase(
            "prospective_elo_validation", validate_elo_prospective, engine, seasons, gate=_elo_clean
        )
        ready = phase(
            "readiness",
            validate_readiness,
            engine,
            season,
            week,
            gate=lambda r: r.ready is True and r.violation_count == 0,
        )
        evidence["readiness"] = json_safe(ready)
        emit(preparation_summary(evidence))
        if not publish:
            evidence["final_status"] = PREPARE_PASS
            emit("STRUCTURALLY READY — DO NOT FINAL-PUBLISH YET")
        else:
            stage = "human_confirmation"
            emit(
                "Champion Readiness PASS proves structural compatibility only.\n"
                "It does not prove the prior-week publication policy."
            )
            try:
                decision = confirm("Type FINAL PUBLICATION READY to continue:") if confirm else None
            except EOFError, KeyboardInterrupt:
                decision = None
            if decision != CONFIRMATION:
                evidence["final_status"] = PUBLICATION_NOT_AUTHORIZED
                emit("PUBLICATION_NOT_AUTHORIZED")
            else:
                evidence["publication_authorized"] = True
                stage = "champion"
                # Record only metadata/paths; never serialize a fitted model object.
                entry = dict(name="champion", status="FAILED", result=None)
                evidence["phases"].append(entry)
                result = run_spread_home_margin_champion(engine, season, week)
                evidence["champion"] = dict(
                    champion_contract=CHAMPION_CONTRACT_VERSION,
                    active_model=ACTIVE_MODEL_VERSION,
                    rollback_model=ROLLBACK_MODEL_VERSION,
                    training_rows=result.manifest.get("training_rows"),
                    target_rows=result.manifest.get("target_rows"),
                )
                entry["result"] = evidence["champion"]
                entry["status"] = "PASS"
                verified = phase("output_verification", verify_outputs, result, ready, season, week)
                evidence["output_verification"] = json_safe(verified)
                evidence["hashes"] = dict(verified.hashes)
                evidence["final_status"] = PUBLICATION_PASS
                emit("PUBLICATION_PASS")
    except (Exception, KeyboardInterrupt) as exc:
        evidence["final_status"] = FAILED
        evidence["error_stage"] = stage
        # External exception text can contain credentials/DSNs; never persist or echo it.
        evidence["error_message"] = (
            str(exc) if isinstance(exc, GateFailure) else f"{stage} raised {type(exc).__name__}"
        )
        emit(f"FAILED at {stage}: {evidence['error_message']}")
    # Preserve failed repository state as evidence even when its gate rejects it.
    if evidence["repository"] is None and evidence["phases"]:
        evidence["repository"] = evidence["phases"][0]["result"]
    evidence["run_completed_at"] = datetime.now(UTC).isoformat()
    path = None
    try:
        path = write_evidence(evidence, evidence_dir)
        emit(f"Evidence: {path}")
    except Exception as exc:
        evidence["final_status"] = FAILED
        evidence["error_stage"] = "evidence_write"
        evidence["error_message"] = f"Evidence write failed: {type(exc).__name__}"
        emit(evidence["error_message"])
    status = evidence["final_status"]
    return WeeklyChampionResult(
        status,
        {PREPARE_PASS: 0, PUBLICATION_PASS: 0, PUBLICATION_NOT_AUTHORIZED: 2, FAILED: 1}[status],
        path,
        evidence,
    )
