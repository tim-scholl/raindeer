import { screen } from "@testing-library/react";
import userEvent from "@testing-library/user-event";
import { describe, expect, it, vi } from "vitest";

import { renderIn, violations } from "@/test-utils";

import { ActionButtons } from "./action-buttons";

// openapi-fetch takes `globalThis.fetch` when the client is created, at import.
const fetchMock = vi.hoisted(() => {
  const mock = vi.fn<(request: Request) => Promise<Response>>();
  globalThis.fetch = mock as unknown as typeof fetch;
  return mock;
});

const FINDING = "019a3c10-0000-7000-8000-0000000000f1";

describe("ActionButtons", () => {
  it("says an outdated proposal is outdated on Accept, and leaves Dismiss", async () => {
    const commands: string[] = [];
    fetchMock.mockImplementation(async (request) => {
      const command = new URL(request.url).pathname.split("/").pop()!;
      commands.push(command);
      return command === "accept_finding"
        ? Response.json({ detail: "proposal_outdated" }, { status: 409 })
        : Response.json({ event_id: "e", replayed: false, objects: [] });
    });
    const user = userEvent.setup();
    const { container } = renderIn(
      "en",
      <ActionButtons
        actions={["accept_finding", "dismiss_finding"]}
        on={{ type: "finding", id: FINDING }}
      />,
    );
    await user.click(screen.getByRole("button", { name: "Accept" }));
    expect((await screen.findByRole("alert")).textContent).toBe(
      "This suggestion no longer fits. You can dismiss it.",
    );
    const dismiss = screen.getByRole("button", { name: "Dismiss" });
    expect(dismiss.hasAttribute("disabled")).toBe(false);
    await user.click(dismiss);
    expect(commands).toEqual(["accept_finding", "dismiss_finding"]);
    expect(await violations(container)).toEqual([]);
  });
});
