import { render, screen } from "@testing-library/react";
import { describe, it } from "vitest";

import { PageTransition, SharedElement } from "./page-transition";

// The `react` package these tests load has no <ViewTransition> (the App Router's React does), so
// this is also the path of a React without it: the content is there, unanimated.
describe("the page transition", () => {
  it("renders its content where React has no view transitions", () => {
    render(
      <PageTransition>
        <h1>Documents</h1>
        <SharedElement name="document-1">
          <p>Kela decision</p>
        </SharedElement>
      </PageTransition>,
    );
    screen.getByRole("heading", { level: 1, name: "Documents" });
    screen.getByText("Kela decision");
  });
});
