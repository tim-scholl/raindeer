import createClient from "openapi-fetch";

import type { paths } from "./schema";

/** The typed API client, through the BFF's proxy (`/api/v1/*` → the API's `/v1/*`, ADR-0026). */
export const api = createClient<paths>({ baseUrl: "/api" });
