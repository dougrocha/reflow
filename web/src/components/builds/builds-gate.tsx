import { Suspense, type ReactNode } from "react";
import { notFound } from "next/navigation";
import { connection } from "next/server";
import { buildsEnabled } from "@/lib/builds/gate";
import { BuildsProvider } from "./builds-provider";

// The gate for pages. An async server component that waits for the request (`connection()`), so
// the check runs per request and is never fixed into a prerendered page. Off: `otherwise` (nothing,
// by default) and no builds code is sent. On: its children inside the BuildsProvider.

async function Gate({ children, otherwise, missing }: { children: ReactNode; otherwise: ReactNode; missing: boolean }) {
  await connection();
  if (!buildsEnabled()) {
    if (missing) notFound();
    return otherwise;
  }
  return <BuildsProvider>{children}</BuildsProvider>;
}

/** `fallback` is shown until the request is known; `otherwise` when builds are off. */
export function BuildsGate({ children, fallback = null, otherwise = null, notFoundWhenOff = false }: {
  children: ReactNode; fallback?: ReactNode; otherwise?: ReactNode; notFoundWhenOff?: boolean;
}) {
  return (
    <Suspense fallback={fallback}>
      <Gate otherwise={otherwise} missing={notFoundWhenOff}>{children}</Gate>
    </Suspense>
  );
}
