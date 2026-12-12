"use client";

import { useRouter } from "next/navigation";
import { useState } from "react";
import { AlertTriangle, Check, ChevronDown, CircleDashed, Cloud, Columns3, Layers, LoaderCircle, RefreshCw } from "lucide-react";
import { useBuilds } from "@/components/builds/context";
import { Button } from "@/components/ui/button";
import {
  Dialog, DialogClose, DialogContent, DialogDescription, DialogFooter, DialogHeader, DialogTitle,
} from "@/components/ui/dialog";
import {
  DropdownMenu, DropdownMenuContent, DropdownMenuGroup, DropdownMenuItem, DropdownMenuLabel, DropdownMenuRadioGroup, DropdownMenuRadioItem,
  DropdownMenuSeparator, DropdownMenuTrigger,
} from "@/components/ui/dropdown-menu";
import type { Generations } from "@/lib/builds/view";
import { compareColsFrom } from "@/lib/compare";
import { shownState, standingChecks, variantState, type VariantState, type VariantTab, type VariantView, type VariantsAnswer } from "@/lib/variants/view";
import { DEFAULT_PIPELINE, variantOf } from "@/pipelines";
import { compareUrl, inspectUrl, viewerUrl } from "@/lib/urls";

/** The questions an API run may ask at most: the cap of each assist step it turns on. */
const CAP = 25;
/** The most an API run may spend on one build. */
const BUILD_CAP = "$5";

const STATE_TEXT: Record<VariantState, string> = {
  built: "Built", stale: "Stale", queued: "Queued", running: "Building", failed: "Failed", "not built": "Not built",
};

function StateIcon({ state, className }: { state: VariantState; className?: string }) {
  const cls = `size-3.5 shrink-0 ${className ?? ""}`;
  if (state === "built") return <Check aria-hidden="true" className={`${cls} text-success`} />;
  if (state === "stale") return <RefreshCw aria-hidden="true" className={`${cls} text-amber-600 dark:text-amber-400`} />;
  if (state === "queued" || state === "running") return <LoaderCircle aria-hidden="true" className={`${cls} motion-safe:animate-spin`} />;
  if (state === "failed") return <AlertTriangle aria-hidden="true" className={`${cls} text-destructive`} />;
  return <CircleDashed aria-hidden="true" className={`${cls} text-muted-foreground`} />;
}

/** The href of `key` in the same view, on the same page. */
const hrefOf = (key: string, view: "view" | "inspect", page: number | null): string =>
  (view === "view" ? viewerUrl : inspectUrl)({ slug: key, page });

/**
 * The variants of a document, as one compact menu in the workspace header: its button names the
 * variant shown. It lists the built variants (and one being built: its page shows the build's
 * progress and refreshes when it is published), opens the compare screen, and, on a server that
 * builds, every pipeline with its state: picking one that is not built queues it first (an API
 * run after a confirmation). It shows only when there is a choice to make: more than one variant,
 * or a server that builds.
 */
export function VariantMenu({ slug, active, built, view, page }: {
  slug: string;
  /** The key of the variant shown. */
  active: string;
  built: VariantTab[];
  view: "view" | "inspect";
  page: number | null;
}) {
  const router = useRouter();
  const builds = useBuilds();
  const [menu, setMenu] = useState<VariantsAnswer | null>(null);
  // What each variant had published when `menu` was asked for (see standingChecks): null while
  // the builds poll had not answered yet.
  const [checkedAt, setCheckedAt] = useState<Generations | null>(null);
  const [loading, setLoading] = useState(false);
  const [confirm, setConfirm] = useState<VariantView | null>(null);

  // The variants: the built ones, then those being built (from the builds poll), then the one shown.
  const tabs = new Map(built.map((t) => [t.key, t]));
  const jobs = builds?.data ? [...builds.data.active] : [];
  for (const job of jobs) {
    const v = variantOf(job.slug);
    if (v && v.doc.slug === slug && !tabs.has(job.slug)) tabs.set(job.slug, { name: v.pipeline.name, label: v.pipeline.label, key: job.slug });
  }
  // A variant published since this page rendered (a sibling's build finished while another tab
  // was open): the poll's publications have it before the page's built list does.
  const polled = builds?.data?.published ?? null;
  // A check asked for before the first poll was made against what that poll reports.
  if (menu && checkedAt === null && polled) setCheckedAt(polled);
  const published = polled ?? {};
  for (const key of Object.keys(published)) {
    const v = published[key] ? variantOf(key) : null;
    if (v && v.doc.slug === slug && !tabs.has(key)) tabs.set(key, { name: v.pipeline.name, label: v.pipeline.label, key });
  }
  const shown = variantOf(active);
  if (shown && !tabs.has(active)) tabs.set(active, { name: shown.pipeline.name, label: shown.pipeline.label, key: active });
  // One variant, on a server that cannot build: nothing to choose.
  if (!builds && tabs.size <= 1) return null;
  const checked = standingChecks(menu?.variants ?? [], checkedAt, published);
  const stateOf = (key: string): VariantState | null =>
    shownState(variantState(jobs.find((j) => j.slug === key), built.some((t) => t.key === key) || Boolean(published[key])), checked.get(key));

  const builtNames = built.map((t) => t.name);
  const activeName = variantOf(active)?.pipeline.name ?? DEFAULT_PIPELINE;
  const activeLabel = tabs.get(active)?.label ?? activeName;
  const activeState = stateOf(active);
  const compareHref = compareUrl(slug, compareColsFrom(activeName, builtNames), page);
  // The pipelines not among the variants above: what a build would add.
  const offered = menu?.variants.filter((v) => !tabs.has(v.key)) ?? [];

  async function load() {
    setLoading(true);
    // Read before the request: a build that publishes while it is out makes the check lapse.
    const at = polled;
    try {
      const r = await fetch(`/api/variants/${slug}?fresh=1`, { cache: "no-store" });
      if (r.ok) {
        setMenu((await r.json()) as VariantsAnswer);
        setCheckedAt(at);
      }
    } finally {
      setLoading(false);
    }
  }

  async function start(v: VariantView) {
    setConfirm(null);
    if (v.state === "not built" || v.state === "failed") await builds?.rebuild(v.key);
    router.push(hrefOf(v.key, view, page));
  }

  function pick(v: VariantView) {
    const building = v.state === "not built" || v.state === "failed";
    if (building && v.where === "api") setConfirm(v);
    else void start(v);
  }

  return (
    <>
      <DropdownMenu onOpenChange={(open) => { if (open && builds) void load(); }}>
        <DropdownMenuTrigger render={<Button variant="ghost" aria-label={`Variant: ${activeLabel}`} data-variant-menu />}>
          {activeState ? <StateIcon state={activeState} /> : <Layers aria-hidden="true" />}
          <span className="max-w-[9rem] truncate max-sm:hidden">{activeLabel}</span>
          <ChevronDown aria-hidden="true" />
        </DropdownMenuTrigger>
        <DropdownMenuContent align="end" className="w-80">
          <DropdownMenuGroup>
            <DropdownMenuLabel>Variants</DropdownMenuLabel>
            <DropdownMenuRadioGroup value={active} onValueChange={(key) => { if (key !== active) router.push(hrefOf(String(key), view, page)); }}>
              {[...tabs.values()].map((t) => {
                const state = stateOf(t.key);
                return (
                  <DropdownMenuRadioItem closeOnClick key={t.key} value={t.key} data-variant-tab={t.name}>
                    <span className="flex-1 truncate">{t.label}</span>
                    {state ? <span className="flex items-center gap-1 type-caption text-muted-foreground"><StateIcon state={state} />{STATE_TEXT[state]}</span> : null}
                  </DropdownMenuRadioItem>
                );
              })}
            </DropdownMenuRadioGroup>
          </DropdownMenuGroup>
          {builtNames.length > 1 ? (
            <DropdownMenuItem onClick={() => router.push(compareHref)} data-compare-link>
              <Columns3 aria-hidden="true" />
              Compare variants
            </DropdownMenuItem>
          ) : null}
          {builds ? (
            <>
              <DropdownMenuSeparator />
              <DropdownMenuGroup>
                <DropdownMenuLabel>Build a variant</DropdownMenuLabel>
                {loading && !menu ? <DropdownMenuItem disabled>Checking what is built…</DropdownMenuItem> : null}
                {menu?.builds === false ? <DropdownMenuItem disabled>Building is available on a local server only.</DropdownMenuItem> : null}
                {menu && menu.builds && offered.length === 0 ? <DropdownMenuItem disabled>Every pipeline is built.</DropdownMenuItem> : null}
                {offered.map((v) => (
                  <DropdownMenuItem key={v.key} onClick={() => pick(v)} data-pipeline={v.name} className="items-start">
                    <StateIcon state={v.state} className="mt-0.5" />
                    <span className="flex min-w-0 flex-1 flex-col">
                      <span className="flex items-center gap-1.5">
                        <span className="font-medium">{v.label}</span>
                        {v.where === "api" ? <Cloud aria-label="Anthropic API" className="size-3.5 text-muted-foreground" /> : null}
                        <span className="ml-auto type-caption text-muted-foreground">{STATE_TEXT[v.state]}</span>
                      </span>
                      <span className="type-caption text-muted-foreground">{v.steps.join(" · ")}</span>
                      {v.state === "failed" && v.job?.error ? <span className="type-caption text-destructive line-clamp-2">{v.job.error}</span> : null}
                    </span>
                  </DropdownMenuItem>
                ))}
              </DropdownMenuGroup>
            </>
          ) : null}
        </DropdownMenuContent>
      </DropdownMenu>
      <Dialog open={confirm !== null} onOpenChange={(open) => { if (!open) setConfirm(null); }}>
        <DialogContent>
          <DialogHeader>
            <DialogTitle>Build with {confirm?.label} through the Anthropic API?</DialogTitle>
            <DialogDescription>This run sends parts of the document to Anthropic, billed to the ANTHROPIC_API_KEY in the server&apos;s .env.</DialogDescription>
          </DialogHeader>
          {confirm?.sends === "pages" ? (
            <div className="space-y-2 type-small">
              <p className="font-medium">What leaves this machine</p>
              <ul className="list-disc space-y-1 pl-5">
                <li>A picture of every page, and the text the PDF holds for it, for the model to transcribe.</li>
              </ul>
              <p>
                <span className="font-medium">Cost:</span> one request per page, capped at {BUILD_CAP} for the build. Pages from an earlier
                build with the same model are reused at no cost.
              </p>
            </div>
          ) : confirm?.sends === "pages-and-transcript" ? (
            <div className="space-y-2 type-small">
              <p className="font-medium">What leaves this machine</p>
              <ul className="list-disc space-y-1 pl-5">
                <li>A picture of every page, and reflow&apos;s transcript of it, for the model to propose structural edits.</li>
              </ul>
              <p>
                <span className="font-medium">Cost:</span> one request per page, capped at {BUILD_CAP} for the build. Pages from an earlier
                build with the same model and transcript are reused at no cost.
              </p>
            </div>
          ) : (
          <div className="space-y-2 type-small">
            <p className="font-medium">What leaves this machine</p>
            <ul className="list-disc space-y-1 pl-5">
              <li>Crops of the page images around each form field, heading or scanned field that the rules are unsure of, with the text near them.</li>
              <li>Each figure that has no alt text, to describe it.</li>
            </ul>
            <p>
              <span className="font-medium">Questions:</span> up to {confirm?.asks ? 3 * CAP : 0} ({CAP} per step for field labels,
              headings and scanned-form fields), plus one per figure. Answers from an earlier build of this variant are reused.
            </p>
          </div>
          )}
          <DialogFooter>
            <DialogClose render={<Button variant="outline" />}>Cancel</DialogClose>
            <Button onClick={() => confirm && void start(confirm)} data-confirm-build>Build</Button>
          </DialogFooter>
        </DialogContent>
      </Dialog>
    </>
  );
}
