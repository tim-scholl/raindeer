"""Fixtures for the notification tests: the Mailpit API, skipped when it isn't reachable.

`RAINDEER_TEST_MAILPIT_URL` points at Mailpit's web port (default http://localhost:8025, as in
`just up`). CI sets `RAINDEER_REQUIRE_MAILPIT=1`, so an unreachable Mailpit fails there instead
of skipping the test the phase depends on.
"""

import os

import httpx
import pytest


@pytest.fixture
async def mailpit() -> str:
    """Mailpit's base URL, or skip (fail in CI) when it doesn't answer."""
    url = os.environ.get("RAINDEER_TEST_MAILPIT_URL") or "http://localhost:8025"
    try:
        async with httpx.AsyncClient(timeout=3) as client:
            response = await client.get(f"{url}/api/v1/info")
        reachable = response.status_code == 200
    except httpx.HTTPError:
        reachable = False
    if not reachable:
        message = f"Mailpit is not reachable at {url} (just up)"
        if os.environ.get("RAINDEER_REQUIRE_MAILPIT") == "1":
            pytest.fail(message)
        pytest.skip(message)
    return url
