import logging

from app.core.config import Settings


def configure_logging(settings: Settings) -> None:
    """
    Dipanggil dari lifespan, bukan saat import — sama alasannya dengan Settings:
    level log bergantung pada config, dan config baru ada saat startup.
    """
    # TODO(phase-08): ganti dengan structured logging (JSON) + request id.
    logging.basicConfig(
        level=logging.DEBUG if settings.DEBUG else logging.INFO,
        format="%(asctime)s - %(name)s - %(levelname)s - %(message)s",
    )
