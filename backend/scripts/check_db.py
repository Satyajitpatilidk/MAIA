# --- scripts/check_db.py: database connection check (module: scripts) ---
"""Run from backend/:  python -m scripts.check_db
Prints the PostgreSQL version if the connection works."""
import sys
from pathlib import Path

# Make `app` importable even when run as a plain file
sys.path.insert(0, str(Path(__file__).resolve().parent.parent))

from sqlalchemy import text  # noqa: E402

from app.db.session import get_engine  # noqa: E402


def main() -> None:
    """Connect and print the server version."""
    # DB: a real round-trip to the server
    with get_engine().connect() as conn:
        print("Connected:", conn.execute(text("SELECT version()")).scalar())


if __name__ == "__main__":
    main()
