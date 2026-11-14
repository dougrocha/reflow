import { connectViewer } from "./parent";
import { isPlainClick, pdfLink, readyDocument, resolveUrl, SITE_KEY, viewerUrl } from "./loader-rules";
import { embedSrc, exactOrigin, newInstanceId } from "./protocol";

// The loader: the one script a site adds to its pages (#355 D4, docs/embed.md).
//
//   <script src="https://<reflow>/embed/loader.js" data-site="KEY" defer></script>
//
// One delegated click listener, so links added later work. A click on a PDF link (loader-rules.ts)
// asks the resolver whether reflow has converted that PDF. Ready: the viewer opens over the page in a
// <dialog>. Anything else, a timeout and an error included: the page goes to the PDF, as the link
// says. The link's href and its name are never touched, so without this script, or when it fails,
// every link is the PDF link it was.
//
// What the page's CSP needs: script-src for this file, connect-src for the resolver and frame-src
// for the viewer, all on reflow's origin. No style-src: the dialog is styled through the CSSOM and
// a constructable stylesheet, which a CSP does not block, and nothing here sets a `style` attribute,
// injects a <style> or uses eval.

/** How long a click waits for the resolver before the page goes to the PDF. */
const RESOLVE_TIMEOUT_MS = 1500;
/** How long the viewer has to say it is ready before the page goes to the PDF instead. */
const READY_TIMEOUT_MS = 10_000;
/** The resolver's answer is a few hundred bytes; a longer one is not an answer. */
const MAX_ANSWER_CHARS = 4096;
const HISTORY_KEY = "reflowEmbed";

type Config = { origin: string; site: string; parent: string };

/** Where this script came from and which site it is for, or null when it cannot work: no script
 *  element to read (it was not loaded by a plain <script src>), a bad `data-site`, or a page
 *  whose origin cannot be named to the viewer (file:, a sandboxed frame). */
function configure(script: HTMLScriptElement | null): Config | null {
  const site = script?.getAttribute("data-site") ?? "";
  const parent = exactOrigin(location.origin);
  let origin: string | null = null;
  try {
    origin = exactOrigin(new URL(script?.src ?? "").origin);
  } catch {
    origin = null;
  }
  return origin !== null && parent !== null && SITE_KEY.test(site) ? { origin, site, parent } : null;
}

/** The document id the resolver says is ready for this PDF, or null: not ready, no answer in time,
 *  or an answer that fails `readyDocument`. Never throws. */
async function resolve(config: Config, pdf: string): Promise<string | null> {
  const controller = new AbortController();
  const timer = setTimeout(() => controller.abort(), RESOLVE_TIMEOUT_MS);
  try {
    const response = await fetch(resolveUrl(config.origin, config.site, pdf), {
      credentials: "omit",
      referrerPolicy: "no-referrer",
      signal: controller.signal,
    });
    if (!response.ok) return null;
    const text = await response.text();
    return text.length > MAX_ANSWER_CHARS ? null : readyDocument(JSON.parse(text), config.origin, config.site);
  } catch {
    return null;
  } finally {
    clearTimeout(timer);
  }
}

/** The dialog's look, set where a CSP lets it: the CSSOM, not a `style` attribute. */
function styleOverlay(dialog: HTMLDialogElement, frame: HTMLIFrameElement) {
  const set = (el: HTMLElement, props: Record<string, string>) =>
    Object.entries(props).forEach(([name, value]) => el.style.setProperty(name, value));
  set(dialog, {
    padding: "0", border: "0", margin: "auto", "max-width": "none", "max-height": "none",
    width: "min(72rem, calc(100vw - 2rem))", height: "calc(100dvh - 2rem)", overflow: "hidden",
    "border-radius": "0.5rem", outline: "none", background: "#fff", "box-shadow": "0 1rem 3rem rgba(0, 0, 0, 0.4)",
  });
  set(frame, { display: "block", width: "100%", height: "100%", border: "0" });
  // ::backdrop can only be reached from a stylesheet. A constructable one is not an inline style;
  // without it the browser's own backdrop stays.
  try {
    const sheet = new CSSStyleSheet();
    sheet.replaceSync("dialog[data-reflow-embed]::backdrop { background: rgba(0, 0, 0, 0.6); }");
    document.adoptedStyleSheets = [...document.adoptedStyleSheets, sheet];
  } catch {
    // An older browser: the default backdrop.
  }
}

type Overlay = { close: () => void };

/** Open the viewer for `src` over the page. `onClosed` runs once, whatever closed it. */
function openOverlay(link: HTMLElement, src: string, instance: string, onClosed: () => void, onFailed: () => void): Overlay {
  const dialog = document.createElement("dialog");
  dialog.setAttribute("data-reflow-embed", "");
  dialog.setAttribute("aria-label", "Accessible document viewer");
  const frame = document.createElement("iframe");
  frame.title = "Accessible document viewer";
  dialog.append(frame);
  styleOverlay(dialog, frame);

  const savedOverflow = document.documentElement.style.overflow;
  let closed = false;
  let ready = false;

  // Closing goes through the history entry this overlay added, so Back and every other way out
  // leave the history as it was: the entry is popped, and popstate does the closing.
  const finish = () => {
    if (closed) return;
    closed = true;
    clearTimeout(readyTimer);
    removeEventListener("popstate", onPop);
    connection.disconnect();
    dialog.close();
    dialog.remove();
    document.documentElement.style.overflow = savedOverflow;
    if (link.isConnected) link.focus();
    onClosed();
  };
  const onPop = () => finish();
  const close = () => {
    if (closed) return;
    if (history.state?.[HISTORY_KEY] === instance) history.back();
    else finish();
  };

  const connection = connectViewer({
    frame, src, instance,
    onReady: () => {
      ready = true;
      clearTimeout(readyTimer);
      // Hand the keyboard to the viewer, so its shortcuts and its Escape work, unless the reader
      // already moved focus somewhere of their own.
      if (document.activeElement === dialog) frame.focus();
    },
    onTitle: (title) => {
      dialog.setAttribute("aria-label", title);
      frame.title = `${title}: accessible version`;
    },
    onClose: close,
  });
  // The viewer posts `close` for Escape pressed inside it. Escape with focus on the dialog itself
  // arrives as `cancel`.
  dialog.addEventListener("cancel", (event) => {
    event.preventDefault();
    close();
  });
  const readyTimer = setTimeout(() => {
    if (ready || closed) return;
    onFailed();
    finish();
  }, READY_TIMEOUT_MS);

  const state = history.state;
  history.pushState({ ...(typeof state === "object" && state !== null ? state : {}), [HISTORY_KEY]: instance }, "");
  addEventListener("popstate", onPop);
  document.body.append(dialog);
  document.documentElement.style.overflow = "hidden";
  // Focus the dialog, not the frame the browser would pick: until the viewer has loaded, Escape in
  // a frame that has no handler yet would do nothing, and on the dialog it closes it.
  dialog.tabIndex = -1;
  dialog.showModal();
  dialog.focus();
  frame.src = src;
  return { close };
}

function start(script: HTMLScriptElement | null) {
  const config = configure(script);
  if (config === null) return;
  const registry = Symbol.for("reflow.embed.loader");
  const flagged = window as unknown as Record<symbol, boolean>;
  if (flagged[registry]) return;
  flagged[registry] = true;

  let busy = false;
  document.addEventListener("click", (event) => {
    if (!isPlainClick(event)) return;
    const origin = event.composedPath()[0] ?? event.target;
    const link = origin instanceof Element ? origin.closest("a[href]") : null;
    if (!(link instanceof HTMLAnchorElement)) return;
    const pdf = pdfLink(link);
    if (pdf === null) return;
    // The resolver answers later than the click, so the click is held now and goes to the PDF
    // below when there is nothing to open. A second click in the meantime waits for the first.
    event.preventDefault();
    if (busy) return;
    busy = true;
    const toPdf = () => location.assign(link.href);
    void resolve(config, pdf).then((id) => {
      if (id === null) {
        busy = false;
        toPdf();
        return;
      }
      const instance = newInstanceId();
      const src = embedSrc(viewerUrl(config.origin, id, config.site), { parent: config.parent, instance });
      try {
        openOverlay(link, src, instance, () => (busy = false), toPdf);
      } catch {
        busy = false;
        toPdf();
      }
    });
  });
}

start(document.currentScript as HTMLScriptElement | null);
