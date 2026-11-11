import { render, screen, waitFor } from "@testing-library/react";
import userEvent from "@testing-library/user-event";
import { FileText } from "lucide-react";
import { describe, expect, it, vi } from "vitest";

import { violations } from "@/test-utils";

import { Badge } from "./badge";
import { Button } from "./button";
import {
  Card,
  CardContent,
  CardDescription,
  CardHeader,
  CardTitle,
} from "./card";
import { EmptyState } from "./empty-state";
import { PageHeader } from "./page-header";
import { SegmentedControl } from "./segmented-control";
import { Skeleton } from "./skeleton";
import { StatTile } from "./stat-tile";
import { StatusChip, type StatusTone } from "./status-chip";

describe("Button", () => {
  it("is busy and can't be pressed again while pending", async () => {
    const onClick = vi.fn();
    render(
      <Button pending onClick={onClick}>
        Save
      </Button>,
    );
    const button = screen.getByRole("button", { name: "Save" });
    expect(button.getAttribute("aria-busy")).toBe("true");
    expect((button as HTMLButtonElement).disabled).toBe(true);
    await userEvent.click(button);
    expect(onClick).not.toHaveBeenCalled();
  });

  it("styles a link as a button", () => {
    render(
      <Button asChild>
        <a href="/now">Go</a>
      </Button>,
    );
    const link = screen.getByRole("link", { name: "Go" });
    expect(link.getAttribute("data-slot")).toBe("button");
  });

  it("isn't busy by default", () => {
    render(<Button>Save</Button>);
    const button = screen.getByRole("button", { name: "Save" });
    expect(button.hasAttribute("aria-busy")).toBe(false);
  });
});

describe("StatusChip", () => {
  it.each(["success", "info", "warning", "danger", "neutral"] as StatusTone[])(
    "tells %s with an icon and a word, not colour alone",
    (tone) => {
      const { container } = render(
        <StatusChip tone={tone}>Due soon</StatusChip>,
      );
      screen.getByText("Due soon");
      expect(container.querySelector("svg")?.getAttribute("aria-hidden")).toBe(
        "true",
      );
      expect(container.firstElementChild?.getAttribute("data-tone")).toBe(tone);
    },
  );
});

describe("SegmentedControl", () => {
  const options = [
    { value: "a", label: "Alpha" },
    { value: "b", label: "Beta" },
  ];

  it("is a labelled radio group that reports the choice", async () => {
    const onValueChange = vi.fn();
    render(
      <SegmentedControl
        label="Letters"
        value="a"
        onValueChange={onValueChange}
        options={options}
      />,
    );
    screen.getByRole("radiogroup", { name: "Letters" });
    expect(
      screen.getByRole("radio", { name: "Alpha" }).getAttribute("aria-checked"),
    ).toBe("true");
    await userEvent.click(screen.getByRole("radio", { name: "Beta" }));
    expect(onValueChange).toHaveBeenCalledWith("b");
  });

  it("moves with the arrow keys", async () => {
    const onValueChange = vi.fn();
    render(
      <SegmentedControl
        label="Letters"
        value="a"
        onValueChange={onValueChange}
        options={options}
      />,
    );
    screen.getByRole("radio", { name: "Alpha" }).focus();
    // Held, as a person presses it: Radix checks the radio that gets focus while an arrow is down.
    await userEvent.keyboard("{ArrowRight>}");
    // Radix moves the roving focus on the next tick.
    await waitFor(() => expect(onValueChange).toHaveBeenCalledWith("b"));
  });
});

describe("PageHeader", () => {
  it("has the page's one h1, a description and actions", () => {
    render(
      <PageHeader
        title="Documents"
        description="What you have uploaded."
        actions={<Button>Upload</Button>}
      />,
    );
    screen.getByRole("heading", { level: 1, name: "Documents" });
    screen.getByText("What you have uploaded.");
    screen.getByRole("button", { name: "Upload" });
  });

  it("puts a short line above the title", () => {
    render(<PageHeader eyebrow="October 5, 2026" title="Your situation now" />);
    const title = screen.getByRole("heading", { level: 1 });
    const eyebrow = screen.getByText("October 5, 2026");
    expect(
      eyebrow.compareDocumentPosition(title) & Node.DOCUMENT_POSITION_FOLLOWING,
    ).toBeTruthy();
  });
});

describe("EmptyState", () => {
  it("says what's missing and offers the next step", () => {
    render(
      <EmptyState
        icon={FileText}
        title="No documents yet"
        description="Upload a decision to start."
        action={<Button>Upload</Button>}
      />,
    );
    screen.getByRole("heading", { name: "No documents yet" });
    screen.getByRole("button", { name: "Upload" });
  });
});

describe("StatTile", () => {
  it("names its value", () => {
    render(<StatTile label="Open deadlines" value="3" hint="Next in 5 days" />);
    screen.getByText("Open deadlines");
    screen.getByText("3");
    screen.getByText("Next in 5 days");
  });
});

describe("Skeleton", () => {
  it("is hidden from assistive technology", () => {
    const { container } = render(<Skeleton className="h-4 w-20" />);
    expect(container.firstElementChild?.getAttribute("aria-hidden")).toBe(
      "true",
    );
  });
});

describe("the shared components", () => {
  it("have no axe violations together", async () => {
    const { container } = render(
      <main>
        <PageHeader title="TEST" description="A page" />
        <Card>
          <CardHeader>
            <CardTitle>Card</CardTitle>
            <CardDescription>Description</CardDescription>
          </CardHeader>
          <CardContent>
            <Badge>New</Badge>
            <StatusChip tone="warning">Due soon</StatusChip>
            <StatTile label="Open" value="3" />
            <Skeleton className="h-4" />
          </CardContent>
        </Card>
        <SegmentedControl
          label="Letters"
          value="a"
          onValueChange={() => {}}
          options={[
            { value: "a", label: "Alpha" },
            { value: "b", label: "Beta" },
          ]}
        />
        <EmptyState icon={FileText} title="Nothing" description="Yet" />
        <Button pending>Saving</Button>
      </main>,
    );
    expect(await violations(container)).toEqual([]);
  });
});
