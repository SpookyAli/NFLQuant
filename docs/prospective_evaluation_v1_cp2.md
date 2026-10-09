# Prospective Evaluation V1 — CP2

`prospective_evaluation.source.load_candidate(connection, publication_key)` reads
the persisted ledger using the existing validated `get_publication` API, then
reads canonical `core.game` and `core.game_result` by `game_id`. It returns None
only for an absent publication. No local prediction artifacts or reconstructed
candidates enter the public reader API.

Eligibility requires the existing CP1 temporal invariants and
`published_at <=` the **frozen ledger kickoff**. Post-kickoff publication is
classified `not_prospectively_published`, without changing or deleting the row.
Equality at kickoff is accepted. Current kickoff, season/week changes, and
result ingestion timestamps are not substituted for frozen publication clocks.

Canonical finality requires `core.game.game_status = 'final'`, a matching
`core.game_result.game_id`, and valid nonnegative integer home/away scores.
CP1's `actual_home_margin` helper realizes `target_home_margin`; ties are valid.
Other targets explicitly return `unsupported_target`. Non-final statuses return
`not_final_yet`; missing/mismatched canonical games or malformed final results
return `invalid_final_result`. Corrupt ledger rows retain existing validation
exceptions instead of becoming eligible candidates.

`EvaluationCandidate` is frozen and holds the original StoredPublication,
eligibility status, and optional actual_value. Only `evaluable` candidates have
a realized target. Callers can pass those values to CP1's pure evaluator.

`load_candidates` requires a fixed model_name/model_version/season/week/target_name
scope and returns every selected publication with its status. Multiple cutoffs
for one game remain distinct. The small reader reuses individual ledger lookups;
it does not duplicate the ledger decoder or implement a reporting query framework.

Callers own connections and transactions; a REPEATABLE READ snapshot is recommended
for consistent batches across the scoped key query and individual reads. All
statements are SELECTs. This checkpoint creates no engine, writes, migrations,
evaluation persistence, aggregation reports, CLI, model execution, or CP3 work.
