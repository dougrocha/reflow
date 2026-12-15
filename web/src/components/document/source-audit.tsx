import { ChevronRight, CircleAlert, CircleCheck, CircleMinus, TriangleAlert } from "lucide-react";
import { Section } from "@/components/app/section";
import type { AuditReport } from "@/lib/docs-data-core";
import { cn } from "@/lib/utils";

type Finding = AuditReport["findings"][number];

const STATUS: Record<Finding["status"], { word: string; icon: typeof CircleCheck; className: string }> = {
  fail: { word: "Failed", icon: CircleAlert, className: "text-severity-error" },
  warn: { word: "Warning", icon: TriangleAlert, className: "text-severity-warning" },
  pass: { word: "Passed", icon: CircleCheck, className: "text-success" },
  skip: { word: "Not checked", icon: CircleMinus, className: "text-muted-foreground" },
};

function FindingRow({ f }: { f: Finding }) {
  const s = STATUS[f.status] ?? STATUS.skip;
  const Icon = s.icon;
  return (
    <li className="flex gap-3 py-2.5">
      <Icon aria-hidden="true" className={cn("mt-0.5 size-4 shrink-0", s.className)} />
      <div className="flex min-w-0 flex-col gap-0.5">
        <p className="type-small font-medium">
          {f.title}
          <span className="sr-only">: {s.word}</span>
        </p>
        {f.status === "fail" || f.status === "warn" ? <p className="type-caption text-muted-foreground">{f.detail}</p> : null}
      </div>
    </li>
  );
}

/**
 * The checks of the original PDF for the structure a screen reader needs. The ones that failed or
 * warn show; the rest are folded behind a disclosure, and all of them are when the PDF passed.
 */
export function SourceAudit({ audit }: { audit: AuditReport }) {
  const open = audit.findings.filter((f) => f.status === "fail" || f.status === "warn");
  const rest = audit.findings.filter((f) => f.status !== "fail" && f.status !== "warn");
  const failed = audit.findings.filter((f) => f.status === "fail").length;
  return (
    <Section
      id="audit"
      title="Source PDF audit"
      description={
        audit.passed
          ? "The original PDF passed the checks for the structure a screen reader needs."
          : `The original PDF failed ${failed === 1 ? "1 check" : `${failed} checks`} for the structure a screen reader needs.`
      }
    >
      {open.length ? (
        <ul role="list" className="divide-y border-y">
          {open.map((f) => <FindingRow key={f.id} f={f} />)}
        </ul>
      ) : null}
      {rest.length ? (
        <details className="group">
          <summary className="inline-flex cursor-pointer list-none items-center gap-1 rounded-md type-small text-muted-foreground hover:text-foreground [&::-webkit-details-marker]:hidden">
            <ChevronRight aria-hidden="true" className="size-4 transition-transform group-open:rotate-90" />
            {open.length ? `The other ${rest.length} checks` : `All ${rest.length} checks`}
          </summary>
          <ul role="list" className="mt-2 divide-y border-y">
            {rest.map((f) => <FindingRow key={f.id} f={f} />)}
          </ul>
        </details>
      ) : null}
    </Section>
  );
}
