---
name: tarea-del-plan
description: Ejecuta una tarea del plan de trabajo del Content Engine (T1.1, T2.4, T3.3, T5.6...). Usala siempre que se nombre una tarea "T*.*", se diga "vamos con T1.3", "empecemos la T2.4", "siguiente tarea" o "que toca ahora", o se vaya a construir algo que es una tarea de docs/07. Tambien cuando se pregunte en que quedo el proyecto, o se quiera cerrar una tarea y dejar el progreso anotado.
---

# Ejecutar una tarea del plan

El plan de trabajo (`docs/07-plan-de-trabajo.md`) esta escrito como un tutorial: cada tarea dice que se construye, que se aprende y los pasos en orden, cada uno con su comprobacion (✔). Esta skill es como se recorre.

## 1. Situate antes de empezar

1. Lee la linea de **progreso** en `CLAUDE.md`: dice cual es la tarea siguiente. El registro completo esta en `docs/progreso.md`.
2. Abre `docs/07-plan-de-trabajo.md` y busca la tarea exacta (`### T1.3 · ...`). Trae: **que vas a construir**, **que vas a aprender**, **lee antes**, los **pasos** con su ✔ y **terminaste cuando**.
3. Lee la seccion que indique "**Lee antes**". Es la parte del diseño que esa tarea implementa; sin eso se termina improvisando.
4. Si la tarea toca algo que no esta decidido en los documentos, **pregunta antes de asumir** en lugar de resolverlo por tu cuenta.
5. **Rama:** crea `feat/…` desde `main` actualizado (`git pull --ff-only`). Borra una rama vieja solo si su PR esta fusionado: `test "$(gh pr view <rama> --json state --jq .state)" = MERGED` tiene que dar exito antes del `git branch -D` y del `git push --delete`, en el mismo comando. Si da otro estado, detente y avisa (26 nov 2026: se borro la rama de un PR abierto y GitHub lo cerro).

Las comprobaciones ✔ estan en `docs/07`, no en ClickUp: las subtareas de ClickUp traen el texto del paso pero no el comando que lo verifica.

## 2. Anuncia el alcance

En pocas lineas, antes de tocar nada: **que se va a construir** y para que sirve en el producto (concreto: "con esto el operador ya puede..."), **que se aprende** en la tarea y **cuantos pasos** son.

Despues, el **modo de trabajo** (2 dic 2026, `docs/00`, fila "Modos de trabajo"), que elige Alex por tarea o por paso:

- **"Alex programa":** Alex escribe el codigo del producto; Claude lo guia, corre las ✔ y explica los errores, pero no escribe codigo del producto salvo que Alex se lo pida.
- **"Claude programa, Alex supervisa":** Claude escribe el codigo, lo explica paso a paso y Alex aprueba.

Si Alex no dijo cual, preguntalo con AskUserQuestion antes del primer paso; si quiere cambiarlo a mitad, se vuelve a preguntar en ese paso.

## 3. Un paso a la vez

Para cada paso del plan:

1. **Que hace** y por que va en ese orden.
2. **Que archivo** se escribe, donde va y que debe contener. En el modo "Alex programa", Claude lo describe (funciones, firma, que reciben y devuelven, reglas que aplica) y Alex lo escribe; antes de la comprobacion, Claude lee lo que escribio.
3. **Como comprobar que funciono** (el ✔ del plan): el comando y que deberia aparecer. Si el paso no trae ✔ en el documento, define una comprobacion concreta y verificable. Las corre Claude en los dos modos.
4. **No sigas al paso siguiente sin la comprobacion en verde.** Si falla, diagnostica antes de cambiar codigo: lee el error, ubica cual de los pasos anteriores lo causa. En el modo "Alex programa", explica el error y la linea y deja que Alex lo arregle, salvo que pida el arreglo. Los docstrings que faltan (`D1` de Ruff) no cuentan como falla: los escribe la skill `documentar-codigo` al cerrar (§5).

## 4. Respeta las reglas del proyecto mientras construyes

Las reglas de `CLAUDE.md` valen tambien dentro de una tarea del plan: no tomes un atajo que rompa el dominio puro, las escrituras por `rpc` o los limites entre modulos. Si el camino corto rompe una regla, dilo y usa el bueno.

Para el detalle que no esta en `CLAUDE.md`: la skill `arquitectura` (flujo, estados, cola, modulos, Edit Spec) y la skill `interfaz` (pantallas y componentes). La skill `revisar-codigo` revisa el codigo contra las reglas al cerrar la tarea (§5, paso 2).

## 5. Cierra la tarea

Cuando se cumpla el "**terminaste cuando**" del documento, el cierre sigue **este orden fijo** (`docs/00`, filas "Modelos y orden de los agentes" y "Skills en vez de agentes"). Cada skill se lanza **una sola vez**; `documentar-codigo` nunca va antes de `revisar-codigo` ni en paralelo con ella, porque cada cambio de codigo posterior le obliga a otra pasada completa (T2.5: 3 pasadas, ~725k tokens). Las skills que corren aparte reciben el contexto del cambio del script `.claude/scripts/contexto-del-cambio.mjs`: no les pases tu explicacion ni la lista de archivos, solo los argumentos que pide cada una.

**Tarea sin codigo del producto** (solo configuracion o `docs/`, como la T3.1 con `supabase/config.toml`): se saltan `revisar-codigo`, los arreglos, `documentar-codigo` y `explicar-codigo`, sin preguntar; quedan `pnpm lint` y `pnpm test` en verde, `revisar-docs` y los pasos 7 a 11, y la linea de progreso dice "sin codigo del producto: sin revisor, documentador ni explicador" (2 dic 2026, indicado por Alex en la T3.1).

1. **Codigo terminado (lo haya escrito Alex o Claude) y `pnpm lint` y `pnpm test` en verde** en la raiz; el CI repite lo mismo en el PR y no deja fusionar si falla. Unica excepcion hasta el paso 5: errores `D1` de Ruff (docstrings que faltan), que son el trabajo de `documentar-codigo`; el hook de cierre tampoco los cuenta (2 dic 2026).
2. **Las revisiones, una tras otra y sin arreglar nada entre ellas** (ninguna edita el repo). Antes, **pregunta a Alex si quiere la explicacion** (AskUserQuestion): una skill que corre aparte no puede preguntar. Las skills que corren aparte no se ejecutan en paralelo aunque se lancen en el mismo mensaje (medido el 14 dic 2026), y juntas tardan alrededor de 1,5 min:
   - `revisar-codigo`, con argumentos: quien escribio el codigo y, si no es `main` contra el arbol de trabajo, el rango. Revisa igual en los dos modos.
   - `revisar-docs`, con la decision o el cambio de la tarea (ver el paso 9).
   - `explicar-codigo`, si Alex dijo que si: quien escribio el codigo (no tu explicacion: es independiente), la ruta de salida de la pagina y la ruta local de la ultima pagina publicada, para que parta de ella: leela antes con `Artifact` (`action: "read"`), que la guarda en un archivo (hoy, la de la T2.7, https://claude.ai/artifact/Bf9ih211nnashqVnzXt4Ub, y la de la camara virtual, https://claude.ai/artifact/BBV9u5zuWy8u5AhMukqXao). Si devuelve una pagina, publicala como artifact y muestra a Alex sus diferencias con `docs/` y sus preguntas de comprobacion antes de abrir el PR. Si dice que no, la linea de progreso del paso 8 dice "sin explicador, a pedido de Alex" (2 dic 2026).
3. **Arreglos** de sus hallazgos, hechos por quien programa en el modo de la tarea, y `pnpm lint` y `pnpm test` otra vez en verde (con la misma excepcion `D1`). Desde aqui el codigo no cambia; si hiciera falta, vuelve al paso 2 antes de seguir.
   - Un arreglo que propone el revisor se comprueba contra la funcion que **consume** el dato antes de aplicarlo (1 dic 2026, T2.7: pasar las palabras crudas a `check_captions`, como sugirio, hizo fallar "caption words", porque esa comprobacion no filtra por el timeline).
   - Si los arreglos tocan audio, cortes o imagen de algo que Alex ya vio u oyo, guarda antes la salida intermedia (timeline, palabras, zooms), comparala despues y, si cambia, Alex vuelve a verlo: las comprobaciones no oyen (T2.7: los 3 clips pasaban mientras se comian silabas).
4. **Numeros medidos a `docs/`.** Si la tarea midio un dato que todavia no esta en `docs/`, anotalo en su documento, para que `documentar-codigo` encuentre el origen y lo explique en el docstring sin citarlo (`06` §9.1; 26 nov 2026: "FFmpeg 7 y 8 no se probaron" solo estaba en el encargo); si midio un tiempo real, anotalo en `03` §9. Si la tarea cambio un numero del tramo de prueba, busca el valor viejo tambien en `worker/src/` (docstrings y doctests) y en todo `docs/` (formulas y cadenas de filtros incluidas), y anota el par viejo -> nuevo para el paso 5 (30 nov 2026, T2.5: la sincronia 9,3 ms y los 33476 ms de audio quedaron en `verify.py` y `clip_probe.py`; 1 dic 2026, T2.7: `limit=0.794328` quedo en `03` §5.6 y `04` §4.1 con el techo ya en −2,5). Una cifra que resume una tabla (suma, diferencia, rango) se recalcula con las filas de esa tabla (T2.7: "sin verify 37–57 s" no salia de la tabla de al lado, que daba 43–63). Si la tarea cambio el timeline o el camino, los ejemplos citados por numero de fotograma se vuelven a buscar en los datos nuevos (T2.7: el "fotograma 1313" de C ya no existia; el caso actual era el 1303). Si dos reglas nuevas mueven el mismo numero, se mide cada una por separado antes de atribuir la cifra (T2.7: el paso de 40,1 a 42,8 s se atribuyo al mapa de sonido y 1,3 s eran de la pausa de 600 ms). Si el dato medido aparece en una tabla de estimacion (tokens y llamadas en `05` §8, tiempos en `03` §9), actualizala tambien. Cada rango dice su unidad: por llamada, por momento, por clip (1 dic 2026, T2.6: `05` §8 seguia con 4k de entrada contra ~6200 medidos, y "2072–3858 tokens por llamada" era en realidad por momento).
5. **Skill `documentar-codigo`, una vez, solo lo cambiado:** argumentos: quien escribio el codigo y los pares viejo -> nuevo del paso 4 (los simbolos cambiados se los arma el script `contexto-del-cambio.mjs`). Comprueba solo lo suyo (Ruff y doctests de los archivos que toco, Prettier en la web). Es lo unico que escribe docstrings, tambien sobre el codigo de Alex: la documentacion nunca es trabajo de Alex. Despues, `pnpm lint` y `pnpm test` en verde, ya sin excepciones.
6. Si los arreglos del paso 3 cambiaron una formula o un numero que `explicar-codigo` explico, dile a Alex cual, junto a la explicacion; no se vuelve a lanzar.
7. Marca la tarea y sus subtareas como hechas en ClickUp (space **Content Engine**, carpeta **Fase 0 y Fase 1**, listas S1 a S6).
8. **Anota el progreso**: agrega una linea a `docs/progreso.md` (fecha, tarea terminada y una nota breve si hace falta) y reemplaza la linea de **Progreso** en `CLAUDE.md` con la ultima tarea cerrada y la siguiente. Una linea, no un informe; si no hubo explicador, la linea lo dice ("sin explicador, a pedido de Alex"). Si la linea remite a `docs/00`, la fila de la tarea tiene que existir ahi antes del PR (1 dic 2026, T2.6: la linea decia "ver `00`" y `00` no tenia ninguna fila de la tarea).
9. Si en la tarea aparecio una decision nueva o algo que contradice un documento, propon actualizar `docs/` y `docs/00-resumen-decisiones.md`, con lo que devolvio `revisar-docs`. Un dato de ejemplo que fija valores del producto (reglas base, topes, mix, cuentas del seed) es una decision y va a `00` con su fecha (2 dic 2026, T3.2: el contenido de las reglas base v1 solo vivia en `seed.sql`). Busca tambien con Grep en todo `docs/` las palabras de la decision (por ejemplo `sendcmd`, `PyAV`, "se valida en la Fase 0") y reescribe los textos que la siguen dando por pendiente (riesgos, tareas futuras de `07`; 26 nov 2026: al cerrar la T2.3 quedaron asi `03` §10, §11 y la T2.7). Busca tambien las palabras del comportamiento **viejo** que la decision reemplaza, en tablas de valores por defecto, filas resumen y pasos de `07` (26 nov 2026, T2.4: "tercio inferior … dentro de la zona segura" quedo en `03` §5.4 y en el paso 5 cuando ya ganaba "debajo de la cara"). Si la tarea renombro una variable de entorno o un archivo, busca el nombre viejo en `docs/`, `CLAUDE.md`, `.claude/` y `.env.example`; si creo un comando o una herramienta, busca "hoy solo" y "por ahora" (14 dic 2026, T3.5: `SERVICE_ROLE` seguia en `00`, `01`, `02`, `06`, `07` y el hook, y "hoy solo `lint:worker`" en `06` §10 y `CLAUDE.md`). Un recuento que crece (las comprobaciones de `verify-clip`) se escribe con la tarea que lo fijo ("10 hasta la T2.3, 14 desde la T2.5"); y un valor por defecto que no viene de la agencia se marca asi en su tabla y va a "Pendientes de confirmar con la agencia" de `07` (30 nov 2026, T2.5: "10 de 10" se leia como actual en `03` y `00`, y el −1 dBTP figuraba como regla de la agencia). Si la tarea escribio SQL que `docs/02` muestra como ejemplo (funciones, politicas, columnas, checks), reescribe ese bloque copiandolo de la migracion, no al reves (2 dic 2026: en la T3.2 se desviaron `numeric` y los checks, y en la T3.3 `search_path` y `coalesce`). Si la tarea creo un puerto o un adaptador, compara su nombre y su firma con la tabla de `01` §7 y con la skill `arquitectura` (1 dic 2026, T2.6: `JsonLlm` quedo como `LLMProvider` con otra firma en los dos).
10. Registra los aprendizajes de la tarea (los que propusieron las skills que corren aparte y los que surgieron en la conversacion) con la skill `registrar-aprendizaje`.
11. Abre el PR.

## Si lo que se pide no es una tarea del plan

Puede pertenecer a una fase todavia sin planificar: solo estan escritas la Fase 0 y la Fase 1. Dilo, y ofrece dos caminos: planificarla primero con el formato de `docs/07`, o hacerla como trabajo suelto sabiendo que queda fuera del plan.

## Como acompañar

Si el entorno local aporta reglas sobre el trato (cuanto codigo entregar, como explicar, en que idioma, a que ritmo), tienen prioridad sobre el tono de esta skill.
