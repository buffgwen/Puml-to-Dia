#!/usr/bin/env python3
# SPDX-License-Identifier: GPL-3.0-only
"""Convert a practical subset of PlantUML class diagrams to editable Dia files."""

from __future__ import annotations

import argparse
import re
import sys
import xml.etree.ElementTree as ET
from collections import defaultdict, deque
from dataclasses import dataclass, field
from pathlib import Path

DIA_NS = "http://www.lysator.liu.se/~alla/dia/"
ET.register_namespace("dia", DIA_NS)

VISIBILITY = {"+": 0, "-": 1, "#": 2, "~": 3}
RELATION_RE = re.compile(
    r'^\s*(?P<left>[\w.$]+)\s*(?P<left_mult>"[^"]+")?\s*'
    r'(?P<arrow><\|--|<\.\.|<--|\.\.>|-->|o--|\*--|--|\.\.)\s*'
    r'(?P<right_mult>"[^"]+")?\s*(?P<right>[\w.$<>]+)'
    r'(?:\s*:\s*(?P<label>.*))?\s*$'
)
CLASS_RE = re.compile(
    r"^\s*class\s+([\w.$]+)(?:\s*\{\s*\}|(?P<opening>\s*\{))?\s*$"
)


@dataclass
class Member:
    name: str
    type_name: str = ""
    visibility: int = 0
    parameters: list[Member] = field(default_factory=list)


@dataclass
class DiagramClass:
    name: str
    attributes: list[Member] = field(default_factory=list)
    operations: list[Member] = field(default_factory=list)
    external: bool = False


@dataclass
class Relation:
    source: str
    target: str
    arrow: str
    source_multiplicity: str = ""
    target_multiplicity: str = ""
    label: str = ""


@dataclass
class Diagram:
    classes: dict[str, DiagramClass] = field(default_factory=dict)
    relations: list[Relation] = field(default_factory=list)


def _layout_endpoints(relation: Relation) -> tuple[str, str]:
    if relation.arrow in ("<--", "<.."):
        return relation.target, relation.source
    return relation.source, relation.target


def _split_parameters(text: str) -> list[str]:
    """Split comma-separated parameters without breaking generic type arguments."""
    parts: list[str] = []
    start = depth = 0
    for index, character in enumerate(text):
        if character == "<":
            depth += 1
        elif character == ">":
            depth = max(0, depth - 1)
        elif character == "," and depth == 0:
            parts.append(text[start:index].strip())
            start = index + 1
    tail = text[start:].strip()
    if tail:
        parts.append(tail)
    return parts


def _parse_member(line: str, line_number: int) -> tuple[str, Member]:
    visibility = 0
    if line[0] in VISIBILITY:
        visibility = VISIBILITY[line[0]]
        line = line[1:].strip()

    operation = re.fullmatch(r"([\w.$]+)\((.*)\)(?:\s*:\s*(.+))?", line)
    if operation:
        parameters = []
        for parameter in _split_parameters(operation.group(2)):
            if ":" in parameter:
                name, type_name = parameter.split(":", 1)
            else:
                name, type_name = parameter, ""
            parameters.append(Member(name.strip(), type_name.strip()))
        return "operation", Member(
            operation.group(1),
            (operation.group(3) or "").strip(),
            visibility,
            parameters,
        )

    if ":" in line:
        name, type_name = line.split(":", 1)
        return "attribute", Member(name.strip(), type_name.strip(), visibility)

    if re.fullmatch(r"[\w.$]+", line):
        return "attribute", Member(line, visibility=visibility)

    raise ValueError(f"line {line_number}: unsupported class member: {line}")


def parse_plantuml(text: str) -> Diagram:
    """Read class declarations and relationships from a PlantUML class diagram."""
    diagram = Diagram()
    current_class: DiagramClass | None = None
    started = ended = False
    outside_lines: list[tuple[int, str]] = []

    for line_number, raw_line in enumerate(text.splitlines(), start=1):
        line = raw_line.strip()
        if not line or line.startswith("'") or line.startswith("//"):
            continue
        if line == "@startuml":
            if started or ended:
                raise ValueError(f"line {line_number}: unexpected @startuml marker")
            started = True
            continue
        if line == "@enduml":
            if not started or ended:
                raise ValueError(f"line {line_number}: unexpected @enduml marker")
            ended = True
            continue
        if not started or ended:
            outside_lines.append((line_number, line))
            continue
        if line.startswith("skinparam ") or line.startswith("title "):
            continue
        if line.startswith("package ") or line.startswith("namespace "):
            continue

        class_match = CLASS_RE.fullmatch(line)
        if class_match:
            name = class_match.group(1)
            diagram_class = diagram.classes.setdefault(name, DiagramClass(name))
            diagram_class.external = False
            current_class = diagram_class if class_match.group("opening") else None
            continue

        if line == "}":
            current_class = None
            continue

        if current_class is not None:
            kind, member = _parse_member(line, line_number)
            target = current_class.operations if kind == "operation" else current_class.attributes
            target.append(member)
            continue

        relation_match = RELATION_RE.fullmatch(line)
        if relation_match:
            relation = Relation(
                source=relation_match.group("left"),
                target=relation_match.group("right"),
                arrow=relation_match.group("arrow"),
                source_multiplicity=(relation_match.group("left_mult") or "").strip('"'),
                target_multiplicity=(relation_match.group("right_mult") or "").strip('"'),
                label=(relation_match.group("label") or "").strip(),
            )
            diagram.relations.append(relation)
            for name in (relation.source, relation.target):
                diagram.classes.setdefault(name, DiagramClass(name, external=True))
            continue

        if line in ("{",) or line.startswith("hide ") or line.startswith("show "):
            continue
        raise ValueError(f"line {line_number}: unsupported PlantUML syntax: {line}")

    if not started or not ended:
        raise ValueError("input must include @startuml and @enduml")
    if outside_lines:
        line_number, line = outside_lines[0]
        raise ValueError(
            f"line {line_number}: content outside @startuml and @enduml: {line}"
        )
    if not diagram.classes:
        raise ValueError("no classes found in input")
    return diagram


def _tag(name: str) -> str:
    return f"{{{DIA_NS}}}{name}"


def _attribute(parent: ET.Element, name: str) -> ET.Element:
    return ET.SubElement(parent, _tag("attribute"), {"name": name})


def _dia_string(parent: ET.Element, name: str, value: str) -> ET.Element:
    item = ET.SubElement(parent, _tag("attribute"), {"name": name})
    ET.SubElement(item, _tag("string")).text = f"#{value}#" if value else "##"
    return item


def _dia_scalar(parent: ET.Element, name: str, child: str, value: str) -> ET.Element:
    item = ET.SubElement(parent, _tag("attribute"), {"name": name})
    ET.SubElement(item, _tag(child), {"val": str(value)})
    return item


def _composite(parent: ET.Element, kind: str) -> ET.Element:
    return ET.SubElement(parent, _tag("composite"), {"type": kind})


def _attribute_composite(parent: ET.Element, name: str, kind: str) -> ET.Element:
    attribute = ET.SubElement(parent, _tag("attribute"), {"name": name})
    return _composite(attribute, kind)


def _class_member(parent: ET.Element, member: Member, operation: bool = False) -> None:
    item = _composite(parent, "umloperation" if operation else "umlattribute")
    _dia_string(item, "name", member.name)
    if operation:
        _dia_string(item, "stereotype", "")
    _dia_string(item, "type", member.type_name)
    if not operation:
        _dia_string(item, "value", "")
    _dia_scalar(item, "visibility", "enum", str(member.visibility))
    _dia_string(item, "comment", "")
    if operation:
        _dia_scalar(item, "abstract", "boolean", "false")
        _dia_scalar(item, "inheritance_type", "enum", "0")
        _dia_scalar(item, "query", "boolean", "false")
    else:
        _dia_scalar(item, "abstract", "boolean", "false")
    _dia_scalar(item, "class_scope", "boolean", "false")

    if operation:
        parameters = ET.SubElement(item, _tag("attribute"), {"name": "parameters"})
        for parameter in member.parameters:
            param = _composite(parameters, "umlparameter")
            _dia_string(param, "name", parameter.name)
            _dia_string(param, "type", parameter.type_name)
            _dia_string(param, "value", "")
            _dia_string(param, "comment", "")
            _dia_scalar(param, "kind", "enum", "0")


def _add_point(parent: ET.Element, tag: str, x: float, y: float) -> None:
    ET.SubElement(parent, _tag(tag), {"val": f"{x:.3f},{y:.3f}"})


def _create_class_object(layer: ET.Element, diagram_class: DiagramClass, object_id: str,
                         x: float, y: float, width: float, height: float) -> None:
    obj = ET.SubElement(layer, _tag("object"), {
        "type": "UML - Class", "version": "0", "id": object_id
    })
    _add_point(_attribute(obj, "obj_pos"), "point", x, y)
    bounds = ET.SubElement(_attribute(obj, "obj_bb"), _tag("rectangle"), {
        "val": f"{x - 0.05:.3f},{y - 0.05:.3f};{x + width + 0.05:.3f},{y + height + 0.05:.3f}"
    })
    del bounds
    _add_point(_attribute(obj, "elem_corner"), "point", x, y)
    _dia_scalar(obj, "elem_width", "real", f"{width:.3f}")
    _dia_scalar(obj, "elem_height", "real", f"{height:.3f}")
    _dia_string(obj, "name", diagram_class.name)
    _dia_string(obj, "stereotype", "external" if diagram_class.external else "")
    _dia_string(obj, "comment", "")
    _dia_scalar(obj, "abstract", "boolean", "false")
    _dia_scalar(obj, "suppress_attributes", "boolean", "false")
    _dia_scalar(obj, "suppress_operations", "boolean", "false")
    _dia_scalar(obj, "visible_attributes", "boolean", "true")
    _dia_scalar(obj, "visible_operations", "boolean", "true")
    _dia_scalar(obj, "visible_comments", "boolean", "false")
    _dia_scalar(obj, "wrap_operations", "boolean", "true")
    _dia_scalar(obj, "wrap_after_char", "int", "38")
    _dia_scalar(obj, "comment_line_length", "int", "40")
    _dia_scalar(obj, "comment_tagging", "boolean", "false")
    _dia_scalar(obj, "line_width", "real", "0.100")
    _dia_scalar(obj, "line_color", "color", "#000000")
    _dia_scalar(obj, "fill_color", "color", "#ffffff")
    _dia_scalar(obj, "text_color", "color", "#000000")

    for name, family, style in (
        ("normal_font", "monospace", "0"),
        ("abstract_font", "monospace", "88"),
        ("polymorphic_font", "monospace", "8"),
        ("classname_font", "sans", "80"),
        ("abstract_classname_font", "sans", "88"),
        ("comment_font", "sans", "8"),
    ):
        font = ET.SubElement(_attribute(obj, name), _tag("font"), {
            "family": family, "style": style,
            "name": "Courier" if family == "monospace" else "Helvetica",
        })
    for name, value in (
        ("normal_font_height", "0.650"),
        ("polymorphic_font_height", "0.650"),
        ("abstract_font_height", "0.650"),
        ("classname_font_height", "0.800"),
        ("abstract_classname_font_height", "0.800"),
        ("comment_font_height", "0.600"),
    ):
        _dia_scalar(obj, name, "real", value)

    attributes = ET.SubElement(obj, _tag("attribute"), {"name": "attributes"})
    for member in diagram_class.attributes:
        _class_member(attributes, member)
    operations = ET.SubElement(obj, _tag("attribute"), {"name": "operations"})
    for member in diagram_class.operations:
        _class_member(operations, member, operation=True)
    _dia_scalar(obj, "template", "boolean", "false")
    ET.SubElement(obj, _tag("attribute"), {"name": "templates"})


def _create_relation_label(
    layer: ET.Element,
    object_id: str,
    text: str,
    x: float,
    y: float,
) -> None:
    width = max(1.0, len(text) * 0.33)
    obj = ET.SubElement(layer, _tag("object"), {
        "type": "Standard - Text", "version": "1", "id": object_id
    })
    _add_point(_attribute(obj, "obj_pos"), "point", x, y)
    ET.SubElement(_attribute(obj, "obj_bb"), _tag("rectangle"), {
        "val": f"{x:.3f},{y - 0.7:.3f};{x + width + 0.2:.3f},{y + 0.3:.3f}"
    })
    text_attribute = ET.SubElement(obj, _tag("attribute"), {"name": "text"})
    text_composite = _composite(text_attribute, "text")
    _dia_string(text_composite, "string", text)
    ET.SubElement(_attribute(text_composite, "font"), _tag("font"), {
        "family": "sans", "style": "0", "name": "Helvetica"
    })
    _dia_scalar(text_composite, "height", "real", "0.65")
    _add_point(_attribute(text_composite, "pos"), "point", x, y)
    _dia_scalar(text_composite, "color", "color", "#000000")
    _dia_scalar(text_composite, "alignment", "enum", "0")
    _dia_scalar(obj, "valign", "enum", "3")


def _label_rectangle(x: float, y: float, text: str) -> tuple[float, float, float, float]:
    width = max(1.0, len(text) * 0.33)
    return x, y - 0.7, x + width + 0.2, y + 0.3


def _rectangles_overlap(
    first: tuple[float, float, float, float],
    second: tuple[float, float, float, float],
) -> bool:
    return (
        first[0] < second[2]
        and first[2] > second[0]
        and first[1] < second[3]
        and first[3] > second[1]
    )


def _rectangle_intersects_route(
    rectangle: tuple[float, float, float, float],
    points: list[tuple[float, float]],
) -> bool:
    left, top, right, bottom = rectangle
    for start, end in zip(points, points[1:]):
        if abs(start[1] - end[1]) < 0.001:
            if (
                top <= start[1] <= bottom
                and max(left, min(start[0], end[0]))
                <= min(right, max(start[0], end[0]))
            ):
                return True
        elif (
            left <= start[0] <= right
            and max(top, min(start[1], end[1]))
            <= min(bottom, max(start[1], end[1]))
        ):
            return True
    return False


def _class_columns(
    boxes: dict[str, tuple[float, float, float, float]],
) -> tuple[dict[str, int], list[tuple[float, float]]]:
    ordered = sorted(
        (box[0], box[0] + box[2], name)
        for name, box in boxes.items()
    )
    columns: list[tuple[float, float]] = []
    class_columns: dict[str, int] = {}
    for left, right, name in ordered:
        if columns and left <= columns[-1][1] + 0.001:
            column_index = len(columns) - 1
            column_left, column_right = columns[column_index]
            columns[column_index] = (column_left, max(column_right, right))
        else:
            column_index = len(columns)
            columns.append((left, right))
        class_columns[name] = column_index
    return class_columns, columns


def _route_around_classes(
    start: tuple[float, float],
    end: tuple[float, float],
    source_column: int,
    target_column: int,
    columns: list[tuple[float, float]],
    boxes: dict[str, tuple[float, float, float, float]],
) -> tuple[list[tuple[float, float]], tuple[int, ...]]:
    if source_column < target_column:
        source_lane = columns[source_column][1] + 0.3
        target_lane = columns[target_column][0] - 0.3
    elif source_column > target_column:
        source_lane = columns[source_column][0] - 0.3
        target_lane = columns[target_column][1] + 0.3
    else:
        source_lane = columns[source_column][1] + 0.3
        target_lane = source_lane + 0.5

    outer_y = min(box[1] for box in boxes.values()) - 1.0
    points = [
        start,
        (source_lane, start[1]),
        (source_lane, outer_y),
        (target_lane, outer_y),
        (target_lane, end[1]),
        end,
    ]
    return points, (0, 1, 0, 1, 0)


def _position_relation_labels(
    labels: list[
        tuple[str, str, list[tuple[float, float]], tuple[int, ...]]
    ],
    routes: list[list[tuple[float, float]]],
    boxes: dict[str, tuple[float, float, float, float]],
) -> list[tuple[str, str, float, float]]:
    placed: list[tuple[float, float, float, float]] = []
    positioned: list[tuple[str, str, float, float]] = []
    top_of_diagram = min(
        [box[1] for box in boxes.values()]
        + [point[1] for route in routes for point in route]
    )
    bottom_of_diagram = max(
        [box[1] + box[3] for box in boxes.values()]
        + [point[1] for route in routes for point in route]
    )
    max_attempts = int((bottom_of_diagram - top_of_diagram) / 1.1) + len(labels) + 10

    for object_id, text, points, orientations in labels:
        width = max(1.0, len(text) * 0.33)
        if points[0][0] < points[-1][0]:
            x = points[0][0] + 0.3
        elif points[0][0] > points[-1][0]:
            x = points[0][0] - width - 0.3
        elif orientations[1] == 0 or abs(points[0][1] - points[-1][1]) < 0.01:
            x = (points[1][0] + points[2][0] - width) / 2
        else:
            x = points[0][0] + 0.3
        preferred_y = min(points[0][1], points[-1][1]) - 1.0

        for attempt in range(max_attempts):
            y = preferred_y - attempt * 1.1
            rectangle = _label_rectangle(x, y, text)
            if any(_rectangles_overlap(rectangle, box) for box in boxes.values()):
                continue
            if any(_rectangle_intersects_route(rectangle, route) for route in routes):
                continue
            if any(_rectangles_overlap(rectangle, other) for other in placed):
                continue
            placed.append(rectangle)
            positioned.append((object_id, text, x, y))
            break
        else:
            raise ValueError(f"unable to place relation label without overlap: {text}")

    return positioned


def _class_dimensions(diagram_class: DiagramClass) -> tuple[float, float]:
    content = [diagram_class.name]
    content.extend(
        f"{item.name}: {item.type_name}" if item.type_name else item.name
        for item in diagram_class.attributes
    )
    for operation in diagram_class.operations:
        parameters = ", ".join(
            f"{parameter.name}: {parameter.type_name}" if parameter.type_name else parameter.name
            for parameter in operation.parameters
        )
        signature = f"{operation.name}({parameters})"
        if operation.type_name:
            signature += f": {operation.type_name}"
        content.append(signature)
    width = max(3.2, max(map(len, content)) * 0.3 + 0.8)
    height = 1.2 + 0.5 * (len(diagram_class.attributes) + len(diagram_class.operations))
    return width, max(1.6, height)


def _create_document() -> tuple[ET.Element, ET.Element]:
    root = ET.Element(_tag("diagram"))
    data = ET.SubElement(root, _tag("diagramdata"))
    _dia_scalar(data, "background", "color", "#ffffff")
    _dia_scalar(data, "pagebreak", "color", "#000099")

    paper = _attribute_composite(data, "paper", "paper")
    _dia_string(paper, "name", "A3")
    for margin in ("tmargin", "bmargin", "lmargin", "rmargin"):
        _dia_scalar(paper, margin, "real", "1.0")
    _dia_scalar(paper, "is_portrait", "boolean", "false")
    _dia_scalar(paper, "scaling", "real", "1.0")
    _dia_scalar(paper, "fitto", "boolean", "true")
    _dia_scalar(paper, "fitwidth", "int", "1")
    _dia_scalar(paper, "fitheight", "int", "1")

    grid = _attribute_composite(data, "grid", "grid")
    _dia_scalar(grid, "width_x", "real", "1.0")
    _dia_scalar(grid, "width_y", "real", "1.0")
    _dia_scalar(grid, "visible_x", "int", "1")
    _dia_scalar(grid, "visible_y", "int", "1")
    ET.SubElement(grid, _tag("composite"), {"type": "color"})
    _dia_scalar(data, "color", "color", "#d8e5e5")
    guides = _attribute_composite(data, "guides", "guides")
    ET.SubElement(guides, _tag("attribute"), {"name": "hguides"})
    ET.SubElement(guides, _tag("attribute"), {"name": "vguides"})

    layer = ET.SubElement(root, _tag("layer"), {
        "name": "Background", "visible": "true", "active": "true"
    })
    return root, layer


def _create_relation_object(layer: ET.Element, relation: Relation, object_id: str,
                            source_id: str, target_id: str,
                            source_box: tuple[float, float, float, float],
                            target_box: tuple[float, float, float, float],
                            all_boxes: dict[str, tuple[float, float, float, float]],
                            ) -> tuple[list[tuple[float, float]], tuple[int, ...]]:
    sx, sy, sw, sh = source_box
    tx, ty, tw, th = target_box
    if source_id == target_id:
        start, end = (sx + sw, sy), (sx + sw, sy + sh)
        outside_x = sx + sw + 0.5
        outside_y = sy + sh + 0.5
        points = [
            start,
            (outside_x, sy),
            (outside_x, outside_y),
            (sx + sw, outside_y),
            end,
        ]
        source_connection, target_connection = 2, 7
        orientations = (0, 1, 0, 1)
    else:
        source_is_left = sx + sw <= tx
        source_is_right = tx + tw <= sx
        source_is_above = sy + sh <= ty
        source_center_y = sy + sh / 2
        target_center_y = ty + th / 2

        if source_is_left or source_is_right:
            if source_is_left:
                if abs(source_center_y - target_center_y) < 0.01:
                    start, end = (sx + sw, sy), (tx, ty)
                    source_connection, target_connection = 2, 0
                elif target_center_y > source_center_y:
                    start, end = (sx + sw, sy + sh), (tx, ty)
                    source_connection, target_connection = 7, 0
                else:
                    start, end = (sx + sw, sy), (tx, ty + th)
                    source_connection, target_connection = 2, 5
            else:
                if abs(source_center_y - target_center_y) < 0.01:
                    start, end = (sx, sy), (tx + tw, ty)
                    source_connection, target_connection = 0, 2
                elif source_center_y > target_center_y:
                    start, end = (sx, sy), (tx + tw, ty + th)
                    source_connection, target_connection = 0, 7
                else:
                    start, end = (sx, sy + sh), (tx + tw, ty)
                    source_connection, target_connection = 5, 2
            middle_x = end[0] - 0.2 if source_is_left else end[0] + 0.2
            points = [start, (middle_x, start[1]), (middle_x, end[1]), end]
            orientations = (0, 1, 0)
        else:
            if source_is_above:
                start, end = (sx + sw, sy + sh), (tx + tw, ty)
                source_connection, target_connection = 7, 2
            else:
                start, end = (sx + sw, sy), (tx + tw, ty + th)
                source_connection, target_connection = 2, 7
            if abs(start[0] - end[0]) < 0.001:
                outside_x = start[0] + 0.3
                points = [
                    start,
                    (outside_x, start[1]),
                    (outside_x, end[1]),
                    end,
                ]
                orientations = (0, 1, 0)
            else:
                middle_y = (start[1] + end[1]) / 2
                points = [start, (start[0], middle_y), (end[0], middle_y), end]
                orientations = (1, 0, 1)

        endpoint_names = {relation.source, relation.target}
        if any(
            name not in endpoint_names and _rectangle_intersects_route(
                (box[0], box[1], box[0] + box[2], box[1] + box[3]),
                points,
            )
            for name, box in all_boxes.items()
        ):
            class_columns, columns = _class_columns(all_boxes)
            points, orientations = _route_around_classes(
                start,
                end,
                class_columns[relation.source],
                class_columns[relation.target],
                columns,
                all_boxes,
            )

    if relation.arrow == "<|--":
        obj_type, version = "UML - Generalization", "0"
    elif relation.arrow in ("..>", "<..", ".."):
        obj_type, version = "UML - Dependency", "1"
    else:
        obj_type, version = "UML - Association", "2"
    obj = ET.SubElement(layer, _tag("object"), {
        "type": obj_type, "version": version, "id": object_id
    })

    if obj_type.endswith("Association"):
        _dia_string(obj, "name", "")
        _dia_scalar(obj, "direction", "enum", "0")
        _dia_scalar(obj, "show_direction", "boolean", "false")
        association_type = {"--": 0, "o--": 1, "*--": 2}.get(relation.arrow, 0)
        _dia_scalar(obj, "assoc_type", "enum", str(association_type))
        _dia_string(obj, "role_a", "")
        _dia_string(obj, "multipicity_a", relation.source_multiplicity)
        _dia_scalar(obj, "visibility_a", "enum", "0")
        _dia_scalar(
            obj,
            "show_arrow_a",
            "boolean",
            "true" if relation.arrow == "<--" else "false",
        )
        _dia_string(obj, "role_b", "")
        _dia_string(obj, "multipicity_b", relation.target_multiplicity)
        _dia_scalar(obj, "visibility_b", "enum", "0")
        _dia_scalar(
            obj,
            "show_arrow_b",
            "boolean",
            "true" if relation.arrow == "-->" else "false",
        )
    elif obj_type.endswith("Dependency"):
        _dia_string(obj, "name", "")
        _dia_string(obj, "stereotype", "")
        _dia_scalar(
            obj,
            "draw_arrow",
            "boolean",
            "false" if relation.arrow == ".." else "true",
        )
    else:
        _dia_string(obj, "name", "")
        _dia_string(obj, "stereotype", "")
        _dia_scalar(obj, "line_colour", "color", "#000000")

    if relation.arrow == "<..":
        points.reverse()
        orientations = tuple(reversed(orientations))
        source_id, target_id = target_id, source_id
        source_connection, target_connection = target_connection, source_connection

    _add_point(_attribute(obj, "obj_pos"), "point", *points[0])
    min_x = min(point[0] for point in points) - 0.05
    min_y = min(point[1] for point in points) - 0.05
    max_x = max(point[0] for point in points) + 0.05
    max_y = max(point[1] for point in points) + 0.05
    ET.SubElement(_attribute(obj, "obj_bb"), _tag("rectangle"), {
        "val": f"{min_x:.3f},{min_y:.3f};{max_x:.3f},{max_y:.3f}"
    })
    _attribute_composite(obj, "meta", "dict")
    orth_points = ET.SubElement(obj, _tag("attribute"), {"name": "orth_points"})
    for point in points:
        _add_point(orth_points, "point", *point)
    orth_orient = ET.SubElement(obj, _tag("attribute"), {"name": "orth_orient"})
    for orientation in orientations:
        ET.SubElement(orth_orient, _tag("enum"), {"val": str(orientation)})
    _dia_scalar(obj, "orth_autoroute", "boolean", "false")
    _dia_scalar(obj, "text_colour", "color", "#000000")
    _dia_scalar(obj, "line_colour", "color", "#000000")
    connections = ET.SubElement(obj, _tag("connections"))
    ET.SubElement(connections, _tag("connection"), {
        "handle": "0", "to": source_id, "connection": str(source_connection)
    })
    ET.SubElement(connections, _tag("connection"), {
        "handle": "1", "to": target_id, "connection": str(target_connection)
    })
    return points, orientations


def _layout_classes(
    diagram: Diagram,
    dimensions: dict[str, tuple[float, float]],
) -> dict[str, tuple[float, float, float, float]]:
    order = list(diagram.classes)
    outgoing: dict[str, list[str]] = defaultdict(list)
    incoming: dict[str, list[str]] = defaultdict(list)
    for relation in diagram.relations:
        source, target = _layout_endpoints(relation)
        outgoing[source].append(target)
        incoming[target].append(source)

    indegree = {name: len(incoming[name]) for name in order}
    ranks = {name: 0 for name in order}
    ready = deque(name for name in order if indegree[name] == 0)
    ranked: set[str] = set()
    while ready:
        name = ready.popleft()
        ranked.add(name)
        for target in outgoing[name]:
            ranks[target] = max(ranks[target], ranks[name] + 1)
            indegree[target] -= 1
            if indegree[target] == 0:
                ready.append(target)

    layers: dict[int, list[str]] = defaultdict(list)
    for name in order:
        layers[ranks[name] if name in ranked else 0].append(name)

    label_gap = max(
        (len(relation.label) * 0.33 + 0.8 for relation in diagram.relations if relation.label),
        default=0.0,
    )
    horizontal_gap = max(4.0, label_gap)
    vertical_gap = 2.0
    max_rank = max(layers)
    column_widths = [
        max(dimensions[name][0] for name in layers[rank])
        for rank in range(max_rank + 1)
    ]
    x_offsets = [1.0]
    for rank in range(1, len(column_widths)):
        x_offsets.append(x_offsets[-1] + column_widths[rank - 1] + horizontal_gap)

    positions: dict[str, float] = {}
    ordered_layers: dict[int, list[str]] = {}
    for rank in sorted(layers):
        names = layers[rank]
        if rank:
            names.sort(
                key=lambda name: (
                    sum(positions[parent] for parent in incoming[name])
                    / max(1, len(incoming[name])),
                    order.index(name),
                )
            )
        ordered_layers[rank] = names
        y = 0.0
        for name in names:
            positions[name] = y + dimensions[name][1] / 2
            y += dimensions[name][1] + vertical_gap

    layer_heights = {
        rank: sum(dimensions[name][1] for name in names) + vertical_gap * (len(names) - 1)
        for rank, names in ordered_layers.items()
    }
    max_layer_height = max(layer_heights.values())
    boxes: dict[str, tuple[float, float, float, float]] = {}
    for rank in sorted(ordered_layers):
        names = ordered_layers[rank]
        y_offset = 1.0 + (max_layer_height - layer_heights[rank]) / 2
        for name in names:
            width, height = dimensions[name]
            boxes[name] = (
                x_offsets[rank] + (column_widths[rank] - width) / 2,
                y_offset + positions[name] - height / 2,
                width,
                height,
            )
    return boxes


def to_dia_xml(diagram: Diagram) -> bytes:
    """Build a Dia-native XML document from a parsed class diagram."""
    root, layer = _create_document()
    dimensions = {name: _class_dimensions(item) for name, item in diagram.classes.items()}
    object_ids: dict[str, str] = {}
    boxes = _layout_classes(diagram, dimensions)
    for index, (name, diagram_class) in enumerate(diagram.classes.items()):
        object_id = f"O{index}"
        object_ids[name] = object_id
        _create_class_object(layer, diagram_class, object_id, *boxes[name])

    labels = []
    routes = []
    for index, relation in enumerate(diagram.relations, start=len(object_ids)):
        points, orientations = _create_relation_object(
            layer,
            relation,
            f"O{index}",
            object_ids[relation.source],
            object_ids[relation.target],
            boxes[relation.source],
            boxes[relation.target],
            boxes,
        )
        routes.append(points)
        if relation.label:
            labels.append((f"O{index}L", relation.label, points, orientations))

    positioned_labels = _position_relation_labels(
        labels,
        routes,
        boxes,
    )
    for object_id, text, x, y in positioned_labels:
        _create_relation_label(layer, object_id, text, x, y)

    return ET.tostring(root, encoding="utf-8", xml_declaration=True)


def convert(input_path: Path, output_path: Path) -> None:
    source = input_path.read_text(encoding="utf-8")
    diagram = parse_plantuml(source)
    output_path.parent.mkdir(parents=True, exist_ok=True)
    output_path.write_bytes(to_dia_xml(diagram))


def main(argv: list[str] | None = None) -> int:
    parser = argparse.ArgumentParser(
        description="Convert PlantUML class-diagram syntax to an editable Dia .dia file."
    )
    parser.add_argument("input", type=Path, help="input .puml file")
    parser.add_argument(
        "output",
        type=Path,
        nargs="?",
        help="output .dia file (defaults to the input name with .dia extension)",
    )
    args = parser.parse_args(argv)
    output_path = args.output or args.input.with_suffix(".dia")

    try:
        convert(args.input, output_path)
    except (OSError, UnicodeError, ValueError) as error:
        print(f"puml-to-dia: {error}", file=sys.stderr)
        return 1
    print(f"Created {output_path}")
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
