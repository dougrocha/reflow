import path from "node:path";
import type { NextConfig } from "next";

// Content Security Policy, one constant for every route. Next injects inline scripts for the
// RSC payload, so script-src keeps 'unsafe-inline' in both modes; 'unsafe-eval' is only needed
// by the dev server (React's debugging tools) and is left out of production builds.
const isDev = process.env.NODE_ENV === "development";
const CSP = [
  "default-src 'self'",
  "img-src 'self' data: blob:",
  // The transcript prints from a hidden frame holding a blob: copy of the document.
  "frame-src 'self' blob:",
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
  // The repository, not web/: the transcript styles import the stylesheet the Python renderer
  // also ships (src/reflow/viewer/transcript.css), and Turbopack reads no file outside its root.
  turbopack: { root: path.join(__dirname, "..") },
  // Extra hostnames (e.g. a LAN IP for testing on a phone) that may load dev assets:
  // REFLOW_DEV_ORIGINS=192.168.0.10,my-host.local bun run dev
  allowedDevOrigins: process.env.REFLOW_DEV_ORIGINS?.split(",").filter(Boolean) ?? [],
  cacheComponents: true,
  partialPrefetching: true,
  // A document built after `next start` booted has files Next does not know (it indexes public/ at
  // boot). Fallback rewrites run only after the static files were checked, so files that existed at
  // boot are still served by Next, and the rest by a route that reads them from disk
  // (src/lib/public-files.ts). The headers() rules below match the original URL, so they apply to both.
  async rewrites() {
    return {
      beforeFiles: [],
      afterFiles: [],
      fallback: [
        { source: "/docs/:slug/:path+", destination: "/api/files/docs/:slug/:path+" },
        { source: "/pdfs/:file", destination: "/api/files/pdfs/:file" },
      ],
    };
  },
  async headers() {
    return [
      // Pages, figures, chunks and assets are immutable only at a versioned URL: the viewer adds
      // "?v=<digest>" (the manifest's "v", a digest of the published output) to every one it
      // loads, so a reconversion that changes any of them changes the URL and nothing stale is kept. The same files at a bare URL
      // (the standalone index.html, older links) are revalidated on every load instead.
      {
        source: "/docs/:slug/:dir(pages|figures|chunks|assets)/:path*",
        has: [{ type: "query", key: "v" }],
        headers: [{ key: "Cache-Control", value: "public, max-age=31536000, immutable" }],
      },
      // (Every matching rule applies, in order, so this one must exclude versioned URLs or it
      // would override the rule above.)
      {
        source: "/docs/:slug/:dir(pages|figures|chunks|assets)/:path*",
        missing: [{ type: "query", key: "v" }],
        headers: [{ key: "Cache-Control", value: "public, max-age=0, must-revalidate" }],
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
