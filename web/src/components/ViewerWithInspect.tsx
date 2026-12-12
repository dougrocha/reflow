"use client";

import { useCallback, useEffect, useState } from "react";
// The viewer itself, not the package index: that also exports ReflowLinks (the dialog viewer
// for the about page), which would bring its dialog code into this page's first load.
import { DocumentViewer } from "@/reflow/react/DocumentViewer";
import { WorkspaceLead, WorkspaceTrail } from "@/components/app/workspace-header";

import type { BuildInfo } from "@/lib/build-info";
import type { VariantTab } from "@/lib/variants/view";
import { inspectUrl, viewerUrl } from "@/lib/urls";

// The /view page: the viewer, with the workspace's header in its top row (the link to the
// inspector follows the page being read).
export function ViewerWithInspect({ slug, title, base, initialPage, askReady, build, variants }: {
  slug: string; title: string; base: string; initialPage?: number;
  /** How the transcript was made (the header's panel). */
  build: BuildInfo | null;
  /** The document's built variants, for the tab strip. */
  variants: VariantTab[];
  /** The document can answer questions (askReady on the server): the viewer then gets the Ask button. */
  askReady?: boolean;
}) {
  const [current, setCurrent] = useState(initialPage ?? 1);
  const pageSourceUrl = useCallback((page: number) => `/api/source/${slug}/${page}`, [slug]);
  useEffect(() => {
    const next = viewerUrl({ slug, page: current });
    if (window.location.pathname + window.location.search + window.location.hash !== next) {
      window.history.replaceState(null, "", next);
    }
  }, [slug, current]);

  // The workspace's back link, title and screen link sit in the viewer's own top row, around its
  // toolbar: one bar on a wide screen.
  return (
    <main id="main" tabIndex={-1} className="flex min-h-0 flex-1 flex-col focus:outline-none">
      <DocumentViewer base={base} documentTitle={title} initialPage={initialPage} onPageChange={setCurrent}
                      pageSourceUrl={pageSourceUrl}
                      askUrl={askReady ? `/api/ask/${slug}` : undefined}
                      barStart={<WorkspaceLead slug={slug} title={title} current="view" />}
                      barEnd={<WorkspaceTrail slug={slug} current="view" viewHref={viewerUrl({ slug, page: current })}
                                              inspectHref={inspectUrl({ slug, page: current })} build={build} variants={variants} page={current} />} />
    </main>
  );
}
