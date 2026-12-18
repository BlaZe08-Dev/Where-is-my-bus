"""METHODOLOGY §3-4 formulas against hand calculations (acceptance 4). Builders are tested in step 4."""
import math

import pytest

from worker.metrics import avg_wait, ewt, label, reliability_index


def test_avg_wait_regular_service():
    # E[h^2]/(2E[h]) with h = 300 everywhere -> 90000 / 600 = 150 s (half the headway)
    assert avg_wait([300, 300, 300, 300]) == pytest.approx(150.0)


def test_avg_wait_and_ewt_hand_calc():
    # observed bunching: h = [60, 540, 60, 540]
    # E[h^2] = (3600 + 291600 + 3600 + 291600) / 4 = 147600 ; E[h] = 300
    # avg_wait = 147600 / 600 = 246 ; scheduled 300s -> 150 ; EWT = 96
    assert avg_wait([60, 540, 60, 540]) == pytest.approx(246.0)
    assert ewt([60, 540, 60, 540], [300] * 4) == pytest.approx(96.0)


def test_avg_wait_empty_is_nan():
    assert math.isnan(avg_wait([]))


@pytest.mark.parametrize(
    "ewt_s, sched, ghost, gap, expected",
    [
        (0, 600, 0.0, 30, 100.0),     # perfect
        (300, 600, 0.0, 30, 75.0),    # P_ewt = 50 * 0.5 = 25
        (600, 600, 0.5, 180, 0.0),    # all three penalties maxed: 50 + 30 + 20
        (1200, 600, 1.0, 999, 0.0),   # clipping: never below 0
        (-120, 600, 0.0, 10, 100.0),  # negative EWT and tiny gaps: no bonus above 100
        (60, 600, 0.1, 105, 79.0),    # 5 + 6 + 10 = 21 -> 79
    ],
)
def test_reliability_index_formula(ewt_s, sched, ghost, gap, expected):
    assert reliability_index(ewt_s, sched, ghost, gap) == pytest.approx(expected)


def test_reliability_index_missing_inputs_do_not_penalise():
    assert reliability_index(float("nan"), 600, float("nan"), float("nan")) == 100.0


@pytest.mark.parametrize("idx, lab", [(80, "Good"), (79.9, "Fair"), (60, "Fair"), (59.9, "Poor"), (None, None)])
def test_label_bands(idx, lab):
    assert label(idx) == lab
