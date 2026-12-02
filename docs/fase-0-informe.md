# Informe de la Fase 0

**Fecha:** 1 dic 2026 · **Tareas:** T1.1 a T2.7 · **Material:** la grabación de prueba (una persona a cámara, horizontal, en inglés, 198 s, 309 palabras; `worker/tests/fixtures/example-video.mp4`) y el Edit Spec de Guidepost.

**Pregunta de la Fase 0** (`03` §10): ¿el pipeline propio produce clips aceptables con videos reales antes de construir la app?

**Respuesta corta: sí, con una salvedad.** Un solo comando (`prototype`) va de la grabación al clip final en 1–2,5 min (63–141 s según la carga de la computadora), y los 3 clips de prueba pasan 22 de 23 comprobaciones automáticas (el aviso que queda es conocido y depende del encuadre de la grabación). Alex los vio en el celular y quedaron bien ("Ya suena bien"). La salvedad: **todos los problemas de cortes que se oyeron vinieron de los tiempos de palabra de AssemblyAI**, no de las decisiones de Claude. Se corrigieron con reglas que miran el sonido real, probadas con una sola grabación. Para la Fase 1 se propone alinear cada palabra con el audio antes de cortar (§6).

Falta un paso del entregable de `03` §10: la comparación lado a lado con la muestra aprobada del 5 nov. Queda **pendiente con la agencia** (§7).

---

## 1. Qué se construyó

Comandos del worker, sin base de datos ni web (`uv run python -m content_engine <comando>`, desde `worker/`):

| Tarea | Comando | Qué hace |
| --- | --- | --- |
| T1.4 | `extract-audio`, `transcribe` | Audio de la grabación y transcripción con AssemblyAI (palabras con tiempos, muletillas, glosario) |
| T1.5–T1.6 | `cut` | Timeline (de palabras a cortes) y el intermedio cortado |
| T2.1 | `detect-faces` | Cajas de cara con MediaPipe y la pista principal |
| T2.2 | `camera-path` | Camino de la ventana 9:16: zona muerta, resorte, zooms, puentes de corte |
| T2.3 | `compose`, `verify-clip` | Recorte variable con `sendcmd` y escala a 1080x1920; comprobaciones medidas sobre el clip |
| T2.4 | `captions` | Subtítulos ASS palabra por palabra, quemados con libass |
| T2.5 | (dentro de `compose`) | Audio a −14 LUFS en dos pasadas con limitador de picos |
| T2.6 | `decide-clip` | Claude devuelve el JSON de decisiones de un momento |
| T2.7 | `prototype` | Todo lo anterior encadenado, más el hook en pantalla y el mapa de sonido |

`prototype` recibe la grabación, su transcripción y un momento (`--from/--to`, y Claude decide) o una decisión ya guardada (`--decision`, sin gastar en la API). Hace, en orden: decisión → mapa de sonido del original → timeline → corte → caras → camino de cámara → subtítulos y hook → compose → las 23 comprobaciones. Deja todo en `--out`, incluido `timings.json` con lo que tardó cada parte.

Los 3 clips de prueba se hicieron con las decisiones que Claude dio en la T2.6 (`tests/fixtures/example-decision-A.json`, `-B` y `-C`), así que no costaron nada en la API.

| Clip | Palabras | Duración | Comprobaciones |
| --- | --- | --- | --- |
| A | 0–108 | 42,8 s | 22 de 23 (aviso: zona segura) |
| B | 109–186 | 35,7 s | 22 de 23 (aviso: zona segura) |
| C | 187–308 | 50,7 s | 22 de 23 (aviso: zona segura) |

---

## 2. Los 7 experimentos (`03` §10)

| # | Experimento | Estado | Cómo quedó |
| --- | --- | --- | --- |
| 1 | Timeline con muletillas, pausas y J cuts: ningún corte se come una sílaba | **Cumplido en la T2.7**, con reglas de sonido | Con solo los tiempos de AssemblyAI se comían sílabas ("S" de "So,", "A" de "AEO", "percent" de "10%"). Con el mapa de sonido (§4) Alex no oyó más cortes bruscos en los 3 clips |
| 2 | Encuadre 16:9 → 9:16: cara completa, sin temblores | **Cumplido** (T2.2–T2.3, ajustado en la T2.7) | 0 fotogramas con la cara afuera en los 3 clips. En la T2.7 aparecieron temblores de 1 px por redondeo; se arreglaron con histéresis de 1 px (§4) |
| 3 | Zooms y puentes con recorte variable (`sendcmd`) | **Cumplido en la T2.3** | `sendcmd` sobre `crop` con `exact=1`; el plan B (PyAV) no hizo falta |
| 4 | Subtítulos Figtree, naranja sobre negro, resaltado por palabra | **Cumplido en la T2.4** | Sincronía ≤ ½ fotograma (16,7 ms), 0 fotogramas sobre la cara |
| 5 | Audio a −14 LUFS, sin efectos de sonido | **Cumplido en la T2.5**, techo ajustado en la T2.7 | Con 7 clips de la grabación (A, B, C y otros 4 momentos) el techo de −2 dBTP no alcanzaba; con −2,5 pasan los 7 (§5) |
| 6 | JSON de decisiones de Claude sobre 3 momentos | **Cumplido en la T2.6** | JSON válido sin intervención en A, B y C; B necesitó una reparación |
| 7 | Tiempo por clip ≤ 3 min | **Cumplido en la T2.7** | 63–141 s por clip con todas las comprobaciones (§3) |

---

## 3. Tiempos (experimento 7)

Medidos en la computadora del desarrollador con las decisiones guardadas. La carga de la máquina cambió hasta un 46 % entre corridas, así que se dan como rango; la tabla es la última corrida, en segundos.

| Parte | A (42,8 s) | B (35,7 s) | C (50,7 s) |
| --- | --- | --- | --- |
| Sonido + timeline | 0,3 | 0,4 | 0,4 |
| Corte (intermedio) | 14,1 | 11,4 | 18,1 |
| Caras | 5,1 | 4,2 | 5,8 |
| Leer el intermedio | 11,6 | 10,9 | 15,5 |
| Camino de cámara | 0 | 0 | 0,1 |
| Subtítulos + hook | 0 | 0 | 0 |
| Compose | 17,0 | 15,9 | 22,5 |
| Verify (23 comprobaciones) | 51,2 | 47,5 | 67,1 |
| **Total** | **99** | **90** | **130** |
| Otras corridas | 71–107 | 63–90 | 90–141 |

- **Sin verify:** 43–63 s por clip en la corrida de la tabla (37–57 s en otras corridas).
- **Con Claude** (si el momento no trae decisión guardada) hay que sumar 19–33 s (medido en la T2.6).
- **Lo que se puede acelerar:** *verify* es más de la mitad del tiempo, porque compara cada fotograma con su ventana; en producción podría comparar una muestra (`03` §9 ya lo proponía). "Leer el intermedio" (9–16 s) se usa solo para saber su tamaño, que `probe_video` da sin decodificarlo.

### CRF y preset definitivos: CRF 20, preset `faster`

Hasta la T2.6 eran CRF 18 y `veryfast`, sin medir. Se midieron sobre el clip C de 48,3 s (compose completo) comparando con una codificación casi sin pérdida (CRF 1) con VMAF, una medida de calidad que imita al ojo (100 = idéntico):

| preset | CRF | compose | VMAF medio | VMAF peor fotograma | MB |
| --- | --- | --- | --- | --- | --- |
| veryfast | 16 / 18 / 20 / 23 | 17,9 / 19,1 / 17,9 / 15,6 s | 98,32 / 97,60 / 96,48 / 93,86 | 94,17 / 92,79 / 90,94 / 87,00 | 58,3 / 43,3 / 32,3 / 21,1 |
| **faster** | 16 / 18 / **20** / 23 | 27,0 / 24,7 / **23,1** / 21,5 | 98,89 / 98,59 / **98,03** / 96,71 | 94,97 / 94,00 / **92,64** / 90,10 | 64,0 / 49,0 / **37,8** / 25,8 |
| fast | 16 / 18 / 20 / 23 | 32,9 / 30,6 / 28,7 / 26,1 | 98,94 / 98,66 / 98,20 / 96,95 | 94,99 / 94,17 / 92,60 / 90,11 | 67,2 / 51,6 / 40,1 / 27,5 |
| medium | 16 / 18 / 20 / 23 | 38,6 / 35,0 / 32,1 / 28,2 | 98,94 / 98,63 / 98,15 / 96,84 | 95,07 / 94,06 / 93,10 / 90,43 | 62,2 / 47,1 / 35,7 / 23,8 |
| slow | 16 / 18 / 20 / 23 | 53,2 / 47,2 / 42,7 / 36,6 | 98,93 / 98,64 / 98,15 / 96,71 | 95,31 / 94,54 / 93,23 / 90,75 | 60,9 / 46,2 / 34,7 / 22,7 |

`faster` con CRF 20 da casi la calidad de `fast`, `medium` o `slow` (VMAF 98,0 contra 98,2) en menos tiempo, y más calidad que `veryfast` con CRF 18 (98,0 contra 97,6) con un archivo más chico. Decidido por Alex.

El peor parecido de un fotograma de C con su ventana (37,2 dB, en los últimos fotogramas) viene del contenido, no de la codificación: con CRF 1 da 38,9, con CRF 18 37,5 y con CRF 20 37,2.

---

## 4. Lo que no funcionó al principio y cómo se resolvió

Alex vio los 3 clips en el celular. La imagen y los zooms se veían bien; los problemas estaban en los cortes de audio.

### Los tiempos de AssemblyAI no alcanzan para cortar

AssemblyAI marca las palabras más cortas de lo que suenan. En las 40 pausas de más de 500 ms de la grabación:

| | Mediana | Percentil 90 | Máximo |
| --- | --- | --- | --- |
| El sonido sigue después del final marcado | 35 ms | 224 ms | 437 ms ("40%.") |
| El sonido empieza antes del inicio marcado | 85 ms | 253 ms | 422 ms |

El margen fijo de la T1.5 (60 ms antes, 120 ms después) no cubría esos casos. Casos concretos que oyó Alex:

- **C, "So,":** se perdían 135 ms de la "S".
- **A, "AEO":** AssemblyAI estiró "about" (903 ms) sobre la "A" de "A-E-O"; se oía "EO".
- **B, "10%.":** "ten percent" vino como una sola palabra con el tiempo de "ten"; el "percent" llega 250 ms después.
- **C, "Second":** AssemblyAI escribió "Second, second," y le dio a la primera copia un tramo casi mudo; Claude conservó esa y se oía "Se".
- **B, "Why?":** la pausa de 2271 ms antes de la pregunta quedaba en 180 ms y sonaba brusca.

### El mapa de sonido (`sound.py`, `SoundMap`)

En vez de confiar solo en las marcas de AssemblyAI, el worker mide el sonido real del original y ajusta cada borde de corte a él. El nivel se mide en bloques de 10 ms; el ruido de la sala es el percentil 10 de esos niveles; "hay sonido" es estar 12 dB por encima del ruido; los tramos de sonido de menos de 60 ms se descartan y los huecos de hasta 120 ms se unen. Con un umbral de 6 dB el ruido del final de C (la oradora se mueve fuera de cuadro) contaba como voz; 12 dB / 120 ms / 60 ms se eligió entre 27 combinaciones probadas.

Reglas que usan el mapa (todas en el timeline):

1. **Cada borde se estira hasta donde suena**, como mucho 500 ms (`SOUND_REACH_MS`) y nunca dentro de la palabra vecina; después se suman los márgenes de siempre (60 ms antes, 120 ms después).
2. **Cifras** ("10%", "40%"): el final puede estirarse hasta 1000 ms y saltar silencios de hasta 300 ms (`NUMBER_REACH_MS`, `NUMBER_JOIN_MS`), porque "percent" llega tarde.
3. **Palabra repetida en el borde de un corte de Claude:** se conserva la copia con más sonido.
4. **Palabra quitada que "derrama" sonido sobre la siguiente:** ese sonido es de la siguiente (`SoundMap.spilled_start`, silencio mínimo de 200 ms, `SPILL_SILENCE_MS`). Resolvió "AEO".
5. **Pausa larga tras fin de frase:** si después de `.` `?` `!` la pausa original pasa de 1 s, quedan 600 ms (300 por lado) en vez de ~180 ms. Resolvió "Why?".
6. **Fundido de 10 ms** en cada unión de audio (`JOIN_FADE_MS`), para que no haga clic.

### Temblores de 1 px en la cámara

El redondeo de la posición a píxeles enteros convertía giros suaves en idas y vueltas. Ejemplo en C, fotograma 1303: la posición exacta fue 1139,56 → 1139,47 → 1139,50, y redondeada 1140 → 1139 → 1140. Se agregó **histéresis de 1 px** (`ROUNDING_HOLD_PX`): la posición redondeada no cambia hasta que la exacta se aleja 1 px de ella. Primero se probó 0,75 px y falló en A.

### Comprobaciones que marcaban falsos problemas

Dos reglas de `path_checks` se ajustaron, porque marcaban movimientos que se veían bien:

- **Los picos de un movimiento suave no son vaivenes:** a → b → a no cuenta si en los 3 fotogramas anteriores la cámara venía yendo hacia b (`TURN_LOOKBACK_FRAMES = 3`).
- **Un movimiento de más de 20 px no es salto si la cara se movió lo mismo:** el límite pasa a ser el borde más rápido de la cara + 1 px.

---

## 5. Decisiones de la T2.7

Todas tomadas por Alex sobre los clips o las mediciones; quedan en `docs/00` y en `03`.

| Decisión | Valor | Motivo |
| --- | --- | --- |
| Hook en pantalla | Figtree Bold 60, blanco #FFFFFF, `keywords` en naranja #FF7B2A, caja negra, arriba desde y = 160, de 0 a 3 s | Opción 1 de las mostradas sobre fotogramas reales. Medido: caja en y = 160–313, a 33–85 px de la cara |
| Logo | Ninguno | La regla base dice "none" |
| Codificación | CRF 20, preset `faster` | §3 |
| Techo del limitador | −2,5 dBTP (antes −2) | Con −2 el AAC subió el pico hasta 1,3 dB y 2 de 7 clips (A, B, C y otros 4 momentos de la misma grabación) pasaron de −1 dBTP (peor −0,7); con −2,5 el peor queda en −1,6 dBTP y el volumen en −14,5 a −14,9 LUFS, 7 de 7; con −3, 2 clips quedan bajo −15 LUFS. La subida del AAC no es pareja (C: +0,1 dB con −2 y +0,9 con −2,5) |
| Cortes ajustados al sonido | §4 | Problemas oídos en el celular |
| Histéresis de la cámara | 1 px | §4 |
| `prototype --decision` | Acepta una decisión guardada | Regenerar sin gastar. Si llama a Claude, peor caso ~0,38 USD por momento (2 llamadas; 6200 + 22 200 tokens de entrada y 16 000 + 16 000 de salida, Sonnet 5.5 a 2/10 USD por millón) |
| Comparación del paso 4 | Contra la lista de control de Guidepost y las reglas base | La muestra del 5 nov queda pendiente con la agencia (§7) |

**Del resto de la Fase 0** (detalle en `00` y `03`): el recorte variable quedó con `sendcmd` en la T2.3 (PyAV descartado: el render reproduce el camino fotograma por fotograma, así que un temblor solo puede venir del camino); el audio, con ganancia fija y limitador a 192 kHz (T2.5); la decisión de Claude, con salida estructurada y una reparación como llamada nueva (T2.6).

### Hook de 3 s: lo que se vio en los 3 momentos

La regla "hook en los primeros 3 s" se cumple en los tres, pero no siempre con un hook verbal real:

- **A** abre fuerte: "Here's something most businesses haven't noticed yet".
- **C** abre con una pregunta: "So, what can you do about it? 3 things".
- **B** abre débil: "So, let me give you a real example." La regla pasa sola y lo que engancha es el texto en pantalla.

Para la Fase 1 conviene que `check_decision` o el prompt distingan una frase de transición de un hook.

---

## 6. Hallazgo principal y propuesta para la Fase 1

**Todos los problemas de cortes salieron de los tiempos de AssemblyAI, ninguno de las decisiones de Claude.** Las reglas del mapa de sonido los corrigen en esta grabación, pero se ajustaron con un solo video: con otra voz, otra sala u otro idioma pueden aparecer casos nuevos.

**Propuesta:** en la Fase 1, alinear cada palabra con el audio (*forced alignment*: un modelo que, dado el texto ya conocido, ubica en qué milisegundo empieza y termina cada palabra) antes de cortar, y dejar el mapa de sonido como red de seguridad. Hay que elegir la herramienta y medir su costo y su tiempo.

Otra lección: **las comprobaciones no oyen.** Los 3 clips pasaban las comprobaciones mientras se comían sílabas. Antes de cerrar un cambio en el audio o en los cortes, alguien tiene que escuchar los clips.

---

## 7. Límites conocidos y pendientes

**Límites del código** (a resolver en la Fase 1 o cuando aparezcan):

- `verify-clip` suelto arma el timeline con `build_timeline(--from, --to)`, sin decisión ni mapa de sonido: no sirve para clips de `prototype` (marca saltos falsos). La verificación válida es la de `prototype`.
- `check_decision` sin mapa de sonido (como en el paso de Claude) calcula duraciones más cortas que las reales: hoy 41,4, 33,0 y 49,5 s contra 42,8, 35,7 y 50,7 s (A, B, C); el mapa suma 1,4–2,7 s después de decidir. Con el timeline de la T2.6 eran 40,1, 31,8 y 48,3 s: la pausa de 600 ms tras fin de frase suma 1,26 s por clip. El paso `clip.decide` debería usar el mismo mapa.
- El subtítulo de C dice "second," en minúscula: es el texto de la copia con voz.
- Los `caption_fixes` de Claude se validan pero `prototype` no los aplica a los subtítulos (ninguno de los 3 clips trae correcciones).
- `measure_sound_levels` carga todo el audio en memoria: pico de 19,8 MB en los 198 s de la grabación, unos 360 MB por hora.
- Las comprobaciones del hook miden `hook.ass` dibujado aparte: no ven un hook que falte en el clip (lo cubre una prueba de integración). Un hook que necesite 3 líneas recién se descubre en "hook clear of face", después del render.
- La regla nueva de saltos acepta un movimiento de más de 20 px si la cara se movió lo mismo: si la detección de cara da un salto falso de un fotograma, la ventana lo sigue y la comprobación no lo marca.
- Valores elegidos por el desarrollador o probando con una sola grabación: `SOUND_REACH_MS` (500), `SPILL_SILENCE_MS` (200), los 12 dB, 60 ms y 120 ms del mapa (elegidos entre 27 combinaciones probadas con esta grabación) y los 3 fotogramas de `TURN_LOOKBACK_FRAMES`. Los 600 ms tras fin de frase, el umbral de 1 s y los 1000 y 300 ms de las cifras los decidió Alex al oír los clips, también con esta sola grabación.
- Aviso de zona segura en los 3 clips: con la grabación en primer plano los subtítulos, debajo de la cara, caen en la zona de botones (`03` §11, ya conocido desde la T2.4).

**Lo que encontró la revisión de código y se arregló** (sin cambiar los 3 clips: sus timelines, palabras de subtítulos y zooms salen idénticos):

- Dos cortes vecinos estirados hacia el sonido podían cruzarse y repetir audio (no pasaba con `pause_max_ms` 500; con 400 la grabación repetía 418 y 466 ms). Ahora se unen en el punto medio.
- El cambio a la copia con voz de una palabra repetida se hacía después de validar la decisión: un zoom o una palabra clave sobre la copia quitada habría detenido `prototype`. Ahora el cambio produce una decisión nueva, con los índices trasladados, que se vuelve a validar con `check_decision` y el mapa de sonido. `prototype --decision` también exige `--from/--to` para esa validación.
- Si el sonido seguía de corrido desde una palabra quitada, el corte siguiente traía de vuelta su cola. Ahora no se mueve hacia ella.
- Un audio con más de 10 % de silencio digital hacía que el ruido de la sala contara como voz. Ahora el silencio digital (≤ −90 dB) no cuenta para medir el ruido.
- Lo esperado por la comprobación de palabras de los subtítulos sale de la decisión, no de la misma función que arma los subtítulos.

**Pendientes con la agencia** (`07`, "Pendientes de confirmar con la agencia"):

- La comparación lado a lado con la muestra aprobada del 5 nov.
- Logo (hoy ninguno) y tarjeta final o CTA.

---

## 8. Conclusión

El pipeline propio sirve: cada parte que la Fase 0 tenía que probar funciona con FFmpeg, MediaPipe, libass y Claude, dentro de 3 minutos por clip, y deja medido lo que entrega. La Fase 1 puede construir la app sobre estos pasos. El riesgo que queda abierto no es el render sino la precisión de la transcripción en los bordes de corte (§6).
