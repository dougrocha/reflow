"use client";

import Link from "next/link";
import { ArrowLeft, BookOpenText, ScanSearch } from "lucide-react";
import { buttonVariants } from "@/components/ui/button-variants";

export type WorkspaceView = "view" | "inspect";

// The workspace header's links: back to the document's overview, and to the other screen (the
// reader or the inspector). Classes are joined by hand: the viewer's first load carries no class
// merger.

/** The one way back: to the document's overview. */
export function BackLink({ href, title }: { href: string; title: string }) {
  return (
    <Link prefetch={false} href={href} aria-label={`Back to ${title} overview`}
          className={buttonVariants({ variant: "ghost", size: "icon" })}>
      <ArrowLeft aria-hidden="true" />
    </Link>
  );
}

/**
 * The other screen of the workspace: from the reader, the inspector; from the inspector, the
 * transcript. One link that names where it goes, at the end of the header, so it does not read as
 * a second "Transcript | Original pages" switch: that one chooses what the reader sees, this one
 * the screen. Its text folds away on phones (the name stays).
 */
export function ScreenLink({ current, viewHref, inspectHref }: { current: WorkspaceView; viewHref: string; inspectHref: string }) {
  const to = current === "view"
    ? { href: inspectHref, text: "Inspector", name: "Open inspector", Icon: ScanSearch }
    : { href: viewHref, text: "Read transcript", name: "Read transcript", Icon: BookOpenText };
  return (
    <Link prefetch={false} href={to.href} aria-label={to.name} data-screen-link={current === "view" ? "inspect" : "view"}
          className={`${buttonVariants({ variant: "outline" })} max-md:w-8 max-md:px-0`}>
      <to.Icon aria-hidden="true" />
      <span className="max-md:hidden">{to.text}</span>
    </Link>
  );
}
