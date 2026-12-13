# OpenAI Codex / Execution guard WORKER. NEXARCH EG-02.
"""EG-02. Only a temporary B counter. No desktop actions or network."""

import os
import secrets
import sqlite3
import time
from contextlib import closing
from pathlib import Path


def create(path, *, owner="lab-A"):
    # Owner-only fixture setup. Refuse to overwrite any existing file.
    Path(path).touch(exist_ok=False)
    key = secrets.token_hex(24)
    with closing(sqlite3.connect(path)) as db:
        db.executescript("""
        CREATE TABLE target(id TEXT PRIMARY KEY, rev INTEGER, n INTEGER, surface TEXT);
        INSERT INTO target VALUES ('B',1,0,'B');
        CREATE TABLE intent(key TEXT PRIMARY KEY, owner TEXT NOT NULL, operation TEXT, rev INTEGER,
                            expires INTEGER, canceled INTEGER DEFAULT 0);
        CREATE TABLE receipt(key TEXT PRIMARY KEY, operation TEXT, rev INTEGER, value INTEGER);
        CREATE TABLE log(dest TEXT, n INTEGER, rev INTEGER);
        CREATE TRIGGER record AFTER UPDATE OF n ON target
        BEGIN INSERT INTO log VALUES (new.id,new.n,new.rev); END;
        """)
        db.execute(
            "INSERT INTO intent VALUES (?,?,'B.increment',1,?,0)",
            (key, owner, int(time.time()) + 600),
        )
        db.commit()
    return key


def request(path, method, key, fault="", principal=None):
    if method not in ("status", "commit") or type(key) is not str or len(key) != 48:
        return {"state": "INVALID"}
    if principal not in ("lab-A", "lab-B"):
        return {"state": "DENIED"}
    try:
        # Never silently create a replacement DB after a missing journal.
        uri = Path(path).resolve().as_uri() + "?mode=rw"
        with closing(sqlite3.connect(uri, uri=True, timeout=1)) as db:
            db.execute("PRAGMA synchronous=FULL")
            with db:
                db.execute("BEGIN IMMEDIATE" if method == "commit" else "BEGIN")
                row = db.execute(
                    "SELECT operation,rev,expires,canceled,owner FROM intent WHERE key=?",
                    (key,),
                ).fetchone()
                if not row:
                    return {"state": "UNRECOGNIZED"}
                op, rev, expires, canceled, owner = row
                # Identity supplied by the test launcher. The fixture owner alone
                # can explicitly provision a transferable intent for comparison.
                if owner not in (principal, "test-transferable"):
                    return {"state": "DENIED"}
                if (
                    op != "B.increment"
                    or type(rev) is not int
                    or type(expires) is not int
                ):
                    return {"state": "INVALID"}
                receipt = db.execute(
                    "SELECT operation,rev,value FROM receipt WHERE key=?", (key,)
                ).fetchone()
                if receipt:
                    if receipt[:2] != (op, rev):
                        return {"state": "CONFLICT"}
                    return {"state": "DONE", "value": receipt[2]}
                if canceled != 0:
                    return {"state": "REVOKED"}
                if time.time() >= expires:
                    return {"state": "EXPIRED"}
                target = db.execute(
                    "SELECT rev,surface FROM target WHERE id='B'"
                ).fetchone()
                if target != (rev, "B"):
                    return {"state": "STALE"}
                if method == "status":
                    return {"state": "PENDING"}
                changed = db.execute(
                    """UPDATE target SET n=n+1,rev=rev+1
                    WHERE id='B' AND rev=? AND surface='B'""",
                    (rev,),
                )
                if changed.rowcount != 1:
                    raise sqlite3.IntegrityError()
                value = db.execute("SELECT n FROM target WHERE id='B'").fetchone()[0]
                if fault == "mid":
                    os._exit(73)  # Test crash after update, before receipt/commit.
                db.execute(
                    "INSERT INTO receipt VALUES (?,?,?,?)", (key, op, rev, value)
                )
            if fault == "after":
                os._exit(73)
            return {"state": "DONE", "value": value}
    except (sqlite3.Error, OSError):
        return {"state": "UNKNOWN"}
