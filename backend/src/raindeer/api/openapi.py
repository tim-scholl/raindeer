"""Write the API's OpenAPI schema to backend/openapi.json (`just openapi`).

The app is built from throwaway settings and its lifespan never runs, so nothing connects to the
database or Keycloak and no real key is read. tests/test_openapi.py fails when the committed file
is stale.
"""

import base64
import json
import os
from pathlib import Path

from pydantic import SecretStr

from raindeer.api.app import create_app
from raindeer.config import Settings

OPENAPI_PATH = Path(__file__).resolve().parents[3] / "openapi.json"


def render_schema() -> str:
    settings = Settings(
        database_url=SecretStr("postgresql://openapi@localhost/openapi"),
        # Random each time: create_app checks it, but the schema never depends on it.
        master_key=SecretStr(base64.b64encode(os.urandom(32)).decode()),
        oidc_issuer="http://localhost/openapi",
    )
    schema = create_app(settings).openapi()
    return json.dumps(schema, indent=2, ensure_ascii=False) + "\n"


def main() -> None:
    OPENAPI_PATH.write_text(render_schema(), encoding="utf-8")


if __name__ == "__main__":
    main()
