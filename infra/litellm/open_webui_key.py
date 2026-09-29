"""Registers Open WebUI's LiteLLM virtual key, limited to the raindeer-* aliases in config.dev.yaml.

Runs as the one-shot compose service `open-webui-key` before Open WebUI starts, so the workbench
only ever holds this key, never the master key. Idempotent: an existing key gets its model list
refreshed, so new aliases reach Open WebUI on the next `just up-full`.
"""

import json
import os
import sys
import urllib.error
import urllib.request

import yaml

BASE_URL = os.environ["LITELLM_URL"]
MASTER_KEY = os.environ["LITELLM_MASTER_KEY"]
KEY = os.environ["OPEN_WEBUI_LITELLM_KEY"]


def request(method: str, path: str, token: str, body: dict | None = None) -> int:
    data = json.dumps(body).encode() if body is not None else None
    req = urllib.request.Request(
        BASE_URL + path,
        method=method,
        data=data,
        headers={"Authorization": f"Bearer {token}", "Content-Type": "application/json"},
    )
    try:
        with urllib.request.urlopen(req, timeout=30) as response:
            return response.status
    except urllib.error.HTTPError as error:
        return error.code


def main() -> None:
    if not KEY.startswith("sk-"):
        sys.exit("open-webui-key: OPEN_WEBUI_LITELLM_KEY must start with sk-")
    with open("/raindeer/config.yaml") as f:
        model_list = yaml.safe_load(f)["model_list"]
    # Explicit names: a key limited to "raindeer-*" can call the aliases, but /v1/models lists none.
    aliases = [m["model_name"] for m in model_list if m["model_name"].startswith("raindeer-")]
    body = {"key": KEY, "key_alias": "open-webui", "models": aliases}

    # Test the key itself: /key/info still answers for deleted keys.
    exists = request("GET", "/v1/models", KEY) == 200
    action = "update" if exists else "generate"
    status = request("POST", f"/key/{action}", MASTER_KEY, body)
    if status != 200:
        sys.exit(f"open-webui-key: /key/{action} failed with HTTP {status}")
    print(f"open-webui-key: key {action}d for {len(aliases)} aliases")


main()
