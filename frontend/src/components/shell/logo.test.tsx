import { render, screen } from "@testing-library/react";
import { describe, expect, it } from "vitest";

import { Logo, LogoMark } from "./logo";

describe("the logo", () => {
  it("reads as the product's name, with the AI in its own colour", () => {
    const { container } = render(<Logo />);
    expect(container.textContent).toBe("rAIndeer");
    expect(screen.getByText("AI").getAttribute("class")).toContain(
      "text-wordmark-ai",
    );
  });

  it("draws the file's seven strokes in the text colour and four tips in the brand colour", () => {
    const { container } = render(<LogoMark />);
    const svg = container.querySelector("svg")!;
    expect(svg.getAttribute("aria-hidden")).toBe("true");
    expect(svg.querySelectorAll("path")).toHaveLength(7);
    expect(svg.querySelector("g")?.getAttribute("class")).toContain(
      "stroke-current",
    );
    expect(svg.querySelectorAll("circle")).toHaveLength(4);
    expect(svg.querySelectorAll("g")[1].getAttribute("class")).toContain(
      "fill-brand",
    );
  });

  it("lights its tips in turn only when asked to", () => {
    const tips = (container: HTMLElement) =>
      container.querySelectorAll("g")[1].getAttribute("class");
    expect(tips(render(<LogoMark />).container)).not.toContain("motion-tips");
    expect(tips(render(<LogoMark animated />).container)).toContain(
      "motion-tips",
    );
  });

  it("is an image with a name when it stands alone", () => {
    render(<LogoMark title="rAIndeer" />);
    screen.getByRole("img", { name: "rAIndeer" });
  });
});
