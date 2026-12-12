// A DOM for the tests of code that walks the transcript's HTML (find, the chunk loader). Bun's own
// fetch classes are kept: happy-dom's drop the request headers a browser forbids (Origin,
// Sec-Fetch-Site) that the API route tests send.
import { GlobalRegistrator } from "@happy-dom/global-registrator";

const kept = { fetch, Request, Response, Headers, FormData, Blob, File, URL, URLSearchParams,
  AbortController, AbortSignal, ReadableStream, TextEncoder, TextDecoder };
// No test loads a subresource. A stylesheet link reports success instead of logging an error, and a
// frame only takes its URL: it loads no page.
GlobalRegistrator.register({
  settings: {
    handleDisabledFileLoadingAsSuccess: true,
    enableIframePageLoading: true,
    navigation: { disableChildFrameNavigation: true },
  },
});
Object.assign(globalThis, kept);
