"""SQL-boundary fixtures faithful to the migration 0024 identity path and RAW PBP."""

import copy

from nfl_quant.core.players.remediation import pbp_references
from nfl_quant.core.players.remediation.reachability import IDENTITY_COLUMNS
from nfl_quant.ingestion.nflverse.pbp_identity_contract import FIELDS

from .conftest import NOW, A, ReadEngine, Rows, fk


def member_fk():
    row = fk("player_game_stats_publication_member")
    row.update(
        referenced_table="player_game_stats_version",
        referencing_columns=list(IDENTITY_COLUMNS),
        referenced_columns=list(IDENTITY_COLUMNS),
        constraint_name="fk_pgs_member_version_identity",
        constraint_definition="FOREIGN KEY "
        "(player_game_stats_version_id, game_id, player_id, team_id) "
        "REFERENCES core.player_game_stats_version "
        "(player_game_stats_version_id, game_id, player_id, team_id)",
    )
    return row


def pbp_row(index=1, payload=None, eligible=True):
    return dict(
        raw_pbp_id=index,
        source_record_hash=f"{index:064x}",
        ingestion_run_id=90,
        source_game_id="2024_01_A_B",
        source_play_id=10,
        season=2024,
        week=1,
        observed_at=NOW,
        raw_payload=dict.fromkeys(FIELDS) | {"passer_player_id": A} if payload is None else payload,
        eligible_run=eligible,
    )


class CoverageEngine(ReadEngine):
    def __init__(self):
        super().__init__()
        self.catalog.append(member_fk())
        self.pbp_rows = [pbp_row()]
        self.relation_counts = {}

    def execute(self, statement, parameters=None, *, execution_options=None):
        params = parameters or {}
        sql = " ".join(str(statement).split())
        if statement is pbp_references.SCAN_SQL:
            assert self.protected and self.readonly
            assert sql.startswith("SELECT") and "FOR UPDATE" not in sql
            if self.fail and self.fail in sql:
                raise RuntimeError("Synthetic failure")
            self.calls.append((statement, copy.deepcopy(params)))
            selected = []
            for row in sorted(self.pbp_rows, key=lambda r: r["raw_pbp_id"]):
                if row["raw_pbp_id"] <= params["after"]:
                    continue
                payload = row["raw_payload"]
                selected.append(
                    dict(
                        {k: v for k, v in row.items() if k != "raw_payload"},
                        payload_type="object" if isinstance(payload, dict) else "array",
                        identifier_values={
                            k: v for k, v in payload.items() if k in params["fields"]
                        }
                        if isinstance(payload, dict)
                        else {},
                        top_level_keys=sorted(payload) if isinstance(payload, dict) else [],
                        complex_keys=[k for k, v in payload.items() if isinstance(v, (list, dict))]
                        if isinstance(payload, dict)
                        else [],
                    )
                )
            return Rows(selected[: params["batch_size"]])
        if "AS target_id" in sql:
            assert self.protected and self.readonly
            if self.fail and self.fail in sql:
                raise RuntimeError("Synthetic failure")
            self.calls.append((statement, copy.deepcopy(params)))
            relation = sql.split(" FROM ")[1].split(" WHERE ")[0].replace('"', "")
            counts = self.relation_counts.get(relation, {})
            if relation == "core.player_external_id":
                counts = {
                    i: sum(r["player_id"] == i for r in self.inputs["mappings"])
                    for i in params["ids"]
                }
            return Rows([dict(target_id=i, matching_rows=counts.get(i, 0)) for i in params["ids"]])
        return super().execute(statement, parameters, execution_options=execution_options)
