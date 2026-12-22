"""
Exercises interruptions and overlapping writers through the same file and
directory promotions the commands use.
"""

from collections.abc    import Iterator
from common.games       import line
from concurrent.futures import ThreadPoolExecutor
from fcntl              import LOCK_EX, LOCK_NB, flock
from os                 import O_RDONLY, close, open as descriptor
from pathlib            import Path
from pytest             import MonkeyPatch, mark, param, raises
from threading          import Barrier

from scotch.index.tables    import PositionIndex
from scotch.sources.writers import replaced, staged, swapped


class Stopped(BaseException):
    """
    Stands for the end of the writing process, after which no rename or
    removal runs, the rollback's included.
    """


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


@mark.parametrize(
    ("stale", "operations", "move", "player"),
    [
        param(True, 0, "e4", "Old", id="removing-a-stale-backup"),
        param(False, 0, "e4", "Old", id="before-the-backup"),
        param(False, 1, "e4", "Old", id="between-the-renames"),
        param(False, 2, "d4", "New", id="removing-the-backup")
    ]
)
def test_a_swap_stopped_at_any_step_is_recovered_by_the_next_reader(
    monkeypatch : MonkeyPatch,
    move        : str,
    operations  : int,
    player      : str,
    stale       : bool,
    tmp_path    : Path
):
    """
    Asserts that a swap stopped after `operations` renames, or partway
    through a removal, leaves a whole index for the next reader and the
    next swap.
    """
    live = tmp_path / "index"
    generation(live, "e4", "Old")

    if stale:
        generation(tmp_path / "index.old", "c4", "Stale")

    finished = []
    replace  = Path.replace

    def renaming(path: Path, target: Path) -> Path:
        """
        Renames until the step the swap stops at, and never after it.
        """
        if len(finished) >= operations:
            raise Stopped

        finished.append(path)
        return replace(path, target)

    def removing(path: Path, ignore_errors: bool = False):
        """
        Stops a removal after its first file.
        """
        next(path.iterdir()).unlink()
        raise Stopped

    with staged(live) as part:
        generation(part, "d4", "New")
        monkeypatch.setattr(Path, "replace", renaming)
        monkeypatch.setattr("scotch.sources.writers.rmtree", removing)

        with raises(Stopped):
            swapped(part, live)

        monkeypatch.undo()

    assert game(live) == (move, player, player)

    with staged(live) as part:
        generation(part, "c4", "Next")
        swapped(part, live)

    assert game(live) == ("c4", "Next", "Next")
    assert list(tmp_path.iterdir()) == [live]


def test_a_promoted_folder_keeps_the_permissions_of_any_new_folder(tmp_path: Path):
    """
    Pins that the private staging folder's permissions never reach the
    index.
    """
    live  = tmp_path / "index"
    plain = tmp_path / "plain"
    plain.mkdir()

    with staged(live) as part:
        swapped(part, live)

    assert live.stat().st_mode == plain.stat().st_mode


def test_a_swap_holds_the_folders_lock_through_both_renames(
    monkeypatch : MonkeyPatch,
    tmp_path    : Path
):
    """
    Asserts that no second handle can lock the folder holding the index
    while a swap renames either generation, so no reader or writer that
    takes the lock meets the index between the two renames.
    """
    live = tmp_path / "index"
    generation(live, "e4", "Old")
    renamed = []
    replace = Path.replace

    def renaming(path: Path, target: Path) -> Path:
        """
        Renames only once the second handle is turned away.
        """
        handle = descriptor(tmp_path, O_RDONLY)
        try:
            with raises(BlockingIOError):
                flock(handle, LOCK_EX | LOCK_NB)
        finally:
            close(handle)

        renamed.append(target)
        return replace(path, target)

    with staged(live) as part:
        generation(part, "d4", "New")
        monkeypatch.setattr(Path, "replace", renaming)
        swapped(part, live)

    assert renamed == [tmp_path / "index.old", live]


@mark.parametrize("stranded", [False, True])
def test_failed_promotion_restores_the_only_copy(
    monkeypatch : MonkeyPatch,
    stranded    : bool,
    tmp_path    : Path
):
    """
    Asserts that a failed promotion restores the earlier index, one left
    stranded by an interrupted swap included.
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
    Asserts that a download finishing inside another leaves each writer's
    file whole.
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
    Asserts that two promotions at once leave one whole generation and
    nothing beside it.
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
    Asserts that a read recovers a stranded generation, and that an index
    opened before a swap still reads its own headers after it.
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
