"""Print an access token for a test user of the dev realm: `just token aino.testi`.

Dev realm only: it uses the `raindeer-dev` client's password grant (ADR-0010). The password is
KEYCLOAK_TEST_USER_PASSWORD from infra/compose/.env and is never printed. Only the access token
goes to stdout, so `TOKEN=$(just token aino.testi)` works.
"""

import json
import os
import sys
import urllib.parse
import urllib.request
from urllib.error import HTTPError, URLError

DEFAULT_ISSUER = "http://localhost:8080/realms/raindeer"
CLIENT_ID = "raindeer-dev"


def main(argv: list[str]) -> int:
    if len(argv) != 2:
        print("usage: dev_token.py <username>", file=sys.stderr)
        return 2
    password = os.environ.get("KEYCLOAK_TEST_USER_PASSWORD")
    if not password:
        print("KEYCLOAK_TEST_USER_PASSWORD is not set (infra/compose/.env)", file=sys.stderr)
        return 1
    issuer = os.environ.get("RAINDEER_OIDC_ISSUER") or DEFAULT_ISSUER
    form = {
        "grant_type": "password",
        "client_id": CLIENT_ID,
        "username": argv[1],
        "password": password,
    }
    request = urllib.request.Request(
        f"{issuer}/protocol/openid-connect/token",
        data=urllib.parse.urlencode(form).encode(),
    )
    try:
        with urllib.request.urlopen(request, timeout=10) as response:
            body = json.load(response)
    except HTTPError as error:
        # Keycloak's error code (e.g. invalid_grant) names the problem without echoing input.
        try:
            code = json.load(error).get("error", "unknown")
        except (ValueError, AttributeError):
            code = "unknown"
        print(f"Keycloak refused the request: HTTP {error.code}, {code}", file=sys.stderr)
        return 1
    except URLError as error:
        print(
            f"Keycloak is not reachable at {issuer} ({error.reason}); run `just up`",
            file=sys.stderr,
        )
        return 1
    print(body["access_token"])
    return 0


if __name__ == "__main__":
    sys.exit(main(sys.argv))
