import { cleanup } from "@testing-library/react";
import { afterEach } from "vitest";

// jsdom has no fetch, so Node's Request is used, and it rejects the relative URLs a browser
// resolves against the page ("/api/v1/...").
const NodeRequest = globalThis.Request;
globalThis.Request = class extends NodeRequest {
  constructor(input: RequestInfo | URL, init?: RequestInit) {
    super(
      typeof input === "string" && typeof location !== "undefined"
        ? new URL(input, location.href)
        : input,
      init,
    );
  }
};

afterEach(cleanup);
