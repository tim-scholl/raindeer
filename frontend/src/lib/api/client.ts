import createClient from "openapi-fetch";

import type { paths } from "./schema";

/** The typed API client, through the BFF's proxy (`/api/v1/*` → the API's `/v1/*`, ADR-0026). */
export const api = createClient<paths>({ baseUrl: "/api" });

// The proxy answers 401 when the session is gone or its refresh failed: sign in again.
api.use({
  onResponse({ response }) {
    if (response.status === 401)
      // A full navigation: /auth/login is a route handler that redirects to Keycloak.
      // eslint-disable-next-line @next/next/no-location-assign-relative-destination
      location.assign(
        `/auth/login?returnTo=${encodeURIComponent(location.pathname + location.search)}`,
      );
  },
});
