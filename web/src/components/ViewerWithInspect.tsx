"use client";

import { DocumentViewer } from "@/reflow/react";
import { inspectUrl } from "@/lib/review";

// The /view page's viewer, with the optional inspector link. A function cannot be passed from
// a server component, so the link is built here.
export function ViewerWithInspect({ slug, base, initialPage }: { slug: string; base: string; initialPage?: number }) {
  return (
    <DocumentViewer
      base={base}
      initialPage={initialPage}
      inspectHref={(page) => inspectUrl({ slug, page })}
    />
  );
}
