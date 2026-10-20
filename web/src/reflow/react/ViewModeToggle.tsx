"use client";

import { useRef, useState, type ReactNode } from "react";
import { cn } from "@/lib/utils";
import { toggleVariants } from "@/components/ui/toggle-variants";

export type ViewModeOption<T extends string> = {
  value: T;
  label: string;
  shortLabel?: string;
  icon?: ReactNode;
};

/** A single-select toolbar with roving focus. Arrow keys move focus; Space or Enter picks. */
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
  const [focused, setFocused] = useState(value);
  const buttons = useRef(new Map<T, HTMLButtonElement>());
  return (
    <div role="group" aria-label={label} className="flex w-fit rounded-lg"
         onKeyDown={(event) => {
           const keys = ["ArrowLeft", "ArrowRight", "Home", "End"];
           if (!keys.includes(event.key)) return;
           event.preventDefault();
           const index = options.findIndex((option) => buttons.current.get(option.value) === document.activeElement);
           const rtl = getComputedStyle(event.currentTarget).direction === "rtl";
           const forward = event.key === (rtl ? "ArrowLeft" : "ArrowRight");
           const next = event.key === "Home" ? 0 : event.key === "End" ? options.length - 1
             : (index + (forward ? 1 : -1) + options.length) % options.length;
           const option = options[next];
           if (option) buttons.current.get(option.value)?.focus();
         }}>
      {options.map((o) => (
        <button key={o.value} type="button" aria-label={o.label} aria-pressed={o.value === value}
                ref={(element) => { if (element) buttons.current.set(o.value, element); else buttons.current.delete(o.value); }}
                tabIndex={o.value === focused ? 0 : -1}
                onFocus={() => setFocused(o.value)} onClick={() => onChange(o.value)}
                className={cn(toggleVariants({ variant: "outline", size: "default" }),
                  "shrink-0 rounded-none border-l-0 px-2 first:rounded-l-lg first:border-l last:rounded-r-lg focus:z-10")}>
          {o.icon}
          {o.shortLabel ? (
            <>
              <span aria-hidden="true" className="sm:hidden">{o.shortLabel}</span>
              <span aria-hidden="true" className="hidden sm:inline">{o.label}</span>
            </>
          ) : o.label}
        </button>
      ))}
    </div>
  );
}
