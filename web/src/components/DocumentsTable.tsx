"use client";

import { useId, useMemo, useRef, useState } from "react";
import Link from "next/link";
import {
  createColumnHelper,
  createSortedRowModel,
  rowSortingFeature,
  tableFeatures,
  useTable,
  type Column,
  type SortingState,
} from "@tanstack/react-table";
import { ArrowDown, ArrowUp, ArrowUpDown } from "lucide-react";
import { DocumentCard } from "@/components/app/document-card";
import { IssueCounts } from "@/components/app/issue-counts";
import { StatusBadge } from "@/components/app/status-badge";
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

export type DocumentRow = {
  slug: string;
  title: string;
  description: string;
  pdfHref: string;
  /** Page count of the converted document, null when it has not been converted. */
  pages: number | null;
  errors: number;
  warnings: number;
  /** Inspector link: the first issue, or page 1. */
  inspectHref: string;
};

const features = tableFeatures({
  rowSortingFeature,
  sortedRowModel: createSortedRowModel(),
});
const helper = createColumnHelper<typeof features, DocumentRow>();

// Columns are module-level so the table's models are not rebuilt on every render.
// Sorting is enabled on Pages and Issues only.
const columns = helper.columns([
  helper.accessor("title", {
    id: "document",
    header: "Document",
    enableSorting: false,
    cell: ({ row }) => (
      <>
        {/* A plain anchor on purpose: ReflowLinks intercepts clicks on PDF links. Never next/link. */}
        <a
          href={row.original.pdfHref}
          className="type-body font-medium text-link underline decoration-link/40 underline-offset-4 hover:decoration-link"
        >
          {row.original.title}
        </a>
        <p className="mt-1 type-small text-muted-foreground">{row.original.description}</p>
      </>
    ),
  }),
  helper.accessor((row) => row.pages ?? undefined, {
    id: "pages",
    header: "Pages",
    sortUndefined: "last",
    cell: ({ row }) => row.original.pages?.toLocaleString("en-US") ?? "—",
  }),
  helper.display({
    id: "status",
    header: "Status",
    enableSorting: false,
    cell: ({ row }) =>
      row.original.pages ? (
        <StatusBadge converted />
      ) : (
        <div className="flex flex-col items-start gap-1.5">
          <StatusBadge converted={false} />
          <code className="rounded-md bg-muted px-1.5 py-0.5 type-mono text-foreground">
            bun run docs:build {row.original.slug}
          </code>
        </div>
      ),
  }),
  helper.accessor("errors", {
    id: "issues",
    header: "Issues",
    // Errors first, then warnings. The table reverses the comparison for descending.
    sortFn: (a, b) =>
      a.original.errors - b.original.errors || a.original.warnings - b.original.warnings,
    cell: ({ row }) => {
      const { slug, errors, warnings, pages } = row.original;
      if (!pages) return <span className="text-muted-foreground">—</span>;
      return <IssueCounts errors={errors} warnings={warnings} href={`/docs/${slug}#issues`} />;
    },
  }),
  helper.display({
    id: "actions",
    header: () => <span className="sr-only">Actions</span>,
    enableSorting: false,
    cell: ({ row }) => {
      const { slug, title, pages, inspectHref } = row.original;
      return (
        <div className="flex justify-end gap-2">
          <Link href={`/docs/${slug}`} className={buttonVariants({ variant: "outline" })}>
            Overview<span className="sr-only">, {title}</span>
          </Link>
          {pages ? (
            <Link href={inspectHref} className={buttonVariants({ variant: "outline" })}>
              Inspect<span className="sr-only">, {title}</span>
            </Link>
          ) : null}
        </div>
      );
    },
  }),
]);

// Column-specific cell and header classes, keyed by column id.
const HEAD_BASE = "h-11 px-3 first:pl-4 last:pr-4 type-label text-muted-foreground";
const CELL_BASE = "px-3 py-3 align-top first:pl-4 last:pr-4";
const CELL_CLASS: Record<string, string> = {
  document: "min-w-64 whitespace-normal",
  pages: "text-right tabular-nums",
  status: "hidden lg:table-cell",
  issues: "whitespace-normal",
  actions: "text-right",
};
const HEAD_CLASS: Record<string, string> = {
  pages: "text-right",
  status: "hidden lg:table-cell",
  actions: "text-right",
};

// The phone sort select and the table header buttons share one `sorting` state.
type SortValue = "default" | "pages-desc" | "pages-asc" | "issues-desc";
const SORT_SELECTION: Record<SortValue, SortingState> = {
  default: [],
  "pages-desc": [{ id: "pages", desc: true }],
  "pages-asc": [{ id: "pages", desc: false }],
  "issues-desc": [{ id: "issues", desc: true }],
};

// Any sorting that is not one of the select's options shows as the default order.
function sortValueOf(sorting: SortingState): SortValue {
  const match = (Object.keys(SORT_SELECTION) as SortValue[]).find((key) => {
    const wanted = SORT_SELECTION[key];
    return (
      wanted.length === sorting.length &&
      wanted.every((w, i) => sorting[i].id === w.id && sorting[i].desc === w.desc)
    );
  });
  return match ?? "default";
}

function ariaSort(column: Column<typeof features, DocumentRow, unknown>) {
  const sorted = column.getIsSorted();
  if (sorted === "asc") return "ascending";
  if (sorted === "desc") return "descending";
  return "none";
}

function SortIcon({ column }: { column: Column<typeof features, DocumentRow, unknown> }) {
  const sorted = column.getIsSorted();
  const Icon = sorted === "asc" ? ArrowUp : sorted === "desc" ? ArrowDown : ArrowUpDown;
  return <Icon aria-hidden="true" className="size-3.5 text-muted-foreground" />;
}

export function DocumentsTable({ rows }: { rows: DocumentRow[] }) {
  const filterId = useId();
  const sortId = useId();
  const inputRef = useRef<HTMLInputElement>(null);
  const [query, setQuery] = useState("");
  const [sorting, setSorting] = useState<SortingState>([]);

  const filtered = useMemo(() => {
    const q = query.trim().toLowerCase();
    if (!q) return rows;
    return rows.filter((row) => `${row.title} ${row.description}`.toLowerCase().includes(q));
  }, [rows, query]);

  const table = useTable({
    features,
    columns,
    data: filtered,
    getRowId: (row) => row.slug,
    state: { sorting },
    onSortingChange: setSorting,
  });

  const bodyRows = table.getRowModel().rows;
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
              value={sortValueOf(sorting)}
              onChange={(event) => setSorting([...SORT_SELECTION[event.target.value as SortValue]])}
              className="h-9 flex-1 rounded-lg border border-input bg-transparent px-2 text-sm dark:bg-input/30"
            >
              <option value="default">Default order</option>
              <option value="pages-desc">Pages, most first</option>
              <option value="pages-asc">Pages, fewest first</option>
              <option value="issues-desc">Issues, most first</option>
            </select>
          </div>
        </div>
        <p aria-live="polite" className="type-small text-muted-foreground">
          {filtered.length === rows.length
            ? `${rows.length} documents`
            : `${filtered.length} of ${rows.length} documents`}
        </p>
      </div>

      {/* Phones: cards. The same rows, filter and sort as the table. */}
      {empty ? (
        <div className="md:hidden">{emptyFilter}</div>
      ) : (
        <ul role="list" className="grid gap-3 md:hidden">
          {bodyRows.map((row) => (
            <li key={row.id}>
              <DocumentCard
                doc={row.original}
                titleHref={row.original.pdfHref}
                plainTitleAnchor
                headingLevel={2}
                footer={
                  row.original.pages ? undefined : (
                    <code className="self-start rounded-md bg-muted px-1.5 py-0.5 type-mono">
                      bun run docs:build {row.original.slug}
                    </code>
                  )
                }
                actions={
                  <>
                    <Link
                      href={`/docs/${row.original.slug}`}
                      className={buttonVariants({ variant: "outline", size: "lg" })}
                    >
                      Overview<span className="sr-only">, {row.original.title}</span>
                    </Link>
                    {row.original.pages ? (
                      <Link
                        href={row.original.inspectHref}
                        className={buttonVariants({ variant: "outline", size: "lg" })}
                      >
                        Inspect<span className="sr-only">, {row.original.title}</span>
                      </Link>
                    ) : null}
                  </>
                }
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
            {table.getHeaderGroups().map((group) => (
              <TableRow key={group.id}>
                {group.headers.map((header) => {
                  const sortable = header.column.getCanSort();
                  return (
                    <TableHead
                      key={header.id}
                      className={cn(HEAD_BASE, HEAD_CLASS[header.column.id])}
                      aria-sort={sortable ? ariaSort(header.column) : undefined}
                    >
                      {header.isPlaceholder ? null : sortable ? (
                        <Button
                          variant="ghost"
                          size="sm"
                          className={cn(
                            "-mx-2.5 font-medium",
                            header.column.id === "pages" && "ml-auto",
                          )}
                          onClick={() => header.column.toggleSorting()}
                        >
                          <table.FlexRender header={header} />
                          <SortIcon column={header.column} />
                        </Button>
                      ) : (
                        <table.FlexRender header={header} />
                      )}
                    </TableHead>
                  );
                })}
              </TableRow>
            ))}
          </TableHeader>
          <TableBody>
            {empty ? (
              <TableRow>
                <TableCell colSpan={columns.length} className="whitespace-normal p-4">
                  {emptyFilter}
                </TableCell>
              </TableRow>
            ) : (
              bodyRows.map((row) => (
                <TableRow key={row.id}>
                  {row.getAllCells().map((cell) => (
                    <TableCell key={cell.id} className={cn(CELL_BASE, CELL_CLASS[cell.column.id])}>
                      <table.FlexRender cell={cell} />
                    </TableCell>
                  ))}
                </TableRow>
              ))
            )}
          </TableBody>
        </Table>
      </div>
    </div>
  );
}
