"use client";

import type { ReactNode } from "react";
import { Sheet, SheetContent, SheetHeader, SheetTitle } from "@/components/ui/sheet";

/**
 * The contents panel on narrow screens: a sheet from the left. It is loaded on demand (the
 * viewer imports it with next/dynamic the first time it opens), so Base UI's dialog code is
 * not part of the viewer's first load. The trigger is the viewer's own button, not a
 * SheetTrigger, so it exists before this module does; `finalFocus` says where focus goes on
 * close (Base UI's default, true, is the previously focused element: that button).
 */
export function ContentsSheet({ open, onOpenChange, finalFocus, children }: {
  open: boolean;
  onOpenChange: (open: boolean) => void;
  finalFocus: () => boolean | HTMLElement | null;
  children: ReactNode;
}) {
  return (
    <Sheet open={open} onOpenChange={onOpenChange}>
      <SheetContent side="left" className="!w-[min(22rem,90vw)] gap-0 overflow-y-auto p-5" finalFocus={finalFocus}>
        <SheetHeader className="p-0 pb-3">
          <SheetTitle className="type-h4">Contents</SheetTitle>
        </SheetHeader>
        {children}
      </SheetContent>
    </Sheet>
  );
}
