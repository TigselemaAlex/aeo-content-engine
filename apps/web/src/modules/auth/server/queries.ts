import "server-only";
import { createClient } from "@/lib/supabase/server";

/**
 * Return the name and role of the signed-in user.
 *
 * Verifies the token with `getClaims`, then reads the user's own row of
 * `profiles`. Row level security hides that row from a deactivated user or one
 * without a profile, so those get `null` as if nobody were signed in.
 *
 * @returns `{ full_name, role }`, or `null` when there is no valid session or
 * row level security hides the profile row.
 * @throws The Supabase error when the profile query itself fails; it is not
 * turned into `null`.
 */
export async function getCurrentProfile() {
  const supabase = await createClient();
  const { data } = await supabase.auth.getClaims();
  if (!data?.claims) return null;

  const { data: profile } = await supabase
    .from("profiles")
    .select("full_name, role")
    .eq("id", data.claims.sub)
    .maybeSingle()
    .throwOnError();
  return profile;
}
