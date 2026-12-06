"""Tests for hardened XML loading, provenance, and xacro degradation."""

import sys
from pathlib import Path
from types import ModuleType
from xml.dom import minidom

import pytest
from lxml import etree

import urdfguard.loader as loader
from urdfguard.loader import (
    DocumentLoadError,
    ExpansionStatus,
    RuleReadiness,
    load_urdf,
)

FIXTURE = Path(__file__).parent / "fixtures" / "clean" / "minimal.urdf"


def test_loads_clean_fixture_with_line_and_path_index() -> None:
    document = load_urdf(FIXTURE)
    root = document.tree.getroot()
    link = root.find("link")

    assert root.sourceline == 2
    assert link is not None
    assert document.path_for(root) == "/robot"
    assert document.path_for(link) == "/robot/link[1]"
    assert document.path_for(root.findall("link")[1]) == "/robot/link[2]"
    assert document.expansion_status is ExpansionStatus.NOT_NEEDED
    assert document.rule_readiness(expansion_dependent=True) is RuleReadiness.READY


def test_rejects_doctype_before_entities_can_be_used(tmp_path: Path) -> None:
    secret = tmp_path / "secret.txt"
    secret.write_text("must not be read", encoding="utf-8")
    source = tmp_path / "hostile.urdf"
    source.write_text(
        f'<!DOCTYPE robot [<!ENTITY leak SYSTEM "{secret.as_uri()}">]>\n'
        '<robot name="plain"/>',
        encoding="utf-8",
    )

    with pytest.raises(DocumentLoadError, match="DOCTYPE declarations are not permitted"):
        load_urdf(source)


def test_external_entity_reference_is_not_resolved(tmp_path: Path) -> None:
    secret = tmp_path / "secret.txt"
    secret.write_text("must not be read", encoding="utf-8")
    source = tmp_path / "external-entity.urdf"
    source.write_text(
        f'<!DOCTYPE robot [<!ENTITY leak SYSTEM "{secret.as_uri()}">]><robot name="&leak;"/>',
        encoding="utf-8",
    )

    with pytest.raises(DocumentLoadError, match="external entity|DOCTYPE declarations"):
        load_urdf(source)


def test_rejects_non_robot_xml(tmp_path: Path) -> None:
    source = tmp_path / "not-urdf.xml"
    source.write_text("<catalog><entry/></catalog>", encoding="utf-8")

    with pytest.raises(DocumentLoadError, match="root element is not <robot>"):
        load_urdf(source)


def test_reports_malformed_xml_as_input_error(tmp_path: Path) -> None:
    source = tmp_path / "truncated.urdf"
    source.write_text("<robot>", encoding="utf-8")

    with pytest.raises(DocumentLoadError, match="cannot parse XML input"):
        load_urdf(source)


def test_xacro_extension_uses_degraded_literal_expander(
    tmp_path: Path, monkeypatch: pytest.MonkeyPatch
) -> None:
    monkeypatch.setattr(loader, "_try_full_xacro", lambda tree: (None, None))
    source = tmp_path / "arm.urdf.xacro"
    source.write_text(
        '<robot xmlns:xacro="http://www.ros.org/wiki/xacro" name="arm">'
        '<xacro:arg name="tip" default="tool"/>'
        '<xacro:property name="prefix" value="forearm"/>'
        '<link name="${prefix}_$(arg tip)"/>'
        "</robot>",
        encoding="utf-8",
    )

    document = load_urdf(source)
    link = document.tree.getroot().find("link")

    assert document.xacro_detected
    assert document.expansion_status is ExpansionStatus.DEGRADED
    assert link is not None and link.get("name") == "forearm_tool"
    assert document.rule_readiness(expansion_dependent=True) is RuleReadiness.SKIPPED
    assert document.rule_readiness(expansion_dependent=False) is RuleReadiness.READY
    assert any("must be skipped" in diagnostic for diagnostic in document.diagnostics)


def test_xacro_namespace_is_detected_without_xacro_extension(
    tmp_path: Path, monkeypatch: pytest.MonkeyPatch
) -> None:
    monkeypatch.setattr(loader, "_try_full_xacro", lambda tree: (None, None))
    source = tmp_path / "robot.urdf"
    source.write_text(
        '<robot xmlns:xacro="http://www.ros.org/wiki/xacro">'
        '<xacro:property name="name" value="arm"/><link name="${name}"/>'
        "</robot>",
        encoding="utf-8",
    )

    document = load_urdf(source)

    assert document.xacro_detected
    assert document.expansion_status is ExpansionStatus.DEGRADED


def test_optional_xacro_processor_receives_dom_and_marks_full_expansion(
    tmp_path: Path, monkeypatch: pytest.MonkeyPatch
) -> None:
    processor = ModuleType("xacro")

    def process_doc(document: minidom.Document) -> None:
        assert document.documentElement.tagName == "robot"
        document.documentElement.setAttribute("expanded", "yes")

    processor.process_doc = process_doc  # type: ignore[attr-defined]
    monkeypatch.setitem(sys.modules, "xacro", processor)
    source = tmp_path / "robot.xacro"
    source.write_text('<robot name="sample"/>', encoding="utf-8")

    document = load_urdf(source)

    assert document.expansion_status is ExpansionStatus.FULL
    assert document.tree.getroot().get("expanded") == "yes"
    assert document.rule_readiness(expansion_dependent=True) is RuleReadiness.READY


def test_unknown_xacro_construct_stays_degraded_and_unexpanded(
    tmp_path: Path, monkeypatch: pytest.MonkeyPatch
) -> None:
    monkeypatch.setattr(loader, "_try_full_xacro", lambda tree: (None, None))
    source = tmp_path / "macro.xacro"
    source.write_text(
        '<robot xmlns:xacro="http://www.ros.org/wiki/xacro">'
        '<xacro:macro name="wheel" params="name"><link name="${name}"/>'
        "</xacro:macro></robot>",
        encoding="utf-8",
    )

    document = load_urdf(source)
    macro = document.tree.getroot()[0]

    assert document.expansion_status is ExpansionStatus.DEGRADED
    assert etree.QName(macro).localname == "macro"
    assert document.rule_readiness(expansion_dependent=True) is RuleReadiness.SKIPPED
    assert any("xacro:macro" in diagnostic for diagnostic in document.diagnostics)


def test_missing_input_has_a_located_loader_error(tmp_path: Path) -> None:
    with pytest.raises(DocumentLoadError, match="cannot parse XML input"):
        load_urdf(tmp_path / "missing.urdf")
