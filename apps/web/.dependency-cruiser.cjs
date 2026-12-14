// Layer rules of the web app (modules, domain, server, ui, lib); `pnpm lint` runs them with `depcruise src`.
/** @type {import('dependency-cruiser').IConfiguration} */
module.exports = {
  forbidden: [
    {
      name: "no-circular",
      severity: "error",
      from: {},
      to: { circular: true },
    },
    {
      name: "not-to-unresolvable",
      severity: "error",
      from: {},
      to: { couldNotResolve: true },
    },
    // Rule 6 of .claude/hooks/check-reglas.mjs repeats this one: change both.
    {
      name: "app-uses-module-index",
      comment:
        "Pages use a module only through its index.ts or index.server.ts.",
      severity: "error",
      from: { path: "^src/app/" },
      to: { path: "^src/modules/[^/]+/(?!index(\\.server)?\\.ts$)" },
    },
    {
      name: "module-uses-other-module-index",
      comment:
        "A module uses another module only through its index.ts or index.server.ts.",
      severity: "error",
      from: { path: "^src/modules/([^/]+)/" },
      to: {
        path: "^src/modules/",
        pathNot: [
          "^src/modules/$1/",
          "^src/modules/[^/]+/index(\\.server)?\\.ts$",
        ],
      },
    },
    {
      name: "client-uses-only-server-actions",
      comment:
        "ui/ and hooks/ run in the browser: from server/ they only import Server Actions, and no server-side lib.",
      severity: "error",
      from: { path: "^src/modules/[^/]+/(ui|hooks)/" },
      to: {
        path: [
          "^src/modules/[^/]+/server/(?!actions\\.ts$)",
          "^src/modules/[^/]+/index\\.server\\.ts$",
          "^src/lib/supabase/(?!browser)",
          "^src/lib/storage/",
        ],
      },
    },
    {
      name: "server-does-not-use-client-code",
      severity: "error",
      from: { path: "^src/modules/[^/]+/server/" },
      to: {
        path: [
          "^src/modules/[^/]+/(ui|hooks)/",
          "^src/components/",
          "^src/hooks/",
          "^src/lib/supabase/browser",
        ],
      },
    },
    {
      name: "domain-is-pure",
      comment:
        "domain/ only imports its own module's domain and the generated database types.",
      severity: "error",
      from: { path: "^src/modules/([^/]+)/domain/" },
      to: {
        path: "^src/",
        pathNot: ["^src/modules/$1/domain/", "^src/lib/database\\.types\\.ts$"],
      },
    },
    {
      name: "domain-has-no-io",
      comment: "No network, database, framework or Node built-ins in domain/.",
      severity: "error",
      from: { path: "^src/modules/[^/]+/domain/", pathNot: "\\.test\\.tsx?$" },
      to: {
        dependencyTypes: ["core", "npm", "npm-dev", "npm-optional", "npm-peer"],
        pathNot: "node_modules/zod/",
      },
    },
    {
      name: "lib-does-not-use-modules",
      severity: "error",
      from: { path: "^src/lib/" },
      to: { path: "^src/modules/" },
    },
    {
      name: "no-lucide",
      comment: "Icons come from @tabler/icons-react.",
      severity: "error",
      from: {},
      to: { path: "(^|/)lucide-react(/|$)" },
    },
  ],
  options: {
    doNotFollow: { path: "node_modules" },
    tsPreCompilationDeps: true,
    tsConfig: { fileName: "tsconfig.json" },
    enhancedResolveOptions: {
      exportsFields: ["exports"],
      conditionNames: ["import", "require", "node", "default", "types"],
    },
  },
};
