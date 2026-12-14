import "server-only";
import { cookies } from "next/headers";
import { createServerClient } from "@supabase/ssr";
import type { Database } from "../database.types";

/**
 * Create a Supabase client for server code that acts as the signed-in user.
 *
 * The client reads the session from the request cookies and sends it to
 * Supabase, so row level security applies to every query as that user. It uses
 * the publishable key (`NEXT_PUBLIC_SUPABASE_PUBLISHABLE_KEY`) and the project
 * URL (`NEXT_PUBLIC_SUPABASE_URL`); the secret key is not used yet. Create one
 * client per request: it is cheap and holds that request's cookies.
 *
 * When Supabase renews the tokens, the client tries to write the new cookies.
 * A Server Component cannot write cookies, so that error is ignored on
 * purpose: the proxy already refreshes the session on every request.
 *
 * @returns A typed Supabase client bound to the current request's cookies.
 */
export async function createClient() {
  const cookieStore = await cookies();
  return createServerClient<Database>(
    process.env.NEXT_PUBLIC_SUPABASE_URL!,
    process.env.NEXT_PUBLIC_SUPABASE_PUBLISHABLE_KEY!,
    {
      cookies: {
        getAll() {
          return cookieStore.getAll();
        },
        setAll(cookieToSet) {
          try {
            cookieToSet.forEach(({ name, value, options }) =>
              cookieStore.set(name, value, options),
            );
          } catch {
            // A Server component cannot set cookies; the proxy refreshes the session instead
          }
        },
      },
    },
  );
}
