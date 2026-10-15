import type { NextConfig } from "next";

// Content Security Policy, one constant for every route. Next injects inline scripts for the
// RSC payload, so script-src keeps 'unsafe-inline' in both modes; 'unsafe-eval' is only needed
// by the dev server (React's debugging tools) and is left out of production builds.
const isDev = process.env.NODE_ENV === "development";
const CSP = [
  "default-src 'self'",
  "img-src 'self' data: blob:",
  "style-src 'self' 'unsafe-inline'",
  `script-src 'self' 'unsafe-inline'${isDev ? " 'unsafe-eval'" : ""}`,
].join("; ");

const SECURITY_HEADERS = [
  { key: "X-Content-Type-Options", value: "nosniff" },
  { key: "Referrer-Policy", value: "strict-origin-when-cross-origin" },
  { key: "X-Frame-Options", value: "SAMEORIGIN" },
  { key: "Permissions-Policy", value: "camera=(), microphone=(), geolocation=()" },
  { key: "Content-Security-Policy", value: CSP },
];

const nextConfig: NextConfig = {
  /* config options here */
  cacheComponents: true,
  partialPrefetching: true,
  async headers() {
    return [
      // Pages, figures, chunks and assets. Their URLs carry no version yet: the viewer does not
      // add "?v=<digest>" (a later unit), so after a reconversion these can be served stale
      // until that lands. immutable is the target policy; it is safe once URLs are versioned.
      {
        source: "/docs/:slug/:dir(pages|figures|chunks|assets)/:path*",
        headers: [{ key: "Cache-Control", value: "public, max-age=31536000, immutable" }],
      },
      // The entry points change in place when a document is converted again.
      {
        source: "/docs/:slug/:file(manifest|toc|review)\\.json",
        headers: [{ key: "Cache-Control", value: "public, max-age=0, must-revalidate" }],
      },
      {
        source: "/:path*",
        headers: SECURITY_HEADERS,
      },
    ];
  },
};

export default nextConfig;
