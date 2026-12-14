# Reglas de la base que ningun linter comprueba

El CI corre las pruebas pgTAP, pero no sabe si falta una. Esto es lo que se revisa a mano.

## 1. Esquema

- Cada cambio de esquema es una migracion nueva; ninguna aplicada se edita.
- Cada tabla nueva da `select` a `authenticated`, activa RLS y escribe sus politicas; toda funcion `security definer` lleva `set search_path = ''` y nombres completos (`public.profiles`); las vistas, `security_invoker`.
- Cumple la "Integridad en la base" de `docs/02` §4: clave compuesta para lo "del mismo cliente", trigger de `truncate` en las tablas inmutables (2 dic 2026, T3.2: un cliente aceptaba la version de otro y `truncate` vaciaba las versiones).
- Nada edita una version existente (perfil, reglas base, piezas): se crea una nueva.
- Compara la migracion con `docs/02` columna por columna: tipo con su precision, nulabilidad, valor por defecto y `check`.

## 2. Escrituras y permisos

- Toda escritura desde la web pasa por una `rpc` que valida rol, asignacion y estado actual. El navegador solo lee.
- Las transiciones de estado se escriben como `update ... where status = <esperado>`.
- Antes de firmar una URL de archivo se lee la fila con la sesion del usuario.

## 3. Pruebas pgTAP

- Cada cambio de RLS o de `rpc` trae su prueba.
- En una `rpc`: cada `raise` tiene una prueba que fija su codigo y su mensaje, con los codigos de `docs/06` §9 (fila "Errores"), y hay al menos una prueba de un rechazo por un `check` de la tabla a traves de la funcion. PL/pgSQL no revisa nombres ni codigos al crear la funcion: un SQLSTATE en minuscula (`'p0002'`), un parametro renombrado, `select … as` en vez de `into` o un `= null` que salta el `if` solo fallan al ejecutar esa rama (3 dic 2026, T3.4).
- Migraciones nuevas sin citas a tareas ni a secciones de `docs/`.
