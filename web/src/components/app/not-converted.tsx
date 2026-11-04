import { CircleDashed, Download } from "lucide-react";
import { ConvertNow } from "@/components/builds/controls";
import { Alert, AlertDescription, AlertTitle } from "@/components/ui/alert";
import { buttonVariants } from "@/components/ui/button-variants";
import { DEFAULT_PIPELINE, variantOf } from "@/pipelines";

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
