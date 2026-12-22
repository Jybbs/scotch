"""
Holds `replaced`, `staged`, `swapped`, `recovered`, and `locked`, through
which `scotch fetch games`, `scotch index games`, and `scotch publish store`
write each file and folder beside its destination and move it into place
whole, one writer at a time across threads and processes.
"""

from collections.abc import Iterable, Iterator
from contextlib      import contextmanager
from fcntl           import LOCK_EX, flock
from os              import O_RDONLY, close, open as descriptor
from pathlib         import Path
from shutil          import rmtree
from tempfile        import TemporaryDirectory


@contextmanager
def locked(directory: Path) -> Iterator[None]:
    """
    Locks the directory itself so replacing or retiring its children never
    changes the inode another reader or writer must lock.
    """
    handle = descriptor(directory, O_RDONLY)

    try:
        flock(handle, LOCK_EX)
        yield
    finally:
        close(handle)


@contextmanager
def staged(path: Path) -> Iterator[Path]:
    """
    Makes a folder inside a private one on the destination filesystem and
    removes only this writer's unfinished work when it exits. The folder
    takes the permissions of any new folder, which a move into place keeps.
    """
    path.parent.mkdir(exist_ok=True, parents=True)

    with TemporaryDirectory(dir=path.parent, prefix=f"{path.name}.part-") as private:
        folder = Path(private) / path.name
        folder.mkdir()
        yield folder


def replaced(chunks: Iterable[bytes], path: Path) -> Path:
    """
    Writes a complete file before the atomic rename, keeping the permissions
    of an existing file, including an executable task script.
    """
    with staged(path) as folder:
        part = folder / path.name
        with part.open("wb") as handle:
            handle.writelines(chunks)

        if path.is_file():
            part.chmod(path.stat().st_mode)

        return part.replace(path)


@contextmanager
def recovered(path: Path) -> Iterator[Path]:
    """
    Restores a generation stranded between renames before any reader opens
    its files or a writer reuses its backup name.
    """
    earlier = path.with_name(f"{path.name}.old")

    with locked(path.parent):
        if not path.exists() and earlier.exists():
            earlier.replace(path)

        yield earlier


def swapped(folder: Path, path: Path) -> Path:
    """
    Promotes the complete index and its manifest together. If promotion
    fails, puts the earlier generation back. A second interruption leaves
    the backup for the next reader or writer to recover.
    """
    with recovered(path) as earlier:
        if path.exists():
            if earlier.exists():
                rmtree(earlier)
            path.replace(earlier)

        try:
            folder.replace(path)
        except BaseException:
            if not path.exists() and earlier.exists():
                earlier.replace(path)
            raise

        rmtree(earlier, ignore_errors=True)

    return path
