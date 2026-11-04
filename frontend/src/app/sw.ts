/// <reference lib="webworker" />
import { NetworkOnly, Serwist, type PrecacheEntry } from "serwist";

declare const self: ServiceWorkerGlobalScope & {
  __SW_MANIFEST: (PrecacheEntry | string)[] | undefined;
};

/**
 * The app shell only: the build's static files, `public/` and the offline page are precached.
 * No runtime caching, so no `/api/` response or page, which hold the case file, reaches the
 * device's cache; a page that can't load offline shows `/offline`.
 */
new Serwist({
  precacheEntries: self.__SW_MANIFEST,
  skipWaiting: true,
  clientsClaim: true,
  // Network only, never cached; the fallback needs a route to attach to.
  runtimeCaching: [{ matcher: () => true, handler: new NetworkOnly() }],
  fallbacks: {
    entries: [
      {
        url: "/offline",
        matcher: ({ request }) => request.mode === "navigate",
      },
    ],
  },
}).addEventListeners();
