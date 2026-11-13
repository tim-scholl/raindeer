import { File as NodeFile } from "node:buffer";
import { createRequire } from "node:module";

import { cleanup } from "@testing-library/react";
import { afterEach } from "vitest";

// Vitest's fetch shim reads a jsdom Blob's bytes where jsdom 30 no longer keeps them, and fails
// on a FormData body with a file (an upload): such a body is rebuilt as Node's FormData here.
// Uses jsdom's internals (jsdom 30.1, Vitest 5.0); drop it once Vitest reads jsdom 30's Blobs.
const { implForWrapper } = createRequire(import.meta.url)(
  "jsdom/lib/generated/idl/utils.js",
) as { implForWrapper: (blob: Blob) => { _bytes: Uint8Array } };
const NodeFormData = (await new Response(new URLSearchParams()).formData())
  .constructor as typeof FormData;

function nodeBody(body: BodyInit | null | undefined) {
  // In the Node environment FormData is already Node's.
  if (!(body instanceof FormData) || NodeFormData === FormData) return body;
  const form = new NodeFormData();
  body.forEach((value, key) => {
    if (typeof value === "string") form.append(key, value);
    else
      form.append(
        key,
        new NodeFile([implForWrapper(value)._bytes], value.name, {
          type: value.type,
        }) as unknown as File,
      );
  });
  return form;
}

// jsdom has no fetch, so Node's Request is used, and it rejects the relative URLs a browser
// resolves against the page ("/api/v1/...").
const NodeRequest = globalThis.Request;
globalThis.Request = class extends NodeRequest {
  constructor(input: RequestInfo | URL, init?: RequestInit) {
    super(
      typeof input === "string" && typeof location !== "undefined"
        ? new URL(input, location.href)
        : input,
      init && { ...init, body: nodeBody(init.body) },
    );
  }
};

// jsdom has no matchMedia: by default no media query matches (a phone's narrow screen). A test
// that needs another screen stubs it (documents.test.tsx).
if (typeof window !== "undefined" && !window.matchMedia)
  window.matchMedia = (media: string) =>
    ({
      matches: false,
      media,
      onchange: null,
      addEventListener: () => {},
      removeEventListener: () => {},
      addListener: () => {},
      removeListener: () => {},
      dispatchEvent: () => false,
    }) as MediaQueryList;

afterEach(cleanup);
