# Reglas de la web que ningun linter comprueba

dependency-cruiser ya comprueba los imports entre `app/`, `modules/`, `lib/`, `ui/`, `server/` y `domain/`, y que no haya Lucide; `check-reglas.mjs`, `server-only` y la clave secreta fuera de `auth/server`. Esto es lo que queda.

## 1. Datos y permisos

- Toda escritura pasa por una Server Action que valida con zod y llama a una `rpc`; el navegador solo lee (RLS + Realtime).
- La clave secreta (`SUPABASE_SECRET_KEY`) solo crea cuentas, y antes verifica que quien llama es admin.
- Un `index.ts` de modulo no mezcla lo de servidor con componentes de cliente: un componente de cliente que lo importe rompe la compilacion (14 dic 2026, T3.5: `getCurrentProfile` junto a los componentes).

## 2. Server Actions y errores

- Devuelven `{ ok: true, data }` o `{ ok: false, error }`; nunca lanzan al cliente ni ignoran el `error` de Supabase (14 dic 2026, T3.5: "Sign out" ignoraba el error y podia dejar la sesion abierta).
- Un mensaje de error no confunde causas distintas (credenciales, limite de intentos, servicio caido).

## 3. Interfaz

- Textos de la interfaz en ingles.
- Accesibilidad basica: un solo `<main>`, un encabezado por pagina, el item activo del menu marcado para lectores de pantalla (`aria-current`), no solo por color.
- Estilo, colores, iconos y tamaños: los de la skill `interfaz`.
