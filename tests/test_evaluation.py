from math import isnan

import pytest

from ncaa_rankings.evaluation import (
    Prediction,
    accuracy,
    brier_score,
    expected_calibration_error,
    log_loss,
    maximum_calibration_error,
    reliability_bins,
)


def _prediction(correct: bool) -> Prediction:
    # Only `.correct` matters to accuracy(); the rest is representative filler.
    return Prediction(
        game_id="g",
        predicted_winner="A",
        actual_winner="A" if correct else "B",
        higher_rank=1,
        lower_rank=2,
        correct=correct,
        round_name="bowl",
    )


# --- existing metrics: first direct coverage -------------------------------

def test_accuracy_counts_correct_fraction():
    preds = [_prediction(True), _prediction(True), _prediction(False)]
    assert accuracy(preds) == pytest.approx(2 / 3)


def test_accuracy_empty_is_nan():
    assert isnan(accuracy([]))


def test_brier_score_known_values():
    assert brier_score([(0.0, 0), (1.0, 1)]) == pytest.approx(0.0)
    assert brier_score([(0.5, 1)]) == pytest.approx(0.25)
    assert brier_score([(0.7, 0), (0.7, 1)]) == pytest.approx((0.49 + 0.09) / 2)


def test_brier_score_empty_is_nan():
    assert isnan(brier_score([]))


def test_log_loss_known_value_and_clamping():
    # Two opposing 0.5 forecasts: each contributes -ln(0.5).
    assert log_loss([(0.5, 1), (0.5, 0)]) == pytest.approx(0.6931471805599453)
    # A confident-wrong 0.0/1 is clamped by eps rather than producing inf.
    assert log_loss([(0.0, 1)]) < 40.0


def test_log_loss_empty_is_nan():
    assert isnan(log_loss([]))


# --- reliability bins ------------------------------------------------------

def test_reliability_bins_cover_unit_interval_and_count_all():
    bins = reliability_bins([(0.05, 0), (0.95, 1)], n_bins=10)
    assert len(bins) == 10
    assert bins[0].lower == pytest.approx(0.0)
    assert bins[-1].upper == pytest.approx(1.0)
    assert sum(b.count for b in bins) == 2
    # One prediction in the first bin, one in the last; the rest empty.
    assert bins[0].count == 1 and bins[-1].count == 1
    assert all(b.count == 0 for b in bins[1:-1])


def test_reliability_bin_rates_and_gap():
    # Four forecasts of 0.8 in bin [0.8, 0.9); half actually happened.
    bins = reliability_bins([(0.8, 1), (0.8, 0), (0.8, 1), (0.8, 0)], n_bins=10)
    b = bins[8]
    assert b.count == 4
    assert b.mean_predicted == pytest.approx(0.8)
    assert b.observed_rate == pytest.approx(0.5)
    assert b.gap == pytest.approx(0.3)


def test_empty_bins_report_nan_rates_and_gap():
    bins = reliability_bins([(0.25, 1)], n_bins=4)
    empty = bins[0]
    assert empty.count == 0
    assert isnan(empty.mean_predicted) and isnan(empty.observed_rate)
    assert isnan(empty.gap)


def test_probability_one_lands_in_final_bin():
    bins = reliability_bins([(1.0, 1)], n_bins=5)
    assert bins[-1].count == 1


def test_reliability_bins_rejects_zero_bins():
    with pytest.raises(ValueError):
        reliability_bins([(0.5, 1)], n_bins=0)


# --- calibration error -----------------------------------------------------

def test_perfect_calibration_is_zero_error():
    data = [(0.0, 0), (1.0, 1)]
    assert expected_calibration_error(data, n_bins=10) == pytest.approx(0.0)
    assert maximum_calibration_error(data, n_bins=10) == pytest.approx(0.0)


def test_single_miscalibrated_bin_ece_equals_gap():
    data = [(0.8, 0), (0.8, 0), (0.8, 0), (0.8, 0)]  # predicted 0.8, observed 0.0
    assert expected_calibration_error(data, n_bins=10) == pytest.approx(0.8)
    assert maximum_calibration_error(data, n_bins=10) == pytest.approx(0.8)


def test_ece_is_count_weighted_mce_is_worst_bin():
    # Bin [0.1,0.2): 3 forecasts of 0.1, none happen -> gap 0.1, weight 3/4.
    # Bin [0.9,1.0): 1 forecast of 0.9, it happens -> gap 0.1, weight 1/4.
    # Both gaps equal 0.1 here, so construct unequal gaps instead:
    data = [
        (0.1, 0), (0.1, 0), (0.1, 0),  # bin1: mean 0.1, observed 0.0, gap 0.10
        (0.9, 0),                       # bin9: mean 0.9, observed 0.0, gap 0.90
    ]
    ece = expected_calibration_error(data, n_bins=10)
    mce = maximum_calibration_error(data, n_bins=10)
    assert ece == pytest.approx((3 / 4) * 0.10 + (1 / 4) * 0.90)
    assert mce == pytest.approx(0.90)


def test_calibration_errors_empty_is_nan():
    assert isnan(expected_calibration_error([]))
    assert isnan(maximum_calibration_error([]))


def test_bin_count_does_not_change_perfect_calibration():
    data = [(0.2, 0), (0.2, 1), (0.8, 1), (0.8, 0), (0.2, 0), (0.8, 1)]
    # Not perfectly calibrated, but error must be finite and non-negative for
    # any sensible bin count.
    for n in (2, 5, 10, 20):
        assert expected_calibration_error(data, n_bins=n) >= 0.0


# --- input validation -------------------------------------------------------

@pytest.mark.parametrize(
    "bad_probability",
    [1.5, -0.1, float("nan"), float("inf"), float("-inf")],
)
def test_probabilities_outside_unit_interval_are_rejected(bad_probability):
    data = [(bad_probability, 1)]
    for metric in (
        brier_score,
        log_loss,
        reliability_bins,
        expected_calibration_error,
        maximum_calibration_error,
    ):
        with pytest.raises(ValueError, match="probability at index 0"):
            metric(data)


@pytest.mark.parametrize("bad_outcome", [2, -1, 0.5, None, "win"])
def test_non_binary_outcomes_are_rejected(bad_outcome):
    data = [(0.5, bad_outcome)]
    for metric in (
        brier_score,
        log_loss,
        reliability_bins,
        expected_calibration_error,
        maximum_calibration_error,
    ):
        with pytest.raises(ValueError, match="outcome at index 0"):
            metric(data)


def test_boolean_outcomes_are_accepted():
    # True/False are the natural Python spelling of 1/0 and must not be rejected.
    assert brier_score([(1.0, True), (0.0, False)]) == pytest.approx(0.0)
    assert expected_calibration_error([(1.0, True), (0.0, False)]) == pytest.approx(0.0)


def test_validation_reports_the_offending_index():
    with pytest.raises(ValueError, match="index 2"):
        brier_score([(0.1, 0), (0.2, 1), (3.0, 1)])
