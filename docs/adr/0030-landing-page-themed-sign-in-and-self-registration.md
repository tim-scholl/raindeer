# ADR-0030: Public landing page, themed Keycloak sign-in and self-registration

- Status: Accepted 2026-11-13 (the directions are the owner's, 2026-11-11: Keycloak stays, with a
  custom look; self-registration on; the wording accepted by the owner with task 10.9's plan,
  which also settled the landing page's pictures: cards with the TEST persona's values, marked
  "Example")
- Date: 2026-11-11

## Context

ADR-0026 sends every signed-out page visit straight to Keycloak (`frontend/src/proxy.ts`), and
`/` redirects to `/now`. A visitor therefore never sees rAIndeer before signing in: the first
screen is Keycloak's stock login page under the realm name "rAIndeer (dev)". The realm has
`registrationAllowed: false`; its two users come from the realm file.

The owner's UI review (2026-11-11) asks for a landing page in the brand design that shows what
rAIndeer does and leads to sign-in, a sign-in page that no longer looks like Keycloak, and a
journey that can be demonstrated from sign-up on. The project isn't deployed (re-plan
2026-10-28): every stack is local and holds synthetic data only.

What already holds and stays: the authorization code flow with PKCE as the confidential client
`raindeer-web`, the encrypted session cookie, tokens never in browser JavaScript (ADR-0026);
the API registers a user on the first request with a new `keycloak_sub` (ADR-0010), so a
Keycloak account is all a new user needs.

## Decision

**Landing page.**
- `/` is a public page in the Next.js app, outside the `(app)` shell: what rAIndeer does (reads
  documents, explains decisions, tracks deadlines, simulates changes, prepares drafts), the deal
  (it never signs in anywhere or sends anything for the user), how it starts, the language
  switch (fi, sv, en) and two actions, "Sign in" and "Create an account".
- The proxy's matcher lets `/` through. A visitor with a valid session cookie is redirected from
  `/` to `/now`, as today. Every other page keeps the redirect to `/auth/login` with `returnTo`.
- Sign-out and account deletion end on the landing page (the existing
  `post_logout_redirect_uri`, the app's origin).
- The page shows no amount, date or deadline of its own. Where it pictures the product, the
  cards are marked as an example and take their values from the synthetic TEST persona
  (`evals/fixtures`), the same ones the seed writes; nothing on it is model output (AGENTS.md
  rule 1) and nothing is real data (rule 5).
- Its texts live in the i18n files like any other; the locale comes from the existing cookie,
  the browser's language before one exists.

**Sign-in.**
- Keycloak stays the identity provider and keeps serving the credential pages. They get a
  custom login theme, `raindeer`, kept in `infra/keycloak/themes/raindeer/login/`, mounted
  read-only into the Keycloak container and set as the realm's `loginTheme`. It covers the
  pages of the `login` theme type the journey reaches: sign-in, registration, the logout
  confirmation, error and info pages.
- The theme carries the design tokens of ADR-0031 (both colour themes, by
  `prefers-color-scheme`: Keycloak can't read the app's theme cookie), the logo and the
  typefaces, and its texts in fi, sv and en; the realm enables those three locales. It extends
  a Keycloak parent theme rather than replacing the templates wholesale, so a Keycloak upgrade
  keeps working forms. Task 10.10 confirms the mechanics against the documentation of the
  pinned Keycloak version before it writes anything.
- The fonts are served from the theme's own resources: the Keycloak pages load nothing from
  the app's origin or from a third party.
- The realm's `displayName` becomes "rAIndeer".
- Keycloak's account console (linked from Settings after deleting the account) keeps its stock
  look; it is another theme type and outside the journey.

**Self-registration.**
- `registrationAllowed: true`. The registration form asks for an email address, which is the
  username (`registrationEmailAsUsername`), a name and a password. No email verification and no
  password reset: the stack sends mail only to Mailpit.
- "Create an account" on the landing page goes to `/auth/login?register=1`, which starts the
  same authorization code flow with Keycloak's registration page first; the callback, the deal
  screen and onboarding follow as for any first sign-in.
- The registration page says that this is a demonstration environment and asks for made-up
  details. The two realm users stay, for the tests.
- This holds for local stacks only. A deployed environment would need email verification, a
  password policy, bot protection and the DPIA's view on account data; that is a new decision.

## Consequences

- A visitor sees the product before any credential form, and the whole journey from sign-up can
  be shown.
- The sign-in pages are still Keycloak's markup under our styles. The end-to-end tests find the
  fields by label; with the email as the username, the label and the specs change together.
- The realm file is imported only when the realm doesn't exist. After task 10.10 the owner
  deletes the realm and recreates Keycloak (the procedure of task 4.8), or sets the theme, the
  locales and registration in the admin console.
- A theme is tied to Keycloak's template structure: an image upgrade means a look at the
  themed pages. The Playwright sign-in and sign-up stories catch a broken form.
- A second public route. It serves no user data and calls no API; the proxy's rule for every
  other route is unchanged.
- Registration on a local stack lets a presenter type real details by mistake. The notice on
  the page and the synthetic-data rule are the guard; the stack stays unreachable from outside.

## Alternatives considered

- An own sign-in form in the Next.js app, sending the password to Keycloak (direct access
  grant): the password would pass through the app, against ADR-0026, and the grant is on its
  way out of OAuth.
- Replacing Keycloak's templates entirely (a full custom theme or a separate login app): the
  most control and the most to maintain on every upgrade, for one sign-in form.
- The landing page as a static site of its own: a second build and a second place for the
  design tokens and the texts.
- Keeping accounts hand-made in the realm file: the demo would start after the most ordinary
  first step of any user.
