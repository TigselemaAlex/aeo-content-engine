import type { NextConfig } from "next";
import { existsSync } from "node:fs";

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
