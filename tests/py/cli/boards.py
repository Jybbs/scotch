"""
Pins that the board every command draws holds eight squares of two cells on
each of its ranks, whichever pieces stand on them and whatever the column it
is set in.
"""

from rich.console import Console
from rich.table   import Table
from rich.text    import Text

from scotch.cli.boards   import Chessboard
from scotch.cli.style    import gutter
from scotch.games.boards import STARTING_FEN


def test_a_board_draws_white_pieces_in_white_and_black_pieces_in_black():
    """
    Asserts that the board draws a piece whose symbol is uppercase in white
    and one whose symbol is lowercase in black.
    """
    segments = Console(color_system="truecolor").render(
        Chessboard("4k3/8/8/8/8/8/8/4K3 w - - 0 1")
    )
    colors = {
        segment.text[0]: segment.style.color.name
        for segment in segments
        if segment.text[:1] in ("♔", "♚")
    }

    assert colors == {"♔": "#ffffff", "♚": "#000000"}


def test_a_board_with_no_color_set_marks_each_empty_dark_square_with_a_dot():
    """
    Asserts that a board on a console whose `no_color` is set, which keeps
    its color system, writes a dot on each empty dark square.
    """
    console = Console(color_system="truecolor", force_terminal=True, no_color=True)

    with console.capture() as capture:
        console.print(Chessboard(STARTING_FEN))

    assert "·" in capture.get()


def test_every_rank_of_a_board_with_black_pawns_holds_the_same_cells():
    """
    Asserts that each of the eight ranks of a position holding black
    pawns renders its eight squares as 16 colored cells, in the column the
    commands set a board in.
    """
    parts = Table.grid(padding=(0, 4))
    parts.add_column()
    parts.add_column()
    parts.add_row(Chessboard("r3k3/p6p/8/8/8/8/8/4K3 w - - 0 1"), Text("beside"))

    console = Console(color_system="truecolor", force_terminal=True, width=80)
    widths  = [
        sum(
            segment.cell_length
            for segment in line
            if segment.style and segment.style.bgcolor
        )
        for line in console.render_lines(gutter(("parts", parts)), pad=False)[:8]
    ]

    assert widths == [16] * 8
