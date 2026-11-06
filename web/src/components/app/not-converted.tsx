import { CircleDashed, Download } from "lucide-react";
import { ConvertNow } from "@/components/builds/controls";
import { Alert, AlertDescription, AlertTitle } from "@/components/ui/alert";
import { buttonVariants } from "@/components/ui/button-variants";
import { RenderedFrom } from "@/components/builds/rendered-from";
import type { SampleDoc } from "@/docs";
import type { DocumentData } from "@/lib/docs-data";
import { inspectUrl, pdfHref as pdfUrl, viewerUrl } from "@/lib/urls";
import type { VariantTab } from "@/lib/variants/view";
import { DEFAULT_PIPELINE, variantOf } from "@/pipelines";
import { WorkspaceHeader } from "./workspace-header";
import type { WorkspaceView } from "./view-switch";

export function NotConvertedNotice({ slug, pdfHref, title }: { slug: string; pdfHref: string; title: string }) {
  // A variant (#262): its tab loads here while its build is queued or running.
  const pipeline = variantOf(slug)?.pipeline;
  const variant = pipeline && pipeline.name !== DEFAULT_PIPELINE ? pipeline : null;
  return (
    <Alert>
      <CircleDashed aria-hidden="true" />
      <AlertTitle>{variant ? `The ${variant.label} variant is not built yet` : "Not converted yet"}</AlertTitle>
      <AlertDescription className="flex flex-col items-start gap-3">
        <p>
          {variant
            ? `There is no ${variant.label} transcript of this PDF yet. While its build runs, its progress shows here, and the transcript opens when it is done. To build it from a terminal, run:`
            : "reflow has not converted this PDF, so there is no transcript or review to show. To convert it, run:"}
        </p>
        <code className="rounded-md bg-muted px-2 py-1 type-mono text-foreground">bun run docs:build {slug}</code>
        {/* With builds on, the page can convert it: the button, then the status; when the build is published the page refreshes. */}
        <ConvertNow slug={slug} title={title} />
        <a href={pdfHref} download className={buttonVariants({ variant: "outline" })}>
          <Download aria-hidden="true" />
          Download PDF
        </a>
      </AlertDescription>
    </Alert>
  );
}

/** A workspace page (the transcript, the inspector) of a document with no transcript: its header
 *  and the notice, where the build's progress shows. `slug` is the variant's key, `page` the
 *  reader's page kept for the tabs. */
export function NotConvertedWorkspace({ data, slug, doc, current, page, variants }: {
  data: DocumentData;
  slug: string;
  doc: SampleDoc;
  current: WorkspaceView;
  page: number | null;
  variants: VariantTab[];
}) {
  return (
    <>
      <RenderedFrom reads={[data]} />
      <WorkspaceHeader slug={slug} title={doc.title} current={current} viewHref={viewerUrl({ slug, page })} inspectHref={inspectUrl({ slug, page })} variants={variants} page={page} />
      <main id="main" tabIndex={-1} className="min-h-0 flex-1 overflow-y-auto p-4 focus:outline-none sm:p-8">
        <div className="mx-auto max-w-2xl">
          <h2 className="sr-only">Not converted yet</h2>
          <NotConvertedNotice slug={slug} pdfHref={pdfUrl(doc.slug)} title={doc.title} />
        </div>
      </main>
    </>
  );
}
