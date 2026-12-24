"""
Holds `Pins` and its kinds, through which `scotch lift pins` lists every
pin lagging its newest release, each kind reading its pins out of a tree,
querying the tool that manages them for the newest release of each, and
yielding a `Lift` for each pin that lags it.
"""

from abc             import ABC, abstractmethod
from collections.abc import Collection, Iterable, Iterator
from datetime        import UTC, datetime, timedelta
from hashlib         import file_digest
from json            import dumps, loads
from pathlib         import Path
from pydantic        import AwareDatetime, BaseModel, ConfigDict, Field, JsonValue, TypeAdapter
from re              import findall, finditer, fullmatch
from shutil          import copy2, copytree
from tempfile        import TemporaryDirectory
from typing          import Any

from scotch.pins.schemas import (
    ALLOW_YOUNG,
    Advisory,
    Bulletin,
    CargoAdvisory,
    Edit,
    Exact,
    Exemption,
    Lift,
    Listing,
    Outdated,
    Pardon,
    Published,
    Spelling,
    UvAudit,
    numbers,
    release
)
from scotch.pins.trees   import Tree
from scotch.repo.schemas import Lock, Package, minor, normalized, pinned


class Pins(BaseModel, ABC, extra="forbid", frozen=True, use_attribute_docstrings=True):
    """
    The pins of one kind, read out of one tree through the tool that manages
    them.
    """

    tree: Tree
    """
    The tree declaring the pins.
    """

    now: AwareDatetime = Field(default_factory=lambda: datetime.now(UTC))
    """
    The instant a release's age is counted up to, against the window the
    resolvers hold a new release for.
    """

    @property
    def window(self) -> timedelta:
        """
        Reads the window `[tool.uv].exclude-newer` records.
        """
        return self.tree.checkout.pyproject.hold

    @abstractmethod
    def lifts(self) -> Iterator[Lift]:
        """
        Yields one lift for each pin of the kind lagging its newest release.
        """


class ActionPins(Pins):
    """
    The commit each workflow and each composite action pins an action
    to, lifted to the commit the tag of the latest release GitHub's REST
    endpoint reports for the action's repository names, read through `git
    ls-remote`.
    """

    def lifts(self) -> Iterator[Lift]:
        """
        Yields a lift for each file pinning an action to a commit other than
        the one its latest release's tag names, named for the tag naming the
        pinned commit where one does, and for the commit otherwise.
        """
        steps = [(path, step) for path, step in self.tree.checkout.steps if step.pin]

        releases: dict[str, tuple[dict[str, str], str]] = {}

        for action in sorted({step.action for _, step in steps}):
            repository = "/".join(action.split("/")[:2])

            if repository not in releases:
                latest = Published.model_validate_json(
                    self.tree.read(
                        "gh",
                        "api",
                        f"repos/{repository}/releases/latest"
                    ).stdout
                )
                tags                 = self.tags(repository)
                releases[repository] = (tags, tags[latest.tag])

            tags, newest = releases[repository]

            for path, pin in sorted(
                {(path, step.pin) for path, step in steps if step.action == action}
            ):
                if pin != newest:
                    yield Lift(
                        current = max(
                            (tag for tag, commit in tags.items() if commit == pin),
                            default = pin,
                            key     = lambda tag: (len(numbers(tag)), tag)
                        ),
                        edits = (
                            Edit(
                                name     = action,
                                path     = self.tree.relative(path),
                                spelling = Spelling.REF,
                                version  = newest
                            ),
                        ),
                        name     = action,
                        newest   = latest.tag,
                        path     = self.tree.relative(path),
                        released = latest.published
                    )

    def tags(self, repository: str) -> dict[str, str]:
        """
        Maps each tag of the GitHub repository `repository` names to the
        commit it names, read through `git ls-remote`, which prints an
        annotated tag twice, once naming the tag object and once, behind
        `^{}`, naming the commit the tag object points at.
        """
        refs = dict(
            reversed(line.split("\t"))
            for line in self.tree.read(
                "git",
                "ls-remote",
                "--tags",
                f"https://github.com/{repository}"
            ).stdout.splitlines()
        )
        return {
            ref.removeprefix("refs/tags/"): refs.get(f"{ref}^{{}}", commit)
            for ref, commit in refs.items()
            if not ref.endswith("^{}")
        }


class BunPins(Pins):
    """
    Every npm package the repository pins, meaning each package and override
    of the site's `docs/package.json` and the Wrangler version a workflow
    passes its action, whose newest releases `bun outdated` and `bun info`
    report, the `*` it marks beside a latest release the window holds back
    sending the lift to `bun info` for the true latest, and whose cleared
    advisories `bun audit` reports.
    """

    @property
    def folder(self) -> Path:
        """
        Locates the site's folder, the one holding the manifest.
        """
        return self.tree.checkout.site.path.parent

    def audit(self, folder: Path) -> frozenset[Advisory]:
        """
        Runs `bun audit` over the site's lockfile in `folder`, which exits 1
        where it reports any advisory.

        Raises:
            subprocess.CalledProcessError: Where the audit exits with any
                                           other nonzero status.
        """
        return frozenset(
            bulletin.advisory(package)
            for package, bulletins in TypeAdapter(
                dict[str, tuple[Bulletin, ...]]
            ).validate_json(
                self.tree.audit("bun", "audit", f"--cwd={folder}", "--json")
            ).items()
            for bulletin in bulletins
        )

    def cleared(self, lifts: Collection[Lift]) -> frozenset[Advisory]:
        """
        Collects the advisories `bun audit` reports against the site's
        lockfile that it no longer reports once `lifts` are written into
        a copy of the site's manifest and that copy is relocked without
        installing.
        """
        if not lifts:
            return frozenset()

        with TemporaryDirectory(prefix="scotch-lift-") as scratch:
            copy = Path(scratch) / self.tree.relative(self.folder)
            copy.mkdir()

            for name in ("bun.lock", "package.json"):
                copy2(self.folder / name, copy / name)

            for lift in lifts:
                lift.write(Path(scratch))

            self.tree.tool(
                "bun",
                "install",
                f"--cwd={copy}",
                "--minimum-release-age=0",
                "--lockfile-only"
            )

            return self.audit(self.folder) - self.audit(copy)

    def info(self, field: str, name: str) -> JsonValue:
        """
        Queries `bun info` for the field `field` names of the package `name`
        names, such as the `version` its `latest` tag names or the `time`
        each of its releases was published at.

        Returns:
            The field, read out of the JSON `bun info` prints.

        Raises:
            pydantic.ValidationError: Titled `bun info`, where it prints
                                      no JSON.
        """
        return TypeAdapter(
            JsonValue,
            config = ConfigDict(title="bun info")
        ).validate_json(
            self.tree.tool("bun", "info", f"--cwd={self.folder}", name, field, "--json")
                .stdout
        )

    def lift(
        self,
        *,
        current  : str,
        key      : str,
        name     : str,
        newest   : str,
        path     : Path,
        spelling : Spelling
    ) -> Lift:
        """
        Builds the lift of the package `name` from `current` to `newest` in
        the file at `path`, dated through `bun info`, whose rewrite finds
        the version beside `key` spelled the way `spelling` names.
        """
        times = TypeAdapter(dict[str, AwareDatetime]).validate_python(
            self.info("time", name)
        )
        return Lift(
            current = current,
            edits   = (
                Edit(
                    name     = key,
                    path     = path,
                    spelling = spelling,
                    version  = newest
                ),
            ),
            name     = name,
            newest   = newest,
            path     = path,
            released = times.get(newest)
        )

    def lifts(self) -> Iterator[Lift]:
        """
        Yields a lift for each package `bun outdated` reports, for each
        override whose package has a newer release, and for each Wrangler
        version a step passes, the site's lifts carrying the advisories the
        newest releases clear.
        """
        site  = self.tree.checkout.site
        found = {
            name: self.info("version", name) if starred else latest
            for name, latest, starred in findall(
                r"(?m)^\| (\S+)(?: \(\w+\))? +\| \S+ +\| \S+ +\| (\S+)( \*)? +\|$",
                self.tree.tool(
                    "bun",
                    "outdated",
                    f"--cwd={self.folder}",
                    self.tree.age
                ).stdout
            )
        }
        path  = self.tree.relative(site.path)
        lifts = [
            self.lift(
                current  = current,
                key      = name,
                name     = name,
                newest   = newest,
                path     = path,
                spelling = Spelling.MEMBER
            )
            for name, current, newest in (
                *(
                    (name, current, found.get(name, current))
                    for name, current in {**site.dependencies, **site.packages}.items()
                ),
                *(
                    (name, current, self.info("version", name))
                    for name, current in site.overrides.items()
                )
            )
            if newest != current
        ]
        cleared = self.cleared(lifts)

        for lift in lifts:
            yield lift.clearing(cleared).holding(
                self.now,
                (
                    Pardon(
                        kind  = Exemption.BUN,
                        name  = lift.name,
                        path  = path,
                        value = lift.newest
                    ),
                ),
                self.window
            )

        for path, step in self.tree.checkout.steps:
            newest = step.wrangler and self.info("version", "wrangler")

            if newest != step.wrangler:
                yield self.lift(
                    current  = step.wrangler,
                    key      = "wranglerVersion",
                    name     = "wrangler",
                    newest   = newest,
                    path     = self.tree.relative(path),
                    spelling = Spelling.INPUT
                )


class CargoPins(Pins):
    """
    The crates the crate's `Cargo.toml` requires, whose newest releases
    `cargo update --dry-run` reports as available and whose publication the
    sparse index at `index.crates.io` dates, leaving out `wasm-bindgen`,
    which lifts with the command line `.mise/config.toml` pins, and whose
    cleared advisories `cargo-deny` reports for each release inside the
    window.
    """

    def audit(self, folder: Path) -> frozenset[Advisory]:
        """
        Runs `cargo-deny check advisories` over the crate in `folder`, which
        exits 1 where it reports any advisory and prints each diagnostic to
        its standard error as one JSON object a line.

        Raises:
            subprocess.CalledProcessError: Where the audit exits with any
                                           other nonzero status.
        """
        audit = self.tree.tool(
            "cargo-deny",
            "--manifest-path",
            folder / "Cargo.toml",
            "--format",
            "json",
            "check",
            "advisories",
            check = False
        )

        if audit.returncode not in (0, 1):
            audit.check_returncode()

        return frozenset(
            CargoAdvisory.model_validate(entry).advisory
            for line in audit.stderr.splitlines()
            if (entry := loads(line))["type"] == "diagnostic"
            and entry["fields"]["severity"]   == "error"
            and "advisory" in entry["fields"]
        )

    def cleared(self, lifts: Collection[Lift]) -> frozenset[Advisory]:
        """
        Collects the advisories `cargo-deny` reports against the crate's
        lockfile that it no longer reports once `lifts` are written into a
        copy of the crate and that copy is relocked with Cargo allowing a
        release inside the window.
        """
        if not lifts:
            return frozenset()

        crate = self.tree.checkout.crate

        with TemporaryDirectory(prefix="scotch-lift-") as scratch:
            copy = Path(scratch) / self.tree.relative(crate.path.parent)
            copytree(crate.path.parent, copy)

            for lift in lifts:
                lift.write(Path(scratch))

            self.tree.tool(
                "cargo",
                "update",
                "--manifest-path",
                copy / "Cargo.toml",
                "--workspace",
                "--config",
                ALLOW_YOUNG
            )

            return self.audit(crate.path.parent) - self.audit(copy)

    def index(self, name: str) -> tuple[dict[str, Any], ...]:
        """
        Reads the entries the sparse index holds for the crate `name`,
        each carrying a release's `vers`, whether it is `yanked`, and the
        `pubtime` Cargo holds a release to the window by.
        """
        name   = name.lower()
        folder = {1: "1", 2: "2", 3: f"3/{name[0]}"}.get(
            len(name),
            f"{name[:2]}/{name[2:4]}"
        )
        return tuple(
            map(
                loads,
                self.tree.read(
                    "curl",
                    "--fail",
                    "--silent",
                    f"https://index.crates.io/{folder}/{name}"
                ).stdout.splitlines()
            )
        )

    def lifts(self) -> Iterator[Lift]:
        """
        Yields a lift for each required crate whose newest release differs
        from the version its requirement names, each carrying the advisories
        its newest release clears where the window holds it.
        """
        crate = self.tree.checkout.crate
        path  = self.tree.relative(crate.path)
        found = []

        available = {
            match["name"]: match["version"]
            for match in finditer(
                r"(?m)^\s*Unchanged (?P<name>\S+) v\S+ "
                r"\(available: v(?P<version>[^,)]+)",
                self.tree.tool(
                    "cargo",
                    "update",
                    "--manifest-path",
                    crate.path,
                    "--workspace",
                    "--dry-run",
                    "--verbose"
                ).stderr
            )
        }

        for name, requirement in sorted(crate.requirements.items()):
            if name == "wasm-bindgen":
                continue

            current = requirement.lstrip("<>=^~")

            if not (compatible := available.get(name)):
                continue

            entries = self.index(name)
            newest  = max(
                (
                    entry["vers"]
                    for entry in entries
                    if not entry.get("yanked") and "-" not in entry["vers"]
                ),
                default = compatible,
                key     = numbers
            )

            if newest != current:
                found.append(
                    Lift(
                        current = current,
                        edits   = (
                            Edit(
                                name     = name,
                                path     = path,
                                spelling = Spelling.ASSIGNMENT,
                                version  = newest
                            ),
                        ),
                        name     = name,
                        newest   = newest,
                        path     = path,
                        released = next(
                            (
                                TypeAdapter(AwareDatetime).validate_python(
                                    entry["pubtime"]
                                )
                                for entry in entries
                                if entry["vers"] == newest and entry.get("pubtime")
                            ),
                            None
                        ),
                        relocked = True
                    )
                )

        cleared = self.cleared(
            [
                lift
                for lift in found
                if lift.released and lift.released + self.window > self.now
            ]
        )

        for lift in found:
            yield lift.clearing(cleared).holding(
                self.now,
                (
                    Pardon(
                        kind  = Exemption.CARGO,
                        name  = lift.name,
                        path  = lift.path,
                        value = lift.newest
                    ),
                ),
                self.window
            )


class ChromePins(Pins):
    """
    The Linux headless shell and its SHA-256 digest in the provision action.
    """

    def lifts(self) -> Iterator[Lift]:
        """
        Lifts both pins together when Chrome for Testing has a newer stable
        release, hashing the same archive the runner downloads.
        """
        path = Path(".github/actions/provision/action.yml")
        text = (self.tree.root / path).read_text(encoding="utf-8")
        pins = findall(Spelling.INPUT.pattern("CHROME_REVISION"), text)

        if not pins:
            return

        current, = pins
        newest   = self.tree.read(
            "curl",
            "--fail",
            "--silent",
            "https://googlechromelabs.github.io/chrome-for-testing/"
            "LATEST_RELEASE_STABLE"
        ).stdout.strip()

        if not fullmatch(r"[0-9]+(?:\.[0-9]+){3}", newest):
            raise ValueError(f"Invalid Chrome for Testing release: {newest}")

        if tuple(map(int, newest.split("."))) <= tuple(map(int, current.split("."))):
            return

        with TemporaryDirectory(prefix="scotch-lift-") as scratch:
            archive = Path(scratch) / "chrome.zip"
            self.tree.read(
                "curl",
                "--fail",
                "--location",
                "--silent",
                "--output",
                archive,
                f"https://storage.googleapis.com/chrome-for-testing-public/{newest}/"
                "linux64/chrome-headless-shell-linux64.zip"
            )

            with archive.open("rb") as source:
                digest = file_digest(source, "sha256").hexdigest()

        yield Lift(
            current = current,
            edits   = tuple(
                Edit(
                    name     = key,
                    path     = path,
                    spelling = Spelling.INPUT,
                    version  = value
                )
                for key, value in (
                    ("CHROME_REVISION", newest),
                    ("CHROME_SHA256", digest)
                )
            ),
            name   = "chrome",
            newest = newest,
            path   = path
        )


class MisePins(Pins):
    """
    The tools `.mise/config.toml` pins, whose newest releases inside the
    window `[settings].minimum_release_age` sets `mise outdated` reports
    and `mise lock` writes, `node` stopping inside the major of the newest
    `@types/node`, and the floor its `min_version` sets, whose newest
    release is the newest `mise ls-remote` lists for mise itself, each dated
    through `mise ls-remote`.
    """

    def lifts(self) -> Iterator[Lift]:
        """
        Yields a lift for each tool `mise outdated` reports against the
        config that has a release to move to, a lift for each tool whose
        newer release the window alone holds back, which stays where it
        stands, then one for the floor where mise has a newer release.
        """
        config     = self.tree.checkout.mise
        path       = self.tree.relative(config.path)
        unwindowed = self.tree.model_copy(
            update = {
                "environment": self.tree.environment | {
                    "MISE_MINIMUM_RELEASE_AGE": "0s"
                }
            }
        )
        windowed = self.outdated(self.tree)

        for name, young in sorted(self.outdated(unwindowed).items()):
            tool   = windowed.get(name)
            lifted = (
                self.newest(self.releases(name, self.tree), name, tool)
                if tool
                else None
            )
            if lifted and tool.newer(name, lifted.version):
                yield Lift(
                    bump     = f"{name}@{lifted.version}",
                    current  = tool.requested,
                    edits    = self.restatements(name, lifted.version),
                    name     = name,
                    newest   = lifted.version,
                    path     = path,
                    released = lifted.created
                ).holding(self.now, (), self.window)
            elif (
                (not tool or young.latest != tool.latest)
                and (
                    held := self.newest(
                        self.releases(name, unwindowed),
                        name,
                        young
                    )
                ).created
                and young.newer(name, held.version)
                and held.created + self.window  > self.now
            ):
                yield Lift(
                    current  = young.requested,
                    held     = held.created + self.window,
                    name     = name,
                    newest   = held.version,
                    path     = path,
                    released = held.created
                )

        if config.floor:
            newest = max(
                (
                    listed
                    for listed in self.releases("github:jdx/mise", self.tree)
                    if not listed.prerelease
                ),
                key = lambda listed: release(listed.version)
            )

            if release(newest.version) > release(config.floor):
                yield Lift(
                    current = config.floor,
                    edits   = (
                        Edit(
                            name     = "min_version",
                            path     = path,
                            spelling = Spelling.ASSIGNMENT,
                            version  = newest.version
                        ),
                    ),
                    name     = "mise",
                    newest   = newest.version,
                    path     = path,
                    released = newest.created
                )

    def newest(
        self,
        listed : tuple[Listing, ...],
        name   : str,
        tool   : Outdated
    ) -> Listing:
        """
        Finds the release the tool `name` names lifts to, the `latest` `mise
        outdated` reports in `tool`, except that `node` passing the major
        of the newest `@types/node` stops at its newest release inside that
        major where the site pins `@types/node`, since `NodeTypesCheck` in
        `scotch.repo.checks` holds the two to one major.

        Returns:
            The release as `listed`, the releases `mise ls-remote` lists for
            the tool, has it, undated where mise lists it undated or not at
            all, or the pinned version where no release inside that major is
            newer.
        """
        version = tool.latest

        if (
            name              == "node"
            and "@types/node" in self.tree.checkout.site.packages
            and numbers(version)[:1] > numbers(tool.requested)[:1]
        ):
            ceiling = BunPins(tree=self.tree).info("version", "@types/node")
            version = max(
                (
                    entry.version
                    for entry in listed
                    if not entry.prerelease
                    and "-" not in entry.version
                    and numbers(entry.version)[:1] <= numbers(ceiling)[:1]
                ),
                default = tool.requested,
                key     = numbers
            )

        return next(
            (entry for entry in listed if entry.version == version),
            Listing(version=version)
        )

    def outdated(self, tree: Tree) -> dict[str, Outdated]:
        """
        Reads each tool `.mise/config.toml` pins that `mise outdated --bump`
        reports in `tree`, whose environment sets the window it holds a
        release for.
        """
        config = self.tree.checkout.mise.path.resolve()

        return {
            name: tool
            for name, tool in TypeAdapter(dict[str, Outdated]).validate_json(
                tree.mise("outdated", "--bump", "--json", "--local").stdout
            ).items()
            if tool.source.resolve() == config
        }

    def releases(self, tool: str, tree: Tree) -> tuple[Listing, ...]:
        """
        Lists each release `mise ls-remote` reads for `tool` in `tree`,
        whose environment sets the window it holds a release for.
        """
        return TypeAdapter(tuple[Listing, ...]).validate_json(
            tree.mise("ls-remote", "--json", tool).stdout
        )

    def restatements(self, tool: str, version: str) -> tuple[Edit, ...]:
        """
        Lists the rewrites moving each restatement of the pin of `tool`
        that `PinCheck` and `ScriptCheck` in `scotch.repo.checks` hold
        to it, meaning the minor of `python` in `requires-python`,
        in each task script's own `requires-python`, and in
        `[tool.prose].target-version`, the `uv` version in
        `[tool.uv].required-version`, and the `wasm-bindgen` version the
        crate requires, and both package URLs in `hk.pkl`.
        """
        manifest = self.tree.relative(self.tree.checkout.pyproject.path)

        match tool:
            case "hk":
                return (
                    Edit(
                        name     = tool,
                        path     = Path("hk.pkl"),
                        spelling = Spelling.PACKAGE,
                        version  = version
                    ),
                )
            case "python":
                return (
                    Edit(
                        name     = "requires-python",
                        path     = manifest,
                        spelling = Spelling.ASSIGNMENT,
                        version  = minor(version)
                    ),
                    Edit(
                        name     = "target-version",
                        path     = manifest,
                        spelling = Spelling.ASSIGNMENT,
                        version  = minor(version)
                    ),
                    *(
                        Edit(
                            name     = "requires-python",
                            path     = self.tree.relative(script.path),
                            spelling = Spelling.ASSIGNMENT,
                            version  = minor(version)
                        )
                        for script in self.tree.checkout.scripts
                        if script.python
                    )
                )
            case "uv":
                return (
                    Edit(
                        name     = "required-version",
                        path     = manifest,
                        spelling = Spelling.ASSIGNMENT,
                        version  = version
                    ),
                )
            case "github:wasm-bindgen/wasm-bindgen":
                return (
                    Edit(
                        name     = "wasm-bindgen",
                        path     = self.tree.relative(self.tree.checkout.crate.path),
                        spelling = Spelling.ASSIGNMENT,
                        version  = version
                    ),
                )
            case _: return ()


class UvPins(Pins):
    """
    Every Python package the repository pins, meaning each package
    `uv.lock` resolves, each requirement and build constraint a task script
    pins inline, and the build requirement and the build constraints of
    `pyproject.toml`, whose newest releases `uv lock --upgrade` over a copy
    of the manifest and its lockfile, with the window lifted, and `uv lock`
    over a scratch project depending on each exact pin's package, resolve,
    and whose cleared advisories `uv audit` reports.
    """

    @property
    def exact(self) -> list[Exact]:
        """
        Lists each exact pin of the build requirement, the build
        constraints, and the task scripts, a task script's dependency on
        a package `uv.lock` resolves following `uv.lock` and its build
        constraint moving as the manifest's does, as `ScriptCheck` in
        `scotch.repo.checks` holds each.
        """
        checkout = self.tree.checkout
        manifest = checkout.pyproject

        return [
            Exact(
                follows = locked
                and checkout.lock.package(normalized(pin["name"])) is not None,
                path    = self.tree.relative(path),
                spelled = pin["name"],
                version = pin["version"]
            )
            for path, requirements, locked in (
                (manifest.path, manifest.build_requirements, False),
                *(
                    (script.path, requirements, locked)
                    for script in checkout.scripts
                    for requirements, locked in (
                        (script.constraints, False),
                        (script.dependencies, True)
                    )
                )
            )
            for requirement in requirements
            if (pin := pinned(requirement))
        ]

    def audit(self, *targets: Path, upgraded: bool = False) -> frozenset[Advisory]:
        """
        Runs `uv audit` over the project at each of `targets` that is a
        directory and over the task script at each that is a file, which
        exits 1 where it reports any advisory. For the upgraded scratch
        project, use the same cutoff that produced its lock.

        Raises:
            subprocess.CalledProcessError: Where an audit exits with any
                                           other nonzero status, such as the
                                           2 an unreachable advisory service
                                           exits with.
        """
        return frozenset(
            vulnerability.advisory
            for target in targets
            for vulnerability in UvAudit.model_validate_json(
                self.tree.audit(
                    "uv",
                    "audit",
                    "--locked",
                    "--output-format",
                    "json",
                    "--preview-features",
                    "audit-command,json-output",
                    *("--exclude-newer", instant(self.now)) if upgraded else (),
                    *("--project", target) if target.is_dir() else ("--script", target)
                )
            ).vulnerabilities
        )

    def lifts(self) -> Iterator[Lift]:
        """
        Yields a lift for each package `uv lock --upgrade` moves, written
        by upgrading it, and for each exact pin lagging the release the
        upgraded `uv.lock` resolves for its package where the pin follows
        it, and the release a scratch project resolves otherwise, each lift
        carrying the advisories its newest release clears.
        """
        checkout = self.tree.checkout

        with TemporaryDirectory(prefix="scotch-lift-") as scratch:
            upgraded, required = Path(scratch) / "upgraded", Path(scratch) / "required"
            upgraded.mkdir()
            required.mkdir()

            for path in (checkout.pyproject.path, checkout.lock.path):
                copy2(path, upgraded / path.name)

            locked, newest = checkout.lock, self.lock(
                upgraded,
                "--upgrade",
                "--exclude-newer",
                instant(self.now)
            )
            pins     = self.exact
            resolved = self.resolve(
                {pin.name for pin in pins if not pin.follows},
                required
            )
            cleared = self.audit(
                self.tree.root,
                *(script.path for script in checkout.scripts)
            ) - self.audit(upgraded, upgraded=True) - self.audit(required)

            for package in locked.packages:
                if (
                    (lifted := newest.package(package.name))
                    and package.version
                    and lifted.version
                    and release(lifted.version) > release(package.version)
                ):
                    yield Lift(
                        current  = package.version,
                        name     = package.name,
                        newest   = lifted.version,
                        path     = self.tree.relative(locked.path),
                        released = lifted.released,
                        upgraded = True
                    ).clearing(cleared).holding(
                        self.now,
                        self.pardons(
                            lifted,
                            self.tree.relative(checkout.pyproject.path)
                        ),
                        self.window
                    )

            for pin in pins:
                lifted = (newest if pin.follows else resolved).package(pin.name)

                if lifted and release(lifted.version) > release(pin.version):
                    yield pin.lift(lifted).clearing(cleared).holding(
                        self.now,
                        self.pardons(lifted, pin.path),
                        self.window
                    )

    def lock(self, project: Path, *flags: str) -> Lock:
        """
        Locks the scratch project at `project` through `uv lock`, passing
        `flags`, and downloading no interpreter where none on `PATH`
        satisfies its `requires-python`.

        Returns:
            The lockfile `uv lock` writes.
        """
        self.tree.tool(
            "uv",
            "lock",
            "--no-locked",
            "--no-python-downloads",
            "--project",
            project,
            *flags
        )
        return Lock.read(project / "uv.lock")

    def pardons(self, package: Package, *paths: Path) -> tuple[Pardon, ...]:
        """
        Lists the exemption admitting the release `package` resolves to,
        one for each file of `paths` whose lockfile has to resolve it, none
        where the lockfile that resolved it records no upload.
        """
        return tuple(
            Pardon(
                kind  = Exemption.UV,
                name  = package.name,
                path  = path,
                value = instant(package.settled)
            )
            for path in paths
            if package.settled
        )

    def resolve(self, names: Iterable[str], project: Path) -> Lock:
        """
        Writes into `project` a scratch manifest depending on each package
        `names` names, unpinned, under the checkout's `requires-python`, and
        locks it.

        Returns:
            The lockfile resolving each package to its newest release.
        """
        (project / "pyproject.toml").write_text(
            "[project]\n"
            'name = "pins"\n'
            'version = "0"\n'
            f"requires-python = {dumps(self.tree.checkout.pyproject.python)}\n"
            f"dependencies = {dumps(sorted(names))}\n",
            encoding = "utf-8"
        )
        return self.lock(project)


def instant(moment: datetime) -> str:
    """
    Writes `moment` as the whole-second UTC instant uv reads,
    `2026-10-22T09:00:01Z`.
    """
    return moment.astimezone(UTC).strftime("%Y-%m-%dT%H:%M:%SZ")
