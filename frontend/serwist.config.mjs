// @ts-check
import { readFileSync } from "node:fs";

import { serwist } from "@serwist/next/config";

// `serwist build` after `next build` (Next 16 builds with Turbopack, which the webpack plugin
// can't join; ADR-0026 amendment).
export default serwist({
  swSrc: "src/app/sw.ts",
  swDest: "public/sw.js",
  // (app) pages hold the case file; only the offline page is precached of the routes.
  precachePrerendered: false,
  additionalPrecacheEntries: [
    { url: "/offline", revision: readFileSync(".next/BUILD_ID", "utf8") },
  ],
});
