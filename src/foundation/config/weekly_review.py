from src.foundation.config.settings import Settings


def weekly_review_enabled(settings: Settings) -> bool:
    return (
        "app_env" in settings.model_fields_set
        and settings.app_env.strip().lower() in {"dev", "local"}
    )
