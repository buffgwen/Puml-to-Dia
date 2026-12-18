# PlantUML to Dia

[Español](#español) | [English](#english) | [English-only README](README.en.md)

## Español

Convierte diagramas de clases PlantUML a archivos `.dia` nativos y editables
en Dia. Está escrito en Python y no necesita dependencias externas.

### Requisitos

- Python 3.10 o posterior para ejecutar el conversor y las pruebas.
- Dia solo para abrir y editar los archivos generados.

### Uso

Desde esta carpeta, convierte un archivo y crea el `.dia` junto al `.puml`:

```powershell
python .\puml_to_dia.py .\diagram.puml
```

También puedes indicar una ruta de salida. Se crean las carpetas necesarias:

```powershell
python .\puml_to_dia.py .\diagram.puml .\output\diagram.dia
```

Abre el `.dia` generado con Dia para ajustar manualmente posiciones, estilos y
detalles de presentación.

### Sintaxis admitida

El conversor admite un único bloque `@startuml` ... `@enduml` y un subconjunto
de diagramas de clases:

- `class Nombre`, `class Nombre {}` y `class Nombre { ... }`.
- Atributos, operaciones, parámetros y retornos con o sin tipo, y visibilidad
  `+`, `-`, `#` o `~`.
- Relaciones `-->`, `<--`, `--`, `o--`, `*--`, `<|--`, `..>`, `<..` y `..`;
  multiplicidades entre comillas y etiquetas después de `:`.
- `..>` y `<..` se convierten en dependencias dirigidas; `..` genera una
  dependencia discontinua sin flecha.
- Directivas `package`, `namespace`, `skinparam`, `title`, `hide` y `show`,
  que se ignoran durante la conversión.

Las clases mencionadas únicamente en relaciones se añaden como clases
externas. El posicionamiento automático organiza las clases por niveles de
dependencia, deja espacio para las etiquetas y evita que estas se solapen con
las líneas o las cajas. Las relaciones quedan conectadas a las esquinas de las
cajas; si una ruta cruza una clase intermedia, se desvía por el exterior del
diagrama.

No se implementa toda la sintaxis de PlantUML. El conversor rechaza contenido
fuera de los marcadores y avisa cuando encuentra sintaxis no admitida, en vez
de omitirla silenciosamente.

### Uso de inteligencia artificial

Se utilizó asistencia de IA durante el desarrollo para revisar código, proponer
pruebas y mejorar la documentación. El conversor no incorpora modelos ni
servicios de IA en ejecución y no envía los diagramas a servicios externos.

### Pruebas

Ejecuta la suite desde esta carpeta:

```powershell
python -m unittest discover -s tests -v
```

### Licencia

Este proyecto se distribuye bajo los términos de GNU GPL versión 3 solamente
(GPL-3.0-only). Consulta el archivo [LICENSE](LICENSE).

## English

Convert PlantUML class diagrams into native, editable Dia `.dia` files. The
converter is written in Python and has no external dependencies.

### Requirements

- Python 3.10 or later to run the converter and tests.
- Dia is only required to open and edit generated files.

### Usage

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

### Supported syntax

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

### Use of artificial intelligence

AI assistance was used during development to review code, suggest tests, and
improve documentation. The converter does not use AI models or services at
runtime and does not send diagrams to external services.

### Tests

Run the test suite from this directory:

```powershell
python -m unittest discover -s tests -v
```

### License

This project is distributed under the terms of GNU GPL version 3 only
(GPL-3.0-only). See the [LICENSE](LICENSE) file.
