type ClassValue = string | number | bigint | boolean | null | undefined | ((...args: never[]) => unknown) | ClassValue[] | { [className: string]: unknown };

const families = [
  ["display", /^(block|inline|inline-block|flex|inline-flex|grid|inline-grid|flow-root|contents|hidden|table(?:-.+)?)$/],
  ["position", /^(static|fixed|absolute|relative|sticky)$/],
  ["overflow", /^overflow-(auto|hidden|clip|visible|scroll)$/],
  ["flex-direction", /^flex-(row|col)(-reverse)?$/],
  ["flex-wrap", /^flex-(wrap|nowrap|wrap-reverse)$/],
  ["flex", /^flex-/],
  ["font-weight", /^font-(thin|extralight|light|normal|medium|semibold|bold|extrabold|black|\[(weight:)?\d+\])$/],
  ["font-family", /^font-/],
  ["text-size", /^text-(xs|sm|base|lg|[2-9]?xl|\[(length:)?[\d.]+(px|r?em)\])/],
  ["text-align", /^text-(left|center|right|justify|start|end)$/],
  ["text-wrap", /^text-(wrap|nowrap|balance|pretty)$/],
  ["text-color", /^text-/],
  ["bg-clip", /^bg-clip-/],
  ["bg-color", /^bg-/],
  ["border-style", /^border-(solid|dashed|dotted|double|hidden|none)$/],
  ["border-width", /^border(?:-(\d+|\[(length:)?[\d.]+(px|r?em)\]))?$/],
  ["border-color", /^border-/],
  ["ring-inset", /^ring-inset$/],
  ["ring-width", /^ring(?:-(\d+|\[(length:)?[\d.]+(px|r?em)\]))?$/],
  ["ring-offset-width", /^ring-offset-\d+$/], ["ring-offset-color", /^ring-offset-/],
  ["ring-color", /^ring-/],
  ["outline-style", /^outline-(none|hidden|solid|dashed|dotted|double)$/],
  ["outline-offset", /^outline-offset-/],
  ["outline-width", /^outline(?:-(\d+|\[(length:)?[\d.]+(px|r?em)\]))?$/],
  ["outline-color", /^outline-/],
  ["shadow", /^shadow(?:-(2xs|xs|sm|md|lg|xl|2xl|none|\[.+\]))?$/],
  ["shadow-color", /^shadow-/],
  ["rounded", /^rounded(?:-(none|[2-4]?x[ls]|[sml]?[mdg]|full|\[.+\]))?$/],
  ["align", /^align-/],
  ["decoration", /^(underline|overline|line-through|no-underline)$/],
  ["font-style", /^(italic|not-italic)$/],
  ["sr", /^(sr-only|not-sr-only)$/],
  ["isolation", /^(isolate|isolation-auto)$/],
  ["size", /^size-/],
  ["w", /^w-/], ["h", /^h-/],
  ["min-w", /^min-w-/], ["max-w", /^max-w-/],
  ["min-h", /^min-h-/], ["max-h", /^max-h-/],
  ["gap-x", /^gap-x-/], ["gap-y", /^gap-y-/], ["gap", /^gap-/],
  ["items", /^items-/], ["justify-self", /^justify-self-/], ["justify", /^justify-/], ["self", /^self-/],
  ["grid-cols", /^grid-cols-/], ["grid-rows", /^grid-rows-/],
  ["col-start", /^col-start-/], ["col-span", /^col-span-/],
  ["row-start", /^row-start-/], ["row-span", /^row-span-/],
  ["transition", /^transition(?:-.+)?$/],
  ["duration", /^duration-/], ["ease", /^ease-/],
  ["whitespace", /^whitespace-/], ["cursor", /^cursor-/],
  ["pointer-events", /^pointer-events-/], ["select", /^select-/],
  ["opacity", /^opacity-/], ["z", /^z-/],
  ["grow", /^grow(?:-.+)?$/], ["shrink", /^shrink(?:-.+)?$/],
  ["leading", /^leading-/], ["tracking", /^tracking-/],
  ["space-y", /^space-y-/], ["space-x", /^space-x-/],
  ["list", /^list-/], ["decoration-color", /^decoration-/], ["underline-offset", /^underline-offset-/],
  ["numeric", /^(tabular-nums|proportional-nums)$/],
  ["place-items", /^place-items-/], ["place-content", /^place-content-/],
  ["backdrop-blur", /^backdrop-blur(?:-.+)?$/],
  ["text-overflow", /^(truncate|text-ellipsis|text-clip)$/],
  ["aspect", /^aspect-/], ["divide-y", /^divide-y(?:-.+)?$/],
  ["line-clamp", /^line-clamp-/], ["break", /^break-/],
  ["animate", /^animate-(?!in$|out$)/], ["object-fit", /^object-(contain|cover|fill|none|scale-down)$/],
  ["scroll-mt", /^scroll-mt-/], ["rotate", /^rotate-/],
  ["translate-x", /^translate-x-/], ["translate-y", /^translate-y-/],
  ["caption", /^caption-/], ["fill", /^fill-/], ["order", /^order-/],
  ["basis", /^basis-/], ["box", /^box-/],
  ["wrap", /^wrap-/], ["container", /^@container(?:\/.+)?$/], ["auto-rows", /^auto-rows-/],
  ["origin", /^origin-/], ["resize", /^resize(?:-.+)?$/],
] satisfies [string, RegExp][];

const conflicts: Record<string, string[]> = {
  p: ["px", "py", "ps", "pe", "pt", "pr", "pb", "pl"], px: ["pr", "pl"], py: ["pt", "pb"],
  m: ["mx", "my", "ms", "me", "mt", "mr", "mb", "ml"], mx: ["mr", "ml"], my: ["mt", "mb"],
  "text-size": ["leading"],
  flex: ["basis", "grow", "shrink"], "line-clamp": ["display", "overflow"],
  size: ["w", "h"], gap: ["gap-x", "gap-y"],
  inset: ["inset-x", "inset-y", "top", "right", "bottom", "left", "start", "end"],
  "inset-x": ["right", "left"], "inset-y": ["top", "bottom"],
  overflow: ["overflow-x", "overflow-y"],
  rounded: ["rounded-t", "rounded-r", "rounded-b", "rounded-l", "rounded-tl", "rounded-tr", "rounded-br", "rounded-bl"],
  "rounded-t": ["rounded-tl", "rounded-tr"], "rounded-r": ["rounded-tr", "rounded-br"],
  "rounded-b": ["rounded-br", "rounded-bl"], "rounded-l": ["rounded-tl", "rounded-bl"],
  "border-width": ["border-width-x", "border-width-y", "border-width-t", "border-width-r", "border-width-b", "border-width-l", "border-width-s", "border-width-e"],
  "border-color": ["border-color-x", "border-color-y", "border-color-t", "border-color-r", "border-color-b", "border-color-l", "border-color-s", "border-color-e"],
};

function classGroup(base: string): string | undefined {
  const utility = base.replace(/^-/, "");
  const spacing = /^(p[xysetrbl]?|m[xysetrbl]?)-/.exec(utility);
  if (spacing) return spacing[1];
  const position = /^(inset(?:-[xy])?|top|right|bottom|left|start|end|overflow-[xy]|rounded-[trblse]{1,2})-/.exec(utility);
  if (position) return position[1];
  const border = /^border-([xytrblse])(?:-(.*))?$/.exec(utility);
  if (border) return `border-${!border[2] || /^\d+$|^\[(length:)?[\d.]+(?:px|r?em)\]$/.test(border[2]) ? "width" : "color"}-${border[1]}`;
  if (utility.startsWith("[")) return /^\[([^:]+):/.exec(utility)?.[1];
  return families.find(([, pattern]) => pattern.test(utility))?.[0];
}

// Split only outside arbitrary selectors/values, which can themselves contain colons.
function classParts(token: string): { scope: string; base: string } {
  let depth = 0;
  let start = 0;
  const modifiers: string[] = [];
  for (let i = 0; i < token.length; i++) {
    if (token[i] === "[" || token[i] === "(") depth++;
    if (token[i] === "]" || token[i] === ")") depth--;
    if (token[i] === ":" && depth === 0) {
      modifiers.push(token.slice(start, i));
      start = i + 1;
    }
  }
  let base = token.slice(start);
  const important = base.startsWith("!") || base.endsWith("!");
  base = base.replace(/^!|!$/g, "");
  // Arbitrary selectors and pseudo-elements preserve order; ordinary variants commute.
  const ordered: string[] = [];
  let sortable: string[] = [];
  for (const modifier of modifiers) {
    if (modifier.startsWith("[") || /^(before|after|placeholder|file|marker|selection|first-letter|first-line|backdrop|\*|\*\*)$/.test(modifier)) {
      ordered.push(...sortable.sort(), modifier);
      sortable = [];
    } else sortable.push(modifier);
  }
  ordered.push(...sortable.sort());
  return { scope: `${ordered.join(":")}:${important ? "!" : ""}`, base };
}

/** Join conditional classes; later utilities override earlier utilities in the same variant. */
export function cn(...inputs: ClassValue[]): string {
  const tokens: string[] = [];
  function append(value: ClassValue): void {
    if (!value) return;
    if (typeof value === "string" || typeof value === "number" || typeof value === "bigint") {
      tokens.push(...String(value).trim().split(/\s+/).filter(Boolean));
    } else if (Array.isArray(value)) {
      value.forEach(append);
    } else if (typeof value === "object") {
      for (const key of Object.keys(value)) if (value[key]) append(key);
    }
  }
  inputs.forEach(append);
  const claimed = new Set<string>();
  const result: string[] = [];
  for (let i = tokens.length - 1; i >= 0; i--) {
    const token = tokens[i];
    const { scope, base } = classParts(token);
    const group = classGroup(base);
    if (group) {
      if (claimed.has(scope + group)) continue;
      claimed.add(scope + group);
      for (const conflict of conflicts[group] ?? []) claimed.add(scope + conflict);
    }
    result.push(token);
  }
  return result.reverse().join(" ");
}
