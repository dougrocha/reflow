"use client";

import { useState } from "react";
import { Badge } from "@/components/ui/badge";
import { buttonVariants } from "@/components/ui/button";
import { Card, CardContent, CardDescription, CardHeader, CardTitle } from "@/components/ui/card";
import { Collapsible, CollapsibleContent, CollapsibleTrigger } from "@/components/ui/collapsible";

// One entry of public/docs/<slug>/review.json (see render_html.review_items in the reflow CLI).
export type ReviewItem = {
  id: string;
  severity: "error" | "warning";
  role: string;
  page: number | null;
  confidence: number;
  source: string;
  needs: string | null;
  warn: string | null;
  text: string;
  alt?: string | null;
  description?: string | null;
};

export type DashboardDoc = {
  slug: string;
  title: string;
  pages: number | null;
  items: ReviewItem[] | null;
};

const WARNING_LABELS: Record<string, string> = {
  "suggested-alt": "Suggested alt text to check",
  "suggested-description": "Suggested description to check",
  "suggested-alt-uncertain": "Uncertain suggested alt text",
};

// The type of problem an item reports, used to group items in the "View more" panel.
function issueType(item: ReviewItem): string {
  if (item.needs === "alt") return "Figure missing alt text";
  if (item.needs) return `Needs ${item.needs}`;
  if (item.warn) return WARNING_LABELS[item.warn] ?? item.warn;
  return "Low-confidence structure";
}

function groupByType(items: ReviewItem[]): [string, ReviewItem[]][] {
  const groups = new Map<string, ReviewItem[]>();
  for (const item of items) {
    const type = issueType(item);
    groups.set(type, [...(groups.get(type) ?? []), item]);
  }
  return [...groups];
}

function DocumentCard({ doc }: { doc: DashboardDoc }) {
  const [open, setOpen] = useState(false);
  const items = doc.items ?? [];
  const errors = items.filter((i) => i.severity === "error").length;
  const warnings = items.length - errors;

  return (
    <Card>
      <CardHeader>
        <CardTitle>
          <h3>{doc.title}</h3>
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
                  <ul className="list-disc space-y-1 pl-5 text-sm">
                    {group.map((item) => (
                      <li key={item.id}>
                        Page {item.page ?? "?"} · {item.role} · {Math.round(item.confidence * 100)}%
                        confidence
                        {item.description || item.alt || item.text ? (
                          <span className="block text-muted-foreground">
                            {item.description || item.alt || item.text}
                          </span>
                        ) : null}
                      </li>
                    ))}
                  </ul>
                </section>
              ))}
            </CollapsibleContent>
          </Collapsible>
        )}
      </CardContent>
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
