import { describe, expect, test } from "bun:test";
import { connectViewer } from "./parent";
import { envelope, parseMessage, PROTOCOL, VERSION } from "./protocol";
import { embedContext, sendToParent } from "./viewer";

// Both sides of the embed protocol with stand-in windows: a window is an EventTarget that records
// what is posted to it, and a message is a MessageEvent-shaped event with the origin and source
// the browser would give it.

const VIEWER = "https://reflow.test";
const PARENT = "https://example.org";
const ID = "0123456789abcdef0123456789abcdef";
const OTHER_ID = "fedcba9876543210fedcba9876543210";

class FakeWindow extends EventTarget {
  posted: { data: unknown; target: string }[] = [];
  parent: FakeWindow = this;
  location = { search: "", ancestorOrigins: undefined as unknown as DOMStringList };
  postMessage(data: unknown, target: string) {
    this.posted.push({ data, target });
  }
}

/** Deliver `data` to `win` as the browser would, from `source` at `origin`. */
function deliver(win: FakeWindow, data: unknown, origin: string, source: unknown) {
  const event = new Event("message");
  Object.defineProperties(event, { data: { value: data }, origin: { value: origin }, source: { value: source } });
  win.dispatchEvent(event);
}

const msg = (body: Record<string, unknown>, instance = ID) => ({ protocol: PROTOCOL, version: VERSION, instance, ...body });

describe("parseMessage", () => {
  test("takes each of the viewer's messages", () => {
    expect(parseMessage(msg({ type: "ready" }), ID)).toEqual(msg({ type: "ready" }) as never);
    expect(parseMessage(msg({ type: "title", title: "Form W-9" }), ID)?.type).toBe("title");
    expect(parseMessage(msg({ type: "close" }), ID)?.type).toBe("close");
  });

  test("takes no other type, and no message with a field its type does not have", () => {
    // `page` is what a viewer from before the page messages were removed still sends.
    expect(parseMessage(msg({ type: "page", page: 3 }), ID)).toBeNull();
    expect(parseMessage(msg({ type: "close", page: 3 }), ID)).toBeNull();
    expect(parseMessage(msg({ type: "title" }), ID)).toBeNull();
  });

});

describe("connectViewer: the parent's side", () => {
  const setup = () => {
    const parent = new FakeWindow();
    const frameWindow = new FakeWindow();
    const frame = { contentWindow: frameWindow } as unknown as HTMLIFrameElement;
    const heard: unknown[] = [];
    const disconnect = connectViewer({
      frame, src: `${VIEWER}/embed/fw9?site=acme&parent=${PARENT}&instance=${ID}`, instance: ID, win: parent as unknown as Window,
      onReady: () => heard.push("ready"), onTitle: (t) => heard.push(["title", t]), onClose: () => heard.push("close"),
    });
    return { parent, frameWindow, heard, disconnect };
  };

  test("hears the viewer's messages from the frame at the viewer's origin", () => {
    const { parent, frameWindow, heard } = setup();
    deliver(parent, msg({ type: "ready" }), VIEWER, frameWindow);
    deliver(parent, msg({ type: "title", title: "Form W-9" }), VIEWER, frameWindow);
    deliver(parent, msg({ type: "close" }), VIEWER, frameWindow);
    expect(heard).toEqual(["ready", ["title", "Form W-9"], "close"]);
  });

  test("hears nothing once it is told to stop", () => {
    const { parent, frameWindow, heard, disconnect } = setup();
    disconnect();
    deliver(parent, msg({ type: "close" }), VIEWER, frameWindow);
    expect(heard).toEqual([]);
  });

  test("ignores a message from another origin, another window, another instance or version", () => {
    const { parent, frameWindow, heard } = setup();
    deliver(parent, msg({ type: "close" }), "https://evil.test", frameWindow);
    deliver(parent, msg({ type: "close" }), VIEWER, new FakeWindow()); // another frame of the viewer's origin
    deliver(parent, msg({ type: "close" }), VIEWER, null);
    deliver(parent, msg({ type: "close" }, OTHER_ID), VIEWER, frameWindow);
    deliver(parent, { ...msg({ type: "close" }), version: 2 }, VIEWER, frameWindow);
    expect(heard).toEqual([]);
  });

});

describe("embedContext and sendToParent: the viewer's side", () => {
  const framedWindow = (search: string, ancestors?: string[]) => {
    const parent = new FakeWindow();
    const win = new FakeWindow();
    win.parent = parent;
    win.location = { search, ancestorOrigins: ancestors as unknown as DOMStringList };
    return { parent, win };
  };
  const query = (p: Record<string, string>) => `?${new URLSearchParams(p)}`;

  test("the parent and instance come from the frame's URL", () => {
    const { win } = framedWindow(query({ site: "acme", parent: PARENT, instance: ID }));
    expect(embedContext(win as unknown as Window)).toEqual({ parent: PARENT, instance: ID });
  });

  test("none when not framed, when a parameter is missing, malformed or twice, or when the browser names another parent", () => {
    const top = new FakeWindow();
    top.location = { search: query({ parent: PARENT, instance: ID }), ancestorOrigins: undefined as unknown as DOMStringList };
    expect(embedContext(top as unknown as Window)).toBeNull();
    for (const search of [
      query({ instance: ID }), query({ parent: PARENT }), query({ parent: "*", instance: ID }),
      query({ parent: `${PARENT}/x`, instance: ID }), query({ parent: PARENT, instance: "short" }),
      `?parent=${encodeURIComponent(PARENT)}&parent=https%3A%2F%2Fevil.test&instance=${ID}`,
    ]) {
      expect(embedContext(framedWindow(search).win as unknown as Window)).toBeNull();
    }
    const lied = framedWindow(query({ parent: PARENT, instance: ID }), ["https://evil.test"]).win;
    expect(embedContext(lied as unknown as Window)).toBeNull();
    const told = framedWindow(query({ parent: PARENT, instance: ID }), [PARENT]).win;
    expect(embedContext(told as unknown as Window)).toEqual({ parent: PARENT, instance: ID });
  });

  test("sends to window.parent at the parent's exact origin, never *", () => {
    const { parent, win } = framedWindow("");
    const context = { parent: PARENT, instance: ID };
    sendToParent(win as unknown as Window, context, { type: "ready" });
    sendToParent(win as unknown as Window, context, { type: "title", title: "Form W-9" });
    expect(parent.posted).toEqual([
      { data: envelope(ID, { type: "ready" }), target: PARENT },
      { data: envelope(ID, { type: "title", title: "Form W-9" }), target: PARENT },
    ]);
  });
});
