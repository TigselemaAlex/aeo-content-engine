import { navMessages } from "@/modules/auth";

/** Show the home page at `/`: the app name and a hint to pick a section in the menu. */
export default function HomePage() {
  return (
    <div>
      <h1 className="text-2xl font-semibold">{navMessages.appName}</h1>
      <p className="mt-1 text-sm text-muted-foreground">
        {navMessages.homeHint}
      </p>
    </div>
  );
}
