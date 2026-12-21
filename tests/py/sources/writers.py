"""
Exercises interruptions and overlapping writers through the same file and
directory promotions the commands use.
"""

from collections.abc    import Iterator
from common.games       import line
from concurrent.futures import ThreadPoolExecutor
from pathlib            import Path
from pytest             import MonkeyPatch, mark, raises
from threading          import Barrier

from scotch.index.tables    import PositionIndex
from scotch.sources.writers import replaced, staged, swapped


def game(directory: Path) -> tuple[str, str, str]:
    """
    Reads the game back through both its mapped moves and its lazy headers.
    """
    held = PositionIndex.read(directory).game(0)
    return held.sans[0], held.tags["White"], (directory / "manifest.json").read_text()


def generation(directory: Path, move: str, player: str):
    """
    Writes a single game and its generation marker.
    """
    PositionIndex.build([line(move, White=player)]).write(directory)
    (directory / "manifest.json").write_text(player)


@mark.parametrize("stranded", [False, True])
def test_failed_promotion_restores_the_only_copy(
    monkeypatch : MonkeyPatch,
    stranded    : bool,
    tmp_path    : Path
):
    """
    Fails the second rename even on the retry of an interrupted swap.
    """
    live = tmp_path / "index"
    old  = tmp_path / "index.old"
    generation(old if stranded else live, "e4", "Old")
    replace = Path.replace
    with staged(live) as part:
        generation(part, "d4", "New")

        def failing(path: Path, target: Path) -> Path:
            """
            Interrupts just the promotion, allowing the rollback to run.
            """
            if path == part:
                raise OSError("promotion")
            return replace(path, target)

        monkeypatch.setattr(Path, "replace", failing)
        with raises(OSError, match="promotion"):
            swapped(part, live)
        assert live.is_dir() and not old.exists()
    assert game(live) == ("e4", "Old", "Old")
    assert list(tmp_path.iterdir()) == [live]


def test_an_interleaved_download_never_writes_the_other_writers_file(tmp_path: Path):
    """
    Finishes a second download in the middle of the first one.
    """
    path = tmp_path / "game.pgn"

    def chunks() -> Iterator[bytes]:
        """
        Lets the outer writer finish last.
        """
        yield b"one "
        replaced([b"two"], path)
        assert path.read_bytes() == b"two"
        yield b"complete"

    replaced(chunks(), path)
    assert path.read_bytes() == b"one complete"
    assert list(tmp_path.iterdir()) == [path]


def test_overlapping_promotions_leave_a_single_complete_generation(tmp_path: Path):
    """
    Starts two promotions together, giving each a distinct game and marker.
    """
    live = tmp_path / "index"
    generation(live, "c4", "First")
    ready = Barrier(2, timeout=20)

    def promote(move: str):
        """
        Waits for both staging folders to hold every file before promoting.
        """
        with staged(live) as part:
            generation(part, move, move)
            ready.wait()
            swapped(part, live)

    with ThreadPoolExecutor(max_workers=2) as pool:
        list(pool.map(promote, ["e4", "d4"]))

    assert game(live) in {("d4",) * 3, ("e4",) * 3}
    assert list(tmp_path.iterdir()) == [live]


def test_reading_recovers_a_lone_backup_and_pins_its_lazy_tables(tmp_path: Path):
    """
    Opens a stranded generation before retrying, but waits to read its
    headers until its paths all hold the next generation.
    """
    live = tmp_path / "index"
    generation(tmp_path / "index.old", "e4", "Old")
    previous = PositionIndex.read(live)
    assert previous.positions.games == 1
    assert (live / "manifest.json").read_text() == "Old"

    with staged(live) as part:
        generation(part, "d4", "New")
        swapped(part, live)

    held = previous.game(0)
    assert (held.sans[0], held.tags["White"]) == ("e4", "Old")
    assert game(live) == ("d4", "New", "New")
