import type { NextConfig } from "next";

// Local `next dev` has no gateway in front, so it forwards /api itself. Every other setup routes
// /api at the gateway or ingress, which also passes the real client address on.
const devApi = process.env.NODE_ENV === "development" ? process.env.API_ORIGIN : undefined;

const nextConfig: NextConfig = {
  output: "standalone",
  poweredByHeader: false,
  turbopack: {
    rules: {
      "*.css": {
        loaders: ["@tailwindcss/turbopack"],
        as: "*.css",
      },
    },
  },
  async rewrites() {
    return devApi ? [{ source: "/api/:path*", destination: `${devApi}/api/:path*` }] : [];
  },
};

export default nextConfig;
