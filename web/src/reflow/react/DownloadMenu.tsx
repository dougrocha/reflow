"use client";

import { Download, FileDown, Printer } from "lucide-react";
import {
  DropdownMenu, DropdownMenuContent, DropdownMenuGroup, DropdownMenuItem, DropdownMenuLabel, DropdownMenuSeparator, DropdownMenuTrigger,
} from "@/components/ui/dropdown-menu";
import { Button } from "@/components/ui/native-button";
import { DOWNLOAD_TRIGGER, DownloadTriggerContent, type DownloadActions } from "./download-trigger";

/**
 * Download and print, one menu at the head of the sidebar (the column, or the sheet on narrow
 * screens). The transcript: download it as one HTML file, and print it once every page is loaded
 * (until then, Load entire document). A fillable form: the PDF with what the reader typed. The
 * original PDF: download, or open it in a tab to print. Each action says what it did in the
 * viewer's status region. Loaded on demand: Base UI's menu is not part of the viewer's first load.
 */
export function DownloadMenu(a: DownloadActions) {
  const busy = a.downloading || a.printing || !!a.fillingPdf || a.loadingAll;
  return (
    <DropdownMenu>
      <DropdownMenuTrigger render={<Button variant="outline" className={DOWNLOAD_TRIGGER} data-download-menu />}>
        <DownloadTriggerContent busy={busy} />
      </DropdownMenuTrigger>
      <DropdownMenuContent align="start" className="w-72">
        <DropdownMenuGroup>
          <DropdownMenuLabel>Transcript</DropdownMenuLabel>
          <DropdownMenuItem onClick={a.onDownloadTranscript} disabled={a.downloading || !a.pageCount}>
            <Download aria-hidden="true" />
            Download transcript (HTML)
          </DropdownMenuItem>
          {a.allLoaded ? (
            <DropdownMenuItem onClick={a.onPrintTranscript} disabled={a.printing || !a.pageCount}>
              <Printer aria-hidden="true" />
              Print transcript (HTML)
            </DropdownMenuItem>
          ) : a.pageCount ? (
            <>
              <DropdownMenuItem onClick={a.onLoadAll} disabled={a.loadingAll}>
                <FileDown aria-hidden="true" />
                Load entire document
              </DropdownMenuItem>
              <p className="px-1.5 pb-1 pl-7 type-caption text-muted-foreground">Printing is offered once the entire document is loaded.</p>
            </>
          ) : null}
        </DropdownMenuGroup>
        {a.fillable ? (
          <>
            <DropdownMenuSeparator />
            <DropdownMenuGroup>
              <DropdownMenuLabel>The form, as you filled it</DropdownMenuLabel>
              <DropdownMenuItem onClick={() => a.onFillPdf("download")} disabled={!!a.fillingPdf}>
                <Download aria-hidden="true" />
                Download filled PDF
              </DropdownMenuItem>
              <DropdownMenuItem onClick={() => a.onFillPdf("print")} disabled={!!a.fillingPdf}>
                <Printer aria-hidden="true" />
                Print filled PDF<span className="sr-only">, opens the filled PDF in a new tab, where you can print it</span>
              </DropdownMenuItem>
            </DropdownMenuGroup>
          </>
        ) : null}
        {a.original ? (
          <>
            <DropdownMenuSeparator />
            <DropdownMenuGroup>
              <DropdownMenuLabel>Original PDF</DropdownMenuLabel>
              <DropdownMenuItem render={<a href={a.original} download />} className="text-popover-foreground">
                <Download aria-hidden="true" />
                Download original PDF
              </DropdownMenuItem>
              <DropdownMenuItem render={<a href={a.original} target="_blank" rel="noopener" />} className="text-popover-foreground">
                <Printer aria-hidden="true" />
                Print original PDF<span className="sr-only">, opens the PDF in a new tab, where you can print it</span>
              </DropdownMenuItem>
            </DropdownMenuGroup>
          </>
        ) : null}
      </DropdownMenuContent>
    </DropdownMenu>
  );
}
