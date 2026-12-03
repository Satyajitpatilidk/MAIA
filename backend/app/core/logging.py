# --- app/core/logging.py: logging setup (module: core) ---
"""Basic structured-looking logging. Request/job IDs are added in later phases."""
import logging


def setup_logging(level: int = logging.INFO) -> None:
    """Configure the root logger once at startup."""
    # One line per event: time, level, logger name, message
    logging.basicConfig(
        level=level, format="%(asctime)s %(levelname)s %(name)s: %(message)s"
    )
