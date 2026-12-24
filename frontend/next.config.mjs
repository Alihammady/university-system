import { existsSync, readFileSync } from "node:fs";

import createNextIntlPlugin from "next-intl/plugin";

// One configuration file for the whole stack: the repository-root .env. Values already in the
// environment (or in frontend/.env*) win. API_URL and NEXT_PUBLIC_DEMO_MODE are read at build.
const rootEnv = new URL("../.env", import.meta.url);
if (existsSync(rootEnv)) {
  for (const line of readFileSync(rootEnv, "utf8").split(/\r?\n/)) {
    const match = line.match(/^\s*([A-Za-z_][A-Za-z0-9_]*)\s*=\s*(.*?)\s*$/);
    if (!match || match[1] in process.env) continue;
    process.env[match[1]] = match[2].replace(/^(["'])(.*)\1$/, "$2");
  }
}

const withNextIntl = createNextIntlPlugin("./src/i18n/request.ts");
const API_URL = process.env.API_URL || "http://localhost:8000";

/** @type {import('next').NextConfig} */
const nextConfig = {
  reactStrictMode: true,
  poweredByHeader: false,
  // Backend-for-frontend: the browser talks only to this origin; the Next server forwards
  // /api/v1 to the Core API, so the httpOnly session cookies stay first-party (architecture §3).
  async rewrites() {
    return [{ source: "/api/v1/:path*", destination: `${API_URL}/api/v1/:path*` }];
  },
  async headers() {
    return [
      {
        source: "/:path*",
        headers: [
          { key: "X-Frame-Options", value: "DENY" },
          { key: "X-Content-Type-Options", value: "nosniff" },
          { key: "Referrer-Policy", value: "strict-origin-when-cross-origin" },
        ],
      },
    ];
  },
};

export default withNextIntl(nextConfig);
