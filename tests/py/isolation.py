"""
Pins the isolation the suite keeps from the machine running it, covering
the shell variables each test starts without, the terminal's type and width
it starts with, the home directory and the system mise configuration it
reads, the block that stops a test without the `network` mark from opening a
connection, and the mark that lets a `network` test open one.
"""

from collections.abc  import Iterator
from common.isolation import CLEARED, PINNED, pytest_collection_modifyitems
from os               import environ
from pathlib          import Path
from pytest           import FixtureRequest, MonkeyPatch, fixture, mark, raises, warns
from pytest_socket    import SocketBlockedError
from socket           import create_connection

from scotch.cli.settings import Settings


def test_a_network_test_gets_the_mark_that_opens_the_socket(request: FixtureRequest):
    """
    Asserts that the collection hook in `common.isolation` gives a test
    carrying the `network` mark pytest-socket's `enable_socket` mark.
    """
    request.node.add_marker(mark.network)
    pytest_collection_modifyitems([request.node])

    assert request.node.get_closest_marker("enable_socket")


def test_a_socket_stays_closed_outside_the_network_mark():
    """
    Asserts that a test without the `network` mark cannot open a connection,
    pytest-socket issuing a warning and then raising `SocketBlockedError`
    from the `getaddrinfo` it replaces on the socket module, which
    `create_connection` looks up on each call.
    """
    with warns(UserWarning), raises(SocketBlockedError):
        create_connection(("blocked.invalid", 80))


@fixture(params=PINNED, scope="module")
def pinned(request: FixtureRequest) -> Iterator[str]:
    """
    Sets the variable `request.param` names to a value other than its pin
    and yields that name, at module scope so the variable differs from
    its pin on every machine, one already at the pin included, before the
    function-scoped `environment` fixture sets it.
    """
    with MonkeyPatch.context() as patch:
        patch.setenv(request.param, "unpinned")
        yield request.param


def test_home_is_an_empty_directory():
    """
    Asserts that `~` resolves to an empty directory, so no test reads a
    dotfile from the developer's home.
    """
    assert list(Path.home().iterdir()) == []


def test_mise_reads_no_system_config():
    """
    Asserts that `MISE_SYSTEM_CONFIG_DIR` names an empty directory, so a
    `mise run` a test starts neither installs nor locks a tool the machine's
    own mise configuration pins.
    """
    assert list(Path(environ["MISE_SYSTEM_CONFIG_DIR"]).iterdir()) == []


def test_the_shell_carries_no_variable_that_changes_a_result(name: str):
    """
    Asserts that no variable `CLEARED` names, and no variable `Settings`
    reads in either case, reaches a test.
    """
    assert name not in environ


@fixture(
    params = (
        *CLEARED,
        *(
            casing(f"{Settings.model_config['env_prefix']}{field}")
            for field in Settings.model_fields
            for casing in (str.upper, str.lower)
        )
    ),
    scope = "module"
)
def name(request: FixtureRequest) -> Iterator[str]:
    """
    Sets the variable `request.param` names and yields that name, at module
    scope so the variable is set on every machine, a CI runner that never
    sets it included, before the function-scoped `environment` fixture
    clears it.
    """
    with MonkeyPatch.context() as patch:
        patch.setenv(request.param, "1")
        yield request.param


def test_the_terminal_type_and_width_are_pinned(pinned: str):
    """
    Asserts that the variable `pinned` names reaches every test set to the
    value `PINNED` gives it, so output a terminal's type or width shapes
    compares byte for byte on any machine.
    """
    assert environ[pinned] == PINNED[pinned]
