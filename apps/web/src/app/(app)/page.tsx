import { navMessages } from "@/modules/auth";

export default function HomePage() {
    return (
        <main>
            <h1 className="text-2xl font-semibold">{navMessages.appName}</h1>
            <p className="mt-1 text-sm text-muted-foreground">{navMessages.homeHint}</p>
        </main>
    )
}