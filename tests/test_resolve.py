"""Tests for package lookup and xacro substitution resolution."""

from pathlib import Path

import pytest

from urdfguard.resolve import PackageResolver, ResolverError, UnresolvedPackageError


def _package(directory: Path, name: str) -> Path:
    directory.mkdir(parents=True)
    (directory / "package.xml").write_text(
        f"<package><name>{name}</name><version>0.1.0</version></package>",
        encoding="utf-8",
    )
    return directory


def test_repeated_package_paths_resolve_package_uri_and_find(tmp_path: Path) -> None:
    first = _package(tmp_path / "first", "first_pkg")
    second = _package(tmp_path / "second", "second_pkg")
    resolver = PackageResolver(
        package_paths=[f"first_pkg={first}", f"second_pkg={second}"]
    )

    assert resolver.resolve_path("package://first_pkg/meshes/base.stl") == (
        first / "meshes" / "base.stl"
    )
    assert resolver.resolve_text("$(find second_pkg)/urdf/robot.urdf") == str(
        second / "urdf" / "robot.urdf"
    )
    assert resolver.packages["first_pkg"] == first


def test_search_root_discovers_package_manifests_recursively(tmp_path: Path) -> None:
    workspace = tmp_path / "workspace"
    package = _package(workspace / "src" / "arm_description", "arm_description")
    resolver = PackageResolver(search_roots=[workspace])

    assert resolver.package_root("arm_description") == package
    assert resolver.resolve_path("package://arm_description/meshes/link.stl") == (
        package / "meshes" / "link.stl"
    )


def test_explicit_package_path_overrides_discovered_package(tmp_path: Path) -> None:
    discovered = _package(tmp_path / "workspace" / "src" / "robot", "robot")
    explicit = _package(tmp_path / "overlay" / "robot", "robot")
    resolver = PackageResolver(
        package_paths=[f"robot={explicit}"], search_roots=[tmp_path / "workspace"]
    )

    assert discovered != explicit
    assert resolver.package_root("robot") == explicit


def test_duplicate_discovered_package_is_an_error(tmp_path: Path) -> None:
    workspace = tmp_path / "workspace"
    _package(workspace / "one" / "robot", "robot")
    _package(workspace / "two" / "robot", "robot")

    with pytest.raises(ResolverError, match="discovered in both"):
        PackageResolver(search_roots=[workspace])


def test_unresolved_package_names_package_and_exact_flag(tmp_path: Path) -> None:
    resolver = PackageResolver()

    with pytest.raises(UnresolvedPackageError) as error:
        resolver.resolve_path("package://missing_pkg/meshes/base.stl")

    assert error.value.package == "missing_pkg"
    assert str(error.value) == (
        "unresolved package 'missing_pkg'; add --package-path "
        "missing_pkg=/absolute/path/to/missing_pkg"
    )


def test_resolves_find_arg_env_and_optenv_substitutions(tmp_path: Path) -> None:
    package = _package(tmp_path / "robot", "robot")
    resolver = PackageResolver(
        package_paths={"robot": package},
        args={"robot_name": "test_bot"},
        environ={"ROBOT_PREFIX": "env_bot", "SET_VALUE": "present"},
    )

    assert resolver.resolve_text("$(find robot)/$(arg robot_name)") == str(
        package / "test_bot"
    )
    assert resolver.resolve_text("$(env SET_VALUE)") == "present"
    assert resolver.resolve_text("$(optenv SET_VALUE fallback)") == "present"
    assert resolver.resolve_text("$(optenv MISSING fallback value)") == "fallback value"
    assert resolver.resolve_text("$(optenv MISSING)") == ""
    assert resolver.resolve_text("$(env ROBOT_PREFIX)") == "env_bot"


def test_relative_resource_uses_base_directory(tmp_path: Path) -> None:
    resolver = PackageResolver()
    base = tmp_path / "description"

    assert resolver.resolve_path("../meshes/link.stl", base_dir=base) == (
        tmp_path / "meshes" / "link.stl"
    )


def test_rejects_package_uri_traversal(tmp_path: Path) -> None:
    package = _package(tmp_path / "robot", "robot")
    resolver = PackageResolver(package_paths={"robot": package})

    with pytest.raises(ResolverError, match="escapes package"):
        resolver.resolve_path("package://robot/../../outside.stl")


def test_ignores_malformed_and_doctype_package_manifests(tmp_path: Path) -> None:
    workspace = tmp_path / "workspace"
    malicious = workspace / "malicious"
    malicious.mkdir(parents=True)
    secret = tmp_path / "secret"
    secret.write_text("must not be read", encoding="utf-8")
    (malicious / "package.xml").write_text(
        f'<!DOCTYPE package [<!ENTITY name SYSTEM "{secret.as_uri()}">]>'
        "<package><name>&name;</name></package>",
        encoding="utf-8",
    )
    malformed = workspace / "malformed"
    malformed.mkdir()
    (malformed / "package.xml").write_text("<package>", encoding="utf-8")

    resolver = PackageResolver(search_roots=[workspace])

    assert resolver.packages == {}
    assert secret.read_text(encoding="utf-8") == "must not be read"


def test_invalid_configuration_and_substitutions_are_actionable(tmp_path: Path) -> None:
    with pytest.raises(ResolverError, match="expected name=/absolute/path"):
        PackageResolver(package_paths=["not-a-mapping"])
    with pytest.raises(ResolverError, match="must be absolute"):
        PackageResolver(package_paths=["robot=relative/path"])

    resolver = PackageResolver(args={})
    with pytest.raises(ResolverError, match="unresolved xacro argument 'missing'"):
        resolver.resolve_text("$(arg missing)")
    with pytest.raises(ResolverError, match="not set"):
        resolver.resolve_text("$(env MISSING)")
    with pytest.raises(ResolverError, match="unsupported substitution"):
        resolver.resolve_text("$(dirname /tmp)")
