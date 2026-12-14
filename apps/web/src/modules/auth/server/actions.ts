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

export type SignInResult = { ok: false; error: string } | null;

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
  const { data: profile } = await supabase
    .from("profiles")
    .select("id")
    .eq("id", data.user.id)
    .maybeSingle();

  if (!profile) {
    await supabase.auth.signOut({ scope: "local" });
    return { ok: false, error: authMessages.accessDenied };
  }

  redirect("/");
}

export async function signOut(): Promise<void> {
  const supabase = await createClient();
  await supabase.auth.signOut({ scope: "local" });
  redirect("/login");
}
