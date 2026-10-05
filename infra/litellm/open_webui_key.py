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


def request(
    base_url: str, method: str, path: str, token: str, body: dict[str, object] | None = None
) -> int:
    data = json.dumps(body).encode() if body is not None else None
    req = urllib.request.Request(
        base_url + path,
        method=method,
        data=data,
        headers={"Authorization": f"Bearer {token}", "Content-Type": "application/json"},
    )
    try:
        with urllib.request.urlopen(req, timeout=30) as response:
            status: int = response.status
            return status
    except urllib.error.HTTPError as error:
        return error.code
    except OSError as error:
        # Unreachable gateway, timeout or dropped connection (URLError is an OSError): fail with
        # the cause instead of a traceback.
        reason = getattr(error, "reason", error)
        sys.exit(f"open-webui-key: {method} {path} failed: {reason}")


def main() -> None:
    base_url = os.environ["LITELLM_URL"]
    master_key = os.environ["LITELLM_MASTER_KEY"]
    key = os.environ["OPEN_WEBUI_LITELLM_KEY"]
    if not key.startswith("sk-"):
        sys.exit("open-webui-key: OPEN_WEBUI_LITELLM_KEY must start with sk-")
    with open("/raindeer/config.yaml") as f:
        model_list = yaml.safe_load(f)["model_list"]
    # Explicit names: a key limited to "raindeer-*" can call the aliases, but /v1/models lists none.
    # An alias may have several deployments (load balancing), so names are deduplicated in order.
    names = [m["model_name"] for m in model_list if m["model_name"].startswith("raindeer-")]
    aliases = list(dict.fromkeys(names))
    body: dict[str, object] = {"key": key, "key_alias": "open-webui", "models": aliases}

    # Test the key itself: /key/info still answers for deleted keys.
    exists = request(base_url, "GET", "/v1/models", key) == 200
    action = "update" if exists else "generate"
    status = request(base_url, "POST", f"/key/{action}", master_key, body)
    if status != 200:
        sys.exit(f"open-webui-key: /key/{action} failed with HTTP {status}")
    print(f"open-webui-key: key {action}d for {len(aliases)} aliases")


if __name__ == "__main__":
    main()
