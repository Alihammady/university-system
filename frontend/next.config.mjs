import { dirname, resolve } from "node:path";
import { fileURLToPath } from "node:url";

import nextEnv from "@next/env";
import createNextIntlPlugin from "next-intl/plugin";

// One configuration file for the whole stack: the repository-root .env (values already in the
// environment win). API_URL and NEXT_PUBLIC_DEMO_MODE are read at build time.
nextEnv.loadEnvConfig(resolve(dirname(fileURLToPath(import.meta.url)), ".."));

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
