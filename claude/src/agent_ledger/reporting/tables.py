from __future__ import annotations

from typing import Sequence


def render_table(
    headers: Sequence[str], rows: Sequence[Sequence[str]], aligns: str | None = None
) -> str:
    """Fixed-width text table. aligns is one 'l'/'r' per column (default left)."""
    widths = [max(len(cell) for cell in column) for column in zip(headers, *rows)]
    aligns = aligns or "l" * len(widths)
    lines = [_render_row(row, widths, aligns) for row in [headers, *rows]]
    return "\n".join(lines)


def _render_row(row: Sequence[str], widths: Sequence[int], aligns: str) -> str:
    cells = [
        cell.rjust(width) if align == "r" else cell.ljust(width)
        for cell, width, align in zip(row, widths, aligns)
    ]
    return "  ".join(cells).rstrip()
