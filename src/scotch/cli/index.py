"""
Holds `games`, the `scotch index games` command, which builds the index
of stored games from the files `scotch fetch games` downloaded, run by the
`data:index` task. `index_group` registers it as the group the app imports
by its path.
"""

from concurrent.futures import ProcessPoolExecutor
from cyclopts           import App, Parameter
from cyclopts.types     import NonNegativeInt, PositiveInt
from functools          import partial
from hashlib            import sha256
from shutil             import rmtree
from typing             import Annotated

from scotch.cli.settings    import Settings, root
from scotch.index.tables    import Batch, PositionIndex
from scotch.sources.schemas import Manifest, Source, Sources
from scotch.sources.writers import swapped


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


def games(
    *,
    shard  : Annotated[
        NonNegativeInt | None,
        Parameter(
            help = (
                "The shard to keep the batches of, counting from 0, or none to build "
                "the index."
            )
        )
    ] = None,
    shards : Annotated[
        PositiveInt, Parameter(help="The count of shards the files are dealt into.")
    ] = 1
):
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

    Where `--shard` is given, deals the files the manifest records, in the
    order `sources.toml` declares them, into the count of shards `--shards`
    sets, the first to shard 0, the second to shard 1, and so on, keeps
    only the batches of the files dealt to that shard, and writes no index,
    so a file stays in its shard while `sources.toml` and `--shards` are
    unchanged, and the batches of every shard, put under one folder, let a
    run without `--shard` merge them with no file to parse. Exits nonzero
    where `--shard` is not below `--shards`.
    """
    if shard is not None and shard >= shards:
        raise SystemExit(f"Shard {shard} is not below the {shards} shards")

    declared, manifest, settings, sources = fetched()
    batches = opened(
        declared = declared,
        manifest = manifest,
        settings = settings,
        sources  = sources if shard is None else sources[shard::shards]
    )

    for batch in batches:
        print(batch.summary)

    if shard is not None:
        return

    index = PositionIndex.merge(batches)
    part  = settings.index.with_name(f"{settings.index.name}.part")
    rmtree(part, ignore_errors=True)
    index.write(part)
    manifest.write(part)
    print(index.written(swapped(part, settings.index)))


def opened(
    declared : Sources,
    manifest : Manifest,
    settings : Settings,
    sources  : list[Source]
) -> list[Batch]:
    """
    Opens the batch of each of `sources`, handing the files with none
    kept, largest first, to a pool of processes that read each and return
    the folder they keep its batch in, and removes every batch under the
    `batches` folder of the data directory that none of `sources` reads.
    Exits naming each such file whose copy on disk no longer holds the bytes
    the manifest records.
    """
    folder = settings.batches / code()
    rows   = [
        (manifest.downloads[source.address].sha256, declared.floor(source), source)
        for source in sources
    ]
    paths = [
        Batch.kept(digest, floor, folder, source) for digest, floor, source in rows
    ]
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

    wanted = {*paths}

    for path in (*settings.batches.glob("*"), *folder.glob("*")):
        if path not in wanted and path != folder:
            rmtree(path) if path.is_dir() else path.unlink()

    return [
        Batch.scan(floor, path, source)
        for path, (_, floor, source) in zip(paths, rows)
    ]


index_group = App(name="index")
index_group.command(games)
