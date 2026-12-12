import { variantOf } from "@/pipelines";
import type { BuildInfo } from "@/lib/build-info";
import { BuildInfoButton } from "./build-info";
import type { VariantTab } from "@/lib/variants/view";
import { VariantMenu } from "./variant-tabs";
import { BackLink, ScreenLink, type WorkspaceView } from "./view-switch";
import { overviewUrl } from "@/lib/urls";

// The workspace header: one slim row. At its start, the one way back (to the document's overview)
// and the title, said once. At its end, the variant menu (only when there is a choice), how the
// transcript was made (one icon), and the link to the other screen. The viewer puts its own toolbar
// between the two on wide screens (DocumentViewer's barStart and barEnd), so that its whole chrome
// is one row; the inspector and the compare screen put theirs on a row below.

/** Where every workspace bar's controls sit: 32 px controls in a 48 px row, an 8 px rhythm. */
export const BAR_ROW = "flex h-12 shrink-0 items-center gap-2 px-2 sm:px-3";

/** The back link and the title. The title is the page's h1; its suffix names the screen for a
 *  screen reader (the browser tab's title says it too). */
export function WorkspaceLead({ slug, title, current, prefix }: {
  slug: string;
  title: string;
  current: WorkspaceView | "compare";
  /** Shown before the title, muted ("Compare:"). */
  prefix?: string;
}) {
  // A variant's overview is its document's (/docs takes no variant keys).
  const doc = variantOf(slug)?.doc.slug ?? slug;
  const suffix = current === "view" ? ": accessible transcript" : current === "inspect" ? ": inspector" : "";
  return (
    <>
      <BackLink href={overviewUrl(doc)} title={title} />
      <h1 className="min-w-0 truncate type-label font-semibold" title={title}>
        {prefix ? <span className="font-normal text-muted-foreground">{prefix} </span> : null}
        {title}
        {suffix ? <span className="sr-only">{suffix}</span> : null}
      </h1>
    </>
  );
}

/** The header's end: the variant menu, how it was made, and the other screen. */
export function WorkspaceTrail({ slug, current, viewHref, inspectHref, build, variants, page = null }: {
  slug: string;
  current: WorkspaceView;
  viewHref: string;
  inspectHref: string;
  /** How the transcript was made (null: a build from before it was recorded); undefined for a
   *  document with no transcript, which gets no button. */
  build?: BuildInfo | null;
  /** The document's built variants, for the variant menu. `page` is kept when switching. */
  variants?: VariantTab[];
  page?: number | null;
}) {
  const doc = variantOf(slug)?.doc.slug ?? slug;
  return (
    <>
      {variants ? <VariantMenu slug={doc} active={slug} built={variants} view={current} page={page} /> : null}
      {build !== undefined ? <BuildInfoButton build={build} slug={slug} /> : null}
      <ScreenLink current={current} viewHref={viewHref} inspectHref={inspectHref} />
    </>
  );
}

/** The header as a row of its own (the inspector, a document that is not converted). */
export function WorkspaceHeader({ slug, title, current, viewHref, inspectHref, build, variants, page = null }: {
  slug: string;
  title: string;
  current: WorkspaceView;
  viewHref: string;
  inspectHref: string;
  build?: BuildInfo | null;
  variants?: VariantTab[];
  page?: number | null;
}) {
  return (
    <header className={`${BAR_ROW} border-b bg-background`}>
      <WorkspaceLead slug={slug} title={title} current={current} />
      <div className="ml-auto flex shrink-0 items-center gap-1.5">
        <WorkspaceTrail slug={slug} current={current} viewHref={viewHref} inspectHref={inspectHref} build={build} variants={variants} page={page} />
      </div>
    </header>
  );
}
