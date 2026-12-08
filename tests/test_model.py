"""Tests for typed URDF models and attribute provenance."""

from collections.abc import Iterator
from pathlib import Path

from urdfguard.loader import load_urdf
from urdfguard.model import Geometry, Joint, Link, Robot, XmlElement, build_robot

FIXTURE = Path(__file__).parent / "fixtures" / "clean" / "minimal.urdf"


def _walk(element: XmlElement) -> Iterator[XmlElement]:
    yield element
    for child in element.children:
        yield from _walk(child)


def test_builds_typed_robot_with_attribute_level_provenance() -> None:
    document = load_urdf(FIXTURE)
    robot = build_robot(document)

    assert isinstance(robot, Robot)
    assert robot.source == FIXTURE
    assert robot.name is not None and robot.name.value == "minimal"
    assert robot.name.loc.file == FIXTURE
    assert robot.name.loc.line == 2
    assert robot.name.loc.path == "/robot"
    assert robot.name.loc.attribute == "name"
    assert [link.name.value for link in robot.links if link.name is not None] == [
        "base_link",
        "tool_link",
    ]

    base = robot.links[0]
    assert isinstance(base, Link)
    assert base.inertial is not None
    assert base.inertial.mass_value is not None
    assert base.inertial.mass_value.value == "1.0"
    assert base.inertial.mass_value.loc.line == 5
    assert base.inertial.mass_value.loc.path == "/robot/link[1]/inertial[1]/mass[1]"
    assert len(base.collisions) == 1
    geometry = base.collisions[0]
    assert isinstance(geometry, Geometry)
    assert geometry.kind == "box"
    assert geometry.attributes["size"].value == "0.2 0.2 0.2"
    assert geometry.attributes["size"].loc.line == 9

    joint = robot.joints[0]
    assert isinstance(joint, Joint)
    assert joint.parent is not None and joint.parent.value == "base_link"
    assert joint.parent.loc.attribute == "link"
    assert joint.parent.loc.path == "/robot/joint[1]/parent[1]"
    assert joint.child is not None and joint.child.value == "tool_link"
    assert joint.joint_type is not None and joint.joint_type.value == "fixed"
    assert joint.origin is not None
    assert joint.origin.xyz is not None and joint.origin.xyz.value == "0 0 0.15"
    assert joint.origin.xyz.loc.line == 24


def test_generic_model_retains_provenance_for_every_document_attribute() -> None:
    document = load_urdf(FIXTURE)
    robot = build_robot(document)
    modeled_attributes = [
        (element.path, name, ref.value, ref.loc)
        for element in _walk(robot.element)
        for name, ref in element.attributes.items()
    ]
    source_attributes = [
        (document.path_for(element), name, value)
        for element in document.tree.getroot().iter()
        if isinstance(element.tag, str)
        for name, value in element.attrib.items()
    ]

    assert [(path, name, value) for path, name, value, _ in modeled_attributes] == source_attributes
    assert all(
        loc.file == FIXTURE
        and loc.line is not None
        and loc.path == path
        and loc.attribute == name
        for path, name, _, loc in modeled_attributes
    )


def test_missing_optional_fields_remain_absent_not_synthesized(tmp_path: Path) -> None:
    source = tmp_path / "bare.urdf"
    source.write_text('<robot name="bare"><link/></robot>', encoding="utf-8")

    robot = build_robot(load_urdf(source))

    assert robot.name is not None and robot.name.value == "bare"
    assert robot.links[0].name is None
    assert robot.links[0].inertial is None
    assert robot.joints == ()
