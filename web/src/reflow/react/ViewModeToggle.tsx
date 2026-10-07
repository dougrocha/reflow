"use client";

import type { ReactNode } from "react";
import { ToggleGroup, ToggleGroupItem } from "@/components/ui/toggle-group";

export type ViewModeOption<T extends string> = {
  value: T;
  label: string;
  /** Shorter text for narrow screens. The accessible name is always `label`. */
  shortLabel?: string;
  icon?: ReactNode;
};

/**
 * Picks one view of a document. Used by the viewer (transcript or original) and the
 * inspector (original, transcript or side by side). The group is single-select, so
 * pressing the selected item again reports an empty list, which is ignored.
 */
export function ViewModeToggle<T extends string>({
  value,
  onChange,
  options,
  label = "View",
}: {
  value: T;
  onChange: (next: T) => void;
  options: ViewModeOption<T>[];
  label?: string;
}) {
  return (
    <ToggleGroup
      aria-label={label}
      variant="outline"
      size="default"
      spacing={0}
      value={[value]}
      onValueChange={(next) => {
        const picked = next[0] as T | undefined;
        if (picked) onChange(picked);
      }}
    >
      {options.map((o) => (
        <ToggleGroupItem key={o.value} value={o.value} aria-label={o.label}>
          {o.icon}
          {o.shortLabel ? (
            <>
              <span aria-hidden="true" className="sm:hidden">{o.shortLabel}</span>
              <span aria-hidden="true" className="hidden sm:inline">{o.label}</span>
            </>
          ) : o.label}
        </ToggleGroupItem>
      ))}
    </ToggleGroup>
  );
}
