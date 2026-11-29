"""
Holds `games`, the `scotch index games` command, which builds the index
of stored games from the files `scotch fetch games` downloaded, run by the
`data:index` task. `index_group` registers it as the group the app imports
by its path.
"""

from concurrent.futures import ProcessPoolExecutor
from cyclopts           import App
from functools          import partial
from hashlib            import sha256
from pathlib            import Path
from shutil             import rmtree

from scotch.cli.settings    import Settings, root
from scotch.index.tables    import Batch, PositionIndex
from scotch.sources.schemas import Manifest, Sources
from scotch.sources.writers import swapped


def code() -> str:
    """
    Digests the code that reads a game, every file of the `scotch.games`
    and `scotch.index` packages and of the crate under the project's `rust`
    folder, so a batch kept under one digest is never read as another's.
    """
    digest = sha256()

    for base in (
        Path(__file__).parents[1] / "games",
        Path(__file__).parents[1] / "index",
        root() / "rust"
    ):
        for path in sorted(base.rglob("*")):
            if path.is_file() and not {"__pycache__", "target"} & set(path.parts):
                digest.update(
                    (
                        path.relative_to(base)
                            .as_posix()
                            .encode()
                    )
                )
                digest.update(path.read_bytes())

    return digest.hexdigest()


def games():
    """
    Reads the games of every file `scotch fetch games` downloaded into the
    `downloads` folder of the data directory, handing the files one at a
    time to a pool of processes, and writes the index of them to its `index`
    folder beside a copy of the manifest the files were read under, writing
    them beside that folder first and replacing it only once every file is
    written, so a build cut off partway leaves the earlier index readable.
    Each file's games are kept under the `batches` folder of the data
    directory, in a folder named for the code that reads them, so a file
    whose bytes and floor are unchanged is read back from there rather than
    parsed again, and a batch no file reads is removed. Files are read in
    the order `sources.toml` declares them, a game several files repeat is
    indexed under the first, and a game rated below the floor `sources.toml`
    sets for its file's section, a game the reader records an error for,
    or one whose `Variant` tag names a variant other than standard chess is
    left out.

    Prints the count of games read from each file beside the count left
    below its floor where its section sets one, one line for each problem
    of a game left out naming its file, its place there, and its players,
    and the count of games indexed. Exits nonzero where no file has been
    fetched, or naming each fetched file whose copy on disk no longer holds
    the bytes the manifest records.
    """
    settings = Settings()
    manifest = Manifest.read(settings.downloads)
    declared = Sources.read()
    sources  = [
        source
        for source in declared.sources
        if source.address in manifest.downloads
    ]

    if not sources:
        raise SystemExit(f"No file has been fetched under {settings.downloads}")

    if stale := manifest.stale(settings.downloads, sources):
        raise SystemExit(
            "\n".join(
                (
                    "These files changed on disk since their fetch, which"
                    " `scotch fetch games` downloads again:",
                    *map(str, stale)
                )
            )
        )

    folder = settings.batches / code()
    floors = list(map(declared.floor, sources))

    with ProcessPoolExecutor() as pool:
        batches = list(
            pool.map(
                partial(Batch.cached, settings.downloads, folder),
                sources,
                (manifest.downloads[source.address].sha256 for source in sources),
                floors
            )
        )

    kept = {
        Batch.kept(folder, manifest.downloads[source.address].sha256, floor)
        for source, floor in zip(sources, floors)
    }

    for path in (*settings.batches.glob("*"), *folder.glob("*")):
        if path not in kept and path != folder:
            rmtree(path)

    for batch in batches:
        print(batch.summary)

    index = PositionIndex.merge(batches)
    part  = settings.index.with_name(f"{settings.index.name}.part")
    rmtree(part, ignore_errors=True)
    index.write(part)
    manifest.write(part)
    print(index.written(swapped(part, settings.index)))


index_group = App(name="index")
index_group.command(games)
