"""
Pins where `Settings` reads each setting from, meaning a keyword argument,
then a `SCOTCH_` environment variable, then the `[tool.scotch]` table of the
`pyproject.toml` at the project's root, how it finds that root, what reading
an index of another layout under the data directory exits on, and that no
swap renames the index while its manifest is read.
"""

from collections.abc import Callable
from fcntl           import LOCK_EX, LOCK_NB, flock
from io              import StringIO
from os              import O_RDONLY, close, open as descriptor
from pathlib         import Path
from pydantic        import ValidationError
from pytest          import Config, MonkeyPatch, mark, param, raises
from types           import SimpleNamespace

from scotch.cli.settings    import Settings, root
from scotch.sources.schemas import Manifest, Source


@mark.parametrize(
    ("variables", "keywords", "data"),
    [
        param({}, {}, "table", id="table"),
        param(
            {"SCOTCH_DATA": "variable"},
            {},
            "variable",
            id = "variable-outranks-table"
        ),
        param(
            {"SCOTCH_DATA": "variable"},
            {"data": "keyword"},
            "keyword",
            id = "keyword-outranks-variable"
        ),
        param(
            {"DATA": "bare", "SCOTCH_DATA": "variable"},
            {},
            "variable",
            id = "bare-variable-unread"
        )
    ]
)
def test_each_source_outranks_the_ones_after_it(
    data        : str,
    keywords    : dict[str, str],
    monkeypatch : MonkeyPatch,
    project     : Path,
    variables   : dict[str, str]
):
    """
    Asserts that a keyword argument outranks a `SCOTCH_` variable, which
    outranks the `[tool.scotch]` table, and that a variable named without
    the prefix is never read, each value read against the project's root.
    """
    for name, value in variables.items():
        monkeypatch.setenv(name, value)

    assert Settings(**keywords).data == project / data


def test_a_misspelled_key_in_the_table_raises(project: Path):
    """
    Asserts that a `[tool.scotch]` key no setting declares raises
    `ValidationError`, so a misspelled key never reads as unset.
    """
    (project / "pyproject.toml").write_text('[tool.scotch]\ndatum = "table"\n')

    with raises(ValidationError):
        Settings()


def test_a_run_from_a_subfolder_reads_the_projects_settings(
    monkeypatch  : MonkeyPatch,
    pytestconfig : Config
):
    """
    Asserts that a run from a folder inside the project reads the same
    data directory a run from its root reads, rather than one under the
    subfolder.
    """
    monkeypatch.chdir(pytestconfig.rootpath / "tests")

    assert Settings().data == (
        pytestconfig.rootpath / Settings.model_fields["data"].default
    )


def test_an_absolute_data_directory_stands_as_given(project: Path, tmp_path: Path):
    """
    Asserts that an absolute data directory is read as it stands rather than
    against the project's root.
    """
    assert Settings(data=tmp_path / "absolute").data == tmp_path / "absolute"


def test_an_index_holding_another_layout_exits_in_one_form(relaid: Path):
    """
    Asserts that `built` exits nonzero naming the folder where the index
    built there holds another layout, the form `scotch render docs` and
    every command calling `opened` exit with.
    """
    with raises(SystemExit) as exited:
        Settings().built()

    assert exited.value.code == f"The index under {relaid} holds another layout"


@mark.parametrize(
    "step",
    [param("is_file", id="empty-read"), param("read_bytes", id="missing-file")]
)
@mark.usefixtures("indexed")
def test_a_swap_never_renames_the_index_while_its_manifest_is_read(
    data        : Path,
    fetched     : Callable[..., tuple[Source, ...]],
    monkeypatch : MonkeyPatch,
    step        : str
):
    """
    Asserts that a swap starting as `opened` reaches either step of reading
    the index's manifest is turned away by the lock, so the command writes
    no warning for files that match and raises nothing.
    """
    fetched(("players/Adams.zip", b"games"))
    Manifest.read(data / "downloads").write(data / "index")
    manifest = data / "index" / "manifest.json"
    original = getattr(Path, step)
    refused  = []

    def racing(path: Path) -> bool | bytes:
        """
        Makes a swap's first rename just before `step` reaches the index's
        manifest, unless the swap's lock is already held.
        """
        if path == manifest:
            handle = descriptor(data, O_RDONLY)
            try:
                flock(handle, LOCK_EX | LOCK_NB)
                manifest.parent.rename(data / "index.old")
            except BlockingIOError:
                refused.append(path)
            finally:
                close(handle)

        return original(path)

    monkeypatch.setattr("scotch.cli.settings.stderr", stderr := StringIO())
    monkeypatch.setattr(Path, step, racing)
    Settings().opened()

    assert stderr.getvalue() == ""
    assert refused == [manifest]


@mark.usefixtures("data")
def test_a_folder_holding_no_index_reads_as_none_built():
    """
    Asserts that `built` returns `None` where no index has been built.
    """
    assert Settings().built() is None


def test_the_fetched_files_sit_beside_the_index(project: Path):
    """
    Asserts that the fetched files and the index sit in the `downloads` and
    `index` folders of one data directory.
    """
    settings = Settings()

    assert (settings.downloads, settings.index) == (
        project / "table" / "downloads",
        project / "table" / "index"
    )


def test_the_root_falls_back_to_the_working_directory(
    monkeypatch : MonkeyPatch,
    tmp_path    : Path
):
    """
    Asserts that an install recording no directory it was installed from,
    such as one from a wheel, leaves the working directory as the root.
    """
    monkeypatch.setattr(
        "scotch.cli.settings.distributions",
        lambda name: iter([SimpleNamespace(origin=None)])
    )
    monkeypatch.chdir(tmp_path)

    assert root() == tmp_path


def test_the_root_is_the_directory_the_package_was_installed_from(pytestconfig: Config):
    """
    Asserts that the root is the clone the editable install records in its
    `direct_url.json`, which holds the `pyproject.toml` the settings read.
    """
    assert root() == pytestconfig.rootpath


def test_the_root_reads_a_clone_whose_path_holds_a_space(
    monkeypatch : MonkeyPatch,
    tmp_path    : Path
):
    """
    Asserts that the root decodes the percent-encoded `file:` address an
    installer writes for a clone whose path holds a space.
    """
    clone = tmp_path / "a clone"
    monkeypatch.setattr(
        "scotch.cli.settings.distributions",
        lambda name: iter(
            [SimpleNamespace(origin=SimpleNamespace(dir_info=None, url=clone.as_uri()))]
        )
    )

    assert root() == clone
