"use client";

import type { ReactNode } from "react";
import { Ellipsis } from "lucide-react";
import { Button } from "@/components/ui/button";
import { DropdownMenu, DropdownMenuContent, DropdownMenuTrigger } from "@/components/ui/dropdown-menu";
import { cn } from "@/lib/utils";

/**
 * The one overflow menu of a row or a page header: everything that is not the screen's primary
 * action. Its name is "More actions", with what it acts on for a screen reader ("More actions,
 * Form W-9"), so it makes sense in a list of links. Items are DropdownMenuLinkItem and
 * DropdownMenuItem.
 */
export function MoreActions({ about, children, size = "icon", variant = "ghost", className }: {
  /** What the actions are about, read after "More actions" by a screen reader; null when the page says it already. */
  about: string | null;
  children: ReactNode;
  size?: "icon" | "icon-lg";
  variant?: "ghost" | "outline";
  className?: string;
}) {
  return (
    <DropdownMenu>
      <DropdownMenuTrigger
        render={<Button variant={variant} size={size} className={cn("text-muted-foreground hover:text-foreground aria-expanded:text-foreground", className)} />}
      >
        <Ellipsis aria-hidden="true" />
        <span className="sr-only">More actions{about ? `, ${about}` : ""}</span>
      </DropdownMenuTrigger>
      <DropdownMenuContent align="end" className="w-auto min-w-48">
        {children}
      </DropdownMenuContent>
    </DropdownMenu>
  );
}
