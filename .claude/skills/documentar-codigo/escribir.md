# Como se escribe cada docstring (lo que `docs/06` §9.1 no dice)

`docs/06` §9.1 manda: que lleva cada cosa, las tres formas del origen de un numero, sin citas y el ejemplo de `crop_window_size`. Esto lo completa.

## Por tipo de simbolo

- **Modulo:** que contiene y en que unidades trabaja (pixeles de que video, milisegundos de que reloj). Los `__init__.py`, una linea.
- **Constante de modulo:** docstring justo debajo de la asignacion, con su origen.
- **Clase y modelo Pydantic:** `Attributes:` con cada campo, su unidad y sus limites (`Field(ge=0)` -> "0 or more").
- **Funcion publica:** resumen en una linea en imperativo (`Return…`, `Build…`, `Pick…`) que termina en punto; linea en blanco; parrafo de como funciona; `Args:`, `Returns:`, `Raises:` (solo lo que lanza o deja pasar a proposito, y cuando) y `Example:` si hay una formula o el resultado no es obvio.
- **Comando de Typer (`main.py`):** el docstring es el `--help`. Comprueba con `uv run python -m content_engine <comando> --help` que se lea bien. Si un argumento no tiene `help=`, sugierelo en el informe.
- **Si el codigo lo escribio Alex:** no supongas que trae docstrings; si a un simbolo le falta, lo escribes completo (Ruff lo marca con `D1`). La documentacion nunca es trabajo de Alex.
- **Citas viejas:** si un docstring que tocas trae `docs/03 §5.3`, `T2.5` o "Before T2.5…", reemplazalas por el porque en una frase. Las de simbolos que no tocas quedan para la limpieza aparte.

## Formulas y doctests

- La cuenta paso a paso con los numeros de la grabacion de prueba vigente y su tramo de referencia (`docs/00`, fila "Material de prueba"; nunca el de `docs/progreso.md`, que es historico) y despues un doctest (`>>>`) con el resultado real.
- Doctests solo en funciones puras (`*/domain` y `shared/`). En adaptadores, `main.py` y `scripts/`, el `Example:` va en prosa, sin `>>>`.

## Trampas conocidas

- Lineas de maximo 100 caracteres. No uses `\` dentro de un docstring (Ruff D301).
- Edit no encuentra un texto con un espacio duro (U+00A0, por ejemplo `NO_BREAK_SPACE` en `captions_ass.py`): edita alrededor de esa linea (26 nov 2026, T2.4).
- En `apps/web`, Git en Windows deja los archivos en CRLF y Edit los mezcla con LF: el script de comprobacion corre Prettier sobre ellos por eso.
