# /plugins/Cabal/cabal/logging_setup.py

"""Shared logging setup for the Cabal apps.

All per-app modules ("Spectacle", "Syncroth", "Vanguard") share one plain
logger name, so the factory must register handlers on exactly that name.
"""

import logging
import logging.handlers
import os

LOG_DIR_DEFAULT = "/tmp/cabal-logs"


def setup_cabal_logger(app_name: str, log_dir: str | None = None) -> logging.Logger:
    logger = logging.getLogger(app_name)
    if not logger.handlers:
        log_dir = log_dir or os.environ.get("CABAL_LOG_DIR", LOG_DIR_DEFAULT)
        os.makedirs(log_dir, exist_ok=True)
        handler = logging.handlers.RotatingFileHandler(
            os.path.join(log_dir, f"{app_name}.log"), maxBytes=5_000_000, backupCount=3
        )
        handler.setFormatter(
            logging.Formatter("%(asctime)s %(levelname)s %(name)s: %(message)s")
        )
        logger.addHandler(handler)
    logger.setLevel(logging.INFO)
    return logger
