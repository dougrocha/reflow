"use client";

import type { ReactNode } from "react";
import { type TocEntry } from "../core";
import { AccordionSection } from "./SidebarAccordion";
import { type SectionId, type Sections } from "./sidebar-sections";

// The viewer's sidebar: its head (the Download and print menu), the contents (Outline) and the Ask
// section's place.

const TOC_TITLE = "Table of contents";
const ASK_TITLE = "Ask a question";
/** What the column, the sheet and the button that opens the sheet are called. */
export const sidebarLabel = (ask: boolean) => (ask ? `${TOC_TITLE} and ${ASK_TITLE.toLowerCase()}` : TOC_TITLE);
/**
 * The sidebar: a head row holding the Download and print menu (one control, so the table of
 * contents gets the height), then an accordion of "Table of contents" and, for a document that can
 * answer, "Ask a question". Rendered twice, in the column and in the sheet; only one shows. Each
 * open item scrolls on its own, so a long outline can neither hide the "Ask a question" header nor
 * push the form or its answer (capped at 50vh) out of reach: in the column the outline takes the
 * height Ask leaves; in the sheet it is capped (45vh while Ask is open, 55vh when it is not). The
 * Ask item's body is an empty host element: the lazily loaded controller draws the form into it.
 */
export function Sidebar({ where, id, contents, head, note, onPick, sections, setSection, askEnabled, onAskOpen, askHeader, askHost }: {
  where: "column" | "sheet";
  id: string;
  contents: OutlineProps;
  /** The head row's controls (the Download and print menu). */
  head: ReactNode;
  /** What the last download or print said, shown under the head while there is something to say. */
  note: string;
  onPick: (page: number, id: string, text: string) => void;
  sections: Sections;
  setSection: (id: SectionId, open: boolean) => void;
  askEnabled: boolean;
  /** The Ask item was opened by hand: time to load its controller. */
  onAskOpen: () => void;
  askHeader: React.Ref<HTMLButtonElement>;
  askHost: React.Ref<HTMLDivElement>;
}) {
  const base = `${id}-${where}`;
  const column = where === "column";
  return (
    <>
      <div className="shrink-0 border-b px-5 py-3">
        <div className="flex items-center gap-2">{head}</div>
        {note ? <p className="mt-2 type-small text-muted-foreground">{note}</p> : null}
      </div>
      {/* In the column, an open table of contents takes the height left (its list scrolls), and the
          Ask header stays in view under it; the column scrolls only when the window is too short
          even for that. The sheet scrolls as a whole, so there the outline is capped instead. */}
      <div className={column ? "flex min-h-0 flex-1 flex-col overflow-y-auto" : ""}>
        <AccordionSection id={`${base}-toc`} title={TOC_TITLE} open={sections.toc}
                          onToggle={() => setSection("toc", !sections.toc)}
                          className={column && sections.toc ? "flex min-h-48 flex-1 flex-col" : ""}
                          panelClassName={column ? (sections.toc ? "min-h-0 flex-1 overflow-y-auto" : "")
                            : askEnabled ? (sections.ask ? "max-h-[45vh] overflow-y-auto" : "max-h-[55vh] overflow-y-auto") : ""}>
          <Outline {...contents} onPick={onPick} />
        </AccordionSection>
        {askEnabled ? (
          <AccordionSection id={`${base}-ask`} title={ASK_TITLE} open={sections.ask} buttonRef={askHeader} keyShortcuts="Alt+Shift+A"
                            className={column ? "shrink-0" : ""}
                            onToggle={() => { if (!sections.ask) onAskOpen(); setSection("ask", !sections.ask); }}>
            {/* Empty for React: the controller draws the form into it. */}
            <div ref={askHost} />
          </AccordionSection>
        ) : null}
      </div>
    </>
  );
}

const RTL_LETTER = /[\u0590-\u08FF\uFB1D-\uFDFF\uFE70-\uFEFF]/;

type OutlineProps = {
  outline: TocEntry[];
  tocComplete: boolean;
  /** The document's language and direction: the entries are its headings. A bilingual
   *  right-to-left document can have left-to-right entries: they take `ltrLang` (the
   *  language its left-to-right text reads as) when there is one, else the viewer's. */
  lang?: string;
  dir?: "ltr" | "rtl";
  ltrLang?: string;
};

/** The table of contents: the outline, the body of its accordion item. The page count is the
 *  toolbar's ("of N"), not said again here. */
function Outline({ outline, tocComplete, lang, dir, ltrLang, onPick }: OutlineProps & {
  onPick: (page: number, id: string, text: string) => void;
}) {
  if (outline.length === 0) return <p className="type-small text-muted-foreground">This document has no headings to list.</p>;
  return (
    <nav aria-label="Document outline">
      <ol role="list" className="space-y-0.5 type-small">
        {outline.map((e) => (
          <li key={e.id} lang={dir === "rtl" && !RTL_LETTER.test(e.text) ? ltrLang : lang} dir="auto" style={{ paddingInlineStart: `${Math.max(0, e.level - 2) * 0.9}rem` }}>
            <a href={`#${e.id}`} className="inline-block rounded-sm py-1 underline-offset-4 hover:underline"
               onClick={(ev) => { ev.preventDefault(); onPick(e.page, e.id, e.text); }}>
              {e.text}
            </a>
          </li>
        ))}
      </ol>
      {!tocComplete ? (
        <p className="mt-3 type-small text-muted-foreground">
          Only the main sections are listed. Find in document searches every page; for every heading in a screen reader&rsquo;s list, use Load entire document under Download and print.
        </p>
      ) : null}
    </nav>
  );
}
