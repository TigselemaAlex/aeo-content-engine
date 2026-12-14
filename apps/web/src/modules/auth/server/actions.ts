"use server";

import "server-only";
import { z } from "zod";
import { authMessages } from "../domain/messages";
import { createClient } from "@/lib/supabase/server";
import { redirect } from "next/navigation";

const signInSchema = z.object({
  email: z.email(),
  password: z.string().min(1),
});

/**
 * Result of `signIn` when it does not redirect: `{ ok: false, error }` with a
 * message for the user, or `null` before the first attempt. A successful
 * sign-in never returns, because it redirects.
 */
export type SignInResult = { ok: false; error: string } | null;

/**
 * Sign a user in with email and password (Server Action for the login form).
 *
 * Validates the form with zod (a valid email and a non-empty password), then
 * asks Supabase to sign in. Then it looks up the user's own profile: a
 * deactivated user, or one without a profile, cannot read even their own row
 * because of row level security, so "profile not found" means access denied.
 * In that case the session is closed again and the user is not let in. If the
 * profile lookup itself fails (for example Supabase is unreachable), the
 * session is also closed and the generic `signInFailed` message is returned,
 * so an outage is not reported as "access denied". On success it redirects
 * to `/`.
 *
 * @param _previous - The previous result; required by `useActionState`, unused.
 * @param formData - The submitted form, with the `email` and `password` fields.
 * @returns `{ ok: false, error }` with a user-facing message when the input is
 * invalid, Supabase rejects the login, the profile cannot be read, or access is
 * denied. It never returns on success.
 *
 * `wrongCredentials` is shown only when Supabase answers with the code
 * `invalid_credentials`. Any other error (Supabase down, 429 too many
 * attempts) shows `signInFailed`, so a bad password is not blamed for an outage.
 */
export async function signIn(
  _previous: SignInResult,
  formData: FormData,
): Promise<SignInResult> {
  const input = signInSchema.safeParse(Object.fromEntries(formData));
  if (!input.success) return { ok: false, error: authMessages.invalidInput };

  const supabase = await createClient();
  const { data, error } = await supabase.auth.signInWithPassword(input.data);

  if (error?.code === "invalid_credentials")
    return { ok: false, error: authMessages.wrongCredentials };
  else if (error) return { ok: false, error: authMessages.signInFailed };

  // A deactivated user cannot read even their own profile, so both cases look the same.
  const { data: profile, error: profileError } = await supabase
    .from("profiles")
    .select("id")
    .eq("id", data.user.id)
    .maybeSingle();

  if (profileError) {
    await supabase.auth.signOut({ scope: "local" });
    return { ok: false, error: authMessages.signInFailed };
  }
  if (!profile) {
    await supabase.auth.signOut({ scope: "local" });
    return { ok: false, error: authMessages.accessDenied };
  }

  redirect("/");
}

/**
 * Sign the current user out and redirect to `/login` (Server Action for the menu).
 *
 * Uses the `local` scope: the library deletes the session cookie before it
 * calls Supabase, so signing out works even if the network or Supabase is
 * down. With the `global` scope, a failed call would leave the cookie in place.
 * The call to Supabase still revokes this session's refresh token; sessions
 * on the user's other devices stay open.
 */
export async function signOut(): Promise<void> {
  const supabase = await createClient();
  await supabase.auth.signOut({ scope: "local" });
  redirect("/login");
}
