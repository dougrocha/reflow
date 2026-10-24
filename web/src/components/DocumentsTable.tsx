"use client";

import { useId, useMemo, useRef, useState } from "react";
import Link from "next/link";
import { ArrowDown, ArrowUp, ArrowUpDown } from "lucide-react";
import { DocumentCard } from "@/components/app/document-card";
import { IssueCounts } from "@/components/app/issue-counts";
import { StatusBadge } from "@/components/app/status-badge";
import { BuildStatus } from "@/components/builds/build-status";
import { BuildsLink } from "@/components/builds/builds-link";
import { useBuilds } from "@/components/builds/builds-provider";
import { RebuildButton } from "@/components/builds/rebuild-button";
import { Button, buttonVariants } from "@/components/ui/button";
import { Input } from "@/components/ui/input";
import { Label } from "@/components/ui/label";
import {
  Table,
  TableBody,
  TableCaption,
  TableCell,
  TableHead,
  TableHeader,
  TableRow,
} from "@/components/ui/table";
import { cn } from "@/lib/utils";
import { sortDocuments, type DocumentRow, type DocumentSort, type SortColumn } from "./documents-sort";

export type { DocumentRow } from "./documents-sort";

// Column-specific cell and header classes.
const HEAD_BASE = "h-11 px-3 first:pl-4 last:pr-4 type-label text-muted-foreground";
const CELL_BASE = "px-3 py-3 align-top first:pl-4 last:pr-4";

// The phone sort select and the table header buttons share one `sort` state. The select
// offers the orders worth naming; any other order shows as the default.
type SortValue = "default" | "pages-desc" | "pages-asc" | "issues-desc";
const SORT_SELECTION: Record<SortValue, DocumentSort> = {
  default: null,
  "pages-desc": { column: "pages", direction: "desc" },
  "pages-asc": { column: "pages", direction: "asc" },
  "issues-desc": { column: "issues", direction: "desc" },
};

function sortValueOf(sort: DocumentSort): SortValue {
  const match = (Object.keys(SORT_SELECTION) as SortValue[]).find((key) => {
    const wanted = SORT_SELECTION[key];
    return wanted === null ? sort === null : sort?.column === wanted.column && sort.direction === wanted.direction;
  });
  return match ?? "default";
}

// A header press cycles ascending, descending, then the default order.
function toggled(sort: DocumentSort, column: SortColumn): DocumentSort {
  if (sort?.column !== column) return { column, direction: "asc" };
  return sort.direction === "asc" ? { column, direction: "desc" } : null;
}

function SortHeader({ column, sort, onSort, label, className }: {
  column: SortColumn;
  sort: DocumentSort;
  onSort: (next: DocumentSort) => void;
  label: string;
  className?: string;
}) {
  const direction = sort?.column === column ? sort.direction : null;
  const Icon = direction === "asc" ? ArrowUp : direction === "desc" ? ArrowDown : ArrowUpDown;
  return (
    <TableHead
      className={cn(HEAD_BASE, className)}
      aria-sort={direction === "asc" ? "ascending" : direction === "desc" ? "descending" : "none"}
    >
      <Button
        variant="ghost"
        size="sm"
        className={cn("-mx-2.5 font-medium", column === "pages" && "ml-auto")}
        onClick={() => onSort(toggled(sort, column))}
      >
        {label}
        <Icon aria-hidden="true" className="size-3.5 text-muted-foreground" />
      </Button>
    </TableHead>
  );
}

function BuildCommand({ slug, className }: { slug: string; className?: string }) {
  return (
    <code className={cn("rounded-md bg-muted px-1.5 py-0.5 type-mono", className)}>
      bun run docs:build {slug}
    </code>
  );
}

function RowActions({ row, size }: { row: DocumentRow; size?: "lg" }) {
  return (
    <>
      <Link href={`/docs/${row.slug}`} className={buttonVariants({ variant: "outline", size })}>
        Overview<span className="sr-only">, {row.title}</span>
      </Link>
      {row.pages ? (
        <Link href={row.inspectHref} className={buttonVariants({ variant: "outline", size })}>
          Inspect<span className="sr-only">, {row.title}</span>
        </Link>
      ) : null}
      <RebuildButton slug={row.slug} title={row.title} size={size} built={row.pages !== null} />
    </>
  );
}

/** The documents list: `rows` arrive in the server's order; the filter and sort are local. */
export function DocumentsTable({ rows }: { rows: DocumentRow[] }) {
  // Set when the server has builds on (a BuildsProvider above): then each row shows its build
  // status and a Rebuild button, in place of the command that builds it.
  const builds = useBuilds();
  const filterId = useId();
  const sortId = useId();
  const inputRef = useRef<HTMLInputElement>(null);
  const [query, setQuery] = useState("");
  const [sort, setSort] = useState<DocumentSort>(null);

  const filtered = useMemo(() => {
    const q = query.trim().toLowerCase();
    if (!q) return rows;
    return rows.filter((row) => `${row.title} ${row.description}`.toLowerCase().includes(q));
  }, [rows, query]);
  const bodyRows = useMemo(() => sortDocuments(filtered, sort), [filtered, sort]);
  const empty = bodyRows.length === 0;

  const emptyFilter = (
    <div className="flex flex-col items-center gap-3 rounded-xl border border-dashed p-8 text-center">
      <p>No documents match &ldquo;{query.trim()}&rdquo;.</p>
      <Button
        variant="outline"
        onClick={() => {
          setQuery("");
          inputRef.current?.focus();
        }}
      >
        Clear filter
      </Button>
    </div>
  );

  return (
    <div className="grid min-w-0 grid-cols-[minmax(0,1fr)] gap-4">
      <div className="flex flex-col gap-3 sm:flex-row sm:items-center sm:justify-between">
        <div className="flex flex-col gap-3 sm:flex-row sm:items-center">
          <Label htmlFor={filterId} className="sr-only">
            Filter documents by title or description
          </Label>
          <Input
            ref={inputRef}
            id={filterId}
            type="search"
            value={query}
            onChange={(event) => setQuery(event.target.value)}
            placeholder="Filter by title or description"
            autoComplete="off"
            className="h-9 sm:w-80"
          />
          <div className="flex items-center gap-2 md:hidden">
            <Label htmlFor={sortId} className="type-label">
              Sort
            </Label>
            <select
              id={sortId}
              value={sortValueOf(sort)}
              onChange={(event) => setSort(SORT_SELECTION[event.target.value as SortValue])}
              className="h-9 flex-1 rounded-lg border border-input bg-transparent px-2 text-sm dark:bg-input/30"
            >
              <option value="default">Default order</option>
              <option value="pages-desc">Pages, most first</option>
              <option value="pages-asc">Pages, fewest first</option>
              <option value="issues-desc">Issues, most first</option>
            </select>
          </div>
        </div>
        <div className="flex items-center gap-3">
          <p aria-live="polite" className="type-small text-muted-foreground">
            {filtered.length === rows.length
              ? `${rows.length} documents`
              : `${filtered.length} of ${rows.length} documents`}
          </p>
          <BuildsLink />
        </div>
      </div>

      {/* Phones: cards. The same rows, filter and sort as the table. */}
      {empty ? (
        <div className="md:hidden">{emptyFilter}</div>
      ) : (
        <ul role="list" className="grid gap-3 md:hidden">
          {bodyRows.map((row) => (
            <li key={row.slug}>
              <DocumentCard
                doc={row}
                titleHref={row.href}
                headingLevel={2}
                footer={builds ? <BuildStatus slug={row.slug} /> : row.pages ? undefined : <BuildCommand slug={row.slug} className="self-start" />}
                actions={<RowActions row={row} size="lg" />}
              />
            </li>
          ))}
        </ul>
      )}

      {/* md and up: the table. */}
      <div className="hidden overflow-hidden rounded-xl ring-1 ring-foreground/10 md:block">
        <Table>
          <TableCaption className="sr-only">
            Public documents, with page counts, review issues and links to the overview and inspector
          </TableCaption>
          <TableHeader>
            <TableRow>
              <TableHead className={HEAD_BASE}>Document</TableHead>
              <SortHeader column="pages" sort={sort} onSort={setSort} label="Pages" className="text-right" />
              <TableHead className={cn(HEAD_BASE, "hidden lg:table-cell")}>Status</TableHead>
              <SortHeader column="issues" sort={sort} onSort={setSort} label="Issues" />
              <TableHead className={cn(HEAD_BASE, "text-right")}>
                <span className="sr-only">Actions</span>
              </TableHead>
            </TableRow>
          </TableHeader>
          <TableBody>
            {empty ? (
              <TableRow>
                <TableCell colSpan={5} className="whitespace-normal p-4">
                  {emptyFilter}
                </TableCell>
              </TableRow>
            ) : (
              bodyRows.map((row) => (
                <TableRow key={row.slug}>
                  <TableCell className={cn(CELL_BASE, "min-w-64 whitespace-normal")}>
                    <Link
                      href={row.href}
                      className="type-body font-medium text-link underline decoration-link/40 underline-offset-4 hover:decoration-link"
                    >
                      {row.title}
                    </Link>
                    <p className="mt-1 type-small text-muted-foreground">{row.description}</p>
                    {builds ? <BuildStatus slug={row.slug} className="mt-2 lg:hidden" /> : null}
                  </TableCell>
                  <TableCell className={cn(CELL_BASE, "text-right tabular-nums")}>
                    {row.pages?.toLocaleString("en-US") ?? "—"}
                  </TableCell>
                  <TableCell className={cn(CELL_BASE, "hidden lg:table-cell")}>
                    {row.pages ? (
                      <div className="flex flex-col items-start gap-1.5">
                        <StatusBadge converted />
                        {builds ? <BuildStatus slug={row.slug} /> : null}
                      </div>
                    ) : (
                      <div className="flex flex-col items-start gap-1.5">
                        <StatusBadge converted={false} />
                        {builds ? <BuildStatus slug={row.slug} /> : <BuildCommand slug={row.slug} className="text-foreground" />}
                      </div>
                    )}
                  </TableCell>
                  <TableCell className={cn(CELL_BASE, "whitespace-normal")}>
                    {row.pages ? (
                      <IssueCounts errors={row.errors} warnings={row.warnings} href={`/docs/${row.slug}#issues`} />
                    ) : (
                      <span className="text-muted-foreground">—</span>
                    )}
                  </TableCell>
                  <TableCell className={cn(CELL_BASE, "whitespace-normal text-right")}>
                    <div className="flex flex-wrap justify-end gap-2">
                      <RowActions row={row} />
                    </div>
                  </TableCell>
                </TableRow>
              ))
            )}
          </TableBody>
        </Table>
      </div>
    </div>
  );
}
