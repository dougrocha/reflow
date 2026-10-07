"use client";

import { useEffect, useRef, useState } from "react";
import Link from "next/link";
import { Badge } from "@/components/ui/badge";
import { Button, buttonVariants } from "@/components/ui/button";
import { Card, CardContent, CardDescription, CardHeader, CardTitle } from "@/components/ui/card";
import { Collapsible, CollapsibleContent, CollapsibleTrigger } from "@/components/ui/collapsible";
import {
  Dialog,
  DialogContent,
  DialogDescription,
  DialogFooter,
  DialogHeader,
  DialogTitle,
} from "@/components/ui/dialog";
import { groupByType, inspectUrl, issueType, orderedItems, type ReviewItem, viewerUrl } from "@/lib/review";
import { pageText } from "@/lib/pages";

export type DashboardDoc = {
  slug: string;
  title: string;
  pages: number | null;
  items: ReviewItem[] | null;
};

// The page image with every flagged box on that page drawn over it. The current item is
// solid, the others on the same page are dashed.
function PageViewer({
  doc,
  items,
  index,
  onNavigate,
}: {
  doc: DashboardDoc;
  items: ReviewItem[];
  index: number;
  onNavigate: (index: number) => void;
}) {
  const item = items[index];
  const page = item.page ?? 1;
  const [width, height] = item.pageSize ?? [];
  const samePage = items.filter((i) => i.page === item.page);
  const image = `/docs/${doc.slug}/pages/${String(page).padStart(4, "0")}.webp`;

  return (
    <DialogContent className="max-h-[90vh] overflow-y-auto sm:max-w-3xl">
      <DialogHeader>
        <DialogTitle>
          {doc.title}, page {pageText(page, item.pageLabel)}
        </DialogTitle>
        <DialogDescription>
          {issueType(item)} · item {index + 1} of {items.length}
        </DialogDescription>
      </DialogHeader>

      <div className="relative overflow-hidden rounded-md border bg-white">
        {/* eslint-disable-next-line @next/next/no-img-element -- static page images in public/ */}
        <img src={image} alt={`Page ${page} of ${doc.title}`} className="block h-auto w-full" />
        {width && height
          ? samePage.map((flag) => {
              if (!flag.bbox) return null;
              const [x0, top, x1, bottom] = flag.bbox;
              const selected = flag.id === item.id;
              return (
                <div
                  key={flag.id}
                  aria-hidden="true"
                  className={
                    selected
                      ? "absolute border-2 border-destructive bg-destructive/15"
                      : "absolute border border-dashed border-muted-foreground"
                  }
                  style={{
                    left: `${(x0 / width) * 100}%`,
                    top: `${(top / height) * 100}%`,
                    width: `${((x1 - x0) / width) * 100}%`,
                    height: `${((bottom - top) / height) * 100}%`,
                  }}
                />
              );
            })
          : null}
      </div>

      <div className="space-y-1 text-sm">
        <p>
          Page {item.page ? pageText(item.page, item.pageLabel) : "?"} · {item.role} · {Math.round(item.confidence * 100)}% confidence ·{" "}
          {item.source}
        </p>
        {item.description || item.alt || item.text ? (
          <p className="text-muted-foreground">{item.description || item.alt || item.text}</p>
        ) : null}
      </div>

      <DialogFooter>
        <Link
          href={viewerUrl({ slug: doc.slug, page })}
          className={buttonVariants({ variant: "outline" })}
        >
          Open in viewer
        </Link>
        <Link
          href={inspectUrl({ slug: doc.slug, page, item: item.id })}
          className={buttonVariants({ variant: "outline" })}
        >
          Inspect this page
        </Link>
        <Button variant="outline" disabled={index === 0} onClick={() => onNavigate(index - 1)}>
          Previous
        </Button>
        <Button
          variant="outline"
          disabled={index === items.length - 1}
          onClick={() => onNavigate(index + 1)}
        >
          Next
        </Button>
      </DialogFooter>
    </DialogContent>
  );
}

function DocumentCard({ doc }: { doc: DashboardDoc }) {
  const [open, setOpen] = useState(false);
  const [viewing, setViewing] = useState<number | null>(null);
  const cardRef = useRef<HTMLDivElement>(null);
  const items = doc.items ?? [];
  // The list is grouped by type, so the viewer walks the same order: Previous and Next
  // never jump to another group.
  const ordered = orderedItems(items);

  // A link to #<slug> (from the inspector's "Back to dashboard") opens this card and brings
  // it into view.
  useEffect(() => {
    if (window.location.hash !== `#${doc.slug}`) return;
    // In a frame, so the card is laid out before it opens and scrolls.
    const frame = requestAnimationFrame(() => {
      setOpen(true);
      cardRef.current?.scrollIntoView({ block: "start" });
    });
    return () => cancelAnimationFrame(frame);
  }, [doc.slug]);
  const errors = items.filter((i) => i.severity === "error").length;
  const warnings = items.length - errors;

  return (
    <Card id={doc.slug} ref={cardRef}>
      <CardHeader>
        <CardTitle>
          <h3 className="text-base leading-snug font-medium">{doc.title}</h3>
        </CardTitle>
        <CardDescription>
          {doc.pages ? `${doc.pages} pages` : "Not converted yet"}
        </CardDescription>
      </CardHeader>
      <CardContent>
        {doc.items === null ? (
          <Badge variant="outline">Not converted</Badge>
        ) : (
          <Collapsible open={open} onOpenChange={setOpen}>
            <div className="flex flex-wrap items-center gap-2">
              {items.length === 0 ? (
                <Badge variant="secondary">No issues</Badge>
              ) : (
                <>
                  <Badge variant={errors ? "destructive" : "secondary"}>
                    {errors} {errors === 1 ? "error" : "errors"}
                  </Badge>
                  <Badge variant="outline">
                    {warnings} {warnings === 1 ? "warning" : "warnings"}
                  </Badge>
                  <CollapsibleTrigger className={buttonVariants({ variant: "outline", size: "sm" })}>
                    {open ? "View less" : "View more"}
                  </CollapsibleTrigger>
                </>
              )}
            </div>
            <CollapsibleContent className="mt-4 space-y-4">
              {groupByType(items).map(([type, group]) => (
                <section key={type}>
                  <h4 className="mb-1 flex items-center gap-2 font-medium">
                    {type} <Badge variant="outline">{group.length}</Badge>
                  </h4>
                  <ul role="list" className="space-y-2 text-sm">
                    {group.map((item) => (
                      <li key={item.id} className="flex flex-wrap items-center gap-2">
                        <span>
                          Page {item.page ? pageText(item.page, item.pageLabel) : "?"} · {item.role} ·{" "}
                          {Math.round(item.confidence * 100)}% confidence
                          {item.description || item.alt || item.text ? (
                            <span className="block text-muted-foreground">
                              {item.description || item.alt || item.text}
                            </span>
                          ) : null}
                        </span>
                        <div className="flex gap-1">
                          <Button
                            variant="ghost"
                            size="sm"
                            onClick={() => setViewing(ordered.indexOf(item))}
                          >
                            View page
                          </Button>
                          <Link
                            href={inspectUrl({ slug: doc.slug, page: item.page, item: item.id })}
                            className={buttonVariants({ variant: "ghost", size: "sm" })}
                          >
                            Inspect
                          </Link>
                        </div>
                      </li>
                    ))}
                  </ul>
                </section>
              ))}
            </CollapsibleContent>
          </Collapsible>
        )}
      </CardContent>

      <Dialog open={viewing !== null} onOpenChange={(next) => !next && setViewing(null)}>
        {viewing !== null ? (
          <PageViewer doc={doc} items={ordered} index={viewing} onNavigate={setViewing} />
        ) : null}
      </Dialog>
    </Card>
  );
}

export function DocumentDashboard({ docs }: { docs: DashboardDoc[] }) {
  const converted = docs.filter((d) => d.items !== null);
  const all = converted.flatMap((d) => d.items ?? []);
  const errors = all.filter((i) => i.severity === "error").length;

  return (
    <>
      <p className="mb-4 text-muted-foreground">
        {converted.length} of {docs.length} documents converted · {errors} errors ·{" "}
        {all.length - errors} warnings
      </p>
      <div className="grid gap-4 sm:grid-cols-2">
        {docs.map((doc) => (
          <DocumentCard key={doc.slug} doc={doc} />
        ))}
      </div>
    </>
  );
}
