import { readFileSync } from "node:fs";
import { join } from "node:path";

import type { Catalog } from "./questions";

/** The onboarding catalog as `GET /v1/catalog` serves it; the backend keeps the file equal to it. */
export const catalog = JSON.parse(
  readFileSync(
    join(
      import.meta.dirname,
      "../../../../../docs/api/examples/onboarding-catalog.json",
    ),
    "utf8",
  ),
) as Catalog;
