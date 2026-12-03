"""
Declares the names a chess position is written in and reads a position in
Forsyth–Edwards Notation (FEN) back into the pieces it places, so nothing
that draws or describes a board asks a chess library for either.
"""

COLORS = ("black", "white")
"""
The names of the two colors, indexed by whether the color is White.
"""

FILES = "abcdefgh"
"""
The letter of each file from the a-file to the h-file.
"""

GLYPHS = dict(zip("PNBRQKpnbrqk", "♙♘♗♖♕♔♟♞♝♜♛♚", strict=True))
"""
The Unicode chess symbol of each piece, by its symbol in FEN, the outline
for a white piece and the filled shape for a black one.
"""

NULL = "0000"
"""
The move in Universal Chess Interface (UCI) notation that passes the turn.
"""

PIECES = {
    "b" : "bishop",
    "k" : "king",
    "n" : "knight",
    "p" : "pawn",
    "q" : "queen",
    "r" : "rook"
}
"""
The name of each kind of piece, by its lowercase symbol in FEN.
"""

STARTING_FEN = "rnbqkbnr/pppppppp/8/8/8/8/PPPPPPPP/RNBQKBNR w KQkq - 0 1"
"""
The standard starting position in FEN.
"""

TAG_ROSTER = ("Event", "Site", "Date", "Round", "White", "Black", "Result")
"""
The Seven Tag Roster in the order the PGN standard, section 8.1.1, lists
its tags.
"""


def fullmove(fen: str) -> int:
    """
    Reads the fullmove number of the position `fen` sets up.
    """
    return int(fen.rsplit(" ", 1)[-1])


def named(piece: str) -> str:
    """
    Writes the color and the name of the piece whose symbol in FEN is
    `piece`.
    """
    return f"{COLORS[piece.isupper()].title()} {PIECES[piece.lower()]}"


def parse_square(name: str) -> int:
    """
    Reads a square's name such as `e4` as its number, counted from 0 at a1
    to 63 at h8.
    """
    return 8 * (int(name[1]) - 1) + FILES.index(name[0])


def pieces(fen: str) -> dict[int, str]:
    """
    Reads the piece on each occupied square of the position `fen` sets up,
    as its symbol in FEN keyed by the square's number counted from 0 at a1
    to 63 at h8.
    """
    placed = {}

    for rank, row in enumerate(reversed(fen.split(" ", 1)[0].split("/"))):
        file = 0

        for symbol in row:
            if symbol.isdigit():
                file += int(symbol)
            else:
                placed[8 * rank + file] = symbol
                file += 1

    return placed


def square_name(square: int) -> str:
    """
    Writes the name of the square numbered `square` from 0 at a1 to 63 at
    h8, such as `e4`.
    """
    return f"{FILES[square % 8]}{square // 8 + 1}"


def white(fen: str) -> bool:
    """
    Checks whether White is to move in the position `fen` sets up.
    """
    return fen.split(" ", 2)[1] == "w"
