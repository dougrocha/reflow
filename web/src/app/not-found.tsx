import type { Metadata } from "next";
import { SiteHeader } from "@/components/app/site-header";
import { SiteFooter } from "@/components/app/site-footer";
import { NotFoundState } from "@/components/app/not-found-state";

// The tab's title for an address that matches no route. That is also every unknown document:
// the proxy answers those with a rewrite to a path that does not exist (src/proxy.ts), so the
// document page's own generateMetadata never runs for them.
export const metadata: Metadata = { title: "Page not found" };

export default function NotFound() {
  return (
    <div className="flex min-h-dvh flex-col">
      <SiteHeader />
      <main id="main" tabIndex={-1} className="flex-1 focus:outline-none">
        <NotFoundState />
      </main>
      <SiteFooter />
    </div>
  );
}
