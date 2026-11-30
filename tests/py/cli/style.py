"""
Pins that every color the commands print in and every square the board is
drawn on holds a contrast of 4.5 to 1 against a pure white and a pure black
terminal background, and against a white and a black piece for the squares,
so the output reads on every terminal between them.
"""

from pytest       import mark, param
from rich.console import Console

from scotch.cli.boards import DARK, LIGHT
from scotch.cli.match  import STORED_SQUARE, SUBMITTED_SQUARE
from scotch.cli.style  import PALETTE, colored, counted, plain

BLACK = "#000000"
WHITE = "#ffffff"


def contrast(first: str, second: str) -> float:
    """
    Reads the contrast ratio between two `#rrggbb` colors.
    """
    high, low = sorted((luminance(first), luminance(second)), reverse=True)

    return (high + 0.05) / (low + 0.05)


def luminance(color: str) -> float:
    """
    Reads the relative luminance of a `#rrggbb` color as WCAG defines it.
    """
    red, green, blue = (
        (
            channel / 12.92
            if (channel := int(color[at:at + 2], 16) / 255) <= 0.04045
            else ((channel + 0.055) / 1.055) ** 2.4
        )
        for at in (1, 3, 5)
    )

    return 0.2126 * red + 0.7152 * green + 0.0722 * blue


@mark.parametrize(
    "color",
    [param(style.color.name, id=name) for name, style in PALETTE.items() if style.color]
)
@mark.parametrize("ground", [WHITE, BLACK], ids=["light", "dark"])
def test_each_palette_color_reads_on_a_light_and_a_dark_terminal(
    color  : str,
    ground : str
):
    """
    Asserts that each color of the palette holds 4.5 to 1 against `ground`.
    """
    assert contrast(color, ground) >= 4.5


@mark.parametrize(
    "square",
    [DARK, LIGHT, STORED_SQUARE, SUBMITTED_SQUARE],
    ids = ["dark", "light", "stored", "submitted"]
)
@mark.parametrize("piece", [WHITE, BLACK], ids=["white", "black"])
def test_each_square_holds_a_piece_of_either_side(piece: str, square: str):
    """
    Asserts that a white piece and a black piece each hold 4.5 to 1 against
    each square the board draws.
    """
    assert contrast(piece, square) >= 4.5


@mark.parametrize(
    ("count", "written"),
    [
        param(0, "0 games", id="none"),
        param(1, "1 game", id="one"),
        param(1234, "1,234 games", id="many")
    ]
)
def test_a_count_takes_the_plural_of_its_noun_unless_it_is_one(
    count   : int,
    written : str
):
    """
    Asserts that `counted` writes the count with its thousands separated
    beside its noun, which takes an s unless the count is 1.
    """
    assert plain(counted(count, "game")) == written


def test_a_console_with_no_color_set_writes_no_color():
    """
    Asserts that `colored` reads a console turned to `no_color` as writing
    no color, though it keeps its color system.
    """
    kept = Console(color_system="truecolor", force_terminal=True, no_color=True)

    assert not colored(kept)
    assert colored(Console(color_system="truecolor", force_terminal=True))
