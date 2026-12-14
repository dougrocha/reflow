"use client";

import { memo, useDeferredValue, useId, useMemo, useRef, useState } from "react";
import Link from "next/link";
import { ArrowDown, ArrowUp, ArrowUpDown, Search } from "lucide-react";
import { DocumentMenu } from "@/components/app/document-menu";
import { IssueSummary } from "@/components/app/issue-summary";
import { LinkPending } from "@/components/app/link-pending";
import { StatusNote } from "@/components/app/status-note";
import { BuildNote } from "@/components/builds/controls";
import { Button } from "@/components/ui/button";
import { Input } from "@/components/ui/input";
import { Label } from "@/components/ui/label";
import { Table, TableBody, TableCaption, TableCell, TableHead, TableHeader, TableRow } from "@/components/ui/table";
import { cn } from "@/lib/utils";
import { sortDocuments, type DocumentRow, type DocumentSort, type SortColumn } from "./documents-sort";

/** A collection (docs.ts) the list can be narrowed to. */
export type CollectionOption = { id: string; name: string };

const ALL = "all";

const HEAD = "h-10 px-3 first:pl-0 last:pr-0 type-label text-muted-foreground";
const CELL = "px-3 py-1.5 first:pl-0 last:pr-0";
const TITLE_LINK =
  "relative type-body font-medium leading-6 text-link underline decoration-link/40 underline-offset-4 hover:decoration-link";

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
      className={cn(HEAD, className)}
      aria-sort={direction === "asc" ? "ascending" : direction === "desc" ? "descending" : "none"}
    >
      <Button variant="ghost" size="sm" className="-mx-2.5 font-medium text-muted-foreground" onClick={() => onSort(toggled(sort, column))}>
        {label}
        <Icon aria-hidden="true" className={cn("size-3.5", direction ? "text-foreground" : "text-muted-foreground")} />
      </Button>
    </TableHead>
  );
}

/** What a row says in place of its issues: nothing, or its state when that is not the normal one. */
function RowState({ row }: { row: DocumentRow }) {
  return row.pages !== null ? <IssueSummary errors={row.errors} warnings={row.warnings} /> : <StatusNote stale={row.stale} />;
}

function RowMenu({ row }: { row: DocumentRow }) {
  return (
    <DocumentMenu slug={row.slug} title={row.title} converted={row.pages !== null} inspectHref={row.inspectHref} pdfHref={row.pdfHref} />
  );
}

// Rows are memoised on the row object, which the server made once: typing in the filter or changing
// the order re-renders the list, not every row in it.
const DesktopRow = memo(function DesktopRow({ row }: { row: DocumentRow }) {
  return (
    <TableRow className="hover:bg-transparent">
      <TableCell className={cn(CELL, "whitespace-normal")}>
        <Link href={row.href} dir="auto" className={TITLE_LINK}>
          {row.title}
          <LinkPending />
        </Link>
        <div className="flex min-w-0 items-center gap-3">
          <p className="min-w-0 truncate type-caption text-muted-foreground">{row.description}</p>
          <BuildNote slug={row.slug} title={row.title} className="shrink-0" />
        </div>
      </TableCell>
      <TableCell className={cn(CELL, "text-right tabular-nums type-small")}>
        {row.pages?.toLocaleString("en-US") ?? <span className="text-muted-foreground">—</span>}
      </TableCell>
      <TableCell className={CELL}>
        <RowState row={row} />
      </TableCell>
      <TableCell className={cn(CELL, "w-10 text-right")}>
        <RowMenu row={row} />
      </TableCell>
    </TableRow>
  );
});

const PhoneRow = memo(function PhoneRow({ row }: { row: DocumentRow }) {
  return (
    <li className="flex items-start gap-2 py-3">
      <div className="flex min-w-0 flex-1 flex-col gap-0.5">
        <Link href={row.href} dir="auto" className={cn(TITLE_LINK, "self-start")}>
          {row.title}
          <LinkPending />
        </Link>
        <p className="type-caption text-muted-foreground">{row.description}</p>
        <div className="mt-1 flex flex-wrap items-center gap-x-3 gap-y-1">
          {row.pages !== null ? <span className="type-small tabular-nums">{row.pages.toLocaleString("en-US")} {row.pages === 1 ? "page" : "pages"}</span> : null}
          <RowState row={row} />
          <BuildNote slug={row.slug} title={row.title} />
        </div>
      </div>
      <RowMenu row={row} />
    </li>
  );
});

/** The documents list: a collection switch, a filter and a sort, all local; rows arrive in the
 *  server's order (the sample list's). */
export function DocumentsTable({ rows, collections }: { rows: DocumentRow[]; collections: CollectionOption[] }) {
  const filterId = useId();
  const sortId = useId();
  const collectionName = useId();
  const inputRef = useRef<HTMLInputElement>(null);
  const [query, setQuery] = useState("");
  const [collection, setCollection] = useState<string>(ALL);
  const [sort, setSort] = useState<DocumentSort>(null);
  // The input shows each key at once; the list follows at the next idle moment.
  const deferredQuery = useDeferredValue(query);

  const haystack = useMemo(() => new Map(rows.map((row) => [row, `${row.title} ${row.description}`.toLowerCase()])), [rows]);
  const inCollection = useMemo(() => (collection === ALL ? rows : rows.filter((row) => row.collection === collection)), [rows, collection]);
  // Sorted before it is filtered: typing filters the sorted rows and never sorts again.
  const sorted = useMemo(() => sortDocuments(inCollection, sort), [inCollection, sort]);
  const q = deferredQuery.trim().toLowerCase();
  const shown = useMemo(() => (q ? sorted.filter((row) => haystack.get(row)!.includes(q)) : sorted), [sorted, q, haystack]);
  const filtering = q !== "";
  const noun = (n: number) => (n === 1 ? "document" : "documents");
  const countText = filtering ? `${shown.length} of ${inCollection.length} ${noun(inCollection.length)}` : `${inCollection.length} ${noun(inCollection.length)}`;
  const collectionLabel = collection === ALL ? null : collections.find((c) => c.id === collection)?.name;

  return (
    <div className="grid min-w-0 grid-cols-[minmax(0,1fr)] gap-4">
      <div className="flex flex-col gap-3 md:flex-row md:items-center md:justify-between">
        <fieldset className="inline-flex self-start rounded-lg bg-muted p-0.5">
          <legend className="sr-only">Collection</legend>
          {[{ id: ALL, name: "All" }, ...collections].map((c) => (
            <label key={c.id} className="relative">
              <input
                type="radio"
                name={collectionName}
                value={c.id}
                checked={collection === c.id}
                onChange={() => setCollection(c.id)}
                className="peer sr-only"
              />
              <span className="inline-flex h-8 cursor-pointer items-center rounded-md px-3 text-sm font-medium text-muted-foreground transition-colors select-none peer-checked:bg-background peer-checked:text-foreground peer-checked:shadow-sm peer-focus-visible:outline-3 peer-focus-visible:outline-offset-2 peer-focus-visible:outline-ring hover:text-foreground">
                {c.name}
              </span>
            </label>
          ))}
        </fieldset>
        <div className="flex flex-col gap-3 sm:flex-row sm:items-center">
          <p aria-live="polite" className="order-last type-small text-muted-foreground tabular-nums sm:order-first">
            {countText}
          </p>
          <div className="relative">
            <Label htmlFor={filterId} className="sr-only">
              Filter documents by title or description
            </Label>
            <Search aria-hidden="true" className="pointer-events-none absolute top-1/2 left-2.5 size-4 -translate-y-1/2 text-muted-foreground" />
            <Input
              ref={inputRef}
              id={filterId}
              type="search"
              value={query}
              onChange={(event) => setQuery(event.target.value)}
              placeholder="Filter"
              autoComplete="off"
              className="h-9 pl-8 sm:w-64"
            />
          </div>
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
      </div>

      {shown.length === 0 ? (
        <div className="flex flex-col items-center gap-3 rounded-xl border border-dashed p-8 text-center">
          <p>
            No documents{collectionLabel ? ` in ${collectionLabel}` : ""} match &ldquo;{deferredQuery.trim()}&rdquo;.
          </p>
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
      ) : (
        <>
          {/* Phones: one line of facts under each title. The same rows, filter and sort as the table. */}
          <ul role="list" aria-label="Documents" className="divide-y border-y md:hidden">
            {shown.map((row) => <PhoneRow key={row.slug} row={row} />)}
          </ul>

          {/* md and up: the table. */}
          <div className="hidden md:block">
            <Table className="table-fixed">
              <TableCaption className="sr-only">
                Documents{collectionLabel ? ` in ${collectionLabel}` : ""}, with page counts and issues. Each title opens the transcript; More actions has the overview, the inspector and the PDF.
              </TableCaption>
              <colgroup>
                <col />
                <col className="w-24" />
                <col className="w-60" />
                <col className="w-12" />
              </colgroup>
              <TableHeader>
                <TableRow className="hover:bg-transparent">
                  <TableHead className={HEAD}>Document</TableHead>
                  <SortHeader column="pages" sort={sort} onSort={setSort} label="Pages" className="text-right [&>button]:ml-auto [&>button]:mr-[-0.625rem] [&>button]:flex" />
                  <SortHeader column="issues" sort={sort} onSort={setSort} label="Issues" />
                  <TableHead className={HEAD}>
                    <span className="sr-only">Actions</span>
                  </TableHead>
                </TableRow>
              </TableHeader>
              <TableBody>
                {shown.map((row) => <DesktopRow key={row.slug} row={row} />)}
              </TableBody>
            </Table>
          </div>
        </>
      )}
    </div>
  );
}
