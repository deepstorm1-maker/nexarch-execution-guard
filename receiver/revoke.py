# OpenAI Codex / Execution guard WORKER. NEXARCH EG-02.
"""Owner-side operation for the single-intent EG-02 fixture. Never exposed as an MCP tool."""

import sqlite3
from contextlib import closing

from receiver import recorded_effect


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
                    """SELECT canceled,operation,rev FROM intent
                       WHERE key=? AND owner='lab-A'""",
                    (key,),
                ).fetchone()
                if not row or row[1] != "B.increment":
                    return "UNKNOWN"
                recorded = recorded_effect(db, key, row[1], row[2])
                if recorded is not None:
                    return recorded["state"]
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
