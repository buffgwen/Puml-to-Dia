# PlantUML to Dia

[Español](README.md) | [English](README.en.md)

Convert PlantUML class diagrams into native, editable Dia `.dia` files. The
converter is written in Python and has no external dependencies.

## Requirements

- Python 3.10 or later to run the converter and tests.
- Dia is only required to open and edit generated files.

## Usage

From this directory, convert a file and write the `.dia` file next to the
`.puml` input:

```powershell
python .\puml_to_dia.py .\diagram.puml
```

You can also provide an output path. Missing parent directories are created:

```powershell
python .\puml_to_dia.py .\diagram.puml .\output\diagram.dia
```

Open the generated `.dia` file in Dia to adjust positions, styles, and other
presentation details.

## Supported syntax

The converter supports one `@startuml` ... `@enduml` block and a subset of
PlantUML class diagrams:

- `class Name`, `class Name {}`, and `class Name { ... }` declarations.
- Attributes, operations, parameters, and return types with or without types;
  visibility markers `+`, `-`, `#`, and `~` are supported.
- Relationships `-->`, `<--`, `--`, `o--`, `*--`, `<|--`, `..>`, `<..`, and
  `..`, quoted multiplicities, and labels after `:`.
- `..>` and `<..` become directed dependencies; `..` becomes a dashed
  dependency without an arrow.
- `package`, `namespace`, `skinparam`, `title`, `hide`, and `show` directives
  are ignored.

Classes referenced only by relationships are added as external classes.
Automatic layout arranges classes by dependency levels, leaves room for
labels, and avoids label overlaps with lines and class boxes. Relationships
are connected to class-box corners; routes that would cross an intermediate
class are detoured around the outside of the diagram.

This is not a full PlantUML implementation. Content outside the markers and
unsupported syntax are reported instead of being silently ignored.

## Use of artificial intelligence

AI assistance was used during development to review code, suggest tests, and
improve documentation. The converter does not use AI models or services at
runtime and does not send diagrams to external services.

## Tests

The test suite covers parsing, XML serialization, Dia relationship types,
connections, labels, routing, class layout, and file conversion. Run it from
this directory:

```powershell
python -m unittest discover -s tests -v
```

## License

This project is distributed under the terms of GNU GPL version 3 only
(GPL-3.0-only). See the [LICENSE](LICENSE) file.
