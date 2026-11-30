"""
Pins that the board every command draws holds eight squares of two cells on
each of its ranks, whichever pieces stand on them and whatever the column it
is set in.
"""

from chess        import Board
from rich.console import Console
from rich.table   import Table
from rich.text    import Text

from scotch.cli.boards import Chessboard
from scotch.cli.style  import gutter


def test_every_rank_of_a_board_with_black_pawns_holds_the_same_cells():
    """
    Asserts that each of the eight ranks of a position holding black
    pawns renders its eight squares as 16 colored cells, in the column the
    commands set a board in.
    """
    parts = Table.grid(padding=(0, 4))
    parts.add_column()
    parts.add_column()
    parts.add_row(Chessboard(Board("r3k3/p6p/8/8/8/8/8/4K3 w - - 0 1")), Text("beside"))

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
