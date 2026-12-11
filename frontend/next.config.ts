import type { NextConfig } from "next";

const strictCsp = process.env.STRICT_CSP === "1";
const nextConfig: NextConfig = {
  poweredByHeader: false,
  ...(process.env.SHOP_NEXT_STANDALONE === "1" ? { output: "standalone" } : {}),
  ...(process.env.SHOP_NEXT_CONTAINER_BUILD === "1" ? { experimental: { cpus: 2 } } : {}),
  async headers() {
    return [{
      source: "/:path*",
      headers: [
        { key: "X-Content-Type-Options", value: "nosniff" },
        { key: "X-Frame-Options", value: "DENY" },
        { key: "Referrer-Policy", value: "strict-origin-when-cross-origin" },
        { key: "Permissions-Policy", value: "camera=(), microphone=(), geolocation=()" },
        ...(!strictCsp ? [{ key: "Content-Security-Policy", value: "object-src 'none'; base-uri 'self'; frame-ancestors 'none'" }] : []),
        ...(process.env.APP_ORIGIN?.startsWith("https://") ? [{ key: "Strict-Transport-Security", value: "max-age=31536000" }] : []),
      ],
    }, { source: "/reset-password", headers: [{ key: "Referrer-Policy", value: "no-referrer" }] },
    { source: "/api/auth/:path*", headers: [{ key: "Cache-Control", value: "no-store" }] },
    { source: "/api/admin/security/:path*", headers: [{ key: "Cache-Control", value: "no-store" }] }];
  },
  cacheComponents: !strictCsp,
  partialPrefetching: !strictCsp,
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
