"""Metrics and tables for the gate reports."""

from __future__ import annotations


def relative_difference(measured: float, reference: float) -> float:
    """``(measured - reference) / reference`` as a fraction."""
    if reference == 0:
        raise ValueError("reference must not be zero")
    return (measured - reference) / reference


def within_tolerance(measured: float, reference: float, tolerance: float) -> bool:
    """Whether ``measured`` is within ``tolerance`` (a fraction) of ``reference``."""
    # Rounded so that a value exactly on the limit is not lost to float error.
    return round(abs(relative_difference(measured, reference)), 12) <= tolerance


def markdown_table(headers, rows) -> str:
    """Render a GitHub-flavoured Markdown table. Cells are used as given."""
    width = len(headers)
    lines = ["| " + " | ".join(headers) + " |", "|" + "---|" * width]
    for row in rows:
        if len(row) != width:
            raise ValueError(f"expected {width} columns, got {len(row)}: {row!r}")
        lines.append("| " + " | ".join(str(cell) for cell in row) + " |")
    return "\n".join(lines)
