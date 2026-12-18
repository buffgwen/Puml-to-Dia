# PlantUML to Dia

[Español](README.md) | [English](README.en.md)

Convierte diagramas de clases PlantUML a archivos `.dia` nativos y editables
en Dia. Está escrito en Python y no necesita dependencias externas.

## Requisitos

- Python 3.10 o posterior para ejecutar el conversor y las pruebas.
- Dia solo para abrir y editar los archivos generados.

## Uso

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

## Sintaxis admitida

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

## Pruebas

La suite comprueba el parser, la serialización XML, los tipos de relación Dia,
las conexiones, etiquetas, rutas, distribución de clases y conversión a
archivo. Ejecútala desde esta carpeta:

```powershell
python -m unittest discover -s tests -v
```

## Licencia

Este proyecto se distribuye bajo los términos de GNU GPL versión 3 solamente
(GPL-3.0-only). Consulta el archivo [LICENSE](LICENSE).
