"""Frozen 51 numeric + 48 unscaled original-null indicator transformation."""

from dataclasses import dataclass

import numpy as np

from nfl_quant.research.receiving_yards_dataset.definitions import (
    ANALYTICAL_FIELDS,
    MODEL_INPUT_FIELDS,
)

from .definitions import feature_values, finite

ANALYTIC_INDICES = tuple(MODEL_INPUT_FIELDS.index(f) for f in ANALYTICAL_FIELDS)


def matrix(rows):
    return np.asarray([feature_values(r) for r in rows], dtype=float).reshape(-1, 51)


@dataclass(frozen=True)
class Transform:
    medians: tuple
    means: tuple
    scales: tuple
    nonmissing_counts: tuple

    def __post_init__(self):
        for values, size in ((self.medians, 48), (self.means, 51), (self.scales, 51)):
            if not isinstance(values, tuple) or len(values) != size:
                raise ValueError("Transform dimension mismatch")
            for value in values:
                finite(value)
        if (
            any(s <= 0 for s in self.scales)
            or not isinstance(self.nonmissing_counts, tuple)
            or len(self.nonmissing_counts) != 48
        ):
            raise ValueError("Transform scale/count mismatch")
        if any(type(n) is not int or n < 0 for n in self.nonmissing_counts):
            raise ValueError("Invalid transform fit counts")
        if any(n == 0 and self.medians[i] != 0 for i, n in enumerate(self.nonmissing_counts)):
            raise ValueError("All-missing columns require explicit structural fill zero")

    @classmethod
    def fit(cls, rows, *, partition):
        if partition != "TRAIN":
            raise ValueError("Preprocessing can fit only TRAIN")
        rows = tuple(rows)
        if not rows or any(r["season_games"] == 0 for r in rows):
            raise ValueError("Preprocessing requires noncold TRAIN rows")
        x = matrix(rows)
        medians, counts = [], []
        for column in ANALYTIC_INDICES:
            values = x[:, column]
            observed = values[~np.isnan(values)]
            counts.append(len(observed))
            median = float(np.median(observed)) if len(observed) else 0.0
            medians.append(median)
            x[np.isnan(values), column] = median
        means = x.mean(axis=0)
        sd = x.std(axis=0, ddof=0)
        sd[sd == 0] = 1.0
        return cls(tuple(medians), tuple(map(float, means)), tuple(map(float, sd)), tuple(counts))

    def apply(self, rows):
        x = matrix(tuple(rows))
        indicators = np.isnan(x[:, ANALYTIC_INDICES]).astype(float)
        for i, column in enumerate(ANALYTIC_INDICES):
            x[np.isnan(x[:, column]), column] = self.medians[i]
        numeric = (x - self.means) / self.scales
        output = np.concatenate((numeric, indicators), axis=1)
        if output.shape[1] != 99 or not np.isfinite(output).all():
            raise ValueError("Nonfinite or malformed transformed features")
        return output
