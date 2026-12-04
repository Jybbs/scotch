"""
Holds `Chessboard`, the board every command that shows a position draws in
the terminal, on squares of two colors beside its ranks and files.
"""

from rich.console import Console, ConsoleOptions, RenderResult
from rich.measure import Measurement
from rich.style   import Style
from rich.text    import Text

from scotch.cli.style    import PALETTE, colored
from scotch.games.boards import GLYPHS, pieces

DARK  = "#617b78"
LIGHT = "#81707f"
"""
The two square colors, a muted teal and a muted mauve, each holding 4.5 to
1 against a white piece and against a black piece, so a piece of either
side shows on either square.
"""

WHITE_PIECE = Style(color="#ffffff")
BLACK_PIECE = Style(color="#000000")


class Chessboard:
    """
    A board of eight ranks, each file two cells wide, on squares of two
    colors with the rank numbers to its left and the file letters beneath,
    each square in `marks` set in the color it names and a dot standing
    on each empty dark square where color is off. Each line is set to
    wrap nowhere, since Rich trims trailing blanks by code points, and the
    selector after a black pawn adds one a cell does not hold.
    """

    def __init__(self, fen: str, marks: dict[int, str] | None = None):
        self.board = pieces(fen)
        self.marks = marks or {}

    def __rich_console__(
        self,
        console : Console,
        options : ConsoleOptions
    ) -> RenderResult:
        tinted = colored(console)

        for rank in range(7, -1, -1):
            line = Text(f"{rank + 1} ", no_wrap=True, style=PALETTE["mute"])

            for file in range(8):
                spot  = 8 * rank + file
                dark  = (file + rank) % 2 == 0
                piece = self.board.get(spot)

                line.append(
                    f"{glyph(piece) if piece else ' ' if tinted or not dark else '·'} ",
                    style = Style(
                        bgcolor = self.marks.get(spot, DARK if dark else LIGHT),
                        bold    = spot in self.marks
                    ) + (WHITE_PIECE if piece and piece.isupper() else BLACK_PIECE)
                )

            yield line

        yield Text("  a b c d e f g h", no_wrap=True, style=PALETTE["mute"])

    def __rich_measure__(
        self,
        console : Console,
        options : ConsoleOptions
    ) -> Measurement:
        return Measurement(18, 18)


def glyph(piece: str | None) -> str:
    """
    Names the glyph that draws the piece whose symbol in Forsyth–Edwards
    Notation is `piece`, the outline of its type for White and the filled
    shape for Black, set as text where the terminal would draw it as an
    emoji, and a space for no piece.
    """
    if piece is None:
        return " "

    return GLYPHS[piece] + ("\N{VARIATION SELECTOR-15}" if piece == "p" else "")

