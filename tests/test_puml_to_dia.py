# SPDX-License-Identifier: GPL-3.0-only
import sys
import tempfile
import unittest
import xml.etree.ElementTree as ET
from pathlib import Path

sys.path.insert(0, str(Path(__file__).resolve().parents[1]))
from puml_to_dia import DIA_NS, convert, parse_plantuml, to_dia_xml


class ParsePlantUmlTests(unittest.TestCase):
    def test_supports_inline_empty_classes_and_untyped_members(self):
        diagram = parse_plantuml(
            """@startuml
            class Empty {}
            class Entry {
              - id
              + save()
              + lookup(key): Result
            }
            @enduml
            """
        )

        self.assertEqual(diagram.classes["Empty"].attributes, [])
        entry = diagram.classes["Entry"]
        self.assertEqual(entry.attributes[0].name, "id")
        self.assertEqual(entry.attributes[0].type_name, "")
        self.assertEqual(entry.operations[0].name, "save")
        self.assertEqual(entry.operations[0].type_name, "")
        self.assertEqual(entry.operations[1].parameters[0].name, "key")

    def test_class_declarations_without_bodies_do_not_consume_following_lines(self):
        diagram = parse_plantuml(
            """@startuml
            class Parent
            class Child
            Parent <|-- Child
            @enduml
            """
        )

        self.assertEqual(set(diagram.classes), {"Parent", "Child"})
        self.assertEqual(len(diagram.relations), 1)

    def test_parses_members_generics_and_relationship_details(self):
        diagram = parse_plantuml(
            """@startuml
            class Author {
              - works: List<Book>
              + find(id: String, page: int): List<Book>
            }
            Author "1" *-- "0..*" Book : writes
            @enduml
            """
        )

        author = diagram.classes["Author"]
        self.assertEqual(author.attributes[0].type_name, "List<Book>")
        self.assertEqual(author.operations[0].parameters[0].type_name, "String")
        self.assertTrue(diagram.classes["Book"].external)
        relation = diagram.relations[0]
        self.assertEqual(relation.source_multiplicity, "1")
        self.assertEqual(relation.target_multiplicity, "0..*")
        self.assertEqual(relation.label, "writes")

    def test_accepts_dotted_class_names_in_declarations_and_relations(self):
        diagram = parse_plantuml(
            """@startuml
            class library.Author {}
            class library.Book {}
            library.Author --> library.Book : writes
            @enduml
            """
        )

        self.assertEqual(
            set(diagram.classes),
            {"library.Author", "library.Book"},
        )
        self.assertEqual(diagram.relations[0].source, "library.Author")
        self.assertEqual(diagram.relations[0].target, "library.Book")

    def test_splits_parameters_with_nested_generic_types(self):
        diagram = parse_plantuml(
            """@startuml
            class Repository {
              + find(values: Map<String, List<Integer>>, limit: int): Optional<Result>
            }
            @enduml
            """
        )

        operation = diagram.classes["Repository"].operations[0]
        self.assertEqual(
            [parameter.name for parameter in operation.parameters],
            ["values", "limit"],
        )
        self.assertEqual(
            operation.parameters[0].type_name,
            "Map<String, List<Integer>>",
        )
        self.assertEqual(operation.parameters[1].type_name, "int")
        self.assertEqual(operation.type_name, "Optional<Result>")

    def test_ignores_comments_directives_and_package_wrappers(self):
        diagram = parse_plantuml(
            """@startuml
            ' single-line comment
            // another comment
            title Book model
            skinparam classAttributeIconSize 0
            package library {
              class Book {
                - title: String
              }
            }
            @enduml
            """
        )

        self.assertEqual(set(diagram.classes), {"Book"})
        self.assertEqual(diagram.classes["Book"].attributes[0].name, "title")

    def test_rejects_diagrams_without_classes(self):
        with self.assertRaisesRegex(ValueError, "no classes found in input"):
            parse_plantuml("@startuml\n@enduml")

    def test_reports_invalid_member_with_line_number(self):
        with self.assertRaisesRegex(
            ValueError, r"line 3: unsupported class member: invalid member !"
        ):
            parse_plantuml(
                "@startuml\nclass Book {\n  invalid member !\n}\n@enduml"
            )

    def test_explicit_declaration_clears_external_class_marker(self):
        diagram = parse_plantuml(
            """@startuml
            Author --> Book
            class Book {
              - title: String
            }
            @enduml
            """
        )

        self.assertFalse(diagram.classes["Book"].external)
        self.assertEqual(diagram.classes["Book"].attributes[0].name, "title")

    def test_reports_unsupported_syntax_with_line_number(self):
        with self.assertRaisesRegex(ValueError, r"line 2: unsupported PlantUML syntax"):
            parse_plantuml("@startuml\nactor User\n@enduml")

    def test_requires_start_and_end_markers(self):
        with self.assertRaisesRegex(ValueError, "must include @startuml and @enduml"):
            parse_plantuml("class Author")

    def test_rejects_content_outside_start_and_end_markers(self):
        samples = (
            ("class Outside\n@startuml\nclass Inside\n@enduml", "line 1"),
            ("@startuml\nclass Inside\n@enduml\nclass Outside", "line 4"),
        )
        for source, expected_line in samples:
            with self.subTest(expected_line=expected_line):
                with self.assertRaisesRegex(
                    ValueError,
                    rf"{expected_line}: content outside @startuml and @enduml",
                ):
                    parse_plantuml(source)

    def test_rejects_duplicate_or_out_of_order_markers(self):
        samples = (
            ("@enduml\n@startuml\nclass Book\n@enduml", "line 1: unexpected @enduml"),
            ("@startuml\n@startuml\nclass Book\n@enduml", "line 2: unexpected @startuml"),
            ("@startuml\nclass Book\n@enduml\n@enduml", "line 4: unexpected @enduml"),
        )
        for source, expected_error in samples:
            with self.subTest(expected_error=expected_error):
                with self.assertRaisesRegex(ValueError, expected_error):
                    parse_plantuml(source)


class DiaConversionTests(unittest.TestCase):
    @staticmethod
    def _object_bounds(obj, namespace):
        attributes = {item.get("name"): item for item in obj.findall("dia:attribute", namespace)}
        x, y = map(
            float,
            attributes["elem_corner"].find("dia:point", namespace).get("val").split(","),
        )
        width = float(attributes["elem_width"].find("dia:real", namespace).get("val"))
        height = float(attributes["elem_height"].find("dia:real", namespace).get("val"))
        return x, y, x + width, y + height

    def test_generated_xml_is_parseable_and_contains_connected_objects(self):
        diagram = parse_plantuml(
            """@startuml
            class Author {
              - name: String
              + getName(): String
            }
            class Book {
            }
            Author --> Book : writes
            @enduml
            """
        )

        root = ET.fromstring(to_dia_xml(diagram))
        ns = {"dia": DIA_NS}
        objects = root.findall(".//dia:object", ns)
        self.assertEqual(len(objects), 4)
        self.assertEqual(
            [obj.get("id") for obj in objects],
            ["O0", "O1", "O2", "O2L"],
        )
        self.assertEqual(
            len(root.findall(".//dia:connections/dia:connection", ns)),
            2,
        )
        relation = root.find(".//dia:object[@type='UML - Association']", ns)
        connections = relation.findall("dia:connections/dia:connection", ns)
        self.assertEqual(
            [connection.get("connection") for connection in connections],
            ["2", "0"],
        )
        author = root.find(".//dia:object[@id='O0']", ns)
        book = root.find(".//dia:object[@id='O1']", ns)
        author_corner = author.find("dia:attribute[@name='elem_corner']/dia:point", ns)
        author_width = float(author.find("dia:attribute[@name='elem_width']/dia:real", ns).get("val"))
        book_corner = book.find("dia:attribute[@name='elem_corner']/dia:point", ns)
        points = relation.find("dia:attribute[@name='orth_points']", ns).findall("dia:point", ns)
        author_x, author_y = map(float, author_corner.get("val").split(","))
        start_x, start_y = map(float, points[0].get("val").split(","))
        self.assertAlmostEqual(start_x, author_x + author_width)
        self.assertAlmostEqual(start_y, author_y)
        self.assertEqual(points[-1].get("val"), book_corner.get("val"))
        self.assertEqual(
            root.find(".//dia:object[@type='Standard - Text']//dia:string", ns).text,
            "#writes#",
        )

    def test_serializes_relationship_multiplicities(self):
        diagram = parse_plantuml(
            """@startuml
            class Author
            class Book
            Author "1" -- "0..*" Book
            @enduml
            """
        )

        root = ET.fromstring(to_dia_xml(diagram))
        ns = {"dia": DIA_NS}
        association = root.find(".//dia:object[@type='UML - Association']", ns)
        source_multiplicity = association.find(
            "dia:attribute[@name='multipicity_a']/dia:string", ns
        ).text
        target_multiplicity = association.find(
            "dia:attribute[@name='multipicity_b']/dia:string", ns
        ).text
        self.assertEqual(source_multiplicity, "#1#")
        self.assertEqual(target_multiplicity, "#0..*#")

    def test_serializes_relationship_only_classes_as_external(self):
        diagram = parse_plantuml(
            """@startuml
            Author --> Book
            @enduml
            """
        )

        root = ET.fromstring(to_dia_xml(diagram))
        ns = {"dia": DIA_NS}
        class_objects = root.findall(
            ".//dia:object[@type='UML - Class']", ns
        )
        self.assertEqual(len(class_objects), 2)
        self.assertEqual(
            [
                obj.find(
                    "dia:attribute[@name='stereotype']/dia:string", ns
                ).text
                for obj in class_objects
            ],
            ["#external#", "#external#"],
        )

    def test_serializes_member_visibility_and_operation_parameters(self):
        diagram = parse_plantuml(
            """@startuml
            class Record {
              + publicField: String
              - privateField: int
              # protectedField: boolean
              ~ packageField: long
              + update(id: String, force: boolean): void
            }
            @enduml
            """
        )

        root = ET.fromstring(to_dia_xml(diagram))
        ns = {"dia": DIA_NS}
        record = root.find(".//dia:object[@type='UML - Class']", ns)
        attributes = record.find(
            "dia:attribute[@name='attributes']", ns
        ).findall("dia:composite", ns)
        self.assertEqual(
            [
                item.find(
                    "dia:attribute[@name='visibility']/dia:enum", ns
                ).get("val")
                for item in attributes
            ],
            ["0", "1", "2", "3"],
        )
        operation = record.find(
            "dia:attribute[@name='operations']/dia:composite", ns
        )
        parameters = operation.find(
            "dia:attribute[@name='parameters']", ns
        ).findall("dia:composite", ns)
        self.assertEqual(
            [
                parameter.find(
                    "dia:attribute[@name='name']/dia:string", ns
                ).text
                for parameter in parameters
            ],
            ["#id#", "#force#"],
        )
        self.assertEqual(
            [
                parameter.find(
                    "dia:attribute[@name='type']/dia:string", ns
                ).text
                for parameter in parameters
            ],
            ["#String#", "#boolean#"],
        )

    def test_connection_endpoints_match_the_selected_class_corners(self):
        diagram = parse_plantuml(
            """@startuml
            class Short {
            }
            class Tall {
              - first: String
              - second: String
              - third: String
              - fourth: String
            }
            class Target {
            }
            class OtherTarget {
            }
            Short --> Target
            Tall --> OtherTarget
            @enduml
            """
        )

        root = ET.fromstring(to_dia_xml(diagram))
        ns = {"dia": DIA_NS}
        objects = {obj.get("id"): obj for obj in root.findall(".//dia:object", ns)}
        corner_offsets = {
            "0": (0, 0),
            "2": (1, 0),
            "5": (0, 1),
            "7": (1, 1),
        }
        for relation in root.findall(".//dia:object[@type='UML - Association']", ns):
            route_points = relation.find(
                "dia:attribute[@name='orth_points']", ns
            ).findall("dia:point", ns)
            for connection in relation.findall("dia:connections/dia:connection", ns):
                bounds = self._object_bounds(objects[connection.get("to")], ns)
                x_offset, y_offset = corner_offsets[connection.get("connection")]
                expected = (
                    bounds[0] if not x_offset else bounds[2],
                    bounds[1] if not y_offset else bounds[3],
                )
                route_endpoint = route_points[
                    0 if connection.get("handle") == "0" else -1
                ]
                self.assertEqual(
                    tuple(map(float, route_endpoint.get("val").split(","))),
                    expected,
                )

    def test_self_relation_routes_outside_class_and_uses_distinct_corners(self):
        diagram = parse_plantuml(
            """@startuml
            class Node {
              - value: String
            }
            Node --> Node : loops
            @enduml
            """
        )

        root = ET.fromstring(to_dia_xml(diagram))
        ns = {"dia": DIA_NS}
        node = root.find(".//dia:object[@type='UML - Class']", ns)
        association = root.find(".//dia:object[@type='UML - Association']", ns)
        left, top, right, bottom = self._object_bounds(node, ns)
        route = [
            tuple(map(float, point.get("val").split(",")))
            for point in association.find(
                "dia:attribute[@name='orth_points']", ns
            ).findall("dia:point", ns)
        ]

        expected = [
            (right, top),
            (right + 0.5, top),
            (right + 0.5, bottom + 0.5),
            (right, bottom + 0.5),
            (right, bottom),
        ]
        self.assertEqual(len(route), len(expected))
        for actual_point, expected_point in zip(route, expected):
            self.assertAlmostEqual(actual_point[0], expected_point[0])
            self.assertAlmostEqual(actual_point[1], expected_point[1])
        connections = association.findall(
            "dia:connections/dia:connection", ns
        )
        self.assertEqual(
            [(item.get("to"), item.get("connection")) for item in connections],
            [("O0", "2"), ("O0", "7")],
        )

    def test_cyclic_relations_do_not_create_zero_length_segments(self):
        diagram = parse_plantuml(
            """@startuml
            class Alpha
            class Beta
            class Gamma
            Alpha --> Beta
            Beta --> Gamma
            Gamma --> Alpha
            @enduml
            """
        )

        root = ET.fromstring(to_dia_xml(diagram))
        ns = {"dia": DIA_NS}
        relations = root.findall(".//dia:object[@type='UML - Association']", ns)
        self.assertEqual(len(relations), 3)
        for relation in relations:
            points = [
                tuple(map(float, point.get("val").split(",")))
                for point in relation.find(
                    "dia:attribute[@name='orth_points']", ns
                ).findall("dia:point", ns)
            ]
            for start, end in zip(points, points[1:]):
                self.assertNotEqual(start, end)
                self.assertTrue(
                    abs(start[0] - end[0]) < 0.001
                    or abs(start[1] - end[1]) < 0.001
                )

    def test_generalization_uses_native_dia_triangle_relation(self):
        diagram = parse_plantuml(
            """@startuml
            class Parent
            class Child
            Parent <|-- Child
            @enduml
            """
        )

        root = ET.fromstring(to_dia_xml(diagram))
        ns = {"dia": DIA_NS}
        generalization = root.find(".//dia:object[@type='UML - Generalization']", ns)
        self.assertIsNotNone(generalization)
        self.assertEqual(
            len(root.findall(".//dia:object[@type='UML - Association']", ns)),
            0,
        )
        connections = generalization.findall("dia:connections/dia:connection", ns)
        self.assertEqual(connections[0].get("to"), "O0")
        self.assertEqual(connections[1].get("to"), "O1")

    def test_reverse_association_arrow_points_to_the_left_operand(self):
        diagram = parse_plantuml(
            """@startuml
            class Left
            class Right
            Left <-- Right
            @enduml
            """
        )

        root = ET.fromstring(to_dia_xml(diagram))
        ns = {"dia": DIA_NS}
        association = root.find(".//dia:object[@type='UML - Association']", ns)
        self.assertEqual(
            association.find("dia:attribute[@name='show_arrow_a']/dia:boolean", ns).get("val"),
            "true",
        )
        self.assertEqual(
            association.find("dia:attribute[@name='show_arrow_b']/dia:boolean", ns).get("val"),
            "false",
        )
        left_x = float(
            root.find(".//dia:object[@id='O0']/dia:attribute[@name='elem_corner']/dia:point", ns)
            .get("val")
            .split(",")[0]
        )
        right_x = float(
            root.find(".//dia:object[@id='O1']/dia:attribute[@name='elem_corner']/dia:point", ns)
            .get("val")
            .split(",")[0]
        )
        self.assertGreater(left_x, right_x)

    def test_reverse_dependency_arrow_reverses_connection_handles(self):
        diagram = parse_plantuml(
            """@startuml
            class Left
            class Right
            Left <.. Right
            @enduml
            """
        )

        root = ET.fromstring(to_dia_xml(diagram))
        ns = {"dia": DIA_NS}
        dependency = root.find(".//dia:object[@type='UML - Dependency']", ns)
        connections = dependency.findall("dia:connections/dia:connection", ns)
        self.assertEqual(connections[0].get("to"), "O1")
        self.assertEqual(connections[1].get("to"), "O0")

    def test_forward_dependency_uses_native_dia_dependency_object(self):
        diagram = parse_plantuml(
            """@startuml
            class Caller
            class Service
            Caller ..> Service
            @enduml
            """
        )

        root = ET.fromstring(to_dia_xml(diagram))
        ns = {"dia": DIA_NS}
        dependency = root.find(".//dia:object[@type='UML - Dependency']", ns)
        self.assertIsNotNone(dependency)
        self.assertEqual(
            dependency.find(
                "dia:attribute[@name='draw_arrow']/dia:boolean", ns
            ).get("val"),
            "true",
        )
        connections = dependency.findall("dia:connections/dia:connection", ns)
        self.assertEqual([connection.get("to") for connection in connections], ["O0", "O1"])

    def test_dotted_relation_uses_dependency_without_arrow(self):
        diagram = parse_plantuml(
            """@startuml
            class Left
            class Right
            Left .. Right
            @enduml
            """
        )

        root = ET.fromstring(to_dia_xml(diagram))
        ns = {"dia": DIA_NS}
        dependency = root.find(".//dia:object[@type='UML - Dependency']", ns)
        self.assertIsNotNone(dependency)
        self.assertIsNone(
            root.find(".//dia:object[@type='UML - Association']", ns)
        )
        self.assertEqual(
            dependency.find(
                "dia:attribute[@name='draw_arrow']/dia:boolean", ns
            ).get("val"),
            "false",
        )
        connections = dependency.findall(
            "dia:connections/dia:connection", ns
        )
        self.assertEqual(
            [connection.get("to") for connection in connections],
            ["O0", "O1"],
        )

    def test_aggregation_and_composition_use_native_association_types(self):
        diagram = parse_plantuml(
            """@startuml
            class Team
            class Player
            class House
            class Room
            Team o-- Player
            House *-- Room
            @enduml
            """
        )

        root = ET.fromstring(to_dia_xml(diagram))
        ns = {"dia": DIA_NS}
        associations = root.findall(
            ".//dia:object[@type='UML - Association']", ns
        )
        association_types = [
            association.find(
                "dia:attribute[@name='assoc_type']/dia:enum", ns
            ).get("val")
            for association in associations
        ]
        self.assertEqual(association_types, ["1", "2"])

    def test_xml_escapes_special_characters_in_members_and_labels(self):
        diagram = parse_plantuml(
            """@startuml
            class Book {
              - format: A & B
            }
            class Author
            Book --> Author : writes & edits
            @enduml
            """
        )

        xml = to_dia_xml(diagram)
        root = ET.fromstring(xml)
        ns = {"dia": DIA_NS}
        self.assertEqual(
            root.find(
                ".//dia:object[@id='O0']/dia:attribute[@name='attributes']"
                "/dia:composite/dia:attribute[@name='type']/dia:string",
                ns,
            ).text,
            "#A & B#",
        )
        self.assertEqual(
            root.find(
                ".//dia:object[@type='Standard - Text']//dia:string", ns
            ).text,
            "#writes & edits#",
        )

    def test_relation_labels_do_not_overlap_their_connector_lines(self):
        diagram = parse_plantuml(
            """@startuml
            class Short {
            }
            class Tall {
              - first: String
              - second: String
              - third: String
              - fourth: String
            }
            class Target {
            }
            class OtherTarget {
            }
            Short --> Target : starts
            Tall --> OtherTarget : transforms
            @enduml
            """
        )

        root = ET.fromstring(to_dia_xml(diagram))
        ns = {"dia": DIA_NS}
        routes = []
        for relation in root.findall(
            ".//dia:object[@type='UML - Association']", ns
        ):
            points = relation.find(
                "dia:attribute[@name='orth_points']", ns
            ).findall("dia:point", ns)
            routes.append([
                tuple(map(float, point.get("val").split(",")))
                for point in points
            ])

        for label in root.findall(".//dia:object[@type='Standard - Text']", ns):
            rectangle = label.find("dia:attribute[@name='obj_bb']/dia:rectangle", ns)
            top_left, bottom_right = rectangle.get("val").split(";")
            left, top = map(float, top_left.split(","))
            right, bottom = map(float, bottom_right.split(","))
            for route in routes:
                for start, end in zip(route, route[1:]):
                    if abs(start[1] - end[1]) < 0.001:
                        intersects = (
                            top <= start[1] <= bottom
                            and max(left, min(start[0], end[0]))
                            <= min(right, max(start[0], end[0]))
                        )
                    else:
                        intersects = (
                            left <= start[0] <= right
                            and max(top, min(start[1], end[1]))
                            <= min(bottom, max(start[1], end[1]))
                        )
                    self.assertFalse(intersects)

    def test_parallel_relation_labels_do_not_overlap_each_other(self):
        diagram = parse_plantuml(
            """@startuml
            class Author
            class Book
            Author --> Book : writes
            Author --> Book : edits
            @enduml
            """
        )

        root = ET.fromstring(to_dia_xml(diagram))
        ns = {"dia": DIA_NS}
        labels = root.findall(
            ".//dia:object[@type='Standard - Text']", ns
        )
        self.assertEqual(len(labels), 2)
        rectangles = []
        for label in labels:
            rectangle = label.find(
                "dia:attribute[@name='obj_bb']/dia:rectangle", ns
            )
            top_left, bottom_right = rectangle.get("val").split(";")
            left, top = map(float, top_left.split(","))
            right, bottom = map(float, bottom_right.split(","))
            rectangles.append((left, top, right, bottom))

        first, second = rectangles
        overlaps = (
            first[0] < second[2]
            and first[2] > second[0]
            and first[1] < second[3]
            and first[3] > second[1]
        )
        self.assertFalse(overlaps)

    def test_layout_handles_classes_declared_before_their_parents(self):
        diagram = parse_plantuml(
            """@startuml
            class Leaf {
            }
            class Root {
            }
            Root --> Middle
            Middle --> Leaf
            @enduml
            """
        )

        root = ET.fromstring(to_dia_xml(diagram))
        ns = {"dia": DIA_NS}
        objects = root.findall(".//dia:object[@type='UML - Class']", ns)
        self.assertEqual(len(objects), 3)
        positions = {}
        for obj in objects:
            attributes = {item.get("name"): item for item in obj.findall("dia:attribute", ns)}
            name = attributes["name"].find("dia:string", ns).text.strip("#")
            x = attributes["elem_corner"].find("dia:point", ns).get("val").split(",")[0]
            positions[name] = float(x)
        self.assertLess(positions["Root"], positions["Middle"])
        self.assertLess(positions["Middle"], positions["Leaf"])

    def test_layout_keeps_class_boxes_separate(self):
        diagram = parse_plantuml(
            """@startuml
            class App {
              + main(args: String[]): void
            }
            class Service {
              + configure(uri: String): Client
            }
            class Client {
              + query(name: String): Result
            }
            App --> Service : starts service
            Service --> Client : configures client
            @enduml
            """
        )

        root = ET.fromstring(to_dia_xml(diagram))
        ns = {"dia": DIA_NS}
        boxes = []
        for obj in root.findall(".//dia:object[@type='UML - Class']", ns):
            attributes = {item.get("name"): item for item in obj.findall("dia:attribute", ns)}
            x, y = map(
                float,
                attributes["elem_corner"].find("dia:point", ns).get("val").split(","),
            )
            width = float(attributes["elem_width"].find("dia:real", ns).get("val"))
            height = float(attributes["elem_height"].find("dia:real", ns).get("val"))
            boxes.append((x, y, x + width, y + height))

        for index, first in enumerate(boxes):
            for second in boxes[index + 1:]:
                overlaps = (
                    first[0] < second[2]
                    and first[2] > second[0]
                    and first[1] < second[3]
                    and first[3] > second[1]
                )
                self.assertFalse(overlaps)

        for label in root.findall(".//dia:object[@type='Standard - Text']", ns):
            rectangle = label.find("dia:attribute[@name='obj_bb']/dia:rectangle", ns)
            top_left, bottom_right = rectangle.get("val").split(";")
            label_left, label_top = map(float, top_left.split(","))
            label_right, label_bottom = map(float, bottom_right.split(","))
            for left, top, right, bottom in boxes:
                overlaps = (
                    label_left < right
                    and label_right > left
                    and label_top < bottom
                    and label_bottom > top
                )
                self.assertFalse(overlaps)

    def test_long_relation_routes_around_intermediate_class_boxes(self):
        diagram = parse_plantuml(
            """@startuml
            class Root {}
            class Middle {
              - id: String
              - name: String
              - count: int
              - enabled: boolean
            }
            class Leaf {}
            Root --> Leaf : skips a layer
            Root --> Middle
            Middle --> Leaf
            @enduml
            """
        )

        root = ET.fromstring(to_dia_xml(diagram))
        ns = {"dia": DIA_NS}
        class_objects = root.findall(".//dia:object[@type='UML - Class']", ns)
        class_bounds = {
            obj.get("id"): self._object_bounds(obj, ns)
            for obj in class_objects
        }
        relation_objects = root.findall(
            ".//dia:object[@type='UML - Association']", ns
        )
        long_route = relation_objects[0].find(
            "dia:attribute[@name='orth_points']", ns
        ).findall("dia:point", ns)
        self.assertEqual(len(long_route), 6)

        for relation in relation_objects:
            connections = relation.findall(
                "dia:connections/dia:connection", ns
            )
            endpoints = {connection.get("to") for connection in connections}
            route = [
                tuple(map(float, point.get("val").split(",")))
                for point in relation.find(
                    "dia:attribute[@name='orth_points']", ns
                ).findall("dia:point", ns)
            ]
            corner_offsets = {
                "0": (0, 0),
                "2": (1, 0),
                "5": (0, 1),
                "7": (1, 1),
            }
            for connection in connections:
                left, top, right, bottom = class_bounds[connection.get("to")]
                x_offset, y_offset = corner_offsets[connection.get("connection")]
                expected = (
                    left if not x_offset else right,
                    top if not y_offset else bottom,
                )
                endpoint = route[
                    0 if connection.get("handle") == "0" else -1
                ]
                self.assertAlmostEqual(endpoint[0], expected[0])
                self.assertAlmostEqual(endpoint[1], expected[1])
            for class_id, (left, top, right, bottom) in class_bounds.items():
                if class_id in endpoints:
                    continue
                for start, end in zip(route, route[1:]):
                    if abs(start[1] - end[1]) < 0.001:
                        intersects = (
                            top <= start[1] <= bottom
                            and max(left, min(start[0], end[0]))
                            <= min(right, max(start[0], end[0]))
                        )
                    else:
                        intersects = (
                            left <= start[0] <= right
                            and max(top, min(start[1], end[1]))
                            <= min(bottom, max(start[1], end[1]))
                        )
                    self.assertFalse(intersects)

    def test_convert_writes_dia_file_and_creates_parent_directory(self):
        with tempfile.TemporaryDirectory() as temporary_directory:
            input_path = Path(temporary_directory) / "diagram.puml"
            output_path = Path(temporary_directory) / "output" / "diagram.dia"
            input_path.write_text(
                "@startuml\nclass Author\n@enduml\n",
                encoding="utf-8",
            )

            convert(input_path, output_path)

            root = ET.parse(output_path).getroot()
            self.assertEqual(root.tag, f"{{{DIA_NS}}}diagram")


if __name__ == "__main__":
    unittest.main()
