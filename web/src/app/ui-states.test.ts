import { describe, expect, test } from "bun:test";
import tailwind from "@tailwindcss/postcss";
import postcss from "postcss";

// Compiles ui-states.css with Tailwind for the given classes and returns the CSS.
async function compile(classes: string[]): Promise<string> {
  const css = `@import "tailwindcss" source(none);\n@import "./ui-states.css";\n`
    + `@source inline("${classes.join(" ")}");`;
  const out = await postcss([tailwind()]).process(css, { from: `${import.meta.dir}/x.css` });
  return out.css.replace(/\s+/g, " ");
}

// The rule body for one class, from the compiled CSS.
function rule(css: string, selectorStart: string): string {
  const at = css.indexOf(selectorStart);
  expect(at).toBeGreaterThanOrEqual(0);
  return css.slice(at, css.indexOf("}", at) + 1);
}

describe("ui-states.css", () => {
  test("a state variant matches Base UI's attribute unless it is false, and Radix's data-state", async () => {
    const css = await compile(["data-open:flex", "data-closed:flex", "data-active:flex"]);
    expect(rule(css, ".data-open\\:flex")).toContain(
      '.data-open\\:flex:where([data-state="open"]), .data-open\\:flex:where([data-open]:not([data-open="false"]))');
    expect(rule(css, ".data-closed\\:flex")).toContain('[data-closed]:not([data-closed="false"])');
    expect(rule(css, ".data-active\\:flex")).toContain('[data-state="active"]');
  });

  test("disabled matches data-disabled, and orientation variants match data-orientation", async () => {
    const css = await compile(["data-disabled:flex", "group-data-vertical/tabs:flex", "data-horizontal:flex"]);
    expect(rule(css, ".data-disabled\\:flex")).toContain('[data-disabled]:not([data-disabled="false"])');
    expect(css).toContain(
      ':is(:where(.group\\/tabs):where([data-orientation="vertical"]) .group-data-vertical\\/tabs\\:flex)');
    expect(rule(css, ".data-horizontal\\:flex")).toContain('[data-orientation="horizontal"]');
  });
});
