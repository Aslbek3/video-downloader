import logging
from logging.handlers import RotatingFileHandler

import config

_downloads_logger: logging.Logger | None = None


def setup_logging() -> None:
    logging.basicConfig(
        format="%(asctime)s - %(name)s - %(levelname)s - %(message)s", level=logging.INFO
    )
    # httpx/aiogram polling loglarini kamaytirish — poster botlardagi kabi shovqin bo'lmasin
    logging.getLogger("httpx").setLevel(logging.WARNING)


def _get_downloads_logger() -> logging.Logger:
    global _downloads_logger
    if _downloads_logger is None:
        logger = logging.getLogger("downloads")
        logger.setLevel(logging.INFO)
        logger.propagate = False
        handler = RotatingFileHandler(
            config.DOWNLOADS_LOG_FILE, maxBytes=5 * 1024 * 1024, backupCount=3, encoding="utf-8"
        )
        handler.setFormatter(logging.Formatter("%(asctime)s\t%(message)s"))
        logger.addHandler(handler)
        _downloads_logger = logger
    return _downloads_logger


def log_attempt(user_id: int, url: str, quality: str, result: str) -> None:
    """Har bir yuklab olish urinishini logs/downloads.log ga yozadi."""
    _get_downloads_logger().info("user=%s quality=%s result=%s url=%s", user_id, quality, result, url)
