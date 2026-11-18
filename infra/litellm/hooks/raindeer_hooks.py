"""The gateway's own callbacks, registered by a mapping's `litellm_settings.callbacks` as
`raindeer_hooks.<instance>`; compose puts this directory on PYTHONPATH (task 9.2)."""

from typing import Any

# LiteLLM is installed in the gateway image only, not in the backend's environment.
from litellm.integrations.custom_logger import CustomLogger  # type: ignore[import-not-found]
from raindeer_schema import adapt_for_anthropic


class AnthropicSchemaHook(CustomLogger):  # type: ignore[misc]
    """Runs after the deployment is chosen, so `model` is the provider's model string."""

    async def async_pre_call_deployment_hook(
        self, kwargs: dict[str, Any], call_type: Any
    ) -> dict[str, Any] | None:
        return adapt_for_anthropic(kwargs)


anthropic_schema_hook = AnthropicSchemaHook()
