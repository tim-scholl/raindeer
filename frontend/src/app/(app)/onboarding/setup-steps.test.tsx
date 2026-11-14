import { screen, within } from "@testing-library/react";
import { describe, expect, it } from "vitest";

import { renderIn, violations } from "@/test-utils";

import { SetupSteps } from "./setup-steps";

describe("SetupSteps", () => {
  it("marks the current step and says the earlier ones are done", async () => {
    const { container } = renderIn("en", <SetupSteps current={2} />);
    const list = screen.getByRole("list", { name: "Getting started" });
    const items = within(list).getAllByRole("listitem");
    const label = (item: HTMLElement) =>
      item.querySelector("[data-slot=step-label]")?.textContent;
    expect(items.map(label)).toEqual([
      "Language and reading (done)",
      "A few questions",
      "Your documents",
    ]);
    expect(items.map((item) => item.getAttribute("aria-current"))).toEqual([
      null,
      "step",
      null,
    ]);
    // The circles are decoration; their state is the step's.
    expect(
      [...list.querySelectorAll("[data-slot=step-circle]")].map((circle) => [
        circle.getAttribute("data-state"),
        circle.getAttribute("aria-hidden"),
      ]),
    ).toEqual([
      ["done", "true"],
      ["next", "true"],
      ["later", "true"],
    ]);
    expect(await violations(container)).toEqual([]);
  });

  it("is in the page's language", () => {
    renderIn("fi", <SetupSteps current={1} />);
    expect(
      within(screen.getByRole("list", { name: "Aloitus" }))
        .getAllByRole("listitem")
        .map(
          (item) => item.querySelector("[data-slot=step-label]")?.textContent,
        ),
    ).toEqual(["Kieli ja luettavuus", "Muutama kysymys", "Asiakirjasi"]);
  });
});
