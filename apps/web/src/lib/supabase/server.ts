import "server-only";
import { cookies } from "next/headers";
import { createServerClient } from "@supabase/ssr";
import type { Database } from "../database.types";

export async function createClient(){
    const cookieStore = await cookies();
    return createServerClient<Database>(
        process.env.NEXT_PUBLIC_SUPABASE_URL!,
        process.env.NEXT_PUBLIC_SUPABASE_PUBLISHABLE_KEY!,
        {
            cookies: {
                getAll() {
                    return cookieStore.getAll();
                },
                setAll(cookieToSet){
                    try {
                        cookieToSet.forEach(({name, value, options}) => cookieStore.set(name, value, options));
                    } catch {
                        // A Server component cannot set cookies; the proxy refreshes the session instead
                    }
                },
            },
        },
    );
}