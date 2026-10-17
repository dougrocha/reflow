import { describe, expect, test } from "bun:test";
import { cn } from "../../lib/utils";
import { buttonVariants } from "./button";

describe("UI class overrides", () => {
  test("joins conditional and nested inputs", () => {
    expect(cn("base", null, false, ["active", [undefined, { hidden: false, selected: true }]], 2)).toBe("base active selected 2");
  });

  test("preserves outline borders and caller overrides", () => {
    const classes = buttonVariants({ variant: "outline", className: "h-12 px-4 text-base" }).split(" ");
    for (const expected of ["border-input", "h-12", "px-4", "text-base", "text-foreground"]) expect(classes).toContain(expected);
    for (const replaced of ["border-transparent", "h-8", "px-2.5", "text-sm"]) expect(classes).not.toContain(replaced);
  });

  test("preserves directional spacing and dimensions", () => {
    expect(cn("p-4 px-2", "pl-1")).toBe("p-4 px-2 pl-1");
    expect(cn("px-2 pl-1", "p-4")).toBe("p-4");
    expect(cn("h-8 w-16", "size-9")).toBe("size-9");
    expect(cn("size-9", "h-8")).toBe("size-9 h-8");
  });

  test("separates font size, color, weight and family", () => {
    expect(cn("font-sans font-medium text-sm text-foreground", "text-base font-semibold")).toBe("font-sans text-foreground text-base font-semibold");
    expect(cn("leading-8", "text-sm")).toBe("text-sm");
  });

  test("separates variants and importance", () => {
    expect(cn("hidden md:flex", "md:block")).toBe("hidden md:block");
    expect(cn("size-4! size-5", "size-6!")).toBe("size-5 size-6!");
    expect(cn("hover:focus:bg-muted", "focus:hover:bg-background")).toBe("focus:hover:bg-background");
  });

  test("parses arbitrary selectors and properties", () => {
    expect(cn("[&_svg:not([class*='size-'])]:size-4", "[&_svg:not([class*='size-'])]:size-3")).toBe("[&_svg:not([class*='size-'])]:size-3");
    expect(cn("[--gap:2]", "[--gap:4]")).toBe("[--gap:4]");
    expect(cn("text-foreground", "[color:var(--link)]")).toBe("text-foreground [color:var(--link)]");
  });

  test("separates border widths, colors, rings and shadows", () => {
    expect(cn("border border-transparent ring-3 ring-ring shadow-sm", "border-input ring-1 shadow-lg")).toBe("border ring-ring border-input ring-1 shadow-lg");
  });

  test("preserves custom type and animation classes", () => {
    expect(cn("type-label font-semibold", "data-open:animate-in data-open:fade-in-0")).toBe("type-label font-semibold data-open:animate-in data-open:fade-in-0");
  });
});
