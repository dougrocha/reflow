import { envelope, exactOrigin, INSTANCE_ID, type ViewerMessage } from "./protocol";

// The viewer's side of the embed protocol (./protocol), in the frame at /embed/<id>.
//
// The frame's URL names the parent's origin (`parent`) and the instance (`instance`). The server
// frames the page only when the site lists that origin, and then sends
// `Content-Security-Policy: frame-ancestors <that origin>`, so the browser itself refuses any other
// parent. That is what makes `parent` safe to post to: a page that names an origin it is not on
// cannot frame the viewer at all. Where the browser says who the parent is (Chromium's
// location.ancestorOrigins), it must say the same.
//
// The viewer takes no messages. What it sends goes to window.parent with that origin as the
// target, never "*".

export type EmbedContext = { parent: string; instance: string };

/** The parent and instance this frame was opened for, or null when it is not framed for one: not in
 *  a frame, no or malformed `parent`/`instance`, or a browser that names a different parent. */
export function embedContext(win: Pick<Window, "location" | "parent">): EmbedContext | null {
  if (win.parent === (win as unknown)) return null;
  const params = new URLSearchParams(win.location.search);
  const parents = params.getAll("parent");
  const instances = params.getAll("instance");
  if (parents.length !== 1 || instances.length !== 1) return null;
  const parent = exactOrigin(parents[0]);
  const instance = instances[0];
  if (parent === null || !INSTANCE_ID.test(instance)) return null;
  const ancestors = win.location.ancestorOrigins;
  if (ancestors && ancestors.length > 0 && ancestors[0] !== parent) return null;
  return { parent, instance };
}

/** Send `message` to the parent named by `context`. */
export function sendToParent(win: Pick<Window, "parent">, { parent, instance }: EmbedContext, message: ViewerMessage): void {
  win.parent.postMessage(envelope(instance, message), parent);
}
