"use client";

import Link from "next/link";
import { usePathname } from "next/navigation";
import { useBuilds } from "@/components/builds/context";
import { LinkPending } from "./link-pending";

// "/" is "Documents" everywhere: here, in the breadcrumbs and in its own title.
const ITEMS = [
  { href: "/", label: "Documents", match: (p: string) => p === "/" || p.startsWith("/docs/") },
  { href: "/review", label: "Review", match: (p: string) => p.startsWith("/review") },
  { href: "/demo", label: "Demo", match: (p: string) => p.startsWith("/demo") },
  { href: "/about", label: "About", match: (p: string) => p.startsWith("/about") },
];

const BUILDS = { href: "/builds", label: "Builds", match: (p: string) => p.startsWith("/builds") };

const ITEM_CLASS =
  "relative inline-flex h-9 items-center gap-1.5 rounded-lg px-2 text-sm font-medium text-muted-foreground no-underline hover:bg-muted hover:text-foreground aria-[current=page]:bg-muted aria-[current=page]:text-foreground sm:px-3";

function NavList({ pathname }: { pathname: string | null }) {
  // Builds is a developer's page: listed only while builds are on (a dev server, or REFLOW_BUILDS=1).
  // It comes last, so the other items do not move when it appears after the page has asked.
  const builds = useBuilds();
  const active = builds?.data?.active.length ?? 0;
  const items = builds ? [...ITEMS, BUILDS] : ITEMS;
  return (
    <nav aria-label="Main">
      <ul role="list" className="flex items-center gap-0.5 sm:gap-1">
        {items.map((item) => (
          <li key={item.href}>
            <Link href={item.href} aria-current={pathname && item.match(pathname) ? "page" : undefined} className={ITEM_CLASS}>
              {item.label}
              <LinkPending variant="bar" className="inset-x-3" />
              {item === BUILDS && active > 0 ? (
                <>
                  <span aria-hidden="true" className="rounded-full bg-foreground px-1.5 text-xs leading-5 text-background tabular-nums">{active}</span>
                  <span className="sr-only">, {active} active</span>
                </>
              ) : null}
            </Link>
          </li>
        ))}
      </ul>
    </nav>
  );
}

function CurrentNav() {
  return <NavList pathname={usePathname()} />;
}

export function MainNav({ static: isStatic = false }: { static?: boolean }) {
  return isStatic ? <NavList pathname={null} /> : <CurrentNav />;
}
