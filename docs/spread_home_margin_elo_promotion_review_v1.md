# Spread Home Margin — Elo Promotion Review V1

Decision record version: `spread_home_margin_elo_promotion_review_v1`.

This is a post-experiment decision record based on already frozen evidence. It is
not a preregistration or a new experiment. This branch is decision documentation
only; it performs no model training, prediction, or operational activation.

## Decision status

| Decision dimension | Status |
| --- | --- |
| Statistical promotion decision | APPROVED FOR PROMOTION IMPLEMENTATION |
| Active production champion | `spread_home_margin_ridge_v1` |
| Proposed promoted model version | `spread_home_margin_ridge_elo_v1` |
| Active champion switch | NOT YET PERFORMED |
| Operational activation status | BLOCKED PENDING PROSPECTIVE ELO INFERENCE SUPPORT |

The Elo treatment passed the preregistered statistical promotion gate. This
approval authorizes implementation work toward a production-capable candidate.
It does not automatically replace the current champion. Production activation
requires the operational readiness and separate activation decision defined below.

## Authoritative evidence

- [Current Ridge baseline](spread_home_margin_baseline_v1.md)
- [Elo feature contract](team_game_elo_context_v1.md)
- [Elo implementation and live validation](team_game_elo_context_v1_validation.md)
- [Frozen Elo ablation methodology](spread_home_margin_elo_context_ablation_v1.md)
- [First frozen Elo ablation results](spread_home_margin_elo_context_ablation_v1_results.md)
- [Prior nonlinear challenger](spread_home_margin_nonlinear_v1.md)
- [Game Matrix V1 contract](game_model_feature_matrix.md)

## Current champion

The active champion remains `spread_home_margin_ridge_v1`:

| Contract element | Frozen value |
| --- | --- |
| Matrix | `game_matrix_v1` |
| Raw predictors | 120 |
| Target | `target_home_margin` |
| Imputer | `SimpleImputer(strategy="median", add_indicator=True, keep_empty_features=True)` |
| Scaler | `StandardScaler()` |
| Estimator | `Ridge(alpha=10.0, solver="svd")` |
| Historical OOF games | 1960 |
| Historical OOF MAE | 11.06074135802531 |
| Historical OOF RMSE | 14.176556215118117 |

## Promotion candidate

Reserve `spread_home_margin_ridge_elo_v1` for the future production-capable
implementation. Its version must differ from `spread_home_margin_ridge_v1`
because its logical predictor contract changes.

The candidate has exactly **122 raw predictors**: first the frozen 120
`MODEL_FEATURE_COLUMNS` from `game_matrix_v1`, in their declared order, followed by:

1. `home_pregame_elo_rating`
2. `away_pregame_elo_rating`

Estimator and preprocessing remain identical to the current Ridge champion.
This is not a new Game Matrix version. Elo remains a separate model-independent
source.

## Frozen experiment evidence

| Evidence | Identity |
| --- | --- |
| Experiment | `spread_home_margin_elo_context_ablation_v1` |
| Freeze tag | `spread-home-margin-elo-context-ablation-v1-freeze` |
| Frozen pre-result implementation | `db26ef589467658867e9b346df4bf79af57c1c4a` |
| Results documentation | [First frozen historical results](spread_home_margin_elo_context_ablation_v1_results.md) |
| Semantic experiment fingerprint | `f58730dd878538883fc93def9f2122d0c6b912ebb46473233e7a9b5b239c6dbd` |

The historical population contained **2227 joined games**, **4454 Elo team-game
rows**, and **1960 OOF games**. Requested seasons were 2018–2025; OOF test seasons
were 2019–2025.

| Metric | CONTROL | TREATMENT | Improvement |
| --- | ---: | ---: | ---: |
| MAE | 11.06074135802531 | 10.949409316437436 | +0.11133204158787535 |
| RMSE | 14.176556215118117 | 14.041122893571284 | +0.13543332154683263 |

Positive improvement means CONTROL error metric minus TREATMENT error metric.
Values above preserve the frozen evidence without rounding.

## Statistical promotion gate

The frozen paired game-level percentile bootstrap used 20,000 resamples, seed 42,
and 95% confidence intervals. Both arms used the same sampled game indices.

| Preregistered condition | Value | Result |
| --- | ---: | --- |
| Aggregate MAE improvement > 0 | 0.11133204158787535 | PASS |
| Aggregate RMSE improvement > 0 | 0.13543332154683263 | PASS |
| Paired MAE 95% CI lower bound > 0 | 0.014838794382581377 | PASS |
| Paired MSE 95% CI lower bound > 0 | 0.9201938243676985 | PASS |

Full paired MAE interval: **[0.014838794382581377, 0.20742799806924175]**.
Full paired MSE interval: **[0.9201938243676985, 6.743232189954076]**.
The MSE interval is not an RMSE interval.

**4 / 4 preregistered conditions passed.** Promotion eligibility: **TRUE**.
Automatic promotion: **FALSE**.

## Temporal diagnostics

TREATMENT had lower MAE in **5 / 7** seasons and lower RMSE in **5 / 7** seasons.
Both metrics improved in 2019, 2020, 2021, 2024, and 2025. Both were negative in
2022 and 2023; 2022 was materially negative and 2023 approximately neutral/slightly
negative.

These are descriptive diagnostics, not promotion gates. Temporal variation remains;
promotion does not imply universal per-season superiority.

## Prior challenger context

`spread_home_margin_hgb_v1` showed smaller aggregate improvement over Ridge but
was **NOT promoted** because its paired bootstrap evidence did not satisfy the
promotion standard: its intervals included zero. HGB is not reopened or retuned
by this decision.

Within the evaluated challenger paths currently under consideration here, the Elo
candidate uniquely satisfies the already-defined promotion gate. This statement
provides decision context only; it does not rank unrelated experiments.

## Why promotion implementation is approved

- The experiment changed only information, not estimator architecture.
- CONTROL exactly reproduced the frozen champion behavior in the historical comparison.
- TREATMENT improved pooled MAE and pooled RMSE.
- Both preregistered paired-bootstrap lower confidence bounds exceeded zero.
- TREATMENT improved both primary metrics in five of seven OOF seasons.
- No methodology was changed after observing results.
- Implementation and result provenance are frozen and reproducible.

Therefore, implementation of a production-capable Ridge + Elo candidate is
approved. This evidence does not guarantee future superiority, market edge,
betting profitability, or improved probability calibration.

## Critical operational gap

`game_matrix_v1` publishes both final and scheduled games. Scheduled rows carry
null targets and can support future inference without labels.

`team_game_elo_context_v1` publishes historical targets only for canonical final
regular/postseason games. It explicitly excludes scheduled games and places
prospective scheduled-target publication outside its V1 milestone.

The current feature foundation supports historical training/evaluation but cannot,
by itself, supply the two required Elo predictors for upcoming scheduled games.
**`spread_home_margin_ridge_elo_v1` MUST NOT become the active production champion
until prospective Elo inference/context support exists and is validated.**

This is an operational-readiness blocker. It does not invalidate the historical
experiment. The historical temporal standard remains current canonical game-order
chronology, without historical source-revision reconstruction or a stronger claim
of historical result-availability-time safety.

## Prospective Elo requirement

A separate future milestone must provide point-in-time-safe Elo values for scheduled
target games. Its explicit design/versioned contract must require:

- The same frozen Elo V1 methodology and parameters.
- Replay/update from eligible prior final games only, with kickoff strictly earlier
  than the target kickoff.
- The existing season carryover policy.
- One home and one away pregame rating, preserving exact home/away orientation.
- No requirement for the target result and no Elo state update from the scheduled target.
- Same-kickoff scheduled targets using the same pre-target state.
- Model independence and deterministic provenance/fingerprinting.
- No market, QB, injury, rest, travel, or other model-context inputs.

Historical `team_game_elo_context_v1` semantics must not silently expand to include
scheduled games. The prospective extension needs its own explicit versioned
contract. No final table name or migration ID is assigned by this record.

## Proposed model version contract

The reserved `spread_home_margin_ridge_elo_v1` must retain `target_home_margin`,
the same frozen Ridge architecture, and exactly 122 raw predictors in the order
specified above. Historical training sources remain `game_matrix_v1` and
`team_game_elo_context_v1`; scheduled inference additionally requires the future
versioned prospective Elo contract.

Promotion must not change Elo parameters, add an Elo differential or expected-win-
probability feature, introduce HGB, or expand interactions.

## Future training artifact requirements

The promoted-model artifact must eventually record and validate at least:

- `model_version`, `matrix_version`, `historical_elo_context_version`, and `target_name`.
- The exact ordered 122-predictor contract, CONTROL 120-column contract identity,
  and exact appended Elo column order.
- Ridge alpha, solver, and preprocessing contract.
- Training seasons, training row count, and joined-training semantic fingerprint.
- Fitted transformed width and fitted pipeline.
- Python, numpy, scikit-learn, scipy, and joblib versions.

No DB URL, secrets, or predictions belong in artifact metadata. The exact artifact
schema must be frozen before implementation.

## Future inference requirements

Before activation, inference must prove:

- A scheduled Game Matrix row is available.
- Exactly one prospective HOME Elo rating and one prospective AWAY Elo rating are available.
- Game/team/opponent/orientation metadata, target kickoff, and season metadata agree.
- Ratings are finite and non-null.
- The raw array has exactly 122 columns, with the first 120 preserving the Matrix V1
  contract and the final two containing the exact HOME/AWAY Elo ratings.
- No label is required.
- Identical semantic inputs produce a deterministic prediction.

Missing prospective Elo must fail closed. The candidate must not silently fall
back to 1500 or to the 120-feature champion. Operational fallback belongs at a
higher orchestration layer.

## Rollback and fallback

`spread_home_margin_ridge_v1` must remain available throughout promotion
implementation and validation. Its artifact must not be overwritten, and its model
version must not be reused.

Rollback means switching orchestration back to the previous champion, not mutating
the new artifact. If prospective Elo cannot be produced for a target, the candidate
must fail closed. Whether orchestration explicitly selects the prior champion as
a fallback is a separate operational policy, never hidden inside inference.

## Activation gates

The new model may become ACTIVE CHAMPION only after all of these gates pass:

1. The prospective scheduled-game Elo contract is designed and frozen.
2. Prospective Elo implementation passes synthetic/offline validation.
3. Prospective Elo produces complete scheduled-game coverage for an operational test scope.
4. The `spread_home_margin_ridge_elo_v1` training/artifact contract is designed and frozen.
5. Final training uses the exact frozen 122-feature contract.
6. Artifact validation passes.
7. Scheduled-game inference works without labels.
8. Inference joins Matrix + prospective Elo fail-closed.
9. End-to-end operational tests pass.
10. Current Ridge V1 remains available for rollback.
11. No new historical OOF tuning is performed.
12. An explicit champion-activation decision is recorded.

These are operational gates. No additional historical performance threshold is
introduced after observing the Elo result.

## No further OOF tuning

The 2019–2025 OOF history has now been used to evaluate this exact treatment.
It must not be used to tune K factor, HFA, season carryover, or Ridge alpha against
this result; add Elo difference or expected win probability because of the result;
select seasons based on treatment performance; remove 2022/2023; or modify
bootstrap thresholds. Any materially different model requires a separately
preregistered experiment.

## Promotion versus activation terminology

| Term | Meaning |
| --- | --- |
| PROMOTION ELIGIBLE | The experiment passed its preregistered statistical gate. |
| APPROVED FOR PROMOTION IMPLEMENTATION | Engineering work toward a production-capable candidate is authorized. |
| ACTIVE CHAMPION | The model actually used by the operational prediction workflow. |

For the Elo candidate: promotion eligible = **YES**; approved for promotion
implementation = **YES**; active champion = **NO**. The current active champion
remains `spread_home_margin_ridge_v1`.

## Decision

**APPROVE implementation of `spread_home_margin_ridge_elo_v1` as the next
spread-home-margin champion candidate. DO NOT activate it as champion yet.**

The remaining blocker is production-safe prospective Elo context for scheduled
games plus the new model artifact/inference readiness gates. Once those gates
pass, perform a separate explicit champion-activation review.

## Next milestone

**Prospective Elo Context for Scheduled Games**.

Purpose: provide the frozen Elo methodology's pregame ratings for future scheduled
targets without changing the historical Elo V1 contract. This milestone must begin
with its own design document before implementation. It is not implemented in this
branch.

## Scope boundary

This decision does not authorize Elo parameter tuning, HGB tuning, Matrix V2,
QB context, availability/injury context, rest context, venue/travel context,
combined context, weather, markets, ATS, calibration, EV, Kelly, totals, or props.
This branch is decision documentation only.
