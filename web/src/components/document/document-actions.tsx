"use client";

import { Download, Printer } from "lucide-react";
import { DropdownMenuLinkItem } from "@/components/ui/dropdown-menu";
import { MoreActions } from "@/components/app/more-actions";
import { RebuildMenuItem } from "@/components/builds/controls";

/** The overview's "More actions": the original PDF, the printable transcript, and Rebuild when builds are on. */
export function DocumentPageMenu({ slug, title, pdfHref, printHref }: {
  slug: string;
  title: string;
  pdfHref: string;
  /** The transcript as one HTML page, or null when the document is not converted. */
  printHref: string | null;
}) {
  return (
    <MoreActions about={null} variant="outline" size="icon-lg">
      <DropdownMenuLinkItem href={pdfHref} download>
        <Download aria-hidden="true" />
        Download PDF
      </DropdownMenuLinkItem>
      {printHref ? (
        <DropdownMenuLinkItem href={printHref} target="_blank" rel="noopener">
          <Printer aria-hidden="true" />
          Printable transcript<span className="sr-only"> (opens in a new tab)</span>
        </DropdownMenuLinkItem>
      ) : null}
      <RebuildMenuItem slug={slug} title={title} built={printHref !== null} />
    </MoreActions>
  );
}
