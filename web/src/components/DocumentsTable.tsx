"use client";

import { useId, useMemo, useState } from "react";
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
import { Badge } from "@/components/ui/badge";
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
        {/* A plain anchor on purpose: ReflowLinks intercepts clicks on PDF links. */}
        <a
          href={row.original.pdfHref}
          className="font-medium underline-offset-4 hover:underline focus-visible:rounded-sm focus-visible:outline-none focus-visible:ring-3 focus-visible:ring-ring/50"
        >
          {row.original.title}
        </a>
        <p className="mt-1 text-sm text-muted-foreground">{row.original.description}</p>
      </>
    ),
  }),
  helper.accessor((row) => row.pages ?? undefined, {
    id: "pages",
    header: "Pages",
    sortUndefined: "last",
    cell: ({ row }) => row.original.pages ?? "—",
  }),
  helper.display({
    id: "status",
    header: "Status",
    enableSorting: false,
    cell: ({ row }) =>
      row.original.pages ? (
        <Badge variant="secondary">Converted</Badge>
      ) : (
        <div className="flex flex-wrap items-center gap-2">
          <Badge variant="outline">Not converted</Badge>
          <code className="rounded bg-muted px-1.5 py-0.5 font-mono text-xs text-foreground">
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
      const { slug, errors, warnings } = row.original;
      if (errors === 0 && warnings === 0) {
        return <span className="text-muted-foreground">None</span>;
      }
      return (
        <Link
          href={`/#${slug}`}
          className="inline-flex flex-wrap gap-1.5 rounded-sm focus-visible:outline-none focus-visible:ring-3 focus-visible:ring-ring/50"
        >
          {errors > 0 && (
            <Badge variant="destructive">{errors === 1 ? "1 error" : `${errors} errors`}</Badge>
          )}
          {warnings > 0 && (
            <Badge variant="outline">
              {warnings === 1 ? "1 warning" : `${warnings} warnings`}
            </Badge>
          )}
        </Link>
      );
    },
  }),
  helper.display({
    id: "actions",
    header: "Actions",
    enableSorting: false,
    cell: ({ row }) => {
      const { slug, title, pages } = row.original;
      if (!pages) return null;
      return (
        <div className="flex flex-wrap gap-2">
          <Link href={`/view/${slug}`} className={buttonVariants({ variant: "outline", size: "sm" })}>
            Viewer<span className="sr-only">, {title}</span>
          </Link>
          <Link href={`/inspect/${slug}`} className={buttonVariants({ variant: "outline", size: "sm" })}>
            Inspect<span className="sr-only">, {title}</span>
          </Link>
        </div>
      );
    },
  }),
]);

// Column-specific cell and header classes, keyed by column id.
const CELL_CLASS: Record<string, string> = {
  document: "min-w-64 whitespace-normal",
  pages: "text-right tabular-nums",
  status: "hidden sm:table-cell",
};
const HEAD_CLASS: Record<string, string> = {
  pages: "text-right",
  status: "hidden sm:table-cell",
};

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

  return (
    <div className="grid min-w-0 grid-cols-[minmax(0,1fr)] gap-4">
      <div className="flex flex-col gap-2 sm:flex-row sm:items-center sm:justify-between">
        <Label htmlFor={filterId} className="sr-only">
          Filter documents by title or description
        </Label>
        <Input
          id={filterId}
          type="search"
          value={query}
          onChange={(event) => setQuery(event.target.value)}
          placeholder="Filter by title or description"
          autoComplete="off"
          className="sm:max-w-xs"
        />
        <p aria-live="polite" className="text-sm text-muted-foreground">
          {filtered.length === rows.length
            ? `${rows.length} documents`
            : `${filtered.length} of ${rows.length} documents`}
        </p>
      </div>

      <div className="rounded-xl ring-1 ring-foreground/10">
        <Table>
          <TableCaption className="sr-only">
            Public documents, with page counts, review issues and links to the viewer and inspector
          </TableCaption>
          <TableHeader>
            {table.getHeaderGroups().map((group) => (
              <TableRow key={group.id}>
                {group.headers.map((header) => {
                  const sortable = header.column.getCanSort();
                  return (
                    <TableHead
                      key={header.id}
                      className={cn(HEAD_CLASS[header.column.id])}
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
            {bodyRows.length === 0 ? (
              <TableRow>
                <TableCell colSpan={columns.length} className="h-24 text-center text-muted-foreground">
                  No documents match &ldquo;{query.trim()}&rdquo;.
                </TableCell>
              </TableRow>
            ) : (
              bodyRows.map((row) => (
                <TableRow key={row.id}>
                  {row.getAllCells().map((cell) => (
                    <TableCell key={cell.id} className={cn(CELL_CLASS[cell.column.id])}>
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
