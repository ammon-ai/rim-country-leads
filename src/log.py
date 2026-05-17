"""Terse logging: pretty console (Rich) + rolling file at logs/<name>.log."""
from __future__ import annotations

import logging
from functools import lru_cache

from rich.console import Console
from rich.logging import RichHandler

from src.config import LOG_DIR

console = Console()


@lru_cache(maxsize=None)
def get_logger(name: str = "ingest") -> logging.Logger:
    logger = logging.getLogger(name)
    if logger.handlers:
        return logger
    logger.setLevel(logging.INFO)

    file_h = logging.FileHandler(LOG_DIR / f"{name}.log")
    file_h.setFormatter(logging.Formatter("%(asctime)s %(levelname)s %(message)s",
                                           datefmt="%Y-%m-%d %H:%M:%S"))
    logger.addHandler(file_h)

    rich_h = RichHandler(console=console, show_path=False, markup=True,
                         rich_tracebacks=True)
    rich_h.setFormatter(logging.Formatter("%(message)s"))
    logger.addHandler(rich_h)

    logger.propagate = False
    return logger
