"""Tick labels of the console's charts."""

import pytest

pytest.importorskip("PySide6")

from joint_health.console.widgets import Chart  # noqa: E402


@pytest.mark.parametrize("step, digits", [(1.0, 0), (2.0, 0), (2.5, 1), (5.0, 0), (0.25, 2), (0.2, 1), (0.05, 2),
                                          (25.0, 0)])
def test_tick_labels_have_enough_digits_for_their_step(step, digits):
    assert Chart._decimals(step) == digits
