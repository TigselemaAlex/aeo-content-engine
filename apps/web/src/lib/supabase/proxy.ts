import { createServerClient } from "@supabase/ssr";
import { NextRequest, NextResponse } from "next/server";
import type { Database } from "../database.types";

/**
 * Refresh the Supabase session of a request and send visitors without one to `/login`.
 *
 * Builds a Supabase client that reads the session cookies from the request.
 * When Supabase renews the tokens, the new cookies are copied to both the
 * request (so the page being rendered sees them) and the response (so the
 * browser stores them). The user is checked with `getClaims`, which verifies
 * the signature of the token; `getSession` would trust the cookie as is. If
 * there are no valid claims and the path is not `/login`, it redirects there.
 *
 * Only a valid token is checked here. A deactivated user still has a valid
 * token; the `(app)` layout handles that case through the profile lookup.
 *
 * @param request - The incoming request.
 * @returns The response to send on, with the session cookies set, or a redirect
 * to `/login`.
 */
export async function updateSession(request: NextRequest) {
  let response = NextResponse.next({ request });
  const supabase = createServerClient<Database>(
    process.env.NEXT_PUBLIC_SUPABASE_URL!,
    process.env.NEXT_PUBLIC_SUPABASE_PUBLISHABLE_KEY!,
    {
      cookies: {
        getAll() {
          return request.cookies.getAll();
        },
        setAll(cookiesToSet, headers) {
          cookiesToSet.forEach(({ name, value }) =>
            request.cookies.set(name, value),
          );
          response = NextResponse.next({ request });
          cookiesToSet.forEach(({ name, value, options }) =>
            response.cookies.set(name, value, options),
          );
          Object.entries(headers).forEach(([key, value]) =>
            response.headers.set(key, value),
          );
        },
      },
    },
  );

  const { data } = await supabase.auth.getClaims();
  if (!data?.claims && request.nextUrl.pathname !== "/login") {
    const url = request.nextUrl.clone();
    url.pathname = "/login";
    return NextResponse.redirect(url);
  }

  return response;
}
