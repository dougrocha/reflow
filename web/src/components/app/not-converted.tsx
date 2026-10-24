import { CircleDashed, Download } from "lucide-react";
import { BuildStatus } from "@/components/builds/build-status";
import { BuildsGate } from "@/components/builds/builds-gate";
import { RebuildButton } from "@/components/builds/rebuild-button";
import { Alert, AlertDescription, AlertTitle } from "@/components/ui/alert";
import { buttonVariants } from "@/components/ui/button-variants";

export function NotConvertedNotice({ slug, pdfHref, title }: { slug: string; pdfHref: string; title: string }) {
  return (
    <Alert>
      <CircleDashed aria-hidden="true" />
      <AlertTitle>Not converted yet</AlertTitle>
      <AlertDescription className="flex flex-col items-start gap-3">
        <p>reflow has not converted this PDF, so there is no transcript or review to show. To convert it, run:</p>
        <code className="rounded-md bg-muted px-2 py-1 type-mono text-foreground">bun run docs:build {slug}</code>
        {/* With builds on, the page can convert it: the button, then the status; when the build ends the page refreshes. */}
        <BuildsGate>
          <div className="flex flex-col items-start gap-2">
            <RebuildButton slug={slug} title={title} built={false} />
            <BuildStatus slug={slug} />
          </div>
        </BuildsGate>
        <a href={pdfHref} download className={buttonVariants({ variant: "outline" })}>
          <Download aria-hidden="true" />
          Download PDF
        </a>
      </AlertDescription>
    </Alert>
  );
}
