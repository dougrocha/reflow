import { exactOrigin, INSTANCE_ID, parseMessage } from "./protocol";

// The parent's side of the embed protocol (./protocol): what the loader runs on a
// customer's page around the <iframe> that holds reflow's viewer. Dependency-free, like the loader.
//
// A message is taken only when all of these hold:
//  - event.origin is the viewer's origin, the origin of the frame's src (exact, never "*");
//  - event.source is that frame's window, so another frame of the viewer's origin is not heard;
//  - it is a message of this protocol, version and instance (parseMessage).
// The parent sends the viewer nothing.

export type ViewerHandlers = {
  /** The viewer has loaded and takes the keyboard. */
  onReady?: () => void;
  onTitle?: (title: string) => void;
  /** The reader asked to close the viewer. Close the dialog and return focus to the link. */
  onClose?: () => void;
};

/**
 * Listen to the viewer in `frame`, whose src is `src` (embedSrc's URL, with this `instance`).
 * `win` is the parent's window (the default, `window`, outside tests). The function it returns
 * stops listening: call it when the frame is removed.
 */
export function connectViewer(
  { frame, src, instance, win = window, ...on }: { frame: HTMLIFrameElement; src: string; instance: string; win?: Window } & ViewerHandlers,
): () => void {
  let origin: string | null = null;
  try {
    origin = exactOrigin(new URL(src).origin);
  } catch {
    origin = null;
  }
  if (origin === null || !INSTANCE_ID.test(instance)) throw new Error("connectViewer: src must be an http(s) URL and instance an instance id");
  const viewerOrigin = origin;

  const listener = (event: MessageEvent) => {
    if (event.origin !== viewerOrigin || event.source === null || event.source !== frame.contentWindow) return;
    const message = parseMessage(event.data, instance);
    if (!message) return;
    switch (message.type) {
      case "ready":
        on.onReady?.();
        break;
      case "title":
        on.onTitle?.(message.title);
        break;
      case "close":
        on.onClose?.();
        break;
    }
  };
  win.addEventListener("message", listener);
  return () => win.removeEventListener("message", listener);
}
