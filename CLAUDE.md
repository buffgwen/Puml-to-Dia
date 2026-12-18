# Agent Guide

This file is for coding agents working in this repository. Keep it focused on
project facts, invariants, validation steps, and known compatibility risks.
The user-facing documentation is in `README.md` (Spanish and English) and
`README.en.md` (English only).

## Project purpose and limits

This project converts a deliberately limited subset of PlantUML class diagrams
into native, editable Dia `.dia` files. It is not a general PlantUML parser.
The converter is Python 3.10+ and uses only the standard library. Dia is not a
runtime dependency; it is useful for opening and validating generated files.

The converter itself does not use AI models, call external services, or send
diagram contents over a network.

## Repository map

- `puml_to_dia.py`
  - Data models, PlantUML parser, class layout, Dia XML serialization, and CLI.
- `tests/test_puml_to_dia.py`
  - Standard-library `unittest` regression tests for parsing, serialization,
    geometry, and file conversion.
- `README.md`
  - Spanish and English documentation on one page.
- `README.en.md`
  - English-only documentation.
- `LICENSE`
  - GNU GPL-3.0-only.
- `.github/workflows/tests.yml`
  - CI test matrix for Python 3.10 and 3.14.
- `.gitignore`
  - Excludes Python caches, virtual environments, and build artifacts.

## Data flow and important symbols

The conversion pipeline is:

1. `main(argv)` parses CLI arguments and chooses the output path.
2. `convert(input_path, output_path)` reads UTF-8 input, parses it, creates
   parent directories, and writes the generated XML.
3. `parse_plantuml(text)` produces a `Diagram`.
4. `to_dia_xml(diagram)` lays out class boxes and emits native Dia objects,
   routes, connections, and separate label objects.

The dataclasses are:

- `Member`: attribute or operation data, including nested operation parameters.
- `DiagramClass`: class name, members, and whether it was inferred as external.
- `Relation`: source, target, operator, multiplicities, and label.
- `Diagram`: insertion-ordered class mapping and relationship list.

Useful implementation points:

- `_parse_member` parses class attributes and operations.
- `_split_parameters` handles commas nested inside generic types.
- `_layout_classes` assigns class positions based on relationship levels.
- `_create_relation_object` selects Dia object types, connection ports, and
  orthogonal paths.
- `_route_around_classes` detours routes that would cross intermediate boxes.
- `_position_relation_labels` places independent text objects without
  overlapping boxes, routes, or other labels.

## Supported PlantUML subset

- Input must contain one `@startuml` followed by one `@enduml`. Non-comment
  content outside the block, duplicated markers, and out-of-order markers are
  errors.
- Supported declarations include `class Name`, `class Name {}`, and
  `class Name { ... }`. Qualified names with dots are supported.
- Class members include attributes, operations, parameters, and return types
  with or without types. Visibility is `+`, `-`, `#`, or `~`.
- Relationship operators:
  - `-->` and `<--`: directed associations.
  - `--`: undirected association.
  - `o--` and `*--`: aggregation and composition.
  - `<|--`: generalization; the left class is the parent.
  - `..>` and `<..`: directed dependencies.
  - `..`: dependency without an arrow.
- Quoted multiplicities and `: label` are accepted.
- A class mentioned only in a relationship is created as an external class.
- `package`, `namespace`, `skinparam`, `title`, `hide`, and `show` are ignored.
- Unsupported syntax raises `ValueError` with a line number. Do not silently
  skip input that the parser does not understand.

When changing parser support, update both READMEs and add focused tests for
valid syntax, invalid syntax, and the resulting Dia representation.

## Dia serialization and geometry invariants

- Output is Dia XML in the `http://www.lysator.liu.se/~alla/dia/` namespace.
- Use native Dia UML objects for classes, associations, dependencies, and
  generalizations. Do not replace editable objects with a flattened image.
- Dia UML class corner connection IDs are:
  - `0`: top-left
  - `2`: top-right
  - `5`: bottom-left
  - `7`: bottom-right
- Every connected route endpoint must coincide with the selected class port.
  Preserve the `<connections>` references and matching `orth_points`.
- Routes must remain orthogonal and non-degenerate. A two-point route caused
  Dia to fail during export in a cycle regression; keep multi-segment routes
  and validate unusual geometry with Dia when available.
- Self-relations must use distinct class ports and route outside the class.
- Long relations must not pass through intermediate class boxes.
- Relation labels are separate editable `Standard - Text` objects, not part of
  the connector. Keep them clear of every class box, connector route, and other
  label.
- XML text must be escaped by `xml.etree.ElementTree`; do not hand-build XML
  fragments from untrusted or user-provided strings.

The layout uses topological levels where possible. Cyclic graphs need special
attention: assert that boxes remain separated, routes have no zero-length
segments, and the resulting file is accepted by Dia.

## Development workflow

Run commands from the repository root. No package installation is required.

Run all tests:

```shell
python -m unittest discover -s tests -v
```

Compile the Python files:

```shell
python -m py_compile puml_to_dia.py tests/test_puml_to_dia.py
```

Check whitespace and conflict markers:

```shell
git diff --check
```

For a routing or serialization change, test a representative generated file
with Dia when installed. A successful XML parse is not sufficient proof that
Dia can render a route. The CI suite intentionally does not require Dia or a
GUI.

## Test-writing guidance

- Add a regression test when fixing a bug; first confirm the failing input or
  output shape, then assert the corrected observable behavior.
- Prefer focused tests in the existing test module. Keep tests deterministic,
  local, and independent of network access and Dia installation.
- For geometry, inspect parsed XML coordinates and connection references.
  Include class-box bounds, route segments, and label rectangles as applicable.
- Avoid tests that only restate implementation details or assert arbitrary
  constants. Assert the PlantUML meaning and resulting Dia behavior.
- Keep the suite useful on both Python 3.10 and 3.14, matching GitHub Actions.

## CLI and error behavior

```shell
python puml_to_dia.py input.puml
python puml_to_dia.py input.puml output.dia
```

Without an output argument, the converter uses the input path with a `.dia`
suffix. It creates output parent directories. File, decoding, and parse errors
are printed to standard error and return a non-zero status; do not add
success-shaped fallbacks.

## Documentation, licensing, and releases

- Keep supported syntax and command examples synchronized in both README
  variants.
- State clearly that AI was used as development assistance, while the
  converter has no AI calls or external network use at runtime.
- The project is licensed under GPL-3.0-only. Preserve the `LICENSE` file and
  SPDX identifiers.
- Release archives should contain the source, tests, documentation, license,
  and CI workflow. Exclude `.git`, `__pycache__`, bytecode, and virtual
  environments. Verify the archive can be extracted and its tests run.
- Do not commit, push, publish a release, or change the remote unless the user
  explicitly requests that action.
