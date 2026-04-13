from .base import BaseProvider


def _create_provider(provider_config: dict) -> BaseProvider:
    """Create a provider instance based on the 'type' field in config."""
    provider_type: str = provider_config.get("type", "").lower()

    if provider_type == "deepseek":
        from .deepseek import DeepSeekProvider
        return DeepSeekProvider(provider_config)
    elif provider_type == "qwen":
        from .qwen import QwenProvider
        return QwenProvider(provider_config)
    elif provider_type == "glm":
        from .glm import GLMProvider
        return GLMProvider(provider_config)
    elif provider_type == "spark":
        from .spark import SparkProvider
        return SparkProvider(provider_config)
    else:
        raise ValueError(
            f"Unknown provider type '{provider_type}'. "
            "Set 'type' in config to one of: deepseek, qwen, glm, spark"
        )


def get_provider(config: dict) -> BaseProvider:
    """Get the active provider based on config."""
    llm_config = config["llm"]
    active_model = llm_config["active_model"]
    providers = llm_config["providers"]

    if active_model not in providers:
        available = ", ".join(providers.keys())
        raise ValueError(
            f"active_model '{active_model}' not found in providers. Available: {available}"
        )

    return _create_provider(providers[active_model])


def get_provider_by_name(config: dict, model_name: str) -> BaseProvider:
    """Get a provider by its name key in config."""
    providers = config["llm"]["providers"]
    if model_name not in providers:
        available = ", ".join(providers.keys())
        raise ValueError(
            f"model '{model_name}' not found in providers. Available: {available}"
        )
    return _create_provider(providers[model_name])


def get_role_providers(config: dict) -> dict[str, BaseProvider]:
    """
    Create provider instances for each role defined in config.llm.roles.
    Falls back to active_model if roles are not configured.
    """
    llm_config = config["llm"]
    roles = llm_config.get("roles", {})
    active_model = llm_config["active_model"]

    result: dict[str, BaseProvider] = {}
    for role, model_name in roles.items():
        try:
            result[role] = get_provider_by_name(config, model_name)
        except Exception:
            # Fallback to active model if role model is not found
            result[role] = get_provider(config)

    # Ensure "chat" role always exists
    if "chat" not in result:
        result["chat"] = get_provider(config)

    return result
