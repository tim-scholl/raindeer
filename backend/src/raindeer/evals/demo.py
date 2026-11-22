"""The showcase demo's readiness check and reset (task 9.4).

`just demo` runs `ready` once the API, the worker and the frontend have started: it waits until
the API answers `/health`, the frontend answers, and exactly one worker has a recent heartbeat,
then fetches the public pages once so the first click doesn't wait for Next to compile them.

`just demo-reset` runs `reset`: the story's test user deletes its account through the API's
`delete_account` command (AGENTS.md rule 2), so the next run starts at the landing page with an
empty case file. An absent case file is no error: the API registers the subject on first sight,
and the command deletes it again. Then the other demo users' files are seeded again through the
commands (task 9.8), as `seed` does before the demo starts: `eero.testi` with Aleksi's file after
months of use, `anna.testi` with Jari's, who receives social assistance, `iida.testi` with Iida's
file and her months of study grant (task 12.5).
"""

import argparse
import asyncio
import json
import sys
import time
import urllib.request
from collections.abc import Awaitable, Callable, Mapping, Sequence
from dataclasses import dataclass
from datetime import timedelta
from typing import Final
from urllib.error import HTTPError, URLError

from sqlalchemy import text
from sqlalchemy.ext.asyncio import AsyncConnection

from raindeer.config import get_settings
from raindeer.db.engine import create_engine
from raindeer.domain.ids import new_id
from raindeer.domain.kinds import Locale
from raindeer.evals.seed import PersonaError, realm_token, seed_dev
from raindeer.log import configure_logging

API_URL: Final = "http://127.0.0.1:8100"
WEB_URL: Final = "http://localhost:3100"
DEMO_USER: Final = "aino.testi"


@dataclass(frozen=True)
class SeededUser:
    """A demo user whose file `just demo` seeds and `just demo-reset` seeds again (task 9.8)."""

    persona: str
    # The email: Keycloak signs a user in by it whether the realm import named the user
    # (`eero.testi`) or the admin console did, which takes the email as the username.
    username: str
    late: bool = False
    locale: Locale | None = None
    # Also the persona's study grant months (task 12.5).
    study_aid: bool = False


SEEDED_USERS: Final = (
    # The third stage: a file in use for months (docs/showcase.md).
    SeededUser(persona="aleksi", username="eero.testi@example.com", late=True),
    # Social assistance paid, which Aleksi's documents can't show; in the demo's language.
    SeededUser(persona="jari", username="anna.testi@example.com", locale=Locale.EN),
    # A student whose study grant income limit is at risk (phase 12, D13); in the demo's language.
    SeededUser(persona="iida", username="iida.testi@example.com", locale=Locale.EN, study_aid=True),
)
# Procrastinate's workers write a heartbeat every 10 seconds by default.
HEARTBEAT_WITHIN: Final = timedelta(seconds=30)
# Pages a signed-out visit reaches; the proxy sends every other page to sign-in uncompiled.
WARM_PATHS: Final = ("/", "/auth/error", "/offline")

Check = Callable[[], Awaitable[str | None]]


class DemoError(Exception):
    """A reset or readiness failure, said in a line the recipe prints."""


async def wait_ready(
    checks: Mapping[str, Check],
    timeout: float,
    interval: float = 1.0,
    clock: Callable[[], float] = time.monotonic,
    sleep: Callable[[float], Awaitable[None]] = asyncio.sleep,
) -> dict[str, str]:
    """Run each check until it passes or `timeout` seconds have gone; a check returns None
    when ready, else its reason. Returns the checks still failing, with their last reason."""
    deadline = clock() + timeout
    pending = dict(checks)
    while True:
        failing: dict[str, str] = {}
        for name, check in pending.items():
            reason = await check()
            if reason is not None:
                failing[name] = reason
        pending = {name: pending[name] for name in failing}
        if not failing or clock() >= deadline:
            return failing
        await sleep(interval)


async def live_workers(connection: AsyncConnection, within: timedelta) -> int:
    """The Procrastinate workers whose last heartbeat is more recent than `within`."""
    result = await connection.execute(
        text("SELECT count(*) FROM procrastinate_workers WHERE last_heartbeat > now() - :within"),
        {"within": within},
    )
    return int(result.scalar_one())


def worker_reason(count: int) -> str | None:
    if count == 1:
        return None
    if count == 0:
        return "no worker with a recent heartbeat"
    # The demo's worker replays; another one (`just worker`) would take the agents' jobs live.
    return f"{count} workers on the queue: stop the other one (`just worker`)"


def http_status(url: str) -> int | None:
    """The status of a GET without following redirects; None if nothing answers."""

    class _NoRedirect(urllib.request.HTTPRedirectHandler):
        def redirect_request(self, *args: object, **kwargs: object) -> None:
            return None

    opener = urllib.request.build_opener(_NoRedirect)
    try:
        with opener.open(url, timeout=10) as response:
            return int(response.status)
    except HTTPError as error:
        return error.code
    except (URLError, OSError):
        return None


def _status_check(url: str, expected: int = 200) -> Check:
    async def check() -> str | None:
        found = await asyncio.to_thread(http_status, url)
        if found == expected:
            return None
        return f"{url} answered {found}" if found is not None else f"{url} doesn't answer"

    return check


def delete_account_request(api_url: str, token: str) -> urllib.request.Request:
    return urllib.request.Request(
        f"{api_url.rstrip('/')}/v1/commands/delete_account",
        data=json.dumps({"confirm": True}).encode(),
        method="POST",
        headers={
            "Authorization": f"Bearer {token}",
            "Content-Type": "application/json",
            "Idempotency-Key": str(new_id()),
        },
    )


async def ready(timeout: float, api_url: str, web_url: str) -> None:
    settings = get_settings()
    engine = create_engine(settings)

    async def worker() -> str | None:
        async with engine.connect() as connection:
            return worker_reason(await live_workers(connection, HEARTBEAT_WITHIN))

    try:
        failing = await wait_ready(
            {
                "api": _status_check(f"{api_url}/health"),
                "frontend": _status_check(f"{web_url}/auth/error"),
                "worker": worker,
            },
            timeout,
        )
    finally:
        await engine.dispose()
    if failing:
        raise DemoError("; ".join(f"{name}: {reason}" for name, reason in failing.items()))
    for path in WARM_PATHS:
        await asyncio.to_thread(http_status, f"{web_url}{path}")


def reset(username: str, api_url: str = API_URL) -> None:
    try:
        token = realm_token(get_settings(), username)
    except PersonaError as error:
        raise DemoError(str(error)) from None
    try:
        with urllib.request.urlopen(delete_account_request(api_url, token), timeout=30):
            pass
    except HTTPError as error:
        raise DemoError(f"delete_account answered HTTP {error.code}") from None
    except OSError:  # URLError, a timeout or a dropped connection
        raise DemoError(f"the API doesn't answer at {api_url}; is the stack running?") from None


def seed_user(user: SeededUser) -> None:
    asyncio.run(
        seed_dev(
            user.persona,
            user.username,
            late=user.late,
            locale=user.locale,
            study_aid=user.study_aid,
        )
    )


def seed_users(seed: Callable[[SeededUser], None] = seed_user) -> None:
    for user in SEEDED_USERS:
        try:
            seed(user)
        # PersonaError: Keycloak or the file; RuntimeError: the seed found the file unexpected.
        except (PersonaError, RuntimeError) as error:
            raise DemoError(f"seeding {user.username}: {error}") from None


def reset_demo(
    delete: Callable[[str], None] = reset,
    seed: Callable[[SeededUser], None] = seed_user,
) -> None:
    """The new user's file emptied, then the other demo users' seeded again."""
    delete(DEMO_USER)
    seed_users(seed)


def main(argv: Sequence[str]) -> int:
    parser = argparse.ArgumentParser(prog="demo", description=__doc__.splitlines()[0])
    commands = parser.add_subparsers(dest="command", required=True)
    ready_parser = commands.add_parser("ready", help="wait until the demo stack answers")
    ready_parser.add_argument("--timeout", type=float, default=180.0)
    # `just live` (task L.1) checks its own stack; the worker check reads the configured database.
    ready_parser.add_argument("--api-url", default=API_URL)
    ready_parser.add_argument("--web-url", default=WEB_URL)
    seeded = ", ".join(user.username for user in SEEDED_USERS)
    commands.add_parser("seed", help=f"seed {seeded} (task 9.8)")
    reset_parser = commands.add_parser(
        "reset", help=f"delete {DEMO_USER}'s case file through the API, seed {seeded} again"
    )
    # `just demo-reset` resets the live stack too (task L.2); the seed writes to the configured
    # database, which the recipe sets to the stack's own.
    reset_parser.add_argument("--api-url", default=API_URL)
    reset_parser.add_argument("--web-url", default=WEB_URL)
    args = parser.parse_args(argv)
    try:
        if args.command == "ready":
            asyncio.run(ready(args.timeout, args.api_url, args.web_url))
            print(f"demo ready: {args.web_url}")
        elif args.command == "seed":
            seed_users()
            print(f"demo seeded: {', '.join(user.username for user in SEEDED_USERS)}")
        else:
            reset_demo(delete=lambda username: reset(username, args.api_url))
            print(
                f"demo reset: {DEMO_USER}'s case file deleted, the others seeded again; "
                f"open {args.web_url} in a new private window"
            )
    except DemoError as error:
        print(f"demo: {error}", file=sys.stderr)
        return 1
    return 0


if __name__ == "__main__":
    configure_logging("WARNING")
    sys.exit(main(sys.argv[1:]))
