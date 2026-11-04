"use client";

import { useEffect } from "react";

/** Registers `serwist build`'s worker; `next dev` has none. */
export function ServiceWorker() {
  useEffect(() => {
    if (process.env.NODE_ENV === "production" && "serviceWorker" in navigator)
      // Without a worker the app works online as before; nothing to tell the user.
      navigator.serviceWorker.register("/sw.js").catch(() => {});
  }, []);
  return null;
}
