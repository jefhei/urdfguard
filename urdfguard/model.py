"""Typed URDF model with raw-value references to XML source attributes."""

from __future__ import annotations

from collections.abc import Mapping
from dataclasses import dataclass
from pathlib import Path
from types import MappingProxyType

from lxml import etree

from urdfguard.loader import LoadedDocument


@dataclass(frozen=True)
class Loc:
    """Source location for one XML attribute."""

    file: Path
    line: int | None
    path: str
    attribute: str


@dataclass(frozen=True)
class Ref[T]:
    """A raw source value and the exact XML attribute that supplied it."""

    value: T
    loc: Loc


@dataclass(frozen=True)
class XmlElement:
    """Lossless element-level view used to retain attributes outside known URDF fields."""

    tag: str
    path: str
    line: int | None
    attributes: Mapping[str, Ref[str]]
    children: tuple[XmlElement, ...]
    text: str | None


@dataclass(frozen=True)
class Origin:
    """URDF origin element; values remain raw until validation rules consume them."""

    attributes: Mapping[str, Ref[str]]
    element: XmlElement

    @property
    def xyz(self) -> Ref[str] | None:
        """Return the source reference for ``xyz``, when present."""
        return self.attributes.get("xyz")

    @property
    def rpy(self) -> Ref[str] | None:
        """Return the source reference for ``rpy``, when present."""
        return self.attributes.get("rpy")


@dataclass(frozen=True)
class Geometry:
    """One URDF primitive or mesh under a visual/collision geometry element."""

    kind: str
    attributes: Mapping[str, Ref[str]]
    origin: Origin | None
    role: str
    element: XmlElement


@dataclass(frozen=True)
class Inertial:
    """Inertial block and its mass/tensor source attributes."""

    attributes: Mapping[str, Ref[str]]
    origin: Origin | None
    mass: XmlElement | None
    inertia: XmlElement | None
    element: XmlElement

    @property
    def mass_value(self) -> Ref[str] | None:
        """Return the ``mass/@value`` reference, if present."""
        return None if self.mass is None else self.mass.attributes.get("value")


@dataclass(frozen=True)
class Link:
    """A robot link with its inertial and geometry blocks."""

    name: Ref[str] | None
    attributes: Mapping[str, Ref[str]]
    inertial: Inertial | None
    visuals: tuple[Geometry, ...]
    collisions: tuple[Geometry, ...]
    element: XmlElement


@dataclass(frozen=True)
class Joint:
    """A robot joint and typed references to its common URDF fields."""

    name: Ref[str] | None
    joint_type: Ref[str] | None
    parent: Ref[str] | None
    child: Ref[str] | None
    attributes: Mapping[str, Ref[str]]
    origin: Origin | None
    axis: XmlElement | None
    limit: XmlElement | None
    mimic: XmlElement | None
    element: XmlElement


@dataclass(frozen=True)
class Robot:
    """Typed robot description retaining a reference for every XML attribute."""

    name: Ref[str] | None
    attributes: Mapping[str, Ref[str]]
    links: tuple[Link, ...]
    joints: tuple[Joint, ...]
    element: XmlElement
    source: Path


def build_robot(document: LoadedDocument) -> Robot:
    """Build the typed model from a safely loaded URDF/xacro document.

    Attribute values intentionally stay strings: structural and numeric rules
    need to diagnose malformed, absent, or non-finite values with their source
    locations rather than having model construction fail early.
    """
    root = document.tree.getroot()
    root_element = _build_xml_element(root, document)
    return Robot(
        name=root_element.attributes.get("name"),
        attributes=root_element.attributes,
        links=tuple(_build_link(element, document) for element in _children(root, "link")),
        joints=tuple(_build_joint(element, document) for element in _children(root, "joint")),
        element=root_element,
        source=document.source,
    )


def _build_link(element: etree._Element, document: LoadedDocument) -> Link:
    xml_element = _build_xml_element(element, document)
    inertial_element = _first_child(element, "inertial")
    return Link(
        name=xml_element.attributes.get("name"),
        attributes=xml_element.attributes,
        inertial=(
            _build_inertial(inertial_element, document) if inertial_element is not None else None
        ),
        visuals=tuple(
            geometry
            for visual in _children(element, "visual")
            for geometry in _build_geometries(visual, "visual", document)
        ),
        collisions=tuple(
            geometry
            for collision in _children(element, "collision")
            for geometry in _build_geometries(collision, "collision", document)
        ),
        element=xml_element,
    )


def _build_inertial(element: etree._Element, document: LoadedDocument) -> Inertial:
    xml_element = _build_xml_element(element, document)
    origin_element = _first_child(element, "origin")
    mass = _first_child(element, "mass")
    inertia = _first_child(element, "inertia")
    return Inertial(
        attributes=xml_element.attributes,
        origin=_build_origin(origin_element, document) if origin_element is not None else None,
        mass=_build_xml_element(mass, document) if mass is not None else None,
        inertia=_build_xml_element(inertia, document) if inertia is not None else None,
        element=xml_element,
    )


def _build_geometries(
    visual_or_collision: etree._Element,
    role: str,
    document: LoadedDocument,
) -> tuple[Geometry, ...]:
    container = _first_child(visual_or_collision, "geometry")
    if container is None:
        return ()
    origin_element = _first_child(visual_or_collision, "origin")
    origin = _build_origin(origin_element, document) if origin_element is not None else None
    result: list[Geometry] = []
    for shape in _element_children(container):
        xml_element = _build_xml_element(shape, document)
        result.append(
            Geometry(
                kind=etree.QName(shape).localname,
                attributes=xml_element.attributes,
                origin=origin,
                role=role,
                element=xml_element,
            )
        )
    return tuple(result)


def _build_joint(element: etree._Element, document: LoadedDocument) -> Joint:
    xml_element = _build_xml_element(element, document)
    parent_element = _first_child(element, "parent")
    child_element = _first_child(element, "child")
    origin_element = _first_child(element, "origin")
    axis = _first_child(element, "axis")
    limit = _first_child(element, "limit")
    mimic = _first_child(element, "mimic")
    return Joint(
        name=xml_element.attributes.get("name"),
        joint_type=xml_element.attributes.get("type"),
        parent=(
            _build_xml_element(parent_element, document).attributes.get("link")
            if parent_element is not None
            else None
        ),
        child=(
            _build_xml_element(child_element, document).attributes.get("link")
            if child_element is not None
            else None
        ),
        attributes=xml_element.attributes,
        origin=_build_origin(origin_element, document) if origin_element is not None else None,
        axis=_build_xml_element(axis, document) if axis is not None else None,
        limit=_build_xml_element(limit, document) if limit is not None else None,
        mimic=_build_xml_element(mimic, document) if mimic is not None else None,
        element=xml_element,
    )


def _build_origin(element: etree._Element, document: LoadedDocument) -> Origin:
    xml_element = _build_xml_element(element, document)
    return Origin(attributes=xml_element.attributes, element=xml_element)


def _build_xml_element(element: etree._Element, document: LoadedDocument) -> XmlElement:
    path = document.path_for(element)
    if path is None:
        raise ValueError("loaded document is missing an element path")
    attributes = {
        name: Ref(
            value=value,
            loc=Loc(
                file=document.source,
                line=element.sourceline,
                path=path,
                attribute=name,
            ),
        )
        for name, value in element.attrib.items()
    }
    children = tuple(_build_xml_element(child, document) for child in _element_children(element))
    return XmlElement(
        tag=etree.QName(element).localname,
        path=path,
        line=element.sourceline,
        attributes=MappingProxyType(attributes),
        children=children,
        text=element.text,
    )


def _children(element: etree._Element, tag: str) -> tuple[etree._Element, ...]:
    return tuple(
        child for child in _element_children(element) if etree.QName(child).localname == tag
    )


def _first_child(element: etree._Element, tag: str) -> etree._Element | None:
    return next(iter(_children(element, tag)), None)


def _element_children(element: etree._Element) -> tuple[etree._Element, ...]:
    return tuple(child for child in element if isinstance(child.tag, str))
