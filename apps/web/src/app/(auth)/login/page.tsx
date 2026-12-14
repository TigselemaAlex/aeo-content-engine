import { LoginForm } from "@/modules/auth";

/** Show the sign-in page at `/login`: the login form centered on the screen, without the menu. */
export default function LoginPage() {
  return (
    <main className="flex flex-1 items-center justify-center p-4">
      <LoginForm />
    </main>
  );
}
