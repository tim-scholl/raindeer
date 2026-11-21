import { act, screen, within } from "@testing-library/react";
import userEvent from "@testing-library/user-event";
import { beforeEach, describe, expect, it, vi } from "vitest";

import { sectionVersion } from "@/components/objects/fixtures";
import type { components } from "@/lib/api/schema";
import { renderIn, violations } from "@/test-utils";

import { SectionVersionSheet } from "./section-version-sheet";

type S = components["schemas"];

// openapi-fetch takes `globalThis.fetch` when the client is created, at import.
const fetchMock = vi.hoisted(() => {
  const mock = vi.fn<(request: Request) => Promise<Response>>();
  globalThis.fetch = mock as unknown as typeof fetch;
  return mock;
});

type Summary = S["SectionVersionSummary"];

const vid = (n: number) =>
  `019a3c10-0000-7000-8000-${String(n).padStart(12, "0")}`;

const summary = (
  n: number,
  validFrom: string,
  validTo: string | null,
  overrides: Partial<Summary> = {},
): Summary => ({
  id: vid(n),
  valid_from: validFrom,
  valid_to: validTo,
  temporary: false,
  repealed: false,
  validity_uncertain: false,
  superseded_at: null,
  ...overrides,
});

const run = (kind: S["DiffKind"], text: string): S["DiffRun"] => ({
  kind,
  text,
});

// What `/versions` lists for the sheet's own version (id 101): a wording of 2010, a corrected-away
// wording of 2015 that shares its day with the correction, the version shown (2015), a later one.
const own = summary(101, "2015-01-01", "2027-01-01");
const early = summary(100, "2010-01-01", "2015-01-01");
const replaced = summary(99, "2015-01-01", "2027-01-01", {
  superseded_at: "2015-02-01T00:00:00Z",
});
const later = summary(102, "2027-01-01", null);

const versionsOf = (versions: Summary[]): S["SectionVersions"] => ({
  statute_id: "938/2014",
  section_key: "34",
  label: "34 §",
  language: "fin",
  versions,
});

const diffOf = (
  against: Summary,
  newer: Summary = own,
): S["SectionVersionDiff"] => ({
  statute_id: "938/2014",
  section_key: "34",
  label: "34 §",
  language: "fin" as const,
  older: against,
  newer,
  heading: [run("equal", "Muutoksenhaku")],
  subsections: [
    {
      number: 1,
      change: "changed" as const,
      runs: [
        run("equal", "Päätökseen saa hakea "),
        run("delete", "kirjallisesti "),
        run("equal", "muutosta "),
        run("insert", "valittamalla "),
        run("equal", "(TEST)."),
      ],
    },
    {
      number: 2,
      change: "added" as const,
      runs: [run("insert", "Lisätty momentti (TEST).")],
    },
  ],
  changed: true,
});

type Routes = {
  versions?: S["SectionVersions"] | number;
  diff?: (against: string) => S["SectionVersionDiff"] | number;
  today?: string;
};

/** Answers each API path the sheet asks for; `diffs` lists the `against` ids it was asked. */
function serve(section: S["SectionVersionDetail"], routes: Routes) {
  const diffs: string[] = [];
  fetchMock.mockImplementation((request) => {
    const url = new URL(request.url);
    const path = url.pathname;
    if (path.endsWith("/v1/me"))
      return Promise.resolve(
        Response.json({ today: routes.today ?? "2026-11-11" }),
      );
    if (path.endsWith("/versions")) {
      const body = routes.versions ?? versionsOf([own]);
      return Promise.resolve(
        typeof body === "number"
          ? new Response(null, { status: body })
          : Response.json(body),
      );
    }
    if (path.endsWith("/diff")) {
      const against = url.searchParams.get("against")!;
      diffs.push(against);
      const body = routes.diff?.(against) ?? 500;
      return Promise.resolve(
        typeof body === "number"
          ? new Response(null, { status: body })
          : Response.json(body),
      );
    }
    return Promise.resolve(Response.json(section));
  });
  return diffs;
}

async function open(
  routes: Routes = {},
  {
    section = sectionVersion,
    locale = "en",
    asOf = "2026-11-01",
  }: {
    section?: S["SectionVersionDetail"];
    locale?: "en" | "fi" | "sv";
    asOf?: string | null;
  } = {},
) {
  const diffs = serve(section, routes);
  renderIn(
    locale,
    <SectionVersionSheet id={section.id} asOf={asOf ?? undefined}>
      <button type="button">34 §</button>
    </SectionVersionSheet>,
  );
  await userEvent.click(screen.getByRole("button", { name: "34 §" }));
  const dialog = await screen.findByRole("dialog", { name: /34 §, 938\/2014/ });
  await within(dialog).findByRole("heading", { name: "Muutoksenhaku" });
  return { dialog, diffs };
}

// The order `/versions` returns: first day, then id.
const byOrder = (a: Summary, b: Summary) =>
  a.valid_from.localeCompare(b.valid_from) || a.id.localeCompare(b.id);

describe("SectionVersionSheet", () => {
  beforeEach(() => {
    // Not an arrow returning the mock: Vitest would run a returned function as a teardown.
    fetchMock.mockReset();
  });

  it("puts the statute above the title and the section's text on its own ground", async () => {
    const { dialog } = await open();
    const header = dialog.querySelector('[data-slot="sheet-header"]')!;
    const statute = within(header as HTMLElement).getByText(
      "Laki yleisestä asumistuesta (TEST)",
    );
    // The cited text is Finnish whatever the UI's language.
    expect(statute.closest("[lang]")?.getAttribute("lang")).toBe("fi");
    const text = dialog.querySelector('[data-slot="section-text"]')!;
    expect(text.getAttribute("lang")).toBe("fi");
    expect(text.textContent).toContain("Päätökseen saa hakea muutosta (TEST).");
    expect(dialog.textContent).toContain("In force from January 1, 2015");
    expect(dialog.querySelectorAll('[data-slot="status-chip"]')).toHaveLength(
      0,
    );
    expect(await violations(document.body)).toEqual([]);
  });

  it("links to the statute's page on finlex.fi, not to the open data API", async () => {
    const { dialog } = await open();
    const href = within(dialog)
      .getByRole("link", { name: "Open in Finlex" })
      .getAttribute("href");
    expect(href).toBe("https://www.finlex.fi/fi/lainsaadanto/2014/938#sec_34");
    expect(href).not.toContain("opendata.finlex.fi");
    // finlex.fi shows only today's text, which may differ from the cited wording.
    expect(dialog.textContent).toContain(
      "Finlex shows the law as in force today.",
    );
  });

  it("shows each of the version's flags as a chip", async () => {
    const { dialog } = await open(
      {},
      {
        section: {
          ...sectionVersion,
          temporary: true,
          repealed: true,
          validity_uncertain: true,
          superseded_at: "2026-01-01T00:00:00Z",
          valid_to: "2026-01-01",
        },
      },
    );
    const chips = [...dialog.querySelectorAll('[data-slot="status-chip"]')].map(
      (chip) => chip.textContent,
    );
    expect(chips).toEqual([
      "Temporary",
      "Repealed",
      "Validity not confirmed",
      "A newer version exists",
    ]);
    expect(dialog.textContent).toContain(
      "In force from January 1, 2015, no longer in force from January 1, 2026",
    );
    expect(await violations(document.body)).toEqual([]);
  });
  describe("the law's changes", () => {
    const all = versionsOf([replaced, early, own, later].sort(byOrder));

    it("offers no comparison when the section has one version only", async () => {
      const { dialog, diffs } = await open({ versions: versionsOf([own]) });
      expect(within(dialog).queryByRole("combobox")).toBeNull();
      expect(within(dialog).queryByText(/Changes in the wording/)).toBeNull();
      expect(within(dialog).queryByRole("list")).toBeNull();
      expect(diffs).toEqual([]);
    });

    it("offers no comparison when every other version is a replaced wording", async () => {
      const { dialog, diffs } = await open({
        versions: versionsOf([replaced, own]),
      });
      expect(await within(dialog).findByRole("list")).toBeTruthy();
      expect(within(dialog).queryByRole("combobox")).toBeNull();
      expect(diffs).toEqual([]);
    });

    it("lists the versions with when each applies", async () => {
      const { dialog } = await open({
        versions: all,
        diff: () => diffOf(early),
      });
      const list = within(dialog).getByRole("list", {
        name: "Versions of this section",
      });
      const items = within(list)
        .getAllByRole("listitem")
        .map((item) => item.textContent);
      expect(items).toEqual([
        "In force from January 1, 2010, no longer in force from January 1, 2015",
        "In force from January 1, 2015, no longer in force from January 1, 2027A newer version exists",
        "In force from January 1, 2015, no longer in force from January 1, 2027Shown above",
        "In force from January 1, 2027",
      ]);
    });

    it("compares with the previous version by default, skipping a replaced wording", async () => {
      const { dialog, diffs } = await open({
        versions: all,
        diff: () => diffOf(early),
      });
      const region = await within(dialog).findByRole("region", {
        name: /Changes in the wording/,
      });
      // The replaced wording shares the shown version's first day; the one before it is compared.
      expect(diffs).toEqual([early.id]);
      expect(
        await within(region).findByText(
          /Changes from the version in force from January 1, 2010 to the version in force from January 1, 2015/,
        ),
      ).toBeTruthy();
      const select = within(region).getByRole("combobox", {
        name: "Compare with",
      });
      expect((select as HTMLSelectElement).value).toBe(early.id);
      const ins = [...region.querySelectorAll("ins")].map((e) => e.textContent);
      const del = [...region.querySelectorAll("del")].map((e) => e.textContent);
      expect(ins[0]).toContain("valittamalla");
      expect(del[0]).toContain("kirjallisesti");
      // Marked for screen readers as well as by underline and strike-through.
      expect(ins[0]).toContain("Added text:");
      expect(del[0]).toContain("Removed text:");
      expect(region.querySelector("ins")!.className).toContain("underline");
      expect(region.querySelector("del")!.className).toContain("line-through");
      // The cited wording is Finnish whatever the UI's language.
      expect(region.querySelector("[lang]")!.getAttribute("lang")).toBe("fi");
    });

    // 1412/1997 section 9 in Finnish: a permanent chain and a temporary wording that ties with one link.
    const p2020 = summary(1, "2020-01-01", "2023-01-01");
    const p2023 = summary(2, "2023-01-01", "2026-02-01");
    const t2023 = summary(3, "2023-01-01", "2024-01-01", { temporary: true });
    const p2026 = summary(4, "2026-02-01", null);
    const chain = versionsOf([p2020, p2023, t2023, p2026].sort(byOrder));

    it("compares the latest wording with the permanent one it took over from, not a temporary one that expired", async () => {
      const { dialog, diffs } = await open(
        { versions: chain, diff: () => diffOf(p2023, p2026) },
        { section: { ...sectionVersion, id: p2026.id } },
      );
      await within(dialog).findByText(/Changes from/);
      expect(diffs).toEqual([p2023.id]);
    });

    it("compares a temporary wording with the permanent one before it", async () => {
      const { dialog, diffs } = await open(
        { versions: chain, diff: () => diffOf(p2020, t2023) },
        { section: { ...sectionVersion, id: t2023.id } },
      );
      await within(dialog).findByText(/Changes from/);
      expect(diffs).toEqual([p2020.id]);
    });

    it("falls back to one in force the day before when no wording ends on the shown one's first day", async () => {
      // The temporary wording and the open one both cover 2022-12-31; the permanent one is chosen.
      const gap = versionsOf(
        [
          summary(1, "2020-01-01", null),
          summary(2, "2020-01-01", "2023-06-01", { temporary: true }),
          summary(3, "2023-01-01", null),
        ].sort(byOrder),
      );
      const { dialog, diffs } = await open(
        { versions: gap, diff: () => diffOf(early) },
        { section: { ...sectionVersion, id: vid(3) } },
      );
      await within(dialog).findByText(/Changes from/);
      expect(diffs).toEqual([vid(1)]);
    });

    it("prefers the wording that ended on the shown one's first day to one still in force that day before", async () => {
      const wordings = versionsOf(
        [
          summary(1, "2018-01-01", "2023-01-01"),
          summary(2, "2020-01-01", null),
          summary(3, "2023-01-01", null),
        ].sort(byOrder),
      );
      const { dialog, diffs } = await open(
        { versions: wordings, diff: () => diffOf(early) },
        { section: { ...sectionVersion, id: vid(3) } },
      );
      await within(dialog).findByText(/Changes from/);
      expect(diffs).toEqual([vid(1)]);
    });

    it("falls back to the latest earlier wording, a permanent one first, when none was in force the day before", async () => {
      const apart = versionsOf([
        summary(1, "2010-01-01", "2011-01-01"),
        summary(5, "2012-01-01", "2013-01-01"),
        summary(6, "2012-01-01", "2013-01-01", { temporary: true }),
        summary(3, "2023-01-01", null),
      ]);
      const { dialog, diffs } = await open(
        { versions: apart, diff: () => diffOf(early) },
        { section: { ...sectionVersion, id: vid(3) } },
      );
      await within(dialog).findByText(/Changes from/);
      expect(diffs).toEqual([vid(5)]);
    });

    it("names the permanent wording as the newer one when a temporary one starts the same day", async () => {
      const wordings = versionsOf(
        [
          summary(1, "2020-01-01", "2023-01-01"),
          summary(2, "2023-01-01", "2024-01-01", { temporary: true }),
          summary(3, "2023-01-01", null),
        ].sort(byOrder),
      );
      const { dialog, diffs } = await open(
        {
          versions: wordings,
          diff: () => diffOf(early, summary(3, "2023-01-01", null)),
        },
        { section: { ...sectionVersion, id: vid(1) }, asOf: "2022-06-01" },
      );
      await within(dialog).findByText(
        "A newer wording applies from January 1, 2023.",
      );
      await userEvent.click(
        within(dialog).getByRole("button", { name: "See what changed" }),
      );
      expect(diffs.at(-1)).toBe(vid(3));
    });

    it("names the UI's language on the screen-reader labels inside the law's text", async () => {
      const { dialog } = await open(
        { versions: all, diff: () => diffOf(early) },
        { locale: "sv" },
      );
      await within(dialog).findByRole("region");
      const label = dialog.querySelector("ins .sr-only")!;
      expect(label.getAttribute("lang")).toBe("sv");
      expect(label.closest("p")!.getAttribute("lang")).toBe("fi");
    });

    it("matches subsections by position and says so", async () => {
      const { dialog } = await open({
        versions: all,
        diff: () => diffOf(early),
      });
      const region = await within(dialog).findByRole("region", {
        name: /Changes in the wording/,
      });
      await within(region).findByText(/Changes from/);
      expect(region.textContent).toContain(
        "Subsections are compared by their position in the section.",
      );
      const subsections = [
        ...region.querySelectorAll('[data-slot="subsection-diff"]'),
      ].map((e) => e.querySelector("p")!.textContent);
      expect(subsections).toEqual(["Subsection 1Changed", "Subsection 2Added"]);
    });

    it("says when the two wordings read the same", async () => {
      const same: S["SectionVersionDiff"] = {
        ...diffOf(early),
        heading: [run("equal", "Muutoksenhaku")],
        subsections: [
          {
            number: 1,
            change: "unchanged",
            runs: [run("equal", "Päätökseen saa hakea muutosta (TEST).")],
          },
        ],
        changed: false,
      };
      const { dialog } = await open({ versions: all, diff: () => same });
      expect(
        await within(dialog).findByText(
          "The wording is the same in both versions.",
        ),
      ).toBeTruthy();
      expect(dialog.querySelector("ins, del")).toBeNull();
    });

    it("compares with any other version the reader picks, oldest to newest as the API returns it", async () => {
      const { dialog, diffs } = await open({
        versions: all,
        diff: (against) =>
          diffOf(
            against === later.id ? own : early,
            against === later.id ? later : own,
          ),
      });
      const select = await within(dialog).findByRole("combobox", {
        name: "Compare with",
      });
      const options = within(select)
        .getAllByRole("option")
        .map((o) => [(o as HTMLOptionElement).value, o.textContent]);
      // Every other version, the replaced wording too and marked; not the one shown.
      expect(options.map(([value]) => value)).toEqual([
        early.id,
        replaced.id,
        later.id,
      ]);
      expect(options[0]?.[1]).toContain("previous version");
      expect(options[1]?.[1]).toContain("A newer version exists");
      await userEvent.selectOptions(select, later.id);
      await within(dialog).findByText(
        /Changes from the version in force from January 1, 2015 to the version in force from January 1, 2027/,
      );
      expect(diffs).toEqual([early.id, later.id]);
    });

    it("names a newer wording after the cited day, and a link compares with it", async () => {
      const { dialog, diffs } = await open({
        versions: all,
        diff: (against) =>
          against === later.id ? diffOf(own, later) : diffOf(early),
      });
      const line = await within(dialog).findByText(
        "A newer wording applies from January 1, 2027.",
      );
      expect(line.textContent).not.toMatch(/mean|affect|your/i);
      await userEvent.click(
        within(dialog).getByRole("button", { name: "See what changed" }),
      );
      await within(dialog).findByText(
        /to the version in force from January 1, 2027/,
      );
      expect(diffs).toEqual([early.id, later.id]);
      expect(
        (
          within(dialog).getByRole("combobox", {
            name: "Compare with",
          }) as HTMLSelectElement
        ).value,
      ).toBe(later.id);
    });

    it("has no such line when no wording applies after the cited day", async () => {
      const { dialog } = await open(
        { versions: all, diff: () => diffOf(early) },
        { asOf: "2027-02-01" },
      );
      await within(dialog).findByRole("combobox", { name: "Compare with" });
      expect(within(dialog).queryByText(/A newer wording applies/)).toBeNull();
    });

    it("takes the day the server calls today when the section is cited for no day", async () => {
      const { dialog } = await open(
        { versions: all, diff: () => diffOf(early), today: "2026-11-11" },
        { asOf: null },
      );
      expect(
        await within(dialog).findByText(
          "A newer wording applies from January 1, 2027.",
        ),
      ).toBeTruthy();
    });

    it("does not call the shown version's own later correction a newer wording", async () => {
      // Shown is the last version: nothing is newer than it.
      const { dialog } = await open(
        {
          versions: versionsOf([early, summary(101, "2015-01-01", null)]),
          diff: () => diffOf(early),
        },
        { asOf: "2014-01-01" },
      );
      await within(dialog).findByRole("combobox", { name: "Compare with" });
      expect(within(dialog).queryByText(/A newer wording applies/)).toBeNull();
    });

    it("says when the comparison can't be loaded, and keeps the section's text", async () => {
      const { dialog } = await open({ versions: all, diff: () => 422 });
      expect(
        await within(dialog).findByText(
          "The comparison couldn't be loaded. Try again later.",
        ),
      ).toBeTruthy();
      expect(dialog.textContent).toContain(
        "Päätökseen saa hakea muutosta (TEST).",
      );
    });

    it("has no violations, with the comparison and the picker shown", async () => {
      const { dialog } = await open({
        versions: all,
        diff: () => diffOf(early),
      });
      await within(dialog).findByText(/Changes from/);
      expect(await violations(document.body)).toEqual([]);
    });

    it.each(["en", "fi", "sv"] as const)(
      "has no axe violation with the history and the diff at 1280 and 360 px in both themes, in %s",
      async (locale) => {
        // The sheet is a portal: axe runs over the whole body.
        const { dialog } = await open(
          { versions: all, diff: () => diffOf(early) },
          { locale },
        );
        await within(dialog).findByRole("region");
        await vi.waitFor(() =>
          expect(dialog.querySelector("ins")).not.toBeNull(),
        );
        const width = window.innerWidth;
        try {
          for (const theme of ["light", "dark"]) {
            document.documentElement.dataset.theme = theme;
            for (const size of [1280, 360]) {
              window.innerWidth = size;
              await act(async () => {
                window.dispatchEvent(new Event("resize"));
              });
              expect(await violations(document.body)).toEqual([]);
            }
          }
        } finally {
          window.innerWidth = width;
          delete document.documentElement.dataset.theme;
        }
      },
      30_000,
    );

    it.each(["fi", "sv"] as const)("reads in %s", async (locale) => {
      const { dialog } = await open(
        { versions: all, diff: () => diffOf(early) },
        { locale },
      );
      await within(dialog).findByRole("region");
      expect(dialog.querySelector("ins")!.textContent).toContain(
        locale === "fi" ? "Lisätty teksti:" : "Tillagd text:",
      );
      expect(await violations(document.body)).toEqual([]);
    });
  });
});
