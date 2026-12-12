/** Where in the scroller's visible box the page being read is picked: 30% down from its top. */
const READING_LINE = 0.3;

/**
 * The page at the reading line. A gap between cards belongs to the card above it. At the very
 * top of the scroller, and when every card starts below the line, it is the first page.
 */
export function pageAtLine(cards: readonly { page: number; top: number }[], line: number, atTop: boolean): number {
  return pageAtLineOf(cards.length, (i) => cards[i].top, (i) => cards[i].page, line, atTop);
}

/**
 * pageAtLine over `count` cards read through `topAt` and `pageAt`. The cards are in document order
 * in one column, so their tops only grow, and the last card whose top is at or above the line is
 * found by a binary search: about log2(count) positions are read, not every card's (12 for the
 * 2,616 pages of the largest document, on every frame of a scroll).
 */
export function pageAtLineOf(count: number, topAt: (i: number) => number, pageAt: (i: number) => number,
                             line: number, atTop: boolean): number {
  if (count === 0) return 1;
  if (atTop) return pageAt(0);
  let lo = 0; // the last card known to start at or above the line, once one does
  let hi = count - 1;
  if (topAt(0) > line) return pageAt(0);
  while (lo < hi) {
    const mid = (lo + hi + 1) >> 1;
    if (topAt(mid) > line) hi = mid - 1;
    else lo = mid;
  }
  return pageAt(lo);
}

interface ReadingPageDeps {
  /** The scroller. */
  root: HTMLElement;
  /** The [data-page] cards, read at each update. */
  cards: () => readonly HTMLElement[];
  /** True while a page the view was moved to holds the counter. */
  isPinned: () => boolean;
  setPage: (page: number) => void;
  /** Injected in tests. */
  ResizeObserver?: typeof ResizeObserver;
  raf?: (cb: FrameRequestCallback) => number;
  cancelRaf?: (id: number) => void;
}

/**
 * Keeps the page at the reading line up to date: it is read from the cards' positions at the
 * start, on scroll, and whenever the scroller or a card changes size (a skeleton that becomes a
 * page, the toolbar growing, a window resize). Returns the cleanup.
 */
export function trackReadingPage(deps: ReadingPageDeps): () => void {
  const { root, cards, isPinned, setPage } = deps;
  const Observer = deps.ResizeObserver ?? ResizeObserver;
  const raf = deps.raf ?? ((cb: FrameRequestCallback) => window.requestAnimationFrame(cb));
  const cancelRaf = deps.cancelRaf ?? ((id: number) => window.cancelAnimationFrame(id));

  let frame: number | null = null;
  let stopped = false;

  const update = () => {
    frame = null;
    if (stopped || isPinned()) return;
    const box = root.getBoundingClientRect();
    const list = cards();
    setPage(pageAtLineOf(list.length, (i) => list[i].getBoundingClientRect().top, (i) => Number(list[i].dataset.page),
                         box.top + READING_LINE * box.height, root.scrollTop <= 0));
  };
  const schedule = () => {
    if (frame === null) frame = raf(update);
  };

  const observer = new Observer(schedule);
  observer.observe(root);
  cards().forEach((c) => observer.observe(c));
  root.addEventListener("scroll", schedule, { passive: true });
  schedule();

  return () => {
    stopped = true;
    root.removeEventListener("scroll", schedule);
    observer.disconnect();
    if (frame !== null) cancelRaf(frame);
    frame = null;
  };
}
