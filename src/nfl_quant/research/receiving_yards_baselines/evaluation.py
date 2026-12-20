"""Pure metrics, coverage, diagnostic slices and paired multiway uncertainty."""

import math
from collections import Counter
from dataclasses import dataclass

import numpy as np

from nfl_quant.ingestion.nflverse.player_stats_contract import integer

from .definitions import cohorts, cold_group, finite, key


@dataclass(frozen=True)
class Prediction:
    game_id: int
    player_id: int
    value: float | None
    status: str
    reason: str | None = None

    def __post_init__(self):
        key(dict(game_id=self.game_id, player_id=self.player_id))
        if self.status not in ("NATIVE", "FALLBACK", "UNSUPPORTED"):
            raise ValueError("Unknown prediction status")
        if self.status == "UNSUPPORTED":
            if (
                self.value is not None
                or not isinstance(self.reason, str)
                or not self.reason.strip()
            ):
                raise ValueError("Unsupported prediction needs a reason and null value")
        elif self.reason is not None:
            raise ValueError("Supported prediction cannot have unsupported reason")
        else:
            finite(self.value, "prediction")

    @property
    def key(self):
        return self.game_id, self.player_id


def indexed(rows, predictions):
    population = {key(r): r for r in rows}
    if len(population) != len(rows):
        raise ValueError("Duplicate evaluation row")
    predicted = {p.key: p for p in predictions}
    if len(predicted) != len(predictions) or not predicted.keys() <= population.keys():
        raise ValueError("Duplicate or out-of-population prediction")
    return population, predicted


def metrics(rows, predictions):
    population, predicted = indexed(tuple(rows), tuple(predictions))
    errors, statuses, reasons = [], Counter(), Counter()
    scored_keys = []
    for k, row in population.items():
        p = predicted.get(k)
        if p is None or p.status == "UNSUPPORTED":
            statuses["UNSUPPORTED"] += 1
            reasons[p.reason if p else "MISSING_PREDICTION"] += 1
        else:
            y = integer(row["label_receiving_yards"], "label", -(2**31), 2**31 - 1)
            errors.append(finite(p.value) - y)
            statuses[p.status] += 1
            scored_keys.append(k)
    n, scored = len(population), len(errors)
    return dict(
        sample_count=n,
        scored_count=scored,
        native_count=statuses["NATIVE"],
        fallback_count=statuses["FALLBACK"],
        unsupported_count=statuses["UNSUPPORTED"],
        unsupported_by_reason=dict(sorted(reasons.items())),
        player_count=len({k[1] for k in population}),
        game_count=len({k[0] for k in population}),
        scored_player_count=len({k[1] for k in scored_keys}),
        scored_game_count=len({k[0] for k in scored_keys}),
        prediction_coverage=scored / n if n else None,
        native_coverage=statuses["NATIVE"] / n if n else None,
        fallback_coverage=statuses["FALLBACK"] / n if n else None,
        MAE=math.fsum(abs(e) for e in errors) / scored if scored else None,
        RMSE=math.sqrt(math.fsum(e * e for e in errors) / scored) if scored else None,
        mean_signed_error=math.fsum(errors) / scored if scored else None,
    )


def matched(rows, left, right):
    rows, left, right = tuple(rows), tuple(left), tuple(right)
    population, a = indexed(rows, left)
    _, b = indexed(rows, right)
    keys = sorted(
        k
        for k in population
        if k in a and k in b and a[k].status != "UNSUPPORTED" and b[k].status != "UNSUPPORTED"
    )
    return [population[k] for k in keys], [a[k] for k in keys], [b[k] for k in keys]


def comparison(rows, comparator, candidate):
    rows, comparator, candidate = tuple(rows), tuple(comparator), tuple(candidate)
    common, left, right = matched(rows, comparator, candidate)
    a, b = metrics(common, left), metrics(common, right)
    return dict(
        matched_comparator=a,
        matched_candidate=b,
        comparator_full_support=metrics(rows, comparator),
        candidate_full_support=metrics(rows, candidate),
        unmatched_count=len(rows) - len(common),
        matched_keys=[list(key(r)) for r in common],
        MAE_improvement=a["MAE"] - b["MAE"] if common else None,
        RMSE_improvement=a["RMSE"] - b["RMSE"] if common else None,
    )


def diagnostic_slices(data, partition, *, positions=None):
    """Metadata-only masks; realized-label slices are never used by selection."""
    rows = data.partition(partition)
    positions = positions or {}
    if not set(positions) <= {key(r) for r in data.rows} or any(
        not isinstance(p, str) or not p.strip() for p in positions.values()
    ):
        raise ValueError("Position diagnostics must be exact keyed nonblank annotations")
    result = {"cohort:" + c: tuple(r for r in rows if c in cohorts(r)) for c in ("A", "B", "C")}
    result.update(
        {
            "history:" + g: tuple(r for r in rows if cold_group(r) == g)
            for g in ("0", "1-2", "3-4", "5+")
        }
    )
    result.update(
        {
            "label:" + sign: tuple(
                r
                for r in rows
                if (
                    r["label_receiving_yards"] < 0
                    if sign == "negative"
                    else r["label_receiving_yards"] == 0
                    if sign == "zero"
                    else r["label_receiving_yards"] > 0
                )
            )
            for sign in ("negative", "zero", "positive")
        }
    )
    for pos in sorted({positions.get(key(r), "UNKNOWN") for r in rows}):
        result["position:" + pos] = tuple(
            r for r in rows if positions.get(key(r), "UNKNOWN") == pos
        )
    for season, week in sorted({(r["season"], r["week"]) for r in rows}):
        result[f"week:{season}:{week}"] = tuple(
            r for r in rows if (r["season"], r["week"]) == (season, week)
        )
    order = ("TRAIN", "VALIDATION", "TEST")
    earlier = {
        r["player_id"] for name in order[: order.index(partition)] for r in data.partition(name)
    }
    result["player:retained_returning"] = tuple(r for r in rows if r["player_id"] in earlier)
    result["player:new_to_retained_scope"] = tuple(r for r in rows if r["player_id"] not in earlier)
    return result


@dataclass(frozen=True)
class BootstrapConfig:
    resamples: int = 10000
    test_configuration: bool = False

    def __post_init__(self):
        integer(self.resamples, "resamples", 1, 10000)
        if type(self.test_configuration) is not bool:
            raise ValueError("Test configuration flag must be bool")
        if self.resamples != 10000 and not self.test_configuration:
            raise ValueError("Approved configuration requires 10,000 resamples")


def bootstrap(rows, comparator, candidate, *, scope, config=BootstrapConfig()):
    """Paired player/game pigeonhole resampling, exactly the approved policy."""
    if scope not in ("REAL", "SYNTHETIC") or (config.test_configuration and scope != "SYNTHETIC"):
        raise ValueError("Reduced bootstrap configuration is synthetic-test only")
    rows, comparator, candidate = tuple(rows), tuple(comparator), tuple(candidate)
    common, left, right = matched(rows, comparator, candidate)
    games = sorted({r["game_id"] for r in common})
    players = sorted({r["player_id"] for r in common})
    result = dict(
        status="UNAVAILABLE",
        reason=None,
        seed=42,
        requested_resamples=config.resamples,
        valid_resamples=0,
        attempts=0,
        discarded_zero_weight=0,
        max_attempts=config.resamples * 10,
        player_clusters=len(players),
        game_clusters=len(games),
        point_comparison=comparison(tuple(rows), tuple(comparator), tuple(candidate)),
        intervals=None,
        interpretation="Approximate paired multiway cluster intervals; not certified coverage.",
    )
    if len(games) < 2 or len(players) < 2:
        result["reason"] = "FEWER_THAN_TWO_PLAYER_OR_GAME_CLUSTERS"
        return result
    pi, gi = {p: i for i, p in enumerate(players)}, {g: i for i, g in enumerate(games)}
    pindex = np.array([pi[r["player_id"]] for r in common])
    gindex = np.array([gi[r["game_id"]] for r in common])
    y = np.array([r["label_receiving_yards"] for r in common], dtype=float)
    a = np.array([p.value for p in left]) - y
    b = np.array([p.value for p in right]) - y
    names = (
        "comparator_MAE",
        "candidate_MAE",
        "MAE_improvement",
        "comparator_RMSE",
        "candidate_RMSE",
        "RMSE_improvement",
        "comparator_bias",
        "candidate_bias",
    )
    draws = []
    rng = np.random.default_rng(42)
    while len(draws) < config.resamples and result["attempts"] < result["max_attempts"]:
        result["attempts"] += 1
        pc = np.bincount(rng.integers(len(players), size=len(players)), minlength=len(players))
        gc = np.bincount(rng.integers(len(games), size=len(games)), minlength=len(games))
        weight = pc[pindex] * gc[gindex]
        total = weight.sum()
        if total == 0:
            result["discarded_zero_weight"] += 1
            continue
        am, bm = float(weight @ np.abs(a) / total), float(weight @ np.abs(b) / total)
        ar = math.sqrt(float(weight @ (a * a) / total))
        br = math.sqrt(float(weight @ (b * b) / total))
        draws.append(
            (am, bm, am - bm, ar, br, ar - br, float(weight @ a / total), float(weight @ b / total))
        )
    result["valid_resamples"] = len(draws)
    if len(draws) != config.resamples:
        result["reason"] = "INSUFFICIENT_VALID_REPLICATES"
        return result
    quantiles = np.quantile(draws, [0.025, 0.975], axis=0, method="linear")
    result.update(
        status="AVAILABLE",
        intervals={n: list(map(float, quantiles[:, i])) for i, n in enumerate(names)},
    )
    return result
