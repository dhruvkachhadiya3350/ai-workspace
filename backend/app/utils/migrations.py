"""CLI helper to apply database/schema SQL migrations idempotently."""

from __future__ import annotations

from app.utils.db import apply_schema_migrations


def main() -> int:
    applied = apply_schema_migrations()
    print("Applied schema scripts:", ", ".join(applied))
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
