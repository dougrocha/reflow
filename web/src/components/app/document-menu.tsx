"use client";

import Link from "next/link";
import { Download, FileText, ScanSearch } from "lucide-react";
import { DropdownMenuLinkItem } from "@/components/ui/dropdown-menu";
import { RebuildMenuItem } from "@/components/builds/controls";
import { MoreActions } from "./more-actions";
import { overviewUrl } from "@/lib/urls";
import type { DocumentRow } from "@/components/documents-sort";

/**
 * A document row's "More actions": Overview, Inspect (when converted), Download PDF, and Rebuild
 * when builds are on. Each item's name ends with the title for a screen reader ("Inspect, Form
 * W-9"), the names the browser checks use.
 */
export function DocumentMenu({ row }: { row: DocumentRow }) {
  const { slug, title, inspectHref, pdfHref } = row;
  const converted = row.pages !== null;
  return (
    <MoreActions about={title}>
      <DropdownMenuLinkItem render={<Link href={overviewUrl(slug)} />}>
        <FileText aria-hidden="true" />
        Overview<span className="sr-only">, {title}</span>
      </DropdownMenuLinkItem>
      {converted ? (
        <DropdownMenuLinkItem render={<Link href={inspectHref} />}>
          <ScanSearch aria-hidden="true" />
          Inspect<span className="sr-only">, {title}</span>
        </DropdownMenuLinkItem>
      ) : null}
      <DropdownMenuLinkItem href={pdfHref} download>
        <Download aria-hidden="true" />
        Download PDF<span className="sr-only">, {title}</span>
      </DropdownMenuLinkItem>
      <RebuildMenuItem slug={slug} title={title} built={converted} />
    </MoreActions>
  );
}
