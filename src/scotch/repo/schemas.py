"""
Holds the records `scotch apply rulesets`, `scotch audit repo`, and `scotch
lift pins` read out of a checkout, meaning the manifest, the crate's
manifest, the mise config, the license, the lockfile, the site's package
manifest, the workflows with their jobs and steps, the action manifests,
the mise tasks, the commands mise runs, and the task scripts, beside the
`Finding` each check reports.
"""

from collections.abc import Callable, Iterable, Mapping
from datetime        import timedelta
from enum            import StrEnum, auto
from itertools       import product
from json            import loads as from_json
from os              import environ
from pathlib         import Path
from pydantic        import AliasPath, AwareDatetime, BaseModel, BeforeValidator, Field, JsonValue, TypeAdapter
from pydantic        import ValidationError
from re              import MULTILINE, Match, findall, fullmatch, search, split, sub
from shlex           import split as words
from subprocess      import run
from tomllib         import loads
from typing          import Annotated, ClassVar, Self, assert_never
from urllib.parse    import urlsplit
from yaml            import AliasToken, AnchorToken, SafeLoader, YAMLError, load, scan

from scotch.repo.formats import Format


class Author(BaseModel, extra="ignore", frozen=True, use_attribute_docstrings=True):
    """
    One entry of `[project].authors` in `pyproject.toml`.
    """

    name: str
    """
    The author's name.
    """


class Cache(StrEnum):
    """
    The caches the provisioning action restores, each member's value being
    the name a finding gives it.
    """

    COMPILER = "compiler cache"
    TOOLS    = "tool cache"


class ConfigFile(BaseModel, extra="ignore", frozen=True, use_attribute_docstrings=True):
    """
    A record read out of one configuration file, parsed as TOML unless
    a subclass's `parser` reads another format, holding the fields its
    subclass declares beside the file's path.
    """

    path: Path
    """
    The file.
    """

    parser: ClassVar[Callable[[str], dict[str, object]]] = staticmethod(loads)

    @classmethod
    def read(cls, path: Path) -> Self:
        """
        Reads the file at `path`.

        Raises:
            ValidationError: Titled with `path`, where the file fails to
                             parse or to validate as the record.
        """
        text = path.read_text(encoding="utf-8")

        try:
            return cls.model_validate({**cls.parser(text), "path": path})
        except ValidationError as error:
            details = error.errors()
        except (ValueError, YAMLError) as error:
            details = [
                {
                    "input" : text,
                    "type"  : "value_error",
                    "ctx"   : {"error": error},
                    "loc"   : ()
                }
            ]

        raise ValidationError.from_exception_data(str(path), details) from None


class Diagnostic(BaseModel, extra="ignore", frozen=True, use_attribute_docstrings=True):
    """
    One `[doctor.checks.<name>]` table of `.mise/config.toml`, a condition
    `mise doctor project` checks by running a command.
    """

    description: str
    """
    The condition the check passes on, in words.
    """

    hint: str
    """
    The step `mise doctor project` prints where the check fails.
    """


class Hold(BaseModel, extra="ignore", frozen=True, use_attribute_docstrings=True):
    """
    The `[tool.uv]` settings that hold a new release out of a lockfile,
    which the window of the other resolvers restates.
    """

    pardons: dict[str, str | bool] = Field(
        {},
        validation_alias = AliasPath("tool", "uv", "exclude-newer-package")
    )
    """
    The release age `[tool.uv].exclude-newer-package` holds each package it
    names to in place of the window, `False` exempting every release of the
    package.
    """

    window: str = Field(
        "",
        validation_alias = AliasPath("tool", "uv", "exclude-newer")
    )
    """
    The age a release has to reach before the lockfile resolves it, written
    as `[tool.uv].exclude-newer` writes it.
    """

    @property
    def days(self) -> int | None:
        """
        Reads the count of days a window spelled `3 days` names, the form uv
        and Cargo both read, or `None` where `window` is any other spelling.
        """
        found = fullmatch(r"(\d+) days?", self.window)

        return int(found[1]) if found else None

    @property
    def hold(self) -> timedelta:
        """
        Reads the window as a duration, `0` where `[tool.uv].exclude-newer`
        names no count of days.
        """
        return timedelta(days=self.days or 0)


class Level(StrEnum):
    """
    The severity of a finding, each member's value being the workflow
    command GitHub Actions turns into an annotation of that severity.
    """

    ERROR   = auto()
    WARNING = auto()


class License(BaseModel, extra="forbid", frozen=True, use_attribute_docstrings=True):
    """
    The license file `[project].license-files` names, read for the license
    it declares and the holders its copyright line names.
    """

    holders: tuple[str, ...]
    """
    The names the file's first copyright line gives after its years, in the
    order it gives them.
    """

    identifier: str | None
    """
    The SPDX license expression the file's `SPDX-License-Identifier` line
    declares, such as `GPL-3.0-or-later`, or `None` where it carries no such
    line.
    """

    path: Path
    """
    The license file.
    """

    @classmethod
    def read(cls, path: Path) -> Self:
        """
        Reads the license file at `path`, splitting the holders on the
        commas and the `and` between them.
        """
        text       = path.read_text(encoding="utf-8")
        notice     = search(r"^Copyright \([cC]\) [\d, -]+ (.+)$", text, MULTILINE)
        identifier = search(r"^SPDX-License-Identifier: (\S+)", text, MULTILINE)

        return cls(
            holders = tuple(
                split(r",\s*|\s+and\s+", notice[1])
            ) if notice else (),
            identifier = identifier[1] if identifier else None,
            path       = path
        )


class Task(BaseModel, extra="ignore", frozen=True, use_attribute_docstrings=True):
    """
    One task `mise tasks ls --json` lists.
    """

    depends: tuple[str, ...]
    """
    The tasks mise runs before this one.
    """

    file: Path | None
    """
    The task's file, `None` for a task declared in TOML without one.
    """

    name: str
    """
    The task's name, such as `repo:ci`.
    """

    aliases: tuple[str, ...] = ()
    """
    The words `mise <alias>` runs the task under.
    """

    description: str = ""
    """
    The sentence `mise tasks ls` prints beside the task.
    """

    dir: Path | None = None
    """
    The folder mise runs the task from, which its `sources` patterns are
    relative to, `None` where mise names none or it lies outside the
    checkout.
    """

    run: tuple[str | dict[str, JsonValue], ...] = ()
    """
    What a task declared in TOML runs, each entry a command or a table
    naming the tasks it runs in its place, empty for a script.
    """

    source: Path | None = None
    """
    The file declaring the task, its file for a script and the TOML file
    holding its table for a task declared in TOML, `None` where mise names
    none.
    """

    sources: tuple[str, ...] = ()
    """
    The patterns naming the files whose change reruns the task, relative to
    `dir`.
    """

    @property
    def command(self) -> str:
        """
        Writes the shortest command running the task from a shell, `mise`
        and the task's first alias where it has one and `mise run` and its
        name otherwise.
        """
        return f"mise {self.aliases[0]}" if self.aliases else f"mise run {self.name}"

    @property
    def writes_summary(self) -> bool:
        """
        Reads whether the task's file names the workflow step summary.
        """
        return self.file is not None and "GITHUB_STEP_SUMMARY" in self.file.read_text(
            encoding = "utf-8"
        )

    @classmethod
    def listed(cls, root: Path) -> tuple[Self, ...]:
        """
        Runs `mise tasks ls`, listing the tasks the repository under `root`
        declares and leaving out the global ones.

        mise prints each task's directory, a script's file, and each task's
        source as absolute paths with every symlink resolved, but a TOML
        task's `file` as the config writes it. A relative one is read from
        the `dir` mise prints for the task, which holds for a config in
        `.config/mise` or one `[task_config] includes` pulls in, and then
        each is joined back onto `root`, whereas one outside `root` reads as
        `None`. A task setting its own `dir` has that folder read in place
        of the one mise starts its script from, so its relative file may
        name a different script, or none, which reads as `None`.
        """
        listing = run(
            ["mise", "tasks", "ls", "--json", "--local"],
            capture_output = True,
            check          = True,
            cwd            = root,
            text           = True
        )
        base = root.resolve()

        def inside(path: Path | None) -> Path | None:
            """
            Joins a path under the resolved root back onto `root`, reading
            as `None` where it falls outside.
            """
            return (
                root / path.relative_to(base)
                if path and path.is_relative_to(base)
                else None
            )

        def script(task: Self) -> Path | None:
            """
            Reads the script a task's relative `file` names under the `dir`
            mise prints, `None` where no file stands there.
            """
            path = task.file and ((task.dir or base) / task.file).resolve()
            return path if path and path.is_file() else None

        return tuple(
            task.model_copy(
                update = {
                    "dir"    : inside(task.dir),
                    "file"   : inside(script(task)),
                    "source" : inside(task.source)
                }
            )
            for task in TypeAdapter(tuple[cls, ...]).validate_json(listing.stdout)
        )


class Trigger(BaseModel, extra="ignore", frozen=True, use_attribute_docstrings=True):
    """
    The filters one event a workflow fires on declares.
    """

    paths: tuple[str, ...] = ()
    """
    The paths at least one of which the event has to touch for the workflow
    to fire.
    """

    paths_ignore: tuple[str, ...] = Field(alias="paths-ignore", default=())
    """
    The patterns naming each path whose change never fires the event.
    """

    types: tuple[str, ...] = ()
    """
    The activity types the event fires on, empty where it fires on GitHub's
    default types.
    """

    def fires(self, path: Path) -> bool:
        """
        Reads whether a change to `path` fires the event, as it does
        for every path where the filter declares no pattern. A path any
        `paths-ignore` pattern matches never fires it. Otherwise the last
        `paths` pattern matching the path decides, as it does for GitHub, so
        a pattern opening on `!` leaves out a path an earlier pattern took
        in, and each pattern reads through `PurePath.full_match`, where `*`
        stops at a `/` and a `**` segment spans any number of folders.
        """
        last = next(
            (
                pattern
                for pattern in reversed(self.paths)
                if path.full_match(pattern.removeprefix("!"))
            ),
            "!"
        )
        return not any(map(path.full_match, self.paths_ignore)) and (
            not self.paths or not last.startswith("!")
        )

    def unmatched(self, tracked: Iterable[Path]) -> tuple[str, ...]:
        """
        Lists each pattern of `paths` and `paths-ignore`, as written, that
        matches none of the `tracked` files once any `!` opening it is taken
        off.
        """
        return tuple(
            glob
            for glob in (*self.paths, *self.paths_ignore)
            if not any(path.full_match(glob.removeprefix("!")) for path in tracked)
        )


class Upload(BaseModel, extra="ignore", frozen=True, use_attribute_docstrings=True):
    """
    One file a `[[package]]` entry of a uv lockfile records, its source
    distribution or one of its wheels.
    """

    uploaded: AwareDatetime | None = Field(None, alias="upload-time")
    """
    The instant the index received the file, or `None` where the lockfile
    records none.
    """


class Usage(BaseModel, extra="forbid", frozen=True, use_attribute_docstrings=True):
    """
    The commands of mise's command line, as the usage spec `mise usage`
    prints them, the KDL document per https://usage.jdx.dev/spec/, and as
    the `Commands:` section of `mise --help` lists them.
    """

    commands: frozenset[str]
    """
    Each word `mise <word>` runs a command under, meaning the name and every
    alias of each top-level command, hidden or not.
    """

    @classmethod
    def parsed(cls, manual: str, spec: str) -> Self:
        """
        Reads the name of each top-level `cmd` node of `spec` and the
        arguments of each `alias` node directly under one, leaving out a
        property such as `hide=#true`, and passing over the lines of each
        multi-line raw string, which opens on a hash and three quotation
        marks closing a line and closes on the three marks and a hash
        opening one. Adds each command and alias the `Commands:` section
        of `manual`, the text `mise --help` prints, lists, which names
        `help`, a command the spec leaves out, and raises `ValueError` where
        `manual` holds no such section.
        """
        commands: set[str] = set()
        command = raw = False

        for line in spec.splitlines():
            if raw:
                raw = not line.startswith('"""#')
                continue

            if search(r"^\S", line):
                if command := line.startswith("cmd "):
                    commands.add(line.split()[1])
            elif command and line.startswith("    alias "):
                commands.update(word for word in words(line)[1:] if "=" not in word)

            raw = line.endswith('#"""')

        if (section := search(
            r"^Commands:.*\n((?:.+\n?)+)",
            manual,
            MULTILINE
        )) is None:
            raise ValueError("`mise --help` lists no command under `Commands:`")

        commands.update(findall(r"^ {2}(\S+)", section[1], MULTILINE))
        commands.update(
            alias
            for aliases in findall(r"\[aliases:\s([^\]]*)\]", section[1])
            for alias in split(r"[\s,]+", aliases)
        )

        return cls(commands=frozenset(commands))

    @classmethod
    def printed(cls, root: Path) -> Self:
        """
        Runs `mise usage` and `mise --help` in `root` with color off and
        reads what they print.
        """
        spec, manual = (
            run(
                ["mise", *args],
                capture_output = True,
                check          = True,
                cwd            = root,
                env            = environ | {"NO_COLOR": "1"},
                text           = True
            ).stdout
            for args in (["usage"], ["--help"])
        )
        return cls.parsed(manual, spec)


class Bunfig(ConfigFile):
    """
    The `[install]` table of the `bunfig.toml` beside the site's manifest,
    which holds the site's lockfile to releases that have aged.
    """

    age: int = Field(
        0,
        validation_alias = AliasPath("install", "minimumReleaseAge")
    )
    """
    The seconds a release has to age before `bun` resolves it, `0` where the
    file sets none.
    """

    excludes: tuple[str, ...] = Field(
        (),
        validation_alias = AliasPath("install", "minimumReleaseAgeExcludes")
    )
    """
    The packages `bun` resolves whatever their release's age, each written as
    a name with `@` and the one version it exempts.
    """


class CargoConfig(ConfigFile):
    """
    A `.cargo/config.toml`, read for the settings that hold the crate's
    lockfile to releases that have aged.
    """

    age: str | None = Field(
        None,
        validation_alias = AliasPath("registry", "global-min-publish-age")
    )
    """
    The age a release has to reach before Cargo resolves it, or `None` where
    the file sets none.
    """

    policy: str | None = Field(
        None,
        validation_alias = AliasPath("resolver", "incompatible-publish-age")
    )
    """
    Whether Cargo `deny`s or `allow`s a release younger than the age, or
    `None` where the file sets none.
    """

    policy_path: Path | None = None
    """
    The file setting `policy`, or `None` where no file sets it.
    """


class Crate(ConfigFile):
    """
    The fields of the crate's `Cargo.toml` the checks compare against the
    pins they restate.
    """

    dependencies: dict[str, str | dict[str, object]] = {}
    """
    Each crate `[dependencies]` names beside the requirement the crate is
    held to, written as the crate's value or as the `version` of its table.
    """

    @property
    def bindgen(self) -> str | None:
        """
        Reads the requirement the crate holds `wasm-bindgen` to, such as
        `=0.2.130`, or `None` where it requires no `wasm-bindgen`.
        """
        return self.requirements.get("wasm-bindgen")

    @property
    def lockfile(self) -> Path:
        """
        Locates `Cargo.lock` beside the manifest.
        """
        return self.path.with_name("Cargo.lock")

    @property
    def requirements(self) -> dict[str, str]:
        """
        Reads the requirement each dependency is held to, whether written as
        the dependency's value or as the `version` of its table.
        """
        return {
            name: str(spec["version"] if isinstance(spec, dict) else spec)
            for name, spec in self.dependencies.items()
        }


class Finding(BaseModel, extra="forbid", frozen=True, use_attribute_docstrings=True):
    """
    One divergence a check reports, at the file and, where one applies, the
    line it concerns.
    """

    message: str
    """
    The sentence naming the divergence.
    """

    path: Path
    """
    The file the divergence sits in.
    """

    level: Level = Level.ERROR
    """
    The severity, where only an error fails the audit.
    """

    line: int | None = None
    """
    The line the divergence sits on, counting from one.
    """

    def render(self, output: Format) -> str:
        """
        Renders the finding as a line of text, or as the workflow command
        GitHub Actions turns into an annotation on the file.

        The command form escapes the characters GitHub's command syntax
        reserves, `%` and the line breaks in the message, and those plus `:`
        and `,` in each property.
        """
        match output:
            case Format.GITHUB:
                data       = {"%": "%25", "\n": "%0A", "\r": "%0D"}
                properties = {"file": self.path.as_posix(), "line": self.line}
                escaped    = str.maketrans(data | {",": "%2C", ":": "%3A"})
                fields     = ",".join(
                    f"{key}={str(value).translate(escaped)}"
                    for key, value in properties.items()
                    if value is not None
                )
                message = self.message.translate(str.maketrans(data))

                return f"::{self.level} {fields}::{message}"
            case Format.TEXT:
                location = f"{self.path}:{self.line}" if self.line else self.path
                return f"{location}: {self.level}: {self.message}"
            case _: assert_never(output)


class Issue(BaseModel, extra="ignore", frozen=True, use_attribute_docstrings=True):
    """
    One problem `mise tasks validate` reports for a task.
    """

    message: str
    """
    The sentence mise prints for the problem.
    """

    severity: Level
    """
    Whether mise reports the problem as an error or as a warning.
    """

    task: str
    """
    The name of the task the problem sits in.
    """

    details: str = ""
    """
    The sentence mise prints beneath the message, such as the task a
    dependency names.
    """

    @property
    def sentence(self) -> str:
        """
        Joins the message and, where mise prints one, the details in
        parentheses after it.
        """
        return f"{self.message} ({self.details})" if self.details else self.message


class MiseConfig(ConfigFile):
    """
    The fields of `.mise/config.toml` the checks compare against the files
    that restate them.
    """

    age: str | None = Field(
        None,
        validation_alias = AliasPath("settings", "minimum_release_age")
    )
    """
    The age a release has to reach before mise resolves it, which
    `[settings].minimum_release_age` spells, or `None` where it sets none and
    mise holds a release for its default of a day.
    """

    bindgen: str | None = Field(
        None,
        validation_alias = AliasPath("tools", "github:wasm-bindgen/wasm-bindgen")
    )
    """
    The wasm-bindgen release mise pins, whose command line writes the
    bindings of the crate's WebAssembly build, or `None` where it pins none.
    """

    diagnostics: dict[str, Diagnostic] = Field(
        {},
        validation_alias = AliasPath("doctor", "checks")
    )
    """
    Each check `mise doctor project` runs, keyed by its name.
    """

    floor: str | None = Field(None, validation_alias="min_version")
    """
    The oldest mise release `min_version` lets read the config, or `None`
    where it sets none.
    """

    node: str | None = Field(None, validation_alias=AliasPath("tools", "node"))
    """
    The Node.js version mise pins for the site, or `None` where it pins
    none.
    """

    python: str = Field(validation_alias=AliasPath("tools", "python"))
    """
    The Python version mise pins.
    """

    uv: str = Field(validation_alias=AliasPath("tools", "uv"))
    """
    The uv version mise pins.
    """

    variables: dict[str, object] = Field({}, validation_alias="env")
    """
    The `[env]` block, each variable mise sets under the config beside the
    `_` table of the paths it puts on `PATH`.
    """

    wrappers: Path = Field(validation_alias=AliasPath("env", "_", "path"))
    """
    The folder the `_.path` entry puts first on `PATH`, holding a wrapper for
    each program run by name out of `.venv`.
    """

    @property
    def lockfile(self) -> Path:
        """
        Locates `mise.lock` beside the config file.
        """
        return self.path.with_name("mise.lock")

    @property
    def minor(self) -> str:
        """
        Cuts the Python version mise pins down to its major and minor.
        """
        return minor(self.python)


class Package(BaseModel, extra="ignore", frozen=True, use_attribute_docstrings=True):
    """
    One `[[package]]` entry of `uv.lock`.
    """

    name: str
    """
    The package's normalized name.
    """

    sdist: Upload | None = None
    """
    The source distribution the lockfile records, or `None` where it records
    wheels alone.
    """

    version: str = ""
    """
    The version the lockfile resolves, empty for a package uv locks from a
    path with no version.
    """

    wheels: tuple[Upload, ...] = ()
    """
    The wheels the lockfile records.
    """

    @property
    def released(self) -> AwareDatetime | None:
        """
        Reads the instant the version was published, the earliest upload of
        any file the lockfile records for it.

        Returns:
            The instant, or `None` where the lockfile records no upload.
        """
        return min(self.uploads, default=None)

    @property
    def settled(self) -> AwareDatetime | None:
        """
        Reads the instant after the last upload of any file the lockfile
        records for the version, which `exclude-newer-package` takes to
        admit the version and none uploaded later.

        Returns:
            The instant, rounded up to a whole second, or `None` where the
            lockfile records no upload.
        """
        last = max(self.uploads, default=None)

        return last and last.replace(microsecond=0) + timedelta(seconds=1)

    @property
    def uploads(self) -> tuple[AwareDatetime, ...]:
        """
        Lists the instant each file the lockfile records for the version
        was uploaded.
        """
        return tuple(
            file.uploaded
            for file in (self.sdist, *self.wheels)
            if file and file.uploaded
        )


class Pyproject(ConfigFile, Hold):
    """
    The fields of `pyproject.toml` the checks compare against the files that
    restate them, beside the description, the homepage, and the keywords
    `scotch apply rulesets` sends to the repository, the homepage cut down
    to its domain.
    """

    authors: tuple[Author, ...] = Field(
        validation_alias = AliasPath("project", "authors")
    )
    """
    The authors `[project]` names.
    """

    builds: tuple[str, ...] = Field(
        validation_alias = AliasPath("build-system", "requires")
    )
    """
    The requirements `[build-system]` builds the package with.
    """

    constraints: tuple[str, ...] = Field(
        (),
        validation_alias = AliasPath("tool", "uv", "build-constraint-dependencies")
    )
    """
    The constraints `[tool.uv]` holds a source distribution's build to.
    """

    crate: Path = Field(validation_alias=AliasPath("tool", "maturin", "manifest-path"))
    """
    The crate's `Cargo.toml` that `[tool.maturin]` builds the package's
    extension module from, relative to the repository's root.
    """

    description: str = Field(validation_alias=AliasPath("project", "description"))
    """
    The sentence `[project].description` declares, which the repository's
    About box carries.
    """

    homepage: str = Field(validation_alias=AliasPath("project", "urls", "Homepage"))
    """
    The address `[project.urls].Homepage` declares, where the docs site
    serves.
    """

    keywords: tuple[str, ...] = Field(validation_alias=AliasPath("project", "keywords"))
    """
    The words `[project].keywords` declares, which the repository carries as
    its topics.
    """

    license: str = Field(validation_alias=AliasPath("project", "license"))
    """
    The SPDX expression `[project].license` declares.
    """

    licenses: tuple[Path, ...] = Field(
        validation_alias = AliasPath("project", "license-files")
    )
    """
    The license files `[project].license-files` names.
    """

    python: str = Field(validation_alias=AliasPath("project", "requires-python"))
    """
    The specifier `[project].requires-python` declares.
    """

    readme: Path = Field(validation_alias=AliasPath("project", "readme"))
    """
    The README `[project].readme` names, relative to the repository's root.
    """

    target: str = Field(validation_alias=AliasPath("tool", "prose", "target-version"))
    """
    The Python version `[tool.prose]` formats the source for.
    """

    uv: str = Field(validation_alias=AliasPath("tool", "uv", "required-version"))
    """
    The specifier `[tool.uv].required-version` holds uv to.
    """

    @property
    def build_requirements(self) -> tuple[str, ...]:
        """
        Lists each requirement `[build-system]` builds the package with
        beside each constraint `[tool.uv]` holds a source distribution's
        build to.
        """
        return (*self.builds, *self.constraints)

    @property
    def domain(self) -> str:
        """
        Cuts the homepage down to its host, such as `scotch.fyi`, the bare
        domain the repository's About box links.
        """
        return urlsplit(self.homepage).netloc

    @property
    def loose(self) -> tuple[str, ...]:
        """
        Lists each build requirement and build constraint that is not an
        exact pin.
        """
        return tuple(
            requirement
            for requirement in self.build_requirements
            if not pinned(requirement)
        )


class Script(Hold):
    """
    The inline metadata a task script declares, per PEP 723.
    """

    path: Path
    """
    The task script.
    """

    dependencies: tuple[str, ...] = ()
    """
    The requirements the script runs with.
    """

    python: str = Field("", alias="requires-python")
    """
    The specifier the script's `requires-python` declares.
    """

    @property
    def pins(self) -> dict[str, str]:
        """
        Maps the normalized name of each requirement pinned with `==` to the
        version it pins, normalized as PEP 503 normalizes a project name.
        """
        return {
            normalized(pin["name"]): pin["version"]
            for dependency in self.dependencies
            if (pin := pinned(dependency))
        }

    @classmethod
    def read(cls, path: Path) -> Self | None:
        """
        Reads the `script` block of the file at `path` through the
        expression PEP 723 gives for finding one.

        Returns:
            The script's metadata, or `None` where the file declares none.
        """
        block = search(
            r"(?m)^# /// script$\s(?P<content>(^#(| .*)$\s)+)^# ///$",
            path.read_text(encoding="utf-8")
        )

        if block is None:
            return None

        content = "".join(
            line.removeprefix("#").removeprefix(" ")
            for line in block["content"].splitlines(keepends=True)
        )
        return cls.model_validate({**loads(content), "path": path})


class Site(ConfigFile):
    """
    The fields of the site's `docs/package.json` the checks compare against
    the pins that restate them.
    """

    parser = staticmethod(from_json)

    dependencies: dict[str, str] = {}
    """
    The version each package the site runs with is pinned to, keyed by its
    name.
    """

    optional: dict[str, str] = Field({}, validation_alias="optionalDependencies")
    """
    The version each package the site installs only where its platform
    allows is pinned to, keyed by its name.
    """

    overrides: dict[str, str] = {}
    """
    The version each package the site's packages depend on is held to in
    place of the one they ask for, keyed by its name.
    """

    packages: dict[str, str] = Field({}, validation_alias="devDependencies")
    """
    The version each package the site builds and checks with is pinned to,
    keyed by its name.
    """

    peers: dict[str, str] = Field({}, validation_alias="peerDependencies")
    """
    The version each package the site expects beside it is pinned to, keyed
    by its name.
    """

    resolutions: dict[str, str] = {}
    """
    The version each package the site's packages depend on is held to through
    the `resolutions` table Bun reads beside `overrides`, keyed by its name.
    """

    @property
    def loose(self) -> tuple[tuple[str, str], ...]:
        """
        Lists the name and the version of each dependency, each optional and
        each peer dependency, each package, and each override and resolution
        not pinned to one exact version.
        """
        return tuple(
            (name, version)
            for name, version in (
                *self.dependencies.items(),
                *self.optional.items(),
                *self.packages.items(),
                *self.peers.items(),
                *self.overrides.items(),
                *self.resolutions.items()
            )
            if not exact(version)
        )


class Step(BaseModel, extra="ignore", frozen=True, use_attribute_docstrings=True):
    """
    One step of a job or of a composite action.
    """

    condition: str = Field("", alias="if")
    """
    The expression the step's `if` runs it under.
    """

    id: str = ""
    """
    The name later steps read the step's outputs through.
    """

    inputs: dict[str, str | int | bool] = Field({}, alias="with")
    """
    The inputs the step's `with` block passes the action it uses.
    """

    run: str = ""
    """
    The shell script the step runs.
    """

    uses: str = ""
    """
    The action the step uses, a local path or an owner, a repository, and a
    ref joined by `@`.
    """

    @property
    def action(self) -> str:
        """
        Cuts the ref off `uses`, leaving the action it names.
        """
        return self.uses.partition("@")[0]

    @property
    def caches(self) -> dict[Cache, str]:
        """
        Names each cache the step restores through the provisioning action,
        the tool cache by the tools `tools` names and the compiler cache,
        which every job turning its `cache` input on shares, by an empty
        name, leaving out a cache the step restores none of.
        """
        names = {Cache.TOOLS: " ".join(sorted(self.tools))} if self.tools else {}

        return {**names, Cache.COMPILER: ""} if self.enabled("cache") else names

    @property
    def commands(self) -> tuple[str, ...]:
        """
        Lists the command each line of the step's script opens on, such as a
        task file the script runs by its path.
        """
        return tuple(
            words[0] for line in self.run.splitlines() if (words := line.split())
        )

    @property
    def packages(self) -> bool:
        """
        Reads whether the step turns the provisioning action's `packages`
        input on, whether it passes `'true'` or an expression that resolves
        at run time.
        """
        return self.enabled("packages")

    @property
    def pin(self) -> str:
        """
        Cuts the action off `uses`, leaving the ref it is pinned to, empty
        for a local action.
        """
        return self.uses.partition("@")[2]

    @property
    def saves(self) -> bool:
        """
        Reads whether the step passes the provisioning action `save:
        'true'`, which writes the tool cache back once the install finishes
        on a cache miss and the compiler cache back once the job ends.
        """
        return self.inputs.get("save") == "true"

    @property
    def tasks(self) -> tuple[str, ...]:
        """
        Lists the mise tasks the step's script runs through `mise
        run`, reading past any flag ahead of the task's name, such as
        `--skip-deps`, or `--report-file` and its quoted path.
        """
        return tuple(
            findall(r"\bmise run (?:--?[\w-]+ (?:\"[^\"]*\" )?)*([\w:-]+)", self.run)
        )

    @property
    def tools(self) -> frozenset[str]:
        """
        Splits the `tools` input into the tools it names, which
        `jdx/mise-action` sorts before hashing them into its cache key.
        """
        return frozenset(str(self.inputs.get("tools", "")).split())

    @property
    def wrangler(self) -> str:
        """
        Reads the version of Wrangler the step's `wranglerVersion` input
        names, or an empty text where it passes none.
        """
        return str(self.inputs.get("wranglerVersion", ""))

    @property
    def writes_summary(self) -> bool:
        """
        Reads whether the step's script names the workflow step summary.
        """
        return "GITHUB_STEP_SUMMARY" in self.run

    def enabled(self, name: str) -> bool:
        """
        Reads whether the step passes the input `name` anything but an empty
        text or `false`.
        """
        return str(self.inputs.get(name, "")).lower() not in {"", "false"}

    def expand(self, leg: Mapping[str, str]) -> Self:
        """
        Copies the step with each `${{ matrix.<key> }}` expression in its
        inputs and its script replaced by the value `leg` holds for that
        key.
        """
        return self.model_copy(
            update = {
                "inputs" : {
                    name: filled(leg, value) for name, value in self.inputs.items()
                },
                "run"    : filled(leg, self.run)
            }
        )


class Action(BaseModel, extra="ignore", frozen=True, use_attribute_docstrings=True):
    """
    A composite action's manifest, `action.yml` in the action's folder.
    """

    anchors: tuple[int, ...]
    """
    The line of each anchor and alias the manifest carries, counting from
    one.
    """

    path: Path
    """
    The manifest.
    """

    inputs: Annotated[tuple[str, ...], BeforeValidator(tuple)] = ()
    """
    The name of each input the manifest declares.
    """

    outputs: dict[str, dict[str, str]] = {}
    """
    The fields of each output the manifest declares, keyed by its name.
    """

    steps: tuple[Step, ...] = Field(validation_alias=AliasPath("runs", "steps"))
    """
    The steps the action runs.
    """

    @property
    def hashed(self) -> tuple[str, ...]:
        """
        Lists each file the package cache's key hashes, read from the
        `hashFiles` calls in the key the restoring step passes.
        """
        key = self.package.inputs.get("key", "") if self.package else ""

        return tuple(
            findall(r"'([^']+)'", " ".join(findall(r"hashFiles\(([^)]*)\)", str(key))))
        )

    @property
    def package(self) -> Step | None:
        """
        Finds the step restoring the package cache, the
        `actions/cache/restore` step the `packages` input gates.

        Returns:
            The step, or `None` where the action restores no package cache.
        """
        return next(
            (
                step
                for step in self.steps
                if step.action        == "actions/cache/restore"
                and "inputs.packages" in step.condition
            ),
            None
        )

    @property
    def package_keys(self) -> frozenset[str]:
        """
        Lists each key a step can save the package cache under to match the
        one the restoring step restores under, meaning the key it passes and
        a `steps.*.outputs` expression for each output of the action that
        forwards the step's primary key, `*` standing for the id of the step
        calling the action.
        """
        if (restore := self.package) is None:
            return frozenset()

        primary = f"${{{{ steps.{restore.id}.outputs.cache-primary-key }}}}"

        return frozenset(
            {
                str(restore.inputs.get("key", "")),
                *(
                    f"${{{{ steps.*.outputs.{name} }}}}"
                    for name, output in self.outputs.items()
                    if output.get("value") == primary
                )
            }
        )

    @property
    def provisions(self) -> bool:
        """
        Reads whether the action installs tools through `jdx/mise-action`.
        """
        return any(step.action == "jdx/mise-action" for step in self.steps)

    @classmethod
    def read(cls, path: Path) -> Self:
        """
        Reads the manifest at `path`, finding each anchor and alias through
        the tokens `yaml.scan` yields, since a load resolves both before any
        record holds the result.
        """
        text = path.read_text(encoding="utf-8")

        return cls.model_validate(
            {
                **load(text, Loader=SafeLoader),
                "anchors" : tuple(
                    token.start_mark.line + 1
                    for token in scan(text, Loader=SafeLoader)
                    if isinstance(token, AnchorToken | AliasToken)
                ),
                "path"    : path
            }
        )


class Job(BaseModel, extra="ignore", frozen=True, use_attribute_docstrings=True):
    """
    One job of a workflow.
    """

    id: str
    """
    The key the workflow's `jobs` mapping gives the job.
    """

    condition: str = Field("", alias="if")
    """
    The expression the job's `if` runs it under.
    """

    matrix: dict[str, tuple[str | dict[str, str], ...]] = Field(
        {},
        validation_alias = AliasPath("strategy", "matrix")
    )
    """
    The matrix the job's strategy declares, each axis a list of values and
    `include` a list of legs.
    """

    name: str = ""
    """
    The name GitHub shows for the job and a ruleset's required check names.
    """

    needs: Annotated[
        tuple[str, ...],
        BeforeValidator(lambda needs: (needs,) if isinstance(needs, str) else needs)
    ] = ()
    """
    The jobs the job waits for, whether `needs` names one or a list.
    """

    runner: str = Field(alias="runs-on")
    """
    The runner image the job runs on.
    """

    steps: tuple[Step, ...] = ()
    """
    The steps the job runs.
    """

    draft: ClassVar[str] = "!github.event.pull_request.draft"
    """
    The condition skipping a job on a draft pull request, which holds on an
    event carrying no pull request, since the absent property reads as an
    empty string.
    """

    @property
    def always(self) -> bool:
        """
        Reads whether the job runs under `always()`, alone or joined to
        `draft`.
        """
        return self.expression.removesuffix(f" && {self.draft}") == "always()"

    @property
    def checks(self) -> tuple[tuple[str, str], ...]:
        """
        Pairs the name each leg of the job's matrix reports its check under
        with each task the leg runs, leaving out each task of the `gha`
        group, whose tasks run the steps only a workflow takes.
        """
        return tuple(
            (filled(leg, self.name), task)
            for leg in self.legs
            for step in self.steps
            for task in step.expand(leg).tasks
            if not task.startswith("gha:")
        )

    @property
    def expression(self) -> str:
        """
        Reads the job's condition with any `${{ }}` around it taken off.
        """
        return self.condition.strip("${} ")

    @property
    def gate(self) -> bool:
        """
        Reads whether the job runs `gha:scoresheet`, the task the `🖋️
        Scoresheet` gate runs.
        """
        return "gha:scoresheet" in self.tasks

    @property
    def guard(self) -> str:
        """
        Reads the condition the job takes in a pull-request workflow,
        `draft` joined to `always()` on a gate, which then runs after a
        failing job, and `draft` alone on any other job.
        """
        return f"always() && {self.draft}" if self.gate else self.draft

    @property
    def instances(self) -> tuple[Step, ...]:
        """
        Expands each step once for each leg of the job's matrix.
        """
        return tuple(step.expand(leg) for leg in self.legs for step in self.steps)

    @property
    def legs(self) -> tuple[Mapping[str, str], ...]:
        """
        Expands the matrix into its legs the way GitHub does, crossing each
        axis value with every other axis's, then merging each `include`
        entry into every leg it overwrites no axis value of, and taking an
        entry that fits no leg as a leg of its own.

        Returns:
            The legs, or one empty leg for a job with no matrix.
        """
        axes = {key: values for key, values in self.matrix.items() if key != "include"}
        legs = [dict(zip(axes, values)) for values in product(
            *axes.values()
        )] if axes else []
        added = []

        for entry in self.matrix.get("include", ()):
            fits = [leg for leg in legs if all(
                leg[key] == entry[key] for key in entry.keys() & axes.keys()
            )]

            for leg in fits:
                leg.update(entry)

            if not fits:
                added.append(entry)

        return (*legs, *added) or ({},)

    @property
    def tasks(self) -> frozenset[str]:
        """
        Collects the mise tasks the job runs across every leg of its matrix.
        """
        return frozenset(*step.tasks for step in self.instances)


class Lock(ConfigFile):
    """
    The packages `uv.lock` resolves.
    """

    packages: tuple[Package, ...] = Field(alias="package")
    """
    Each package the lockfile resolves.
    """

    def package(self, name: str) -> Package | None:
        """
        Finds the package `name` names among those the lockfile resolves.

        Returns:
            The package, or `None` where the lockfile resolves no such
            package.
        """
        return next(
            (package for package in self.packages if package.name == name),
            None
        )

    def version(self, name: str) -> str | None:
        """
        Looks up the version the lockfile resolves for the package `name`
        names.

        Returns:
            The version, or `None` where the lockfile resolves no such
            package.
        """
        return package.version if (package := self.package(name)) else None


class Validation(BaseModel, extra="ignore", frozen=True, use_attribute_docstrings=True):
    """
    The report `mise tasks validate --json` prints.
    """

    issues: tuple[Issue, ...]
    """
    Each problem mise found, in the order it reports them.
    """


class Workflow(BaseModel, extra="ignore", frozen=True, use_attribute_docstrings=True):
    """
    One workflow under `.github/workflows/`.
    """

    jobs: tuple[Job, ...]
    """
    The workflow's jobs, in the order the file declares them.
    """

    path: Path
    """
    The workflow file.
    """

    triggers: dict[str, Annotated[Trigger, BeforeValidator(
        lambda trigger: trigger or {}
    )]]
    """
    The events the workflow fires on, each beside the filters it declares,
    an event declaring none reading as a `Trigger` with every field empty.
    """

    name: str = ""
    """
    The name GitHub shows for the workflow, which its checks list shows
    ahead of the name of each check its jobs report.
    """

    @property
    def gate(self) -> Job | None:
        """
        Finds the job running `gha:scoresheet`.

        Returns:
            The gate, or `None` where no job runs `gha:scoresheet`.
        """
        return next((job for job in self.jobs if job.gate), None)

    @property
    def instances(self) -> tuple[Step, ...]:
        """
        Expands every job's steps once for each leg of the job's matrix.
        """
        return tuple(*job.instances for job in self.jobs)

    @property
    def requests(self) -> bool:
        """
        Reads whether the workflow fires on a pull request.
        """
        return "pull_request" in self.triggers

    @property
    def rows(self) -> tuple[Job, ...]:
        """
        Lists every job but the gate.
        """
        return tuple(job for job in self.jobs if not job.gate)

    @property
    def saved(self) -> frozenset[Cache]:
        """
        Lists each cache a step of the workflow writes back by passing
        `save: 'true'`.
        """
        return frozenset(
            cache for step in self.instances if step.saves for cache in step.caches
        )

    @property
    def steps(self) -> tuple[Step, ...]:
        """
        Lists every job's steps as the file declares them.
        """
        return tuple(*job.steps for job in self.jobs)

    @property
    def ungated(self) -> tuple[str, ...]:
        """
        Lists every job the gate does not wait for, empty where the workflow
        has no gate.
        """
        if (gate := self.gate) is None:
            return ()

        return tuple(job.id for job in self.rows if job.id not in gate.needs)

    def fires(self, event: str, path: Path) -> bool:
        """
        Reads whether a change to `path` fires the workflow on `event`,
        which it never does where the workflow does not fire on `event` and
        always does where the event declares no filter.
        """
        return event in self.triggers and self.triggers[event].fires(path)

    @classmethod
    def read(cls, path: Path) -> Self:
        """
        Reads the workflow file at `path`.

        YAML 1.1, which PyYAML follows, reads the bare `on` key as the
        boolean `True`, so the events load from that key into `triggers`.
        """
        workflow = load(path.read_text(encoding="utf-8"), Loader=SafeLoader)

        return cls.model_validate(
            {
                **workflow,
                "jobs" : [{**job, "id": key} for key, job in workflow["jobs"].items()],
                "path" : path,
                "triggers": workflow[True]
            }
        )

    def saves(self, keys: Iterable[str], uses: str) -> bool:
        """
        Reads whether a step of the workflow runs `actions/cache/save` under
        one of `keys`, a `steps.<id>.outputs` expression in the step's key
        reading as `steps.*.outputs` where `<id>` names a step of the same
        job calling `uses`.
        """
        keys = set(keys)

        return any(
            step.action == "actions/cache/save"
            and sub(
                r"steps\.([\w-]+)\.outputs",
                lambda match: (
                    "steps.*.outputs"
                    if match[1] in {each.id for each in job.steps if each.uses == uses}
                    else match[0]
                ),
                str(step.inputs.get("key", ""))
            ) in keys
            for job in self.jobs
            for step in job.steps
        )

    def unfiltered(self, paths: Iterable[Path], root: Path) -> list[Path]:
        """
        Lists each of `paths`, and the workflow's own file, that a push
        leaves the workflow unfired by, each relative to `root`, the
        directory the patterns are relative to.
        """
        relative = {path.relative_to(root) for path in {*paths, self.path}}

        return sorted(path for path in relative if not self.fires("push", path))


def exact(version: str) -> Match[str] | None:
    """
    Matches `version` against the shape of one exact version as npm writes
    it, meaning a major, a minor, and a patch, with an optional prerelease
    and build after them, and no range.
    """
    return fullmatch(r"\d+\.\d+\.\d+(?:-[\w.-]+)?(?:\+[\w.-]+)?", version)


def filled[T: (str, int, bool)](leg: Mapping[str, str], text: T) -> T:
    """
    Replaces each `${{ matrix.<key> }}` expression in `text` with the value
    `leg` holds for that key, an expression naming a key the leg lacks
    reading as empty, leaving a value that is no string as it stands.
    """
    if not isinstance(text, str):
        return text

    return sub(
        r"\$\{\{\s*matrix\.([\w-]+)\s*\}\}",
        lambda match: leg.get(match[1], ""),
        text
    )


def minor(version: str) -> str:
    """
    Cuts a Python version down to its major and minor, such as `3.14` for
    `3.14.6`, the form `requires-python` and `[tool.prose].target-version`
    restate it in.
    """
    return ".".join(version.split(".")[:2])


def normalized(name: str) -> str:
    """
    Normalizes a project's name as PEP 503 does, lowering its case and
    folding each run of `-`, `_`, and `.` into one `-`, the form a uv
    lockfile records a package's name in.
    """
    return sub(r"[-_.]+", "-", name).lower()


def pinned(requirement: str) -> Match[str] | None:
    """
    Matches `requirement` against the shape of an exact pin, meaning a name,
    `==`, and one version with no wildcard.

    Returns:
        The match, whose `name` and `version` groups hold the two halves, or
        `None` where `requirement` is not an exact pin.
    """
    return fullmatch(r"(?P<name>[\w.-]+)==(?P<version>[\w.+!]+)", requirement)
