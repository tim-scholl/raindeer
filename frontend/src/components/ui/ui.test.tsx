import { render, screen, waitFor } from "@testing-library/react";
import userEvent from "@testing-library/user-event";
import { FileText } from "lucide-react";
import { describe, expect, it, vi } from "vitest";

import { textsOver, violations } from "@/test-utils";

import { Badge } from "./badge";
import { Button } from "./button";
import {
  Card,
  CardContent,
  CardDescription,
  CardHead,
  CardHeader,
  CardTitle,
} from "./card";
import { EmptyState } from "./empty-state";
import { FilterChips } from "./filter-chips";
import { IconTile } from "./icon-tile";
import { PageHeader } from "./page-header";
import { SegmentedControl } from "./segmented-control";
import { Skeleton } from "./skeleton";
import { StatTile } from "./stat-tile";
import { StatusChip, type StatusTone } from "./status-chip";
import { StepCircle } from "./step-circle";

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

  it("takes its name from another element", () => {
    render(
      <>
        <span id="letters-name">Letters</span>
        <SegmentedControl
          labelledBy="letters-name"
          value="a"
          onValueChange={() => undefined}
          options={options}
        />
      </>,
    );
    expect(
      screen
        .getByRole("radiogroup", { name: "Letters" })
        .hasAttribute("aria-label"),
    ).toBe(false);
  });
});

describe("FilterChips", () => {
  const options = [
    { value: "all", label: "All", count: 3 },
    { value: "income", label: "Income", count: 2 },
  ];

  it("is a labelled radio group, each chip with its count, that reports the choice", async () => {
    const onValueChange = vi.fn();
    const { container } = render(
      <FilterChips
        label="Show documents"
        value="all"
        onValueChange={onValueChange}
        options={options}
      />,
    );
    screen.getByRole("radiogroup", { name: "Show documents" });
    expect(
      screen.getByRole("radio", { name: "All 3" }).getAttribute("aria-checked"),
    ).toBe("true");
    await userEvent.click(screen.getByRole("radio", { name: "Income 2" }));
    expect(onValueChange).toHaveBeenCalledWith("income");
    expect(await violations(container)).toEqual([]);
  });

  it("moves with the arrow keys", async () => {
    const onValueChange = vi.fn();
    render(
      <FilterChips
        label="Show documents"
        value="all"
        onValueChange={onValueChange}
        options={options}
      />,
    );
    screen.getByRole("radio", { name: "All 3" }).focus();
    await userEvent.keyboard("{ArrowRight>}");
    await waitFor(() => expect(onValueChange).toHaveBeenCalledWith("income"));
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

describe("StatTile's figure", () => {
  it("is the served value from the first frame and never another number", async () => {
    const { container } = render(
      <StatTile
        className="motion-enter"
        label="Expected each month"
        value={"1\u00a0506,55\u00a0€"}
        tone="brand"
      />,
    );
    expect(await textsOver(container.querySelector("dd")!)).toEqual([
      "1\u00a0506,55\u00a0€",
    ]);
  });

  it("takes the brand hue only through its token", () => {
    const { container } = render(
      <StatTile label="Open" value="3" tone="brand" />,
    );
    expect(container.querySelector("dd")?.className).toContain("text-figure");
  });
});

describe("Card", () => {
  it("has a head with a tracked line above the title and what stands beside it", () => {
    render(
      <Card>
        <CardHead
          icon={FileText}
          eyebrow="Kela"
          title="Housing allowance"
          aside={<a href="#all">All</a>}
        />
      </Card>,
    );
    screen.getByRole("heading", { level: 2, name: "Housing allowance" });
    screen.getByText("Kela");
    screen.getByRole("link", { name: "All" });
  });

  it("can take its title a level down", () => {
    render(<CardHead title="A row's card" level={3} />);
    screen.getByRole("heading", { level: 3, name: "A row's card" });
  });

  it("marks the one highlighted card", () => {
    const { container } = render(
      <>
        <Card highlighted>Next</Card>
        <Card>Other</Card>
      </>,
    );
    expect(container.querySelectorAll("[data-highlighted]")).toHaveLength(1);
  });
});

describe("IconTile and StepCircle", () => {
  it("are decoration: hidden from assistive technology", () => {
    const { container } = render(
      <>
        <IconTile icon={FileText} />
        <StepCircle number={2} state="next" />
      </>,
    );
    for (const element of container.children)
      expect(element.getAttribute("aria-hidden")).toBe("true");
  });

  it("show a step's number until it is done, then a check", () => {
    const { container } = render(
      <>
        <StepCircle number={1} state="done" />
        <StepCircle number={2} state="next" />
        <StepCircle number={3} state="later" />
      </>,
    );
    const [done, next, later] = container.children;
    expect(done.textContent).toBe("");
    expect(done.querySelector("svg")).not.toBeNull();
    expect(next.textContent).toBe("2");
    expect(later.textContent).toBe("3");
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
            <StatTile label="Open" value="3" icon={FileText} highlighted />
            <Skeleton className="h-4" />
          </CardContent>
        </Card>
        <Card highlighted>
          <CardHead icon={FileText} eyebrow="1 of 3 done" title="Next" />
          <CardContent>
            <StepCircle number={1} state="done" />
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
