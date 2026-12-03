"""
Pins the names and readers `scotch.games.boards` declares for a position:

- The squares, as the number counted from a1 and the name written back
- The pieces a position in FEN places, its side to move, and its fullmove
  number
- The color and name each piece symbol writes as
- The constants the drawings and the PGN writer read
"""

from pytest import mark, param

from scotch.games.boards import (
    COLORS, FILES, GLYPHS, NULL, PIECES, STARTING_FEN, TAG_ROSTER,
    fullmove, named, parse_square, pieces, square_name, white
)

AFTER_E4 = "rnbqkbnr/pppppppp/8/8/4P3/8/PPPP1PPP/RNBQKBNR b KQkq e3 0 1"


@mark.parametrize(
    ("name", "square"),
    [("a1", 0), ("h1", 7), ("a8", 56), ("h8", 63), ("e4", 28)]
)
def test_a_square_reads_as_its_number_and_writes_back_as_its_name(
    name   : str,
    square : int
):
    """
    Asserts that `parse_square` counts a square from 0 at a1 to 63 at h8 and
    `square_name` writes the number back as the name.
    """
    assert (parse_square(name), square_name(square)) == (square, name)


def test_pieces_places_each_piece_of_the_starting_position_on_its_square():
    """
    Asserts that `pieces` reads 32 pieces from the starting position, White
    on ranks one and two, with the kings on the e-file.
    """
    placed = pieces(STARTING_FEN)

    assert len(placed) == 32
    assert (placed[4], placed[60], placed[8], placed[48]) == ("K", "k", "P", "p")
    assert all(placed[square].isupper() for square in range(16))
    assert all(placed[square].islower() for square in range(48, 64))


def test_pieces_reads_a_run_of_empty_squares_by_its_digit():
    """
    Asserts that `pieces` skips the empty squares a digit counts, leaving
    out an empty board's pieces and moving the pawn of a position to e4.
    """
    assert pieces("8/8/8/8/8/8/8/8 w - - 0 1") == {}
    assert pieces(AFTER_E4)[28] == "P"
    assert 12 not in pieces(AFTER_E4)


@mark.parametrize(
    ("fen", "to_move", "number"),
    [
        param(STARTING_FEN, True, 1, id="starting"),
        param(AFTER_E4, False, 1, id="black to move"),
        param("8/8/8/8/8/8/8/K6k w - - 5 42", True, 42, id="late fullmove")
    ]
)
def test_a_position_reads_its_side_to_move_and_its_fullmove_number(
    fen     : str,
    to_move : bool,
    number  : int
):
    """
    Asserts that `white` and `fullmove` read the side to move and the
    fullmove number from the fields of a position in FEN.
    """
    assert (white(fen), fullmove(fen)) == (to_move, number)


@mark.parametrize(
    ("symbol", "expected"),
    [("P", "White pawn"), ("n", "Black knight"), ("K", "White king")]
)
def test_a_piece_names_its_color_and_its_kind(symbol: str, expected: str):
    """
    Asserts that `named` writes the color of a piece's case and the name of
    its kind.
    """
    assert named(symbol) == expected


def test_the_constants_a_drawing_and_a_pgn_read_hold_their_declared_values():
    """
    Asserts the values of the constants the drawings and the PGN writer
    read, so a change to one shows as a failing test.
    """
    assert (COLORS, FILES, NULL) == (("black", "white"), "abcdefgh", "0000")
    assert sorted(PIECES) == list("bknpqr")
    assert len(GLYPHS) == 12
    assert GLYPHS["K"] == "♔" and GLYPHS["k"] == "♚"
    assert TAG_ROSTER == (
        "Event", "Site", "Date", "Round", "White", "Black", "Result"
    )
    assert STARTING_FEN.split()[0].count("/") == 7
