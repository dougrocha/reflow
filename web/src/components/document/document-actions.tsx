"use client";

import { Download, Printer } from "lucide-react";
import { DropdownMenuLinkItem } from "@/components/ui/dropdown-menu";
import { MoreActions } from "@/components/app/more-actions";
import { RebuildMenuItem } from "@/components/builds/controls";
import { docBase, pdfHref } from "@/lib/urls";

/** The overview's "More actions": the original PDF, the printable transcript, and Rebuild when builds are on. */
export function DocumentPageMenu({ slug, title }: { slug: string; title: string }) {
  return (
    <MoreActions about={null} variant="outline" size="icon-lg">
      <DropdownMenuLinkItem href={pdfHref(slug)} download>
        <Download aria-hidden="true" />
        Download PDF
      </DropdownMenuLinkItem>
      <DropdownMenuLinkItem href={`${docBase(slug)}index.html`} target="_blank" rel="noopener">
        <Printer aria-hidden="true" />
        Printable transcript<span className="sr-only"> (opens in a new tab)</span>
      </DropdownMenuLinkItem>
      <RebuildMenuItem slug={slug} title={title} built />
    </MoreActions>
  );
}
