"use client";

import { useId, useState } from "react";
import Link from "next/link";
import { CircleAlert, Image as ImageIcon, TriangleAlert } from "lucide-react";
import { Button } from "@/components/ui/button";
import { Dialog } from "@/components/ui/dialog";
import { groupByType, suggestionText, type ReviewItem } from "@/lib/review";
import { pageText } from "@/lib/pages";
import { cn } from "@/lib/utils";
import type { PageImages } from "@/lib/docs-data-core";
import { DecidedBadge } from "@/components/builds/controls";
import { LinkPending } from "@/components/app/link-pending";
import { PagePreviewDialog } from "./page-preview-dialog";
import { excerptOf, whereOf } from "./issue-words";
import { itemUrl } from "@/lib/urls";

const SEVERITY = {
  error: { icon: CircleAlert, word: "Error", className: "text-severity-error" },
  warning: { icon: TriangleAlert, word: "Warning", className: "text-severity-warning" },
} as const;

/** "Error" or "Warning": an icon and a word in the severity's colour, never colour alone. */
function Severity({ severity }: { severity: ReviewItem["severity"] }) {
  const s = SEVERITY[severity];
  const Icon = s.icon;
  return (
    <span className={cn("inline-flex items-center gap-1 type-caption font-medium", s.className)}>
      <Icon aria-hidden="true" className="size-3.5 shrink-0" />
      {s.word}
      <span className="sr-only">: </span>
    </span>
  );
}

/**
 * A document's issues, grouped by kind. Each row is one link that opens the issue in the
 * inspector, and says what is wrong and where in plain words; "Preview page" is the small control
 * beside it.
 */
/** How many issues of a kind show before "Show all". */
const FIRST = 5;

export function IssueList({ slug, title, items, images }: { slug: string; title: string; items: ReviewItem[]; images: PageImages }) {
  const [viewing, setViewing] = useState<number | null>(null);
  // The kinds whose whole list is shown; the others show their first few.
  const [expanded, setExpanded] = useState<ReadonlySet<string>>(new Set());
  const baseId = useId();
  return (
    <div className="flex flex-col gap-8">
      {groupByType(items).map(([type, group], g) => (
        <section key={type} aria-labelledby={`${baseId}-${g}`} className="flex flex-col gap-2">
          <h3 id={`${baseId}-${g}`} className="flex items-baseline gap-2 type-h4">
            {type}
            <span className="sr-only">, </span>
            <span className="type-small font-normal text-muted-foreground tabular-nums">
              {group.length}
              <span className="sr-only"> {group.length === 1 ? "issue" : "issues"}</span>
            </span>
          </h3>
          <ul role="list" id={`${baseId}-${g}-list`} className="divide-y border-y">
            {(expanded.has(type) ? group : group.slice(0, FIRST)).map((item) => {
              const excerpt = excerptOf(item);
              return (
                <li key={item.id} className="flex items-center gap-2">
                  <Link
                    href={itemUrl(slug, item)}
                    className="group/issue relative -mx-2 flex min-w-0 flex-1 flex-col gap-0.5 rounded-md px-2 py-2.5 text-foreground no-underline hover:bg-muted/60"
                  >
                    <span className="flex flex-wrap items-center gap-x-3 gap-y-1">
                      <Severity severity={item.severity} />
                      <span className="type-small font-medium text-link underline decoration-link/40 underline-offset-4 group-hover/issue:decoration-link">
                        {whereOf(item)}
                      </span>
                      <DecidedBadge slug={slug} item={item} />
                    </span>
                    {excerpt ? <span className="truncate type-caption text-muted-foreground">{excerpt}</span> : null}
                    {item.suggestions?.map((s, i) => (
                      <span key={`${i}-${s.was}`} className="type-caption">{suggestionText(s)}</span>
                    ))}
                    <LinkPending className="right-2" />
                  </Link>
                  {item.page ? (
                    <Button
                      variant="ghost"
                      size="icon"
                      className="text-muted-foreground hover:text-foreground"
                      onClick={() => setViewing(items.indexOf(item))}
                    >
                      <ImageIcon aria-hidden="true" />
                      <span className="sr-only">Preview page {pageText(item.page, item.pageLabel)}</span>
                    </Button>
                  ) : (
                    <span aria-hidden="true" className="size-8 shrink-0" />
                  )}
                </li>
              );
            })}
          </ul>
          {group.length > FIRST && !expanded.has(type) ? (
            <Button
              variant="ghost"
              className="-ml-2.5 self-start text-muted-foreground hover:text-foreground"
              aria-controls={`${baseId}-${g}-list`}
              aria-expanded={false}
              onClick={(event) => {
                // Focus moves to the first issue that was hidden, so the list goes on from there.
                const list = event.currentTarget.previousElementSibling;
                setExpanded((e) => new Set(e).add(type));
                requestAnimationFrame(() => list?.querySelectorAll<HTMLElement>(":scope > li > a")[FIRST]?.focus());
              }}
            >
              Show all {group.length}<span className="sr-only"> issues: {type}</span>
            </Button>
          ) : null}
        </section>
      ))}

      <Dialog open={viewing !== null} onOpenChange={(open) => { if (!open) setViewing(null); }}>
        {viewing !== null ? (
          <PagePreviewDialog slug={slug} title={title} items={items} index={viewing} images={images} onNavigate={setViewing} />
        ) : null}
      </Dialog>
    </div>
  );
}
