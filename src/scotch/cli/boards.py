"""
Holds `Chessboard`, the board every command that shows a position draws in
the terminal, on squares of two colors beside its ranks and files.
"""

from chess        import Board, Piece, square
from rich.console import Console, ConsoleOptions, RenderResult
from rich.measure import Measurement
from rich.style   import Style
from rich.text    import Text

from scotch.cli.style import PALETTE

DARK  = "#9c6a58"
LIGHT = "#557f5d"
"""
The two square colors, which differ in hue alone, each at the relative
luminance whose contrast against a white piece and against a black piece is
at least 4.5 to 1, so a piece of either side shows on either square.
"""

WHITE_PIECE = Style(color="#ffffff")
BLACK_PIECE = Style(color="#000000")


class Chessboard:
    """
    A board of eight ranks, each file two cells wide, on squares of two
    colors with the rank numbers to its left and the file letters beneath,
    each square in `marks` set in the color it names and a dot standing on
    each empty dark square where color is off.
    """

    def __init__(self, board: Board, marks: dict[int, str] | None = None):
        self.board = board
        self.marks = marks or {}

    def __rich_console__(
        self,
        console : Console,
        options : ConsoleOptions
    ) -> RenderResult:
        colored = console.color_system is not None

        for rank in range(7, -1, -1):
            line = Text(f"{rank + 1} ", style=PALETTE["mute"])

            for file in range(8):
                spot  = square(file, rank)
                dark  = (file + rank) % 2 == 0
                piece = self.board.piece_at(spot)
                cell  = glyph(piece) if piece else " " if colored or not dark else "·"

                line.append(
                    f"{cell} ",
                    style = Style(
                        bgcolor = self.marks.get(spot, DARK if dark else LIGHT),
                        bold    = spot in self.marks
                    ) + (WHITE_PIECE if piece and piece.color else BLACK_PIECE)
                )

            yield line

        yield Text("  a b c d e f g h", style=PALETTE["mute"])

    def __rich_measure__(
        self,
        console : Console,
        options : ConsoleOptions
    ) -> Measurement:
        return Measurement(18, 18)


def glyph(piece: Piece | None) -> str:
    """
    Names the glyph that draws `piece`, the outline of its type for White
    and the filled shape for Black, set as text where the terminal would
    draw it as an emoji, and a space for no piece.
    """
    if piece is None:
        return " "

    return piece.unicode_symbol() + (
        "\N{VARIATION SELECTOR-15}" if piece.symbol() == "p" else ""
    )

