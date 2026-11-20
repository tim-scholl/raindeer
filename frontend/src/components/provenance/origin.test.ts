import { describe, expect, it } from "vitest";

import { origin } from "./origin";

const style = (line: string) =>
  line.match(/decoration-(solid|double|wavy|dotted|dashed)/)?.[1];
const colour = (line: string) =>
  line
    .split(" ")
    .find((token) => !style(token) && token.startsWith("decoration-"));

describe("origin", () => {
  it("gives each origin its own underline and its own icon", () => {
    const kinds = Object.values(origin);
    expect(new Set(kinds.map((kind) => kind.line)).size).toBe(kinds.length);
    expect(new Set(kinds.map((kind) => kind.icon)).size).toBe(kinds.length);
    for (const { line } of kinds) {
      expect(style(line)).toBeDefined();
      expect(colour(line)).toBeDefined();
    }
  });

  it("underlines an estimate straight in the warning colour, easier to read than a wave (task 9.4)", () => {
    expect(style(origin.estimated.line)).toBe("solid");
    expect(colour(origin.estimated.line)).toBe("decoration-warning-foreground");
  });
});
