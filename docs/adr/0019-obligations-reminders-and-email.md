# ADR-0019: Obligations, reminders and reminder email

- Status: Accepted
- Date: 2026-10-16 (accepted 2026-10-16)
- Amends: ADR-0008 (new commands), ADR-0010 (a service account reads users' email addresses),
  the plan's data model (notifications, users)

## Context

The plan's third flow: a periodic worker job scans deadlines and obligations, creates
notifications by lead time (14, 7, 3, 1 days) and sends them in-app and by email; Mailpit catches
the email locally. Phase 4 is done when reminders arrive at those lead times. The product concept
adds: always send email (or SMS) for any deadline under 7 days away.

What exists: `Obligation` (kind, RRULE recurrence, next due, source, status `active`/`ended`) and
`Notification` (object, channel, send at, sent at, status `scheduled`/`sent`/`cancelled`) as
models and tables; nothing creates either. ADR-0010 stores no claims, so the API doesn't know a
user's email address. CI runs Postgres only; Keycloak and SeaweedFS tests are skipped there by
pytest markers.

Owner decisions (2026-10-16, phase 4 planning):
- Obligations are created by a user command (an agent may propose); obligations derived from
  decisions or life events come in phase 6.
- Recurrence through `python-dateutil`'s `rrule` (already in `uv.lock` through botocore), as a
  direct dependency.
- Reminder email goes to the app user; the address is read from Keycloak when the email is sent
  (not stored in `users`).

## Decision

**Obligations.**
- `add_obligation` (user; agent `propose`, handled by the framework's default `agent_proposal`
  finding): kind, recurrence, first due date on or after today, optional source object (the
  user's own decision or document). It creates an `active` obligation whose `next_due` is the
  first occurrence. `end_obligation` (user only) sets it `ended` and cancels its reminders.
- Recurrence: a restricted RRULE accepted by the command and parsed by the engine
  (`engines/deadlines/recurrence.py`, `dateutil.rrule`): `FREQ=WEEKLY|MONTHLY`, `INTERVAL`,
  `BYDAY` (weekly) and `BYMONTHDAY` (monthly, 1–28 or -1); no `COUNT`, `UNTIL` or times. The engine
  is pure: occurrences are dates, computed from the first due date (stored as `dtstart` on the
  obligation) and today. Obligation dates aren't rolled to business days (no legal source
  for them yet).
- A daily job dispatches `advance_obligations` (system) per user: an obligation whose `next_due`
  has passed moves to its next occurrence and gets that occurrence's reminders. There is no
  per-occurrence "done" in phase 4.

**Reminder schedule.** `engines/deadlines/reminders.py`: for a due date and the current time,
the send times `due − 14, 7, 3, 1 days` at 09:00 Europe/Helsinki, stored in UTC; lead times
already past are skipped. Reminders are for **tracked** deadlines and **active** obligations
only; a proposed deadline waits for "Track" in the inbox. Each lead time gets one `in_app` and
one `email` notification (so every reminder under 7 days has an email). Notifications carry the
lead time (`lead_days`); a unique key on (user, object, channel, send time) makes scheduling
idempotent.
- Scheduled by the commands that change the object, in their transaction: `track_deadline`,
  `add_obligation`, `advance_obligations`. Cancelled (status `cancelled`) by `dismiss_deadline`,
  `complete_deadline`, `mark_deadlines_missed` and `end_obligation`. A shared helper in
  `commands/_reminders.py` does both.

**Sending.**
- A worker job every minute finds notifications `scheduled` with `send_at` ≤ now, across users
  (a read of ids only, like the intake sweeper), and queues one `send_notification` job per
  notification (queueing lock per id).
- `in_app`: the system command `mark_notification_sent` sets it `sent`; `/v1/now` lists sent
  in-app reminders whose object is still open (tracked deadline, active obligation).
- `email`: the job looks up the address, renders the email, sends it over SMTP, then dispatches
  `mark_notification_sent`. Delivery is at least once: a crash between sending and marking can
  send a second copy, which is better than a lost deadline warning. If the user has no verified
  address or has turned email reminders off, the job dispatches `cancel_notification` with a
  reason code (logged, not stored). An unreachable Keycloak or SMTP server is retried by the job
  (about 15 minutes), then left `scheduled` for the next scan.
- SMTP through the standard library (`smtplib` in a worker thread, `email.message`): no new
  dependency. Settings `RAINDEER_SMTP_HOST`, `RAINDEER_SMTP_PORT`, `RAINDEER_SMTP_FROM`
  (Mailpit on 1025 in dev); TLS and authentication settings wait for a real provider (staging).
- A preference `email_reminders` (default on) on `users`, set with `update_preferences`.

**Email address from Keycloak.**
- A confidential realm client `raindeer-notifier` with a service account holding only
  `realm-management` `view-users`; its secret in `.env` (`RAINDEER_NOTIFIER_CLIENT_SECRET`). The
  worker gets a client-credentials token and reads the user by Keycloak id
  (`GET /admin/realms/{realm}/users/{users.keycloak_sub}`). Only `email` and `emailVerified` are
  read; an unverified address isn't used.
- The address lives only in the job's memory for the send; it is never stored, logged, put in a
  job argument or traced. The API never holds this client's secret (only the worker does).
- An `EmailDirectory` protocol with the Keycloak implementation and an in-memory fake for tests.

**Email content.** Rendered by the backend from fixed templates per locale (`fi`, `sv`, `en`,
from `users.locale`, Finnish by default) in `notifications/templates/`: the kind of deadline or
obligation, its due date, how many days are left and a link to the app. No authority, benefit,
amount, name or document detail: email leaves the local environment once a real provider is
used (AGENTS.md rule 6), and a reminder only needs to bring the user back to the app. These
strings are backend templates, not the frontend i18n files; their wording is part of the owner
review.

**Tests.** CI gains a Mailpit service container (no secret), so the reminder test reads the
messages from Mailpit's API in CI as well as locally; a `mailpit` pytest marker skips when it
isn't reachable, like `keycloak`. The Keycloak directory is tested against the dev realm locally
(`keycloak` marker) and faked elsewhere.

## Consequences

Reminders depend on the worker running and on Keycloak at send time; a Keycloak outage delays
email but not in-app reminders. No email address sits in the case file, so export and deletion
need no change for it, and deleting the Keycloak user removes the address. At-least-once sending
can duplicate an email. The Keycloak service account can read every user's profile in the realm;
its secret is the worker's alone and is rotated with the other `.env` values. SMS and push stay
out (later, with a provider). Obligations created by the user carry no legal source; derived ones
(phase 6) will.

## Alternatives considered

- Storing the email address encrypted in `users`: no Keycloak call at send time, but a second
  copy of personal data to keep in sync, export and delete (owner chose the lookup, option A).
- Address from the access token at sign-in: only fresh while the user is active; reminders matter
  most when they aren't.
- `aiosmtplib`: async, but a dependency for one call a minute; a thread suffices.
- Reminders for proposed deadlines too: the user hasn't confirmed the date; the inbox card is
  the prompt.
- One periodic job that sends inline: a slow SMTP server would hold every user's reminders;
  per-notification jobs retry independently.
- Own RRULE subset: no dependency, but more code to get right than the restricted parser around
  `dateutil`.
