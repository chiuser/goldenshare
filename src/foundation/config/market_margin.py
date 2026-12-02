from src.foundation.config.settings import Settings


def market_margin_enabled(settings: Settings) -> bool:
    return (
        "app_env" in settings.model_fields_set
        and settings.app_env.strip().lower() in {"dev", "local"}
    )
