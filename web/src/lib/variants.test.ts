import { describe, expect, test } from "bun:test";
import { variants } from "./variants";

const button = variants("btn", {
  variants: {
    variant: { default: "solid", ghost: "clear" },
    size: { default: "h-8", sm: "h-7", "icon-sm": "size-7" },
  },
  defaultVariants: { variant: "default", size: "default" },
});

describe("variants", () => {

  test("an asked value replaces the default, and className comes last", () => {
    expect(button({ variant: "ghost", size: "icon-sm", className: "w-full" })).toBe("btn clear size-7 w-full");
  });

});
