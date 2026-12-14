"use client";

import { useActionState, useState } from "react";
import { signIn } from "../server/actions";
import {
  Card,
  CardContent,
  CardDescription,
  CardHeader,
  CardTitle,
} from "@/components/ui/card";
import { authMessages } from "../domain/messages";
import { Label } from "@/components/ui/label";
import { Input } from "@/components/ui/input";
import { Button } from "@/components/ui/button";

/**
 * Render the sign-in card with email and password fields.
 *
 * Submits to the `signIn` Server Action and shows its error message, if any.
 * The email is a controlled input (kept in `useState`) so it stays after a
 * failed attempt: React 19 clears the uncontrolled fields when an action ends
 * without throwing. The password is left uncontrolled on purpose, so it is
 * cleared after every attempt. The button is disabled while the request runs.
 */
export function LoginForm() {
  const [result, formAction, pending] = useActionState(signIn, null);
  const [email, setEmail] = useState("");

  return (
    <Card className="w-full max-w-md gap-6 rounded-3xl py-8 ring-0">
      <CardHeader className="px-8">
        <CardTitle className="text-2xl font-semibold">
          <h1>{authMessages.title}</h1>
        </CardTitle>
        <CardDescription>{authMessages.subtitle}</CardDescription>
      </CardHeader>
      <CardContent className="px-8">
        <form action={formAction} className="flex flex-col gap-5">
          <div className="flex flex-col gap-2">
            <Label htmlFor="email">{authMessages.email}</Label>
            <Input
              id="email"
              type="email"
              name="email"
              required
              autoComplete="email"
              className="h-11 text-sm"
              value={email}
              onChange={(event) => setEmail(event.target.value)}
            />
          </div>
          <div className="flex flex-col gap-2">
            <Label htmlFor="password">{authMessages.password}</Label>
            <Input
              id="password"
              type="password"
              name="password"
              required
              autoComplete="current-password"
              className="h-11 text-sm"
            />
          </div>
          {result && (
            <p role="alert" className="text-sm text-destructive">
              {result.error}
            </p>
          )}
          <Button
            type="submit"
            className="h-12 w-full text-sm"
            disabled={pending}
          >
            {pending ? authMessages.submitting : authMessages.submit}
          </Button>
        </form>
      </CardContent>
    </Card>
  );
}
