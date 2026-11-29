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
from scotch.sources.schemas import Manifest, Source, Sources
from scotch.sources.writers import swapped


def batches(shard: int, shards: int):
    """
    Keeps the batch of each file in the `shard`th of `shards` shards of the
    files `scotch fetch games` downloaded, the files `sources.toml` declares
    at each `shards`th place from the `shard`th, reading each file whose
    batch is not kept already, as `scotch index games` does, and writes no
    index. A file stays in its shard while `sources.toml` and `shards` are
    unchanged, so one runner's batches are those another run of the shard
    keeps.

    Prints the count of games read from each file read and exits as `scotch
    index games` does.

    Parameters
    ----------
    shard
        The shard to keep the batches of, counted from zero.
    shards
        The count of shards the files are dealt into.
    """
    declared, manifest, settings, sources = fetched()

    for source, path in zip(
        sources[shard::shards],
        kept(
            declared = declared,
            manifest = manifest,
            settings = settings,
            sources  = sources[shard::shards]
        )
    ):
        print(Batch.scan(declared.floor(source), path, source).summary)


def code() -> str:
    """
    Digests the code a batch runs under, the crate's manifest, lockfile,
    and sources apart from `wasm.rs`, the modules of `scotch.games` and
    `scotch.index`, `scotch.sources.schemas`, and `uv.lock`, each read from
    the project's root, so a batch kept under one digest is never read as
    another's and a built extension, which two builds of one source do not
    share bytes in, never enters it.
    """
    base   = root()
    digest = sha256()
    paths  = {
        path
        for pattern in (
            "rust/Cargo.lock", "rust/Cargo.toml", "rust/src/*.rs",
            "src/scotch/games/*.py", "src/scotch/index/*.py",
            "src/scotch/sources/schemas.py", "uv.lock"
        )
        for path in base.glob(pattern)
    } - {base / "rust" / "src" / "wasm.rs"}

    for path in sorted(paths):
        digest.update(
            (
                path.relative_to(base)
                    .as_posix()
                    .encode()
            )
        )
        digest.update(path.read_bytes())

    return digest.hexdigest()


def fetched() -> tuple[Sources, Manifest, Settings, list[Source]]:
    """
    Reads the sources `sources.toml` declares and the manifest of the files
    fetched under the `downloads` folder of the data directory, naming the
    declared sources the manifest records, and exits where it records none.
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

    return declared, manifest, settings, sources


def games():
    """
    Reads the games of every file `scotch fetch games` downloaded into the
    `downloads` folder of the data directory, handing the files to a pool
    of processes, and writes the index of them to its `index` folder beside
    a copy of the manifest the files were read under, writing them beside
    that folder first and replacing it only once every file is written, so
    a build cut off partway leaves the earlier index readable. Each file's
    games are kept under the `batches` folder of the data directory, in a
    folder named for the code that reads them, so a file whose bytes and
    floor are unchanged is read back from there rather than parsed again,
    and a batch no file reads is removed. Files are parsed largest first
    and merged in the order `sources.toml` declares them, so a game several
    files repeat is indexed under the first, and a game rated below the
    floor `sources.toml` sets for its file's section, a game the reader
    records an error for, or one whose `Variant` tag names a variant other
    than standard chess is left out.

    Prints the count of games read from each file beside the count left
    below its floor where its section sets one, one line for each problem
    of a game left out naming its file, its place there, and its players,
    and the count of games indexed. Exits nonzero where no file has been
    fetched, or naming each file to parse whose copy on disk no longer holds
    the bytes the manifest records.
    """
    declared, manifest, settings, sources = fetched()
    batches = [
        Batch.scan(declared.floor(source), path, source)
        for source, path in zip(
            sources,
            kept(
                declared = declared,
                manifest = manifest,
                settings = settings,
                sources  = sources
            )
        )
    ]

    for batch in batches:
        print(batch.summary)

    index = PositionIndex.merge(batches)
    part  = settings.index.with_name(f"{settings.index.name}.part")
    rmtree(part, ignore_errors=True)
    index.write(part)
    manifest.write(part)
    print(index.written(swapped(part, settings.index)))


def kept(
    declared : Sources,
    manifest : Manifest,
    settings : Settings,
    sources  : list[Source]
) -> list[Path]:
    """
    Names the folder keeping the batch of each of `sources`, handing the
    files with none kept, largest first, to a pool of processes that read
    each and keep its batch, and removing every batch under the `batches`
    folder of the data directory that none of `sources` reads. Exits naming
    each such file whose copy on disk no longer holds the bytes the manifest
    records.
    """
    folder = settings.batches / code()
    rows   = [
        (manifest.downloads[source.address].sha256, declared.floor(source), source)
        for source in sources
    ]
    paths = [Batch.kept(
        digest,
        floor,
        folder,
        source
    ) for digest, floor, source in rows]
    absent = [at for at, path in enumerate(paths) if not path.is_dir()]

    if stale := manifest.stale(settings.downloads, (sources[at] for at in absent)):
        raise SystemExit(
            "\n".join(
                (
                    "These files changed on disk since their fetch, which"
                    " `scotch fetch games` downloads again:",
                    *map(str, stale)
                )
            )
        )

    absent.sort(
        key     = lambda at: sources[at].path(settings.downloads).stat().st_size,
        reverse = True
    )

    with ProcessPoolExecutor() as pool:
        for at, path in zip(
            absent,
            pool.map(
                partial(Batch.cached, directory=settings.downloads, folder=folder),
                *zip(*(rows[at] for at in absent))
            )
        ):
            paths[at] = path

    for path in (*settings.batches.glob("*"), *folder.glob("*")):
        if path not in {*paths} and path != folder:
            rmtree(path) if path.is_dir() else path.unlink()

    return paths


index_group = App(name="index")
index_group.command(batches)
index_group.command(games)
