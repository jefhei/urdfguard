"""Offline package and xacro substitution resolution for resource paths."""

from __future__ import annotations

import os
import re
import shlex
from collections.abc import Iterable, Mapping
from pathlib import Path
from types import MappingProxyType

from lxml import etree

type PackagePathInput = Iterable[str] | Mapping[str, str | Path]
_PACKAGE_NAME_RE = re.compile(r"[A-Za-z0-9][A-Za-z0-9_.-]*\Z")
_SUBSTITUTION_RE = re.compile(r"\$\((find|arg|env|optenv)\s+([^()]*)\)")
_ANY_SUBSTITUTION_RE = re.compile(r"\$\([^()]*\)")
_PACKAGE_URI_PREFIX = "package://"
_MAX_PACKAGE_MANIFEST_BYTES = 1024 * 1024


class ResolverError(ValueError):
    """Raised when a package or a substitution cannot be resolved safely."""


class UnresolvedPackageError(ResolverError):
    """A package name is unknown to the configured resolver."""

    def __init__(self, package: str) -> None:
        self.package = package
        super().__init__(
            f"unresolved package '{package}'; add --package-path "
            f"{package}=/absolute/path/to/{package}"
        )


class PackageResolver:
    """Resolve ROS package paths and common xacro substitutions without ROS.

    ``package_paths`` accepts repeatable CLI-style ``name=/absolute/path`` values
    or a mapping. Explicit entries take precedence over packages discovered below
    ``search_roots``. Discovery is deterministic and rejects ambiguous names.
    """

    def __init__(
        self,
        package_paths: PackagePathInput = (),
        search_roots: Iterable[str | Path] = (),
        *,
        args: Mapping[str, str] | None = None,
        environ: Mapping[str, str] | None = None,
    ) -> None:
        self._packages: dict[str, Path] = {}
        self._args = dict(args or {})
        self._environ = os.environ if environ is None else environ

        if isinstance(package_paths, Mapping):
            for name, path in package_paths.items():
                self._add_explicit(name, path)
        else:
            for entry in package_paths:
                self._add_cli_entry(entry)

        roots = tuple(self._configured_directory(root, "search root") for root in search_roots)
        self._discover(roots)

    @property
    def packages(self) -> Mapping[str, Path]:
        """Return an immutable view of known package roots."""
        return MappingProxyType(dict(self._packages))

    def resolve_text(self, value: str) -> str:
        """Expand supported ``$(...)`` substitutions in a resource string."""

        def substitute(match: re.Match[str]) -> str:
            kind = match.group(1)
            try:
                words = shlex.split(match.group(2))
            except ValueError as exc:
                raise ResolverError(f"malformed $({kind}) substitution: {exc}") from exc

            if kind == "find":
                if len(words) != 1:
                    raise ResolverError("$(find) expects exactly one package name")
                return str(self.package_root(words[0]))
            if kind == "arg":
                if len(words) != 1:
                    raise ResolverError("$(arg) expects exactly one argument name")
                try:
                    return self._args[words[0]]
                except KeyError as exc:
                    raise ResolverError(f"unresolved xacro argument '{words[0]}'") from exc
            if kind == "env":
                if len(words) != 1:
                    raise ResolverError("$(env) expects exactly one environment variable name")
                try:
                    return self._environ[words[0]]
                except KeyError as exc:
                    raise ResolverError(f"environment variable '{words[0]}' is not set") from exc

            if not words:
                raise ResolverError("$(optenv) expects a variable name and optional default")
            return self._environ.get(words[0], " ".join(words[1:]))

        resolved = _SUBSTITUTION_RE.sub(substitute, value)
        unsupported = _ANY_SUBSTITUTION_RE.search(resolved)
        if unsupported is not None:
            raise ResolverError(f"unsupported substitution '{unsupported.group(0)}'")
        return resolved

    def resolve_path(self, value: str, *, base_dir: str | Path | None = None) -> Path:
        """Resolve a package URI or local path after expanding substitutions."""
        expanded = self.resolve_text(value)
        if expanded.startswith(_PACKAGE_URI_PREFIX):
            package_and_path = expanded[len(_PACKAGE_URI_PREFIX) :]
            package, separator, relative = package_and_path.partition("/")
            if not package or package in {".", ".."}:
                raise ResolverError(f"invalid package URI '{expanded}'")
            root = self.package_root(package)
            relative_path = Path(relative if separator else ".")
            if relative_path.is_absolute():
                raise ResolverError(f"package URI path must be relative: '{expanded}'")
            resolved = (root / relative_path).resolve()
            if not resolved.is_relative_to(root):
                raise ResolverError(f"package URI escapes package '{package}': '{expanded}'")
            return resolved

        path = Path(expanded).expanduser()
        if not path.is_absolute():
            parent = Path(base_dir).expanduser() if base_dir is not None else Path.cwd()
            path = parent / path
        return path.resolve()

    def package_root(self, package: str) -> Path:
        """Return the configured root for a package or raise an actionable error."""
        try:
            return self._packages[package]
        except KeyError as exc:
            raise UnresolvedPackageError(package) from exc

    def _add_cli_entry(self, entry: str) -> None:
        name, separator, raw_path = entry.partition("=")
        if not separator or not raw_path:
            raise ResolverError(
                f"invalid --package-path '{entry}'; expected name=/absolute/path"
            )
        self._add_explicit(name, raw_path)

    def _add_explicit(self, name: str, raw_path: str | Path) -> None:
        if not _PACKAGE_NAME_RE.fullmatch(name):
            raise ResolverError(f"invalid package name '{name}' in --package-path")
        path = Path(raw_path).expanduser()
        if not path.is_absolute():
            raise ResolverError(f"--package-path for '{name}' must be absolute: '{raw_path}'")
        directory = self._configured_directory(path, f"package '{name}'")
        previous = self._packages.get(name)
        if previous is not None and previous != directory:
            raise ResolverError(f"package '{name}' was configured more than once")
        self._packages[name] = directory

    @staticmethod
    def _configured_directory(raw_path: str | Path, label: str) -> Path:
        path = Path(raw_path).expanduser().resolve()
        if not path.is_dir():
            raise ResolverError(f"{label} is not a directory: '{raw_path}'")
        return path

    def _discover(self, roots: tuple[Path, ...]) -> None:
        discovered: dict[str, Path] = {}
        for root in roots:
            for manifest in sorted(root.rglob("package.xml")):
                if not manifest.is_file():
                    continue
                package = _package_name_from_manifest(manifest)
                if package is None or package in self._packages:
                    continue
                package_root = manifest.parent.resolve()
                previous = discovered.get(package)
                if previous is not None and previous != package_root:
                    raise ResolverError(
                        f"package '{package}' was discovered in both '{previous}' "
                        f"and '{package_root}'; configure one with --package-path"
                    )
                discovered[package] = package_root
        self._packages.update(discovered)


def _package_name_from_manifest(manifest: Path) -> str | None:
    """Read a bounded package.xml without DTD, entity, or network processing."""
    try:
        with manifest.open("rb") as stream:
            content = stream.read(_MAX_PACKAGE_MANIFEST_BYTES + 1)
        if len(content) > _MAX_PACKAGE_MANIFEST_BYTES:
            return None
        parser = etree.XMLParser(
            resolve_entities=False,
            no_network=True,
            load_dtd=False,
            dtd_validation=False,
            recover=False,
            huge_tree=False,
            collect_ids=False,
        )
        root = etree.fromstring(content, parser)
    except (OSError, etree.XMLSyntaxError, ValueError):
        return None
    if root.getroottree().docinfo.doctype or etree.QName(root).localname != "package":
        return None
    name_element = next(
        (
            child
            for child in root
            if isinstance(child.tag, str) and etree.QName(child).localname == "name"
        ),
        None,
    )
    if name_element is None or not name_element.text:
        return None
    name = name_element.text.strip()
    return name if _PACKAGE_NAME_RE.fullmatch(name) else None
