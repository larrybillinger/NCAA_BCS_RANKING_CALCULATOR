from __future__ import annotations

from collections.abc import Iterable
from dataclasses import dataclass
from math import log

from .backtest import Prediction


def accuracy(predictions: Iterable[Prediction]) -> float:
    values = tuple(predictions)
    if not values:
        return float("nan")
    return sum(p.correct for p in values) / len(values)


def brier_score(probabilities: Iterable[tuple[float, int]]) -> float:
    values = tuple(probabilities)
    if not values:
        return float("nan")
    return sum((p - y) ** 2 for p, y in values) / len(values)


def log_loss(probabilities: Iterable[tuple[float, int]], eps: float = 1e-15) -> float:
    values = tuple(probabilities)
    if not values:
        return float("nan")
    total = 0.0
    for p, y in values:
        p = min(1.0 - eps, max(eps, p))
        total += -(y * log(p) + (1 - y) * log(1 - p))
    return total / len(values)


@dataclass(frozen=True, slots=True)
class ReliabilityBin:
    """One equal-width probability bin of a reliability table.

    ``mean_predicted`` is the average forecast probability of the predictions
    that fell in ``[lower, upper)`` (the final bin includes 1.0), and
    ``observed_rate`` is the fraction of those that actually happened. A
    well-calibrated forecaster has ``mean_predicted`` close to
    ``observed_rate`` in every populated bin. Empty bins report ``count = 0``
    and ``nan`` rates.
    """

    lower: float
    upper: float
    count: int
    mean_predicted: float
    observed_rate: float

    @property
    def gap(self) -> float:
        """Absolute calibration gap for this bin, or ``nan`` when empty."""
        if self.count == 0:
            return float("nan")
        return abs(self.mean_predicted - self.observed_rate)


def _bin_index(probability: float, n_bins: int) -> int:
    # Clamp so floating error and out-of-range inputs still land in a real bin;
    # the final bin owns p == 1.0.
    if probability <= 0.0:
        return 0
    if probability >= 1.0:
        return n_bins - 1
    return min(n_bins - 1, int(probability * n_bins))


def reliability_bins(
    probabilities: Iterable[tuple[float, int]], n_bins: int = 10
) -> tuple[ReliabilityBin, ...]:
    """Group ``(probability, outcome)`` pairs into ``n_bins`` equal-width bins.

    Returns one :class:`ReliabilityBin` per bin, in ascending order, including
    empty bins (so the result is a complete reliability table ready to display
    or chart). ``outcome`` is treated as 1 when truthy, else 0.
    """
    if n_bins < 1:
        raise ValueError("n_bins must be at least 1")
    width = 1.0 / n_bins
    sums = [0.0] * n_bins
    hits = [0] * n_bins
    counts = [0] * n_bins
    for probability, outcome in probabilities:
        index = _bin_index(probability, n_bins)
        sums[index] += probability
        hits[index] += 1 if outcome else 0
        counts[index] += 1
    bins: list[ReliabilityBin] = []
    for index in range(n_bins):
        count = counts[index]
        if count:
            mean_predicted = sums[index] / count
            observed_rate = hits[index] / count
        else:
            mean_predicted = float("nan")
            observed_rate = float("nan")
        bins.append(
            ReliabilityBin(
                lower=index * width,
                upper=(index + 1) * width,
                count=count,
                mean_predicted=mean_predicted,
                observed_rate=observed_rate,
            )
        )
    return tuple(bins)


def expected_calibration_error(
    probabilities: Iterable[tuple[float, int]], n_bins: int = 10
) -> float:
    """Count-weighted mean calibration gap across populated bins (ECE).

    0.0 is perfect calibration; higher is worse. ``nan`` when there are no
    predictions.
    """
    values = tuple(probabilities)
    if not values:
        return float("nan")
    total = 0.0
    for b in reliability_bins(values, n_bins):
        if b.count:
            total += (b.count / len(values)) * b.gap
    return total


def maximum_calibration_error(
    probabilities: Iterable[tuple[float, int]], n_bins: int = 10
) -> float:
    """Largest calibration gap of any populated bin (MCE).

    ``nan`` when there are no predictions.
    """
    values = tuple(probabilities)
    if not values:
        return float("nan")
    gaps = [b.gap for b in reliability_bins(values, n_bins) if b.count]
    return max(gaps) if gaps else float("nan")
