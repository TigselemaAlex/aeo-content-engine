# Reglas del worker que ningun linter comprueba

Lo de imports (capas, dominio puro, `steps` sin `adapters`, modulos por `api.py`) ya lo comprueban import-linter y `check-reglas.mjs`. Esto es lo que queda.

## 1. Limites y capas, por lo que hace el codigo (no por sus imports)

- El dominio no hace I/O aunque no importe nada prohibido: ni `open()`, ni `Path.read_text`, ni `os.environ`, ni la hora actual.
- Nadie lee las tablas de otro modulo, ni con SQL escrito a mano.
- Lo del clip que deberia ser dominio puro (timeline, camino de camara, subtitulos ASS, plan de render, argumentos de FFmpeg) no quedo mezclado con la ejecucion de FFmpeg.
- Un adaptador solo lee o ejecuta y convierte el resultado a tipos internos: cualquier decision (que comparar, que umbral, que descartar) va en `domain`, donde se prueba sin video (26 nov 2026: la eleccion de ventanas vecinas de `verify-clip` habia quedado en `clip_probe.py`).
- Quien verifica un resultado reutiliza las funciones de conversion de quien lo produce, nunca las reescribe (26 nov 2026: `check_path` repetia la cuenta de cortes de `camera_path`; en la T2.4 se repitio tres veces mas). Las canonicas: `ms_to_frame` y `frames_to_ms` (`timeline.py`), `Timeline.locate`/`to_clip_ms` (mapa de tiempos), `command_time_s` (medio fotograma antes, `sendcmd.py`) y `face_box_px` (cara del intermedio en pixeles de salida, `captions_ass.py`). Al comparar, los dos lados pasan por la misma normalizacion (1 dic 2026, T2.6: `brand_terms` partia el hook con una expresion regular y la transcripcion con `_bare`, y "ChatGPT's" no coincidia con "ChatGPT").

## 2. Comprobaciones `verify`

- Mide contra la misma entrada que uso quien produjo (la lee del archivo producido, como el estilo del ASS), nunca contra valores por defecto; lo esperado sale de una fuente independiente (la transcripcion y el timeline), no de la funcion que produjo (26 nov 2026, T2.4: `verify-clip` armaba `CaptionStyle()` y con `--highlight none` fallaba siempre).
- Mide sobre el archivo entregado, ya codificado, no sobre un paso anterior (30 nov 2026, T2.5: el AAC sube el pico real 0,2–1,5 dB).
- Una deteccion (por pixeles o de audio) se prueba tambien con lo que puede enganarla, incluido el mecanismo que usa el propio productor, no solo con el caso feliz (26 nov 2026, T2.4: dos lineas seguidas de una palabra no se detectaban como cambio; 30 nov 2026, T2.5: el corrimiento del audio solo se probo con `adelay`, que agrega muestras, y no veia un audio atrasado en sus marcas de tiempo, que es lo que reescribe `asetpts`).
- Sin nada que medir, falla con su motivo: nunca pasa sin haber medido ni lanza una excepcion (30 nov 2026, T2.5: un clip sin audio detenia `verify-clip` y dos pistas vacias daban un corrimiento de 0 ms que pasaba).

## 3. Pasos del worker

- Idempotente: correrlo dos veces con la misma entrada deja el mismo resultado.
- No escribe estados; los aplica el orquestador.
- Valida entrada y salida con sus modelos Pydantic.
- Lanza el error correcto: `RetryableError`, `PermanentError`, `BudgetExceeded`, `NeedsConfirmation`.
- Claves de almacenamiento deterministas; los archivos se suben antes de completar el paso.
- Los pasos largos llaman `heartbeat()`.

## 4. Claude y prompts

- Claude devuelve solo JSON validado y referencia indices de palabras, nunca milisegundos ni pixeles.
- Claude no escribe HTML, Markdown ni schema.
- Las citas se toman textuales de la transcripcion por rango de palabras.
- Si cambio el texto de un prompt: subio su `version` (el hook solo mira que exista) y hay que correr `worker/evals`.

## 5. Convenciones

- Tipos de paso `modulo.accion`, logs en JSON con `job_id`/`piece_id`/`step_id`, configuracion solo por variables de entorno (y toda nueva en `.env.example`).
- Comentarios `#` sin historia: cada uno explica su porque en una frase (`docs/06` §9.1). Los docstrings no se revisan aqui: los escribe la skill del documentador despues.
