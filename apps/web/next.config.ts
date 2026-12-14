import type { NextConfig } from "next";
import { existsSync } from "node:fs";

/**
 * Next.js configuration.
 *
 * The monorepo has a single `.env`, in its root. It is loaded here (the path is
 * relative to `apps/web`, where Next.js runs) when it exists; in the CI there
 * is none and the build works anyway. The web app reads
 * `NEXT_PUBLIC_SUPABASE_URL` and `NEXT_PUBLIC_SUPABASE_PUBLISHABLE_KEY` from
 * it; the secret key is not used yet. CSS goes through the Tailwind loader.
 *
 * @module
 */
const rootEnv = "../../.env";
if (existsSync(rootEnv)) process.loadEnvFile(rootEnv); // Load the env variables in the root monorepo

const nextConfig: NextConfig = {
  /* config options here */
  turbopack: {
    rules: {
      "*.css": {
        loaders: ["@tailwindcss/turbopack"],
        as: "*.css",
      },
    },
  },
};

export default nextConfig;
