"use client";

import Link from "next/link";
import { useRouter } from "next/navigation";
import { useEffect, useId, useState, type FormEvent } from "react";
import { Button, buttonVariants } from "@/components/ui/button";
import { Input } from "@/components/ui/input";
import { Label } from "@/components/ui/label";
import { inspectUrl } from "@/lib/review";
import { pageText } from "@/lib/pages";
import { cn } from "@/lib/utils";

// The review state of the page being inspected, computed on the server from the review
// items. Every link is a URL, so the state is shareable.
export type ReviewBar = {
  total: number;
  /** 1-based position of the selected item in the walk order, or null. */
  position: number | null;
  current: { type: string; page: string | null } | null;
  prevIssueHref: string | null;
  nextIssueHref: string | null;
  pageIssues: { id: string; label: string; href: string; selected: boolean }[];
};

export function IssueBar({ review }: { review: ReviewBar }) {
  if (review.total === 0) {
    return <p className="text-muted-foreground">No issues in this document.</p>;
  }
  return (
    <section aria-label="Review issues" className="space-y-3 rounded-xl bg-card p-4 text-card-foreground shadow-sm ring-1 ring-foreground/10">
      <div className="flex flex-wrap items-center justify-between gap-3">
        <p className="font-medium">
          {review.position && review.current
            ? `Issue ${review.position} of ${review.total} · ${review.current.type} · page ${review.current.page ?? "?"}`
            : `${review.total} issues in this document. Choose one below or use Next issue.`}
        </p>
        <div className="flex gap-2">
          {review.prevIssueHref ? (
            <Link href={review.prevIssueHref} className={buttonVariants({ variant: "outline", size: "sm" })}>
              Previous issue
            </Link>
          ) : (
            <Button variant="outline" size="sm" disabled>Previous issue</Button>
          )}
          {review.nextIssueHref ? (
            <Link href={review.nextIssueHref} className={buttonVariants({ variant: "outline", size: "sm" })}>
              Next issue
            </Link>
          ) : (
            <Button variant="outline" size="sm" disabled>Next issue</Button>
          )}
        </div>
      </div>
      {review.pageIssues.length > 0 ? (
        <ul role="list" className="flex flex-wrap gap-1.5">
          {review.pageIssues.map((issue) => (
            <li key={issue.id}>
              <Link
                href={issue.href}
                aria-current={issue.selected ? "true" : undefined}
                className={buttonVariants({ variant: issue.selected ? "secondary" : "outline", size: "sm" })}
              >
                {issue.label}
              </Link>
            </li>
          ))}
        </ul>
      ) : (
        <p className="text-sm text-muted-foreground">No issues on this page.</p>
      )}
      <p className="text-sm text-muted-foreground">
        Shortcuts: j and k move to the next and previous issue; ] and [ to the next and previous page.
        They do nothing while you are typing in a field.
      </p>
    </section>
  );
}

/** Page navigation: a validated go-to-page field, a jump to pages with issues, and Previous and Next. */
export function PageNav({
  slug,
  page,
  pageLabel,
  pageCount,
  prevPageHref,
  nextPageHref,
  pagesWithIssues,
}: {
  slug: string;
  page: number;
  /** The number the document prints on this page, when it differs. */
  pageLabel: string | null;
  pageCount: number;
  prevPageHref: string | null;
  nextPageHref: string | null;
  pagesWithIssues: { page: number; count: number; label: string | null }[];
}) {
  const router = useRouter();
  const id = useId();
  const [value, setValue] = useState("");
  const [error, setError] = useState<string | null>(null);

  const submit = (e: FormEvent<HTMLFormElement>) => {
    e.preventDefault();
    const n = Number(value.trim());
    if (!Number.isInteger(n) || n < 1 || n > pageCount) {
      setError(`Enter a page from 1 to ${pageCount}.`);
      return;
    }
    setError(null);
    setValue("");
    router.push(inspectUrl({ slug, page: n }));
  };

  const onList = pagesWithIssues.some((p) => p.page === page);

  return (
    <div className="flex flex-wrap items-start gap-x-4 gap-y-3">
      <nav aria-label="Pages" className="flex flex-wrap items-center gap-2">
        {prevPageHref ? (
          <Link href={prevPageHref} className={buttonVariants({ variant: "outline", size: "sm" })}>Previous page</Link>
        ) : null}
        <span className="text-sm text-muted-foreground">Page {pageText(page, pageLabel)} of {pageCount}</span>
        {nextPageHref ? (
          <Link href={nextPageHref} className={buttonVariants({ variant: "outline", size: "sm" })}>Next page</Link>
        ) : null}
      </nav>

      <form onSubmit={submit} noValidate className="flex flex-wrap items-start gap-2">
        <Label htmlFor={`${id}-page`} className="sr-only">Go to PDF page number</Label>
        <div className="flex flex-col gap-1">
          <div className="flex items-center gap-2">
            <Input
              id={`${id}-page`}
              inputMode="numeric"
              placeholder={String(page)}
              value={value}
              onChange={(e) => { setValue(e.target.value); if (error) setError(null); }}
              aria-invalid={error ? true : undefined}
              aria-describedby={error ? `${id}-error` : undefined}
              className="h-8 w-24 text-right tabular-nums"
            />
            <Button type="submit" variant="outline" size="sm">Go</Button>
          </div>
          {error ? (
            <p id={`${id}-error`} role="alert" className="text-sm text-destructive">{error}</p>
          ) : null}
        </div>
      </form>

      {pagesWithIssues.length > 0 ? (
        <div className="flex items-center gap-2">
          <Label htmlFor={`${id}-issues`} className="text-sm">Pages with issues</Label>
          <select
            id={`${id}-issues`}
            value={onList ? String(page) : ""}
            onChange={(e) => {
              if (e.target.value) router.push(inspectUrl({ slug, page: Number(e.target.value) }));
            }}
            className={cn(
              "h-8 rounded-lg border border-input bg-transparent px-2 text-sm outline-none",
              "focus-visible:border-ring focus-visible:ring-3 focus-visible:ring-ring",
              "dark:bg-input/30",
            )}
          >
            {!onList ? <option value="">Choose a page</option> : null}
            {pagesWithIssues.map((p) => (
              <option key={p.page} value={String(p.page)}>
                Page {pageText(p.page, p.label)}: {p.count} {p.count === 1 ? "issue" : "issues"}
              </option>
            ))}
          </select>
        </div>
      ) : null}
    </div>
  );
}

/** The j, k, [ and ] shortcuts. They move through the same links as the buttons. */
export function InspectorShortcuts({
  prevIssueHref,
  nextIssueHref,
  prevPageHref,
  nextPageHref,
}: {
  prevIssueHref: string | null;
  nextIssueHref: string | null;
  prevPageHref: string | null;
  nextPageHref: string | null;
}) {
  const router = useRouter();
  useEffect(() => {
    const onKey = (e: KeyboardEvent) => {
      if (e.defaultPrevented || e.metaKey || e.ctrlKey || e.altKey) return;
      const t = e.target as HTMLElement | null;
      if (t && (t.isContentEditable || t.tagName === "INPUT" || t.tagName === "TEXTAREA" || t.tagName === "SELECT")) return;
      const href =
        e.key === "j" ? nextIssueHref
        : e.key === "k" ? prevIssueHref
        : e.key === "]" ? nextPageHref
        : e.key === "[" ? prevPageHref
        : null;
      if (!href) return;
      e.preventDefault();
      router.push(href);
    };
    window.addEventListener("keydown", onKey);
    return () => window.removeEventListener("keydown", onKey);
  }, [router, prevIssueHref, nextIssueHref, prevPageHref, nextPageHref]);
  return null;
}
