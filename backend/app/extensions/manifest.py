"""The extension manifest (`manifest.json`) schema: SPEC-P2.1, FINAL_PLAN §5, docs/EXTENSIONS.md.

Pure validation: imports only the standard library and pydantic, never the rest of the app, so the same models can
check a manifest anywhere (loader, installer, a packaging tool). Manifests are untrusted input: unknown fields are
rejected, paths must stay inside the extension folder and secret values are refused.
"""
from __future__ import annotations

import re
from dataclasses import dataclass
from enum import StrEnum
from functools import total_ordering
from typing import Annotated, Any, Literal

from pydantic import AfterValidator, BaseModel, ConfigDict, Field, model_validator

MANIFEST_FILENAME = "manifest.json"

_IDENT = r"(?:0|[1-9]\d*|\d*[a-zA-Z-][0-9a-zA-Z-]*)"
_SEMVER = re.compile(  # semver.org 2.0.0 grammar
    rf"^(0|[1-9]\d*)\.(0|[1-9]\d*)\.(0|[1-9]\d*)(?:-({_IDENT}(?:\.{_IDENT})*))?(?:\+([0-9a-zA-Z-]+(?:\.[0-9a-zA-Z-]+)*))?$"
)
_ID = re.compile(r"^[a-z0-9][a-z0-9-]{1,62}[a-z0-9]$")
# Folder names Windows refuses to create, whatever the case or extension.
_WINDOWS_DEVICES = frozenset({"con", "prn", "aux", "nul"} | {f"{p}{n}" for p in ("com", "lpt") for n in range(10)})
_MODULE = r"^[A-Za-z_][A-Za-z0-9_]*(?:\.[A-Za-z_][A-Za-z0-9_]*)*$"
_SECRET_NAME = r"^[A-Z][A-Z0-9_]{1,63}$"
_TOOL_NAME = r"^[A-Za-z0-9_.-]{1,64}$"
_SECRET_VALUE_KEYS = frozenset({"value", "default", "secret"})


@total_ordering
@dataclass(frozen=True, eq=False)
class SemVer:
    """A semantic version with semver §11 precedence (build metadata is kept but ignored for ordering)."""

    major: int
    minor: int
    patch: int
    prerelease: tuple[str, ...] = ()
    build: str = ""

    @classmethod
    def parse(cls, text: str) -> SemVer:
        match = _SEMVER.match(text)
        if not match:
            raise ValueError(f"{text!r} is not a semantic version (MAJOR.MINOR.PATCH, e.g. 1.2.0)")
        major, minor, patch, pre, build = match.groups()
        return cls(int(major), int(minor), int(patch), tuple(pre.split(".")) if pre else (), build or "")

    def release(self) -> SemVer:
        return SemVer(self.major, self.minor, self.patch)

    def _key(self) -> tuple[Any, ...]:
        # A release ranks above its pre-releases; numeric identifiers rank below alphanumeric ones.
        pre = tuple((0, int(part), "") if part.isdigit() else (1, 0, part) for part in self.prerelease)
        return (self.major, self.minor, self.patch, not self.prerelease, pre)

    def __eq__(self, other: object) -> bool:
        return isinstance(other, SemVer) and self._key() == other._key()

    def __lt__(self, other: SemVer) -> bool:
        return self._key() < other._key()

    def __hash__(self) -> int:
        return hash(self._key())

    def __str__(self) -> str:
        text = f"{self.major}.{self.minor}.{self.patch}"
        if self.prerelease:
            text += "-" + ".".join(self.prerelease)
        return text + (f"+{self.build}" if self.build else "")


def _semver(value: str) -> str:
    SemVer.parse(value)
    return value


def _plain_release(value: str) -> str:
    version = SemVer.parse(value)
    if version.prerelease or version.build:
        raise ValueError("core versions are plain MAJOR.MINOR.PATCH (no -pre-release or +build)")
    return value


def validate_extension_id(value: str) -> str:
    """Returns `value` if it is a valid extension id; raises ValueError otherwise."""
    if not _ID.match(value):
        raise ValueError("id must be 3-64 characters of a-z, 0-9 and '-', starting and ending with a letter or digit")
    if value in _WINDOWS_DEVICES:
        raise ValueError(f"id {value!r} is a reserved device name on Windows")
    return value


def _not_blank(value: str) -> str:
    if not value.strip():
        raise ValueError("must not be blank")
    return value


def _relative_path(value: str) -> str:
    if "\\" in value:
        raise ValueError("use forward slashes in paths")
    if ":" in value or "\0" in value or any(part in ("", ".", "..") for part in value.split("/")):
        raise ValueError("paths must be relative to the extension folder and stay inside it (no '/', '..' or drive)")
    return value


def _js_module(value: str) -> str:
    if not value.endswith((".js", ".mjs")):
        raise ValueError("the UI module must be a prebuilt .js or .mjs file")
    return value


SemVerStr = Annotated[str, AfterValidator(_semver)]
CoreVersion = Annotated[str, AfterValidator(_plain_release)]
ExtensionId = Annotated[str, AfterValidator(validate_extension_id)]
Label = Annotated[str, Field(min_length=1, max_length=64), AfterValidator(_not_blank)]
RelativePath = Annotated[str, Field(min_length=1, max_length=255), AfterValidator(_relative_path)]
ToolName = Annotated[str, Field(pattern=_TOOL_NAME)]


class Permission(StrEnum):
    """Closed set (FINAL_PLAN §5). Adding one is a core change, never something an extension can invent."""

    FILES_READ = "files.read"
    FILES_WRITE = "files.write"
    GMAIL = "gmail"
    CALENDAR = "calendar"
    NETWORK = "network"
    SHELL = "shell"
    NOTIFICATIONS = "notifications"


class _Strict(BaseModel):
    model_config = ConfigDict(extra="forbid", frozen=True)


class CoreRange(_Strict):
    """Core versions this extension works with: `min` and `max` are both inclusive; no `max` = no upper bound."""

    min: CoreVersion
    max: CoreVersion | None = None

    @model_validator(mode="after")
    def _ordered(self) -> CoreRange:
        if self.max is not None and SemVer.parse(self.max) < SemVer.parse(self.min):
            raise ValueError(f"core.max {self.max} is lower than core.min {self.min}")
        return self

    def accepts(self, core: SemVer) -> bool:
        """Compares the release part only, so a 0.1.0 dev/pre-release core accepts `min: 0.1.0`."""
        release = core.release()
        if release < SemVer.parse(self.min):
            return False
        return self.max is None or release <= SemVer.parse(self.max)

    def describe(self) -> str:
        return f">= {self.min}" + (f", <= {self.max}" if self.max else "")


class RequiredSecret(_Strict):
    """A secret the extension needs, by name only. Values live in the OS keychain, never in the manifest."""

    name: Annotated[str, Field(pattern=_SECRET_NAME)]
    description: str = Field(default="", max_length=200)

    @model_validator(mode="before")
    @classmethod
    def _no_values(cls, data: Any) -> Any:
        if isinstance(data, dict) and _SECRET_VALUE_KEYS & data.keys():
            raise ValueError("manifest.json lists secret names only; never put a secret value in it")
        return data


class PythonServer(_Strict):
    """MCP server run as `python -m <module>` with `<root>` on the path, in its own uv env built from `requirements`."""

    type: Literal["python"]
    module: Annotated[str, Field(pattern=_MODULE, max_length=128)]
    root: RelativePath = "server"
    requirements: RelativePath = "server/requirements.txt"
    # "core": a built-in that runs on the core's own interpreter and packages, no uv env (D-46, SPEC-P2.4)
    runtime: Literal["isolated", "core"] = "isolated"

    @property
    def uses_core_runtime(self) -> bool:
        return self.runtime == "core"

    def module_candidates(self) -> tuple[str, str]:
        """Relative paths that can satisfy `python -m module`: a module file or a package with `__main__.py`."""
        base = f"{self.root}/{self.module.replace('.', '/')}"
        return f"{base}.py", f"{base}/__main__.py"


class ExecutableServer(_Strict):
    """MCP server shipped as a native executable. Always full trust: the core can't see what it runs."""

    type: Literal["executable"]
    path: RelativePath


class UiEntry(_Strict):
    module: Annotated[RelativePath, AfterValidator(_js_module)]
    slot: Literal["panel", "radial"]


Server = Annotated[PythonServer | ExecutableServer, Field(discriminator="type")]


def _unique(values: tuple[Any, ...], what: str) -> None:
    seen: set[Any] = set()
    for value in values:
        if value in seen:
            raise ValueError(f"{what} {value!s} is listed twice")
        seen.add(value)


class ExtensionManifest(_Strict):
    """The parsed `manifest.json`. Frozen: loaded manifests are cached and shared."""

    manifest_version: Literal[1]
    id: ExtensionId
    name: Label
    version: SemVerStr
    publisher: Label
    description: str = Field(default="", max_length=500)
    core: CoreRange
    permissions: tuple[Permission, ...] = ()
    secrets: tuple[RequiredSecret, ...] = ()
    server: Server
    ui: UiEntry | None = None
    read_only_tools: tuple[ToolName, ...] = ()  # a hint only: the core still pauses unless it can verify (P2.3)

    @model_validator(mode="after")
    def _no_duplicates(self) -> ExtensionManifest:
        _unique(self.permissions, "permission")
        _unique(tuple(secret.name for secret in self.secrets), "secret")
        _unique(self.read_only_tools, "read-only tool")
        return self

    @property
    def semver(self) -> SemVer:
        return SemVer.parse(self.version)

    @property
    def full_trust(self) -> bool:
        """Derived by the core, never declared: shell access or an opaque executable means nothing is contained."""
        return Permission.SHELL in self.permissions or isinstance(self.server, ExecutableServer)
