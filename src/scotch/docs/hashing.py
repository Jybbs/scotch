"""
Holds `Hashing`, the numbers of Polyglot's table each move of a line takes
out of its position's key and puts in, beside the `Passant` positions whose
en passant file the key reads or leaves out, which `scotch render docs`
writes out as the JSON the Position Keys page draws.
"""

from itertools import pairwise
from pydantic  import BaseModel, NonNegativeInt, computed_field
from typing    import ClassVar, Self

from scotch.games         import readers
from scotch.games.boards  import COLORS, FILES, PIECES, pieces, square_name
from scotch.games.schemas import Game

POLYGLOT = tuple(readers.polyglot())
"""
The 781 numbers of Polyglot's table, as shakmaty's `ZobristValue` gives them.
"""


class Passant(BaseModel, extra="forbid", frozen=True, use_attribute_docstrings=True):
    """
    A position whose pawn has just advanced two squares beside a pawn of the
    side to move, with its key and the key of the same position with no en
    passant square, each as sixteen hexadecimal digits.
    """

    cleared: str
    """
    The key of the position with no en passant square.
    """

    counted: str
    """
    The key of the position as the index keys it.
    """

    fen: str
    """
    The position in Forsyth–Edwards Notation (FEN).
    """

    legal: bool
    """
    Whether a legal move plays the en passant capture.
    """

    @classmethod
    def from_fen(cls, fen: str) -> Self:
        """
        Keys the position `fen` sets up with its en passant square and
        without.
        """
        [written]            = readers.fens([], fen=fen)
        fields               = written.split(" ")
        bare                 = " ".join((*fields[:3], "-", *fields[4:]))
        [counted], [cleared] = (readers.keys([], fen=each) for each in (written, bare))

        return cls(
            cleared = f"{cleared:016x}",
            counted = f"{counted:016x}",
            fen     = fen,
            legal   = fields[3] != "-"
        )


class Term(BaseModel, extra="forbid", frozen=True, use_attribute_docstrings=True):
    """
    One number of Polyglot's table a position's key combines, beside what it
    stands for.
    """

    index: NonNegativeInt
    """
    The number's place in Polyglot's table of 781.
    """

    name: str
    """
    What the number stands for, such as `White pawn d4`, `White castling
    short`, or `White to move`.
    """

    piece: str | None = None
    """
    The symbol of the piece the number stands for, or `None` where it
    stands for a castling right, the en passant file, or the side to move.
    """

    square: NonNegativeInt | None = None
    """
    The square the piece stands on, a1 being 0, or `None` beside no piece.
    """

    @classmethod
    def combined(cls, fen: str) -> tuple[Self, ...]:
        """
        Lists every number the key of the position `fen` sets up combines, as
        python-chess's `ZobristHasher` reads them, save that the en passant
        file counts only where a legal move plays the capture, as the index
        keys it: one for each piece on its square, a1 first, one for each
        castling right, one for the file, and one where White is to move.
        """
        _, turn, castling, passant, *_ = fen.split(" ")
        rights = (
            (768, "White castling short", "K"),
            (769, "White castling long", "Q"),
            (770, "Black castling short", "k"),
            (771, "Black castling long", "q")
        )

        return (
            *(
                cls(
                    index = 64 * (2 * "pnbrqk".index(symbol.lower()) + symbol.isupper())
                    + square,
                    name  = (
                        f"{COLORS[symbol.isupper()].title()}"
                        f" {PIECES[symbol.lower()]} {square_name(square)}"
                    ),
                    piece  = symbol,
                    square = square
                )
                for square, symbol in sorted(pieces(fen).items())
            ),
            *(cls(index=index, name=name) for index, name, right in rights if right in castling),
            *(
                (
                    cls(
                        index = 772 + FILES.index(passant[0]),
                        name  = f"En passant, {passant[0]} file"
                    ),
                )
                if passant != "-"
                else ()
            ),
            *((cls(index=780, name="White to move"),) if turn == "w" else ())
        )

    @computed_field
    @property
    def value(self) -> str:
        """
        Writes the number as its sixteen hexadecimal digits.
        """
        return f"{POLYGLOT[self.index]:016x}"


class Turn(BaseModel, extra="forbid", frozen=True, use_attribute_docstrings=True):
    """
    The numbers one move takes out of the key and puts in, or every number
    of the first position's key, which no move reached.
    """

    joins: tuple[Term, ...]
    """
    The numbers the key gains.
    """

    leaves: tuple[Term, ...]
    """
    The numbers the key loses.
    """

    @classmethod
    def between(cls, after: tuple[Term, ...], before: tuple[Term, ...]) -> Self:
        """
        Reads the numbers `after` holds and `before` does not as joining,
        and those `before` holds and `after` does not as leaving.
        """
        return cls(
            joins  = tuple(term for term in after if term not in before),
            leaves = tuple(term for term in before if term not in after)
        )


class Hashing(BaseModel, extra="forbid", frozen=True, use_attribute_docstrings=True):
    """
    A line keyed a move at a time, beside the positions showing when the key
    reads the en passant file.
    """

    passants: ClassVar[tuple[str, ...]] = (
        "r5k1/8/8/3pP3/8/8/8/4K3 w - d6 0 2", "4r1k1/8/8/3pP3/8/8/8/4K3 w - d6 0 2"
    )
    """
    A White pawn on e5 beside the Black pawn just advanced to d5, free to
    capture, then pinned against its king by a rook on the e file.
    """

    line: tuple[Turn, ...]
    """
    The numbers each position of the line combines as its predecessor's
    turned, every number of its first position's key first.
    """

    passant: tuple[Passant, ...]
    """
    The positions `passants` sets up.
    """

    @classmethod
    def from_game(cls, game: Game) -> Self:
        """
        Reads the numbers each position of the mainline of `game` combines.
        """
        combined = list(map(Term.combined, game.fens))

        return cls(
            line = tuple(
                Turn.between(after, before)
                for before, after in pairwise(((), *combined))
            ),
            passant = tuple(map(Passant.from_fen, cls.passants))
        )
