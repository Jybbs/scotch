"""
Pins which Actions cache entries `gha:prune` deletes, keeping the newest
entry of each ref and tool subset and of each ref and Cargo cache, and the
commands it sends GitHub.

Each case loads the script in the test process and answers each command it
runs through pytest-subprocess, so no case reaches GitHub.
"""

from collections.abc import Callable
from pytest          import Config
from pytest_subprocess.fake_process import FakeProcess
from types import ModuleType
from yaml  import safe_load


def test_each_entry_a_newer_one_replaced_is_deleted(
    fp      : FakeProcess,
    listing : Callable[..., None],
    task    : ModuleType
):
    """
    Asserts that every entry but the newest of its ref and tool subset, or
    of its ref and Cargo cache, or of its ref and runner platform for an
    `mbx` cache, or of its ref and deploy, download, batch, site, store,
    or total cache, is deleted, in the order the listing gives them, an
    older entry naming another mise version, runner image, toolchain, crate
    lockfile, commit, or dispatch run included, while a tool subset, a Cargo
    cache, or a ref of its own keeps its one entry, and an entry another
    action saved stays. Bun, Chrome, and uv keep one per platform.
    """
    listing(
        (
            3, "mise-v1-linux-x64-ubuntu26-2026.9.18-aaa-new",
            "refs/heads/main", "2026-10-02T12:00:00Z"
        ),
        (
            2, "mise-v1-linux-x64-ubuntu26-2026.9.18-aaa-mid",
            "refs/heads/main", "2026-10-01T12:00:00Z"
        ),
        (
            1, "mise-v1-linux-x64-ubuntu26-2026.9.18-aaa-old",
            "refs/heads/main", "2026-09-30T12:00:00Z"
        ),
        (
            4, "mise-v1-linux-x64-ubuntu26-2026.9.18-bbb-old",
            "refs/heads/main", "2026-09-30T12:00:00Z"
        ),
        (
            5, "mise-v1-linux-x64-ubuntu26-2026.9.18-aaa-old",
            "refs/heads/4/ci-gate", "2026-09-29T12:00:00Z"
        ),
        (
            6, "mise-v1-linux-x64-ubuntu24-2026.9.10-aaa-old",
            "refs/heads/main", "2026-09-20T12:00:00Z"
        ),
        (
            7, "v0-rust-scotch-python-Linux-x64-1234abcd-00000002",
            "refs/heads/main", "2026-10-02T12:00:00Z"
        ),
        (
            8, "v0-rust-scotch-python-Linux-x64-5678ef90-00000001",
            "refs/heads/main", "2026-10-01T12:00:00Z"
        ),
        (
            9, "v0-rust-scotch-wasm-Linux-x64-1234abcd-00000001",
            "refs/heads/main", "2026-09-30T12:00:00Z"
        ),
        (
            10, "node-cache-Linux-x64-npm-aaa",
            "refs/heads/main", "2026-09-30T12:00:00Z"
        ),
        (
            11, "node-cache-Linux-x64-npm-bbb",
            "refs/heads/main", "2026-10-01T12:00:00Z"
        ),
        (
            12, "batches-cccc-dddd", "refs/heads/main", "2026-09-30T12:00:00Z"
        ),
        (
            13, "batches-eeee-ffff", "refs/heads/main", "2026-10-02T12:00:00Z"
        ),
        (
            14, "downloads-gggg", "refs/heads/main", "2026-09-30T12:00:00Z"
        ),
        (
            15, "downloads-hhhh", "refs/heads/main", "2026-10-02T12:00:00Z"
        ),
        (
            16, "deployed-1-1", "refs/heads/main", "2026-09-30T12:00:00Z"
        ),
        (
            17, "deployed-2-1", "refs/heads/main", "2026-10-02T12:00:00Z"
        ),
        (
            18, "site-aaaa", "refs/heads/main", "2026-09-30T12:00:00Z"
        ),
        (
            19, "site-bbbb", "refs/heads/main", "2026-10-02T12:00:00Z"
        ),
        (
            20, "total-cccc", "refs/heads/main", "2026-09-30T12:00:00Z"
        ),
        (
            21, "total-dddd", "refs/heads/main", "2026-10-02T12:00:00Z"
        ),
        (
            22, "linux-x64-mbx-v1-dir-rust-0123456789ab-aaaa",
            "refs/heads/main", "2026-09-30T12:00:00Z"
        ),
        (
            23, "linux-x64-mbx-v1-dir-rust-0123456789ab-bbbb-run-77-1",
            "refs/heads/main", "2026-10-02T12:00:00Z"
        ),
        (
            24, "linux-x64-mbx-v1-dir-rust-ba9876543210-aaaa",
            "refs/heads/main", "2026-10-01T12:00:00Z"
        ),
        (
            25, "linux-x64-mbx-v1-dir-rust-0123456789ab-cccc-run-78-1",
            "refs/heads/175/mbx-rust-build", "2026-10-03T12:00:00Z"
        ),
        (
            26,
            "bun-Linux-X64-" + "a" * 64,
            "refs/heads/main", "2026-09-30T12:00:00Z"
        ),
        (
            27,
            "bun-Linux-X64-" + "b" * 64,
            "refs/heads/main", "2026-10-02T12:00:00Z"
        ),
        (28, "bun-Linux-ARM64-" + "a" * 64, "refs/heads/main", "2026-09-30T12:00:00Z"),
        (29, "uv-Linux-X64-" + "a" * 64, "refs/heads/main", "2026-09-30T12:00:00Z"),
        (30, "uv-Linux-X64-" + "b" * 64, "refs/heads/main", "2026-10-02T12:00:00Z"),
        (31, "chrome-Linux-X64-1.0.0.1", "refs/heads/main", "2026-09-30T12:00:00Z"),
        (32, "chrome-Linux-X64-1.0.0.2", "refs/heads/main", "2026-10-02T12:00:00Z"),
        (33, "bun-aaaa", "refs/heads/main", "2026-09-30T12:00:00Z"),
        (34, "bun-bbbb", "refs/heads/main", "2026-10-02T12:00:00Z"),
        (35, "chrome-Linux-X64-1", "refs/heads/main", "2026-09-30T12:00:00Z"),
        (36, "uv-Linux-X64-aaaa", "refs/heads/main", "2026-09-30T12:00:00Z")
    )
    fp.register(["gh", "cache", "delete", fp.any()], occurrences=14)

    task.Store.from_gh().prune()

    assert list(fp.calls) == [
        [
            "gh", "cache", "list", "--jq", "map({created: .createdAt, id, key, ref})",
            "--json", "createdAt,id,key,ref", "--limit", "1000"
        ],
        ["gh", "cache", "delete", "2"],
        ["gh", "cache", "delete", "1"],
        ["gh", "cache", "delete", "6"],
        ["gh", "cache", "delete", "8"],
        ["gh", "cache", "delete", "12"],
        ["gh", "cache", "delete", "14"],
        ["gh", "cache", "delete", "16"],
        ["gh", "cache", "delete", "18"],
        ["gh", "cache", "delete", "20"],
        ["gh", "cache", "delete", "22"],
        ["gh", "cache", "delete", "24"],
        ["gh", "cache", "delete", "26"],
        ["gh", "cache", "delete", "29"],
        ["gh", "cache", "delete", "31"]
    ]


def test_the_tool_cache_key_ends_on_the_two_hashes_the_lineage_reads(
    pytestconfig: Config
):
    """
    Asserts that the composite passes `jdx/mise-action` a
    `cache_max_age_days` of `0`, which leaves the period field out of the
    key it writes, so the key ends on the hash of the tool subset and then
    the hash of the mise config and lockfile that `Entry.lineage` reads.
    """
    path = pytestconfig.rootpath / ".github" / "actions" / "provision" / "action.yml"

    (step,) = (
        step
        for step in safe_load(path.read_text())["runs"]["steps"]
        if step.get("uses", "").startswith("jdx/mise-action@")
    )

    assert step["with"]["cache_max_age_days"] == "0"
