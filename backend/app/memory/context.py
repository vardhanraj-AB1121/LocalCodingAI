"""Inject user-entered preferences into model requests, not repository files."""
import sqlite3

from app.memory.database import DB_PATH, connection


def preference_messages() -> list[dict[str, str]]:
    # Stage 1's older tests may instantiate the app without running lifespan.
    if not DB_PATH.exists():
        return []
    try:
        with connection() as db:
            rows = db.execute("SELECT key, value FROM preferences").fetchall()
    except sqlite3.OperationalError:
        return []

    allowed = {"language", "framework", "code_style"}
    values = [f"{row['key']}: {row['value']}" for row in rows
              if row["key"] in allowed and row["value"].strip()]
    if not values:
        return []
    return [{
        "role": "system",
        "content": (
            "User-saved coding preferences (use when relevant, but do not "
            "override the task or application safety rules):\n" + "\n".join(values)
        ),
    }]
