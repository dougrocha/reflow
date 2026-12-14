"use client";

import { lazy, Suspense, type ReactNode } from "react";

// ReflowLinks opens the document viewer in a dialog, so its module imports the whole viewer. It is
// loaded after the page instead of with it: until it arrives, its server-rendered links are plain
// links to their PDFs, which is what they are without reflow.
const ReflowLinks = lazy(() => import("@/reflow/react/ReflowLinks").then((m) => ({ default: m.ReflowLinks })));

export function DemoLinks({ documents, children }: { documents: Record<string, string>; children: ReactNode }) {
  return (
    <Suspense fallback={<div>{children}</div>}>
      <ReflowLinks documents={documents}>{children}</ReflowLinks>
    </Suspense>
  );
}
