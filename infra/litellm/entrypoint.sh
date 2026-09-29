#!/bin/sh
# Starts LiteLLM with the mounted config, adding the Langfuse callback only when both Langfuse keys
# are set. Without keys the callback falls back to printing every span, prompt text included, to the
# log (AGENTS rule 6), so it must not be in the config then.
# langfuse_otel, not langfuse: Langfuse v4 rejects the legacy ingestion API the langfuse callback uses.
set -eu

config=/app/config.yaml
if [ -n "${LANGFUSE_PUBLIC_KEY:-}" ] && [ -n "${LANGFUSE_SECRET_KEY:-}" ]; then
  python3 - <<'PY'
import yaml

with open("/app/config.yaml") as f:
    config = yaml.safe_load(f)
settings = config.get("litellm_settings") or {}
# LiteLLM accepts a single callback as a plain string; normalise to a list before appending.
callbacks = settings.get("callbacks") or []
if isinstance(callbacks, str):
    callbacks = [callbacks]
if "langfuse_otel" not in callbacks:
    callbacks.append("langfuse_otel")
settings["callbacks"] = callbacks
config["litellm_settings"] = settings
with open("/tmp/config.yaml", "w") as f:
    yaml.safe_dump(config, f, sort_keys=False)
PY
  config=/tmp/config.yaml
  echo "entrypoint: Langfuse tracing on (${LANGFUSE_HOST})"
else
  echo "entrypoint: Langfuse keys not set, tracing off"
fi

exec /app/docker/prod_entrypoint.sh --config "$config" "$@"
