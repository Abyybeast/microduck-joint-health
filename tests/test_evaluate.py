"""Comparison helpers used by the gate reports."""

import pytest

from joint_health import evaluate


def test_relative_difference_is_measured_minus_reference_over_reference():
    assert evaluate.relative_difference(0.85, 0.80) == pytest.approx(0.0625)
    assert evaluate.relative_difference(0.60, 0.80) == pytest.approx(-0.25)


def test_relative_difference_refuses_a_zero_reference():
    with pytest.raises(ValueError, match="reference"):
        evaluate.relative_difference(0.1, 0.0)


def test_within_tolerance_counts_the_limit_itself_as_inside():
    assert evaluate.within_tolerance(0.92, 0.80, 0.15)
    assert evaluate.within_tolerance(0.68, 0.80, 0.15)
    assert not evaluate.within_tolerance(0.93, 0.80, 0.15)


def test_markdown_table_has_a_header_a_rule_and_one_line_per_row():
    table = evaluate.markdown_table(["Case", "Heat [W]"], [["Standing", "0.029"], ["Squat", "0.782"]])

    assert table.splitlines() == [
        "| Case | Heat [W] |",
        "|---|---|",
        "| Standing | 0.029 |",
        "| Squat | 0.782 |",
    ]


def test_markdown_table_refuses_a_row_of_the_wrong_width():
    with pytest.raises(ValueError, match="2 columns"):
        evaluate.markdown_table(["Case", "Heat [W]"], [["Standing"]])
