import type { NextRequest } from "next/server";
import { updateSession } from "@/lib/supabase/proxy";

/**
 * Run the session check on every request that the `config.matcher` selects.
 *
 * Next.js 16 calls this function before rendering a page (it was called
 * `middleware` in earlier versions). All the work is in `updateSession`.
 *
 * @param request - The incoming request.
 * @returns The response that carries the refreshed session cookies, or a
 * redirect to `/login` when nobody is signed in.
 */
export function proxy(request: NextRequest) {
  return updateSession(request);
}

/**
 * Paths where `proxy` runs: every path except Next.js static files, optimized
 * images and the favicon, which never need a session.
 */
export const config = {
  matcher: ["/((?!_next/static|_next/image|favicon.ico).*)"],
};
