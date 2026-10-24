import { BuildsGate } from "@/components/builds/builds-gate";
import { BuildsView } from "@/components/builds/builds-view";
import { ContentSkeleton } from "@/components/app/content-skeleton";
import { PageHeader } from "@/components/app/page-header";
import { SAMPLE_DOCS } from "@/docs";

export const metadata = { title: "Builds" };

// Every build of a document, from this page or from `bun run docs:build`: the queue, what is
// running with its progress, and the latest finished ones. Only when builds are on (docs/builds.md);
// otherwise this is the not-found page.
export default function BuildsPage() {
  const titles = Object.fromEntries(SAMPLE_DOCS.map((d) => [d.slug, d.title]));
  return (
    <BuildsGate fallback={<ContentSkeleton rows={3} />} notFoundWhenOff>
      <PageHeader
        title="Builds"
        lead="Document builds that are queued, running or finished, whether you started them here or from the command line."
      />
      <BuildsView titles={titles} />
    </BuildsGate>
  );
}
