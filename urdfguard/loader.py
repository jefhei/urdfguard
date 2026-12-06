"""Secure URDF parsing, source provenance, and conservative xacro expansion."""

from __future__ import annotations

import re
from collections import defaultdict
from collections.abc import Mapping
from dataclasses import dataclass
from enum import StrEnum
from pathlib import Path
from xml.dom import minidom

from lxml import etree

XACRO_NAMESPACE = "http://www.ros.org/wiki/xacro"
_XACRO = f"{{{XACRO_NAMESPACE}}}"
_PROPERTY_RE = re.compile(r"\$\{([A-Za-z_][A-Za-z0-9_]*)\}")
_ARGUMENT_RE = re.compile(r"\$\(arg\s+([A-Za-z_][A-Za-z0-9_]*)\)")
_SUBSTITUTION_RE = re.compile(r"\$\([^)]+\)")


class DocumentLoadError(ValueError):
    """Raised when an input cannot safely be loaded as a URDF document."""


class ExpansionStatus(StrEnum):
    """How completely a xacro input was expanded."""

    NOT_NEEDED = "not_needed"
    FULL = "full"
    DEGRADED = "degraded"


class RuleReadiness(StrEnum):
    """Whether an expansion-dependent rule has valid input to evaluate."""

    READY = "ready"
    SKIPPED = "skipped"


@dataclass(frozen=True)
class LoadedDocument:
    """A parsed robot document with source locations and expansion metadata."""

    tree: etree._ElementTree
    source: Path
    element_paths: Mapping[etree._Element, str]
    xacro_detected: bool
    expansion_status: ExpansionStatus
    diagnostics: tuple[str, ...] = ()

    def path_for(self, element: etree._Element) -> str | None:
        """Return the stable XML path assigned to an element, if it is indexed."""
        return self.element_paths.get(element)

    def rule_readiness(self, *, expansion_dependent: bool) -> RuleReadiness:
        """Never let an expansion-dependent rule pass on degraded xacro input."""
        if (
            expansion_dependent
            and self.xacro_detected
            and self.expansion_status is not ExpansionStatus.FULL
        ):
            return RuleReadiness.SKIPPED
        return RuleReadiness.READY


def load_urdf(path: str | Path) -> LoadedDocument:
    """Parse a URDF or xacro file with external entity/network access disabled.

    When the optional ``xacro`` package is unavailable, a built-in subset expands
    literal properties and arguments. That subset is always marked degraded so
    consumers can skip rules that require complete macro expansion.
    """
    source = Path(path)
    parser = etree.XMLParser(
        resolve_entities=False,
        no_network=True,
        load_dtd=False,
        dtd_validation=False,
        recover=False,
        huge_tree=False,
        remove_comments=False,
        strip_cdata=False,
        collect_ids=False,
    )
    try:
        tree = etree.parse(str(source), parser)
    except (OSError, etree.XMLSyntaxError, ValueError) as exc:
        raise DocumentLoadError(f"cannot parse XML input {source}: {exc}") from exc

    if tree.docinfo.doctype:
        raise DocumentLoadError(f"DOCTYPE declarations are not permitted: {source}")

    root = tree.getroot()
    if etree.QName(root).localname != "robot":
        raise DocumentLoadError(f"input is XML but its root element is not <robot>: {source}")

    xacro_detected = _is_xacro(source, root)
    expansion_status = ExpansionStatus.NOT_NEEDED
    diagnostics: tuple[str, ...] = ()
    if xacro_detected:
        expanded, processor_diagnostic = _try_full_xacro(tree)
        if expanded is not None:
            tree = expanded
            expansion_status = ExpansionStatus.FULL
        else:
            tree, fallback_diagnostics = _expand_builtin_subset(tree)
            expansion_status = ExpansionStatus.DEGRADED
            diagnostics = fallback_diagnostics
            if processor_diagnostic:
                diagnostics = (processor_diagnostic, *diagnostics)

    expanded_root = tree.getroot()
    if etree.QName(expanded_root).localname != "robot":
        raise DocumentLoadError(f"xacro expansion did not produce a <robot> root: {source}")

    return LoadedDocument(
        tree=tree,
        source=source,
        element_paths=_build_element_paths(expanded_root),
        xacro_detected=xacro_detected,
        expansion_status=expansion_status,
        diagnostics=diagnostics,
    )


def _is_xacro(source: Path, root: etree._Element) -> bool:
    if source.name.lower().endswith(".xacro"):
        return True
    return any(
        isinstance(element.tag, str) and etree.QName(element).namespace == XACRO_NAMESPACE
        for element in root.iter()
    )


def _try_full_xacro(
    tree: etree._ElementTree,
) -> tuple[etree._ElementTree | None, str | None]:
    """Use the optional xacro package without reparsing the source file."""
    try:
        import xacro
    except ImportError:
        return None, None

    serialized_source = etree.tostring(tree, encoding="utf-8")
    candidate = minidom.parseString(serialized_source)
    try:
        processed = xacro.process_doc(candidate)
        if processed is not None:
            candidate = processed
        expanded_parser = etree.XMLParser(
            resolve_entities=False,
            no_network=True,
            load_dtd=False,
            recover=False,
            huge_tree=False,
            remove_comments=False,
            collect_ids=False,
        )
        expanded_root = etree.fromstring(candidate.toxml(encoding="utf-8"), expanded_parser)
    except Exception as exc:  # xacro exposes several processor-specific exception types.
        return None, f"full xacro expansion unavailable ({type(exc).__name__}); using degraded mode"
    return etree.ElementTree(expanded_root), None


def _expand_builtin_subset(
    tree: etree._ElementTree,
) -> tuple[etree._ElementTree, tuple[str, ...]]:
    """Expand only literal properties/arguments; never evaluate expressions."""
    root = tree.getroot()
    values: dict[str, str] = {}
    declarations: list[etree._Element] = []
    unsupported: list[str] = []

    for element in root.iter():
        if not isinstance(element.tag, str):
            continue
        if element.tag in (f"{_XACRO}property", f"{_XACRO}arg"):
            name = element.get("name")
            value = element.get("value", element.get("default"))
            if (
                name
                and value is not None
                and not _PROPERTY_RE.search(value)
                and not _SUBSTITUTION_RE.search(value)
            ):
                values[name] = value
                declarations.append(element)
            else:
                unsupported.append(f"non-literal xacro:{etree.QName(element).localname}")
        elif etree.QName(element).namespace == XACRO_NAMESPACE:
            unsupported.append(f"xacro:{etree.QName(element).localname}")

    unresolved = False

    def substitute(value: str) -> str:
        nonlocal unresolved

        def replace_property(match: re.Match[str]) -> str:
            nonlocal unresolved
            replacement = values.get(match.group(1))
            if replacement is None:
                unresolved = True
                return match.group(0)
            return replacement

        def replace_argument(match: re.Match[str]) -> str:
            nonlocal unresolved
            replacement = values.get(match.group(1))
            if replacement is None:
                unresolved = True
                return match.group(0)
            return replacement

        result = _PROPERTY_RE.sub(replace_property, value)
        result = _ARGUMENT_RE.sub(replace_argument, result)
        if _SUBSTITUTION_RE.search(result):
            unresolved = True
        return result

    for element in root.iter():
        if not isinstance(element.tag, str):
            continue
        for attribute, value in tuple(element.attrib.items()):
            element.set(attribute, substitute(value))
        if element.text:
            element.text = substitute(element.text)
        if element.tail:
            element.tail = substitute(element.tail)

    for declaration in declarations:
        parent = declaration.getparent()
        if parent is not None:
            parent.remove(declaration)

    details = [
        "built-in xacro expander supports literal xacro:property/xacro:arg declarations "
        "and simple substitutions only"
    ]
    if unsupported:
        details.append("unexpanded constructs: " + ", ".join(sorted(set(unsupported))))
    if unresolved:
        details.append("one or more substitutions could not be resolved")
    details.append("expansion-dependent rules must be skipped in degraded mode")
    return tree, tuple(details)


def _build_element_paths(root: etree._Element) -> dict[etree._Element, str]:
    """Index elements with deterministic same-tag sibling positions."""
    paths: dict[etree._Element, str] = {}
    root_name = etree.QName(root).localname
    paths[root] = f"/{root_name}"
    stack = [root]

    while stack:
        parent = stack.pop()
        counts: defaultdict[str, int] = defaultdict(int)
        children = [child for child in parent if isinstance(child.tag, str)]
        for child in children:
            tag = child.tag
            counts[tag] += 1
            child_name = etree.QName(child).localname
            paths[child] = f"{paths[parent]}/{child_name}[{counts[tag]}]"
        stack.extend(reversed(children))

    return paths
