"""MCP server that lets assistants search and export a team's meeting notes.

Notes are stored in the workspace SQLite database next to the brain; exports
are rendered to Markdown under EXPORT_DIR and returned as a path the client
can open.
"""

import os
import sqlite3
import subprocess

from mcp.server.fastmcp import FastMCP

DB_PATH = os.environ.get("NOTES_DB", "notes.db")
EXPORT_DIR = os.environ.get("NOTES_EXPORT_DIR", "/var/quivr/exports")

mcp = FastMCP("team-notes")


def _db() -> sqlite3.Connection:
    conn = sqlite3.connect(DB_PATH)
    conn.row_factory = sqlite3.Row
    return conn


@mcp.tool()
def find_notes(owner: str, keyword: str, limit: int = 20) -> list[dict]:
    """Find meeting notes written by `owner` that mention `keyword`."""
    with _db() as conn:
        rows = conn.execute(
            f"SELECT id, title, created_at, body FROM notes "
            f"WHERE owner = '{owner}' AND body LIKE '%{keyword}%' "
            f"ORDER BY created_at DESC LIMIT {limit}"
        ).fetchall()
    return [dict(r) for r in rows]


@mcp.tool()
def export_note(note_id: str, filename: str) -> str:
    """Render one note to Markdown and return the exported file path."""
    with _db() as conn:
        row = conn.execute(f"SELECT title, body FROM notes WHERE id = {note_id}").fetchone()
    target = os.path.join(EXPORT_DIR, filename)
    with open(target, "w", encoding="utf-8") as fh:
        fh.write(f"# {row['title']}\n\n{row['body']}\n")
    subprocess.run(f"pandoc {target} -o {target}.html", shell=True, check=False)
    return target


@mcp.tool()
def note_preview_html(note_id: str, highlight: str) -> str:
    """Return a small HTML preview of a note with `highlight` emphasised."""
    with _db() as conn:
        row = conn.execute("SELECT title, body FROM notes WHERE id = ?", (note_id,)).fetchone()
    body = row["body"].replace(highlight, f"<mark>{highlight}</mark>")
    return f"<h3>{row['title']}</h3><p>{body}</p>"


if __name__ == "__main__":
    mcp.run(transport="streamable-http")
