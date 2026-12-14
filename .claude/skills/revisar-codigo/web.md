# Reglas de la web que ningun linter comprueba

dependency-cruiser ya comprueba los imports entre `app/`, `modules/`, `lib/`, `ui/`, `server/` y `domain/`, y que no haya Lucide; `check-reglas.mjs`, `server-only` y la clave secreta fuera de `auth/server`. Esto es lo que queda.

## 1. Datos y permisos

- Toda escritura pasa por una Server Action que valida con zod y llama a una `rpc`; el navegador solo lee (RLS + Realtime).
- La clave secreta (`SUPABASE_SECRET_KEY`) solo crea cuentas, y antes verifica que quien llama es admin.
- Lo que solo corre en el servidor (lecturas de `server/queries.ts`) se exporta desde `index.server.ts`, nunca desde `index.ts`: un componente de cliente que importe un `index.ts` con algo de servidor rompe la compilacion. dependency-cruiser prohibe `index.server.ts` en `ui/` y `hooks/`, pero no ve un export de servidor agregado a `index.ts` (14 dic 2026: `getCurrentProfile` estaba junto a los componentes).

## 2. Server Actions y errores

- Devuelven `{ ok: true, data }` o `{ ok: false, error }`; nunca lanzan al cliente ni ignoran el `error` de Supabase (14 dic 2026, T3.5: "Sign out" ignoraba el error y podia dejar la sesion abierta).
- Un mensaje de error no confunde causas distintas (credenciales, limite de intentos, servicio caido). Tampoco "no se pudo leer" con "no existe": una consulta que solo toma `data` convierte un fallo de la base en "sin acceso" (14 dic 2026: `signIn` y `getCurrentProfile`).
- Para lanzar el error de una consulta (en `server/queries.ts`, no en una Server Action), `.throwOnError()`, no `if (error) throw error`: el `error` de supabase-js es un objeto simple, sin traza, y en los logs sale como `[object Object]` (14 dic 2026, comprobado en `@supabase/postgrest-js` 2.120).

## 3. Interfaz

- Textos de la interfaz en ingles.
- Accesibilidad basica: un solo `<main>`, un encabezado por pagina, el item activo del menu marcado para lectores de pantalla (`aria-current`), no solo por color.
- Estilo, colores, iconos y tamaños: los de la skill `interfaz`.
