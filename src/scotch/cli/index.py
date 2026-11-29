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
from shutil             import rmtree

from scotch.cli.settings    import Settings, root
from scotch.index.tables    import Batch, PositionIndex
from scotch.sources.schemas import Manifest, Sources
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


def games():
    """
    Reads the games of every file `scotch fetch games` downloaded into
    the `downloads` folder of the data directory, handing the files with
    no batch kept to a pool of processes that read each and return the
    folder they keep its batch in, and writes the index of them to its
    `index` folder beside a copy of the manifest the files were read under,
    writing them beside that folder first and replacing it only once every
    file is written, so a build cut off partway leaves the earlier index
    readable. Each file's games are kept under the `batches` folder of the
    data directory, in a folder named for the code that reads them, so a
    file whose bytes and floor are unchanged is read from there rather than
    parsed again, and a batch no file reads is removed. Files are parsed
    largest first and merged in the order `sources.toml` declares them, so
    a game several files repeat is indexed under the first, and a game rated
    below the floor `sources.toml` sets for its file's section, a game the
    reader records an error for, or one whose `Variant` tag names a variant
    other than standard chess is left out.

    Prints the count of games read from each file beside the count left
    below its floor where its section sets one, one line for each problem
    of a game left out naming its file, its place there, and its players,
    and the count of games indexed. Exits nonzero where no file has been
    fetched, or naming each file to parse whose copy on disk no longer holds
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
        kept = pool.map(
            partial(Batch.cached, directory=settings.downloads, folder=folder),
            *zip(*(rows[at] for at in absent))
        )

        for at, path in zip(absent, kept):
            paths[at] = path

    wanted = {*paths}

    for path in (*settings.batches.glob("*"), *folder.glob("*")):
        if path not in wanted and path != folder:
            rmtree(path) if path.is_dir() else path.unlink()

    batches = [
        Batch.scan(floor, path, source)
        for path, (_, floor, source) in zip(paths, rows)
    ]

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
