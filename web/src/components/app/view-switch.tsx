"use client";

import Link, { useLinkStatus } from "next/link";
import { useRouter } from "next/navigation";
import type { ReactNode } from "react";
import { ArrowLeft, BookOpenText, LoaderCircle, ScanSearch } from "lucide-react";
import { buttonVariants } from "@/components/ui/button-variants";

export type WorkspaceView = "view" | "inspect";

// The workspace header's links: back to the document's overview, and to the other screen (the
// reader or the inspector). Each shows that it is on its way the moment it is pressed (a spinner in
// place of its icon, while Next fetches the next screen), and starts that fetch on intent: on
// hover, focus or touch, not for every link on the screen. Classes are joined by hand: the viewer's
// first load carries no class merger.

/** The link's icon, or a spinner while its navigation is pending. Inside the Link (useLinkStatus). */
function PendingIcon({ children }: { children: ReactNode }) {
  const { pending } = useLinkStatus();
  return pending ? <LoaderCircle aria-hidden="true" className="motion-safe:animate-spin" /> : children;
}

/** Props that prefetch `href` when the pointer or focus comes to the link. */
function usePrefetchOnIntent(href: string) {
  const router = useRouter();
  const prefetch = () => router.prefetch(href);
  return { onMouseEnter: prefetch, onFocus: prefetch, onTouchStart: prefetch };
}

/** The one way back: to the document's overview. */
export function BackLink({ href, title }: { href: string; title: string }) {
  const intent = usePrefetchOnIntent(href);
  return (
    <Link prefetch={false} href={href} {...intent} aria-label={`Back to ${title} overview`}
          className={buttonVariants({ variant: "ghost", size: "icon" })}>
      <PendingIcon><ArrowLeft aria-hidden="true" /></PendingIcon>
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
  const intent = usePrefetchOnIntent(to.href);
  return (
    <Link prefetch={false} href={to.href} {...intent} aria-label={to.name} data-screen-link={current === "view" ? "inspect" : "view"}
          className={`${buttonVariants({ variant: "outline" })} max-md:w-8 max-md:px-0`}>
      <PendingIcon><to.Icon aria-hidden="true" /></PendingIcon>
      <span className="max-md:hidden">{to.text}</span>
    </Link>
  );
}
