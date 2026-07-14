from agent_ledger.reporting.tables import render_table


def test_columns_pad_to_the_widest_cell():
    text = render_table(["ID", "NAME"], [["1", "alpha"], ["22", "b"]])
    assert text.splitlines() == ["ID  NAME", "1   alpha", "22  b"]


def test_right_aligned_columns_align_header_and_cells():
    text = render_table(["N"], [["5"], ["500"]], aligns="r")
    assert text.splitlines() == ["  N", "  5", "500"]


def test_no_rows_renders_the_header_only():
    assert render_table(["A", "B"], []) == "A  B"


def test_lines_carry_no_trailing_whitespace():
    text = render_table(["A", "B"], [["x", ""], ["longer", "y"]])
    assert all(line == line.rstrip() for line in text.splitlines())
