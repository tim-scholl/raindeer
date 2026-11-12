import { afterEach, describe, expect, it } from "vitest";

import {
  clearStartRecord,
  readStartRecord,
  writeStartRecord,
} from "./start-record";

describe("the guided start's record", () => {
  afterEach(() => {
    localStorage.clear();
  });

  it("is missing until something is written", () => {
    expect(readStartRecord()).toBeNull();
  });

  it("reads back what was written, and is gone once cleared", () => {
    writeStartRecord({ open: true, done: ["questions"] });
    expect(readStartRecord()).toEqual({ open: true, done: ["questions"] });
    clearStartRecord();
    expect(readStartRecord()).toBeNull();
  });

  it("holds only the steps' names, nothing from the case file", () => {
    writeStartRecord({ open: true, done: ["questions", "document"] });
    expect(Object.values(localStorage).join()).toBe(
      '{"open":true,"done":["questions","document"]}',
    );
  });

  it("treats what it can't read as missing", () => {
    for (const stored of [
      "{",
      "[]",
      '{"open":1}',
      '{"open":true,"done":[3]}',
    ]) {
      localStorage.setItem("raindeer.start", stored);
      expect(readStartRecord()).toBeNull();
    }
  });
});
