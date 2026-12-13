# OpenAI Codex / Execution guard WORKER. NEXARCH EG-02.
"""Owner-side operation for the single-intent EG-02 fixture. Never exposed as an MCP tool."""

import sqlite3
from contextlib import closing


def revoke(path, key, *, timeout=1.0, before_commit=None):
    """Only the lab owner calls this. before_commit is a test barrier."""
    try:
        with closing(
            sqlite3.connect(
                path.resolve().as_uri() + "?mode=rw", uri=True, timeout=timeout
            )
        ) as db:
            with db:
                db.execute("BEGIN IMMEDIATE")
                row = db.execute(
                    """SELECT i.canceled,i.operation,i.rev,r.operation,r.rev
                                  FROM intent i LEFT JOIN receipt r ON r.key=i.key
                                  WHERE i.key=? AND i.owner='lab-A'""",
                    (key,),
                ).fetchone()
                if not row or row[1] != "B.increment":
                    return "UNKNOWN"
                if row[3] is not None:
                    return "DONE" if row[1:3] == row[3:] else "UNKNOWN"
                if row[0] == 0:
                    if (
                        db.execute(
                            "UPDATE intent SET canceled=1 WHERE key=? AND canceled=0",
                            (key,),
                        ).rowcount
                        != 1
                    ):
                        raise sqlite3.IntegrityError()
                    if before_commit is not None:
                        before_commit()
                elif row[0] != 1:
                    return "UNKNOWN"
            # Deliberately outside the transaction context: commit may fail.
            return "REVOKED"
    except sqlite3.Error:
        return "UNKNOWN"
