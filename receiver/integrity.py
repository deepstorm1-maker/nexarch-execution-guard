# OpenAI Codex / Execution guard WORKER. NEXARCH EG-03.
"""Reply and storage controls for disposable single-intent databases only."""

import json
import sqlite3
from contextlib import closing
from pathlib import Path
from tempfile import TemporaryDirectory
from unittest.mock import patch

from checks import change, check, checked_reply, create, read, session, verify_done
from revoke import revoke


def reply(value=1, error=False):
    payload = {"state": "DONE", "value": value}
    return {
        "jsonrpc": "2.0",
        "id": 2,
        "result": {
            "content": [{"type": "text", "text": json.dumps(payload)}],
            "isError": error,
        },
    }


def expect_rejection(path, key, msg, expected):
    try:
        checked_reply(msg, 2, path, key)
    except RuntimeError as exc:
        check(str(exc) == expected, "Unexpected rejection reason")
    else:
        raise RuntimeError(f"Missed negative control ({expected})")


def replies(path):
    key = create(path)
    with session(path) as call:
        check(call("commit", key) == "DONE")
        check(call("commit", key) == "DONE")
    with session(path) as fresh:
        check(fresh("status", key) == "DONE")
        check(fresh("commit", key) == "DONE")
    check(read(path) == {"n": 1, "receipts": 1, "log": [("B", 1, 2)]})

    # Isolate the client assertion from receiver behavior with synthetic replies.
    check(checked_reply(reply(), 2, path, key) == "DONE")
    invalid = {
        "zero": (reply(value=0), "Invalid DONE value"),
        "boolean_value": (reply(value=True), "Invalid DONE value"),
        "error_flag": (reply(error=True), "Inconsistent isError"),
        "numeric_flag": (reply(error=0), "Inconsistent isError"),
    }
    for msg, reason in invalid.values():
        expect_rejection(path, key, msg, reason)
    return list(invalid)


def blocked_readback(path):
    """Block only the test client's read after a real DONE has arrived."""
    key = create(path)
    busy = []

    def behind_lock(db_path, reply_key, value):
        check((db_path, reply_key, value) == (path, key, 1))
        with closing(sqlite3.connect(path)) as blocker:
            check(blocker.execute("PRAGMA journal_mode").fetchone() == ("delete",))
            blocker.execute("BEGIN EXCLUSIVE")
            try:
                verify_done(db_path, reply_key, value, timeout=0)
            except sqlite3.OperationalError as exc:
                check(exc.sqlite_errorcode == sqlite3.SQLITE_BUSY)
                busy.append(exc.sqlite_errorname)
                raise

    # Insert a scheduling barrier. Neither the reply nor the SQL error is mocked.
    with session(path) as call, patch("checks.verify_done", behind_lock):
        outcome = call("commit", key)
    check(busy == ["SQLITE_BUSY"] and outcome == "UNKNOWN", "Unverified success")
    before = read(path)
    check(before == {"n": 1, "receipts": 1, "log": [("B", 1, 2)]})
    with session(path) as fresh:
        recovered = fresh("status", key)
        repeat = fresh("commit", key)
    check(recovered == repeat == "DONE" and read(path) == before)
    return [busy[0], outcome, recovered, repeat, before["n"]]


DAMAGE = {
    "lost_receipt": "DELETE FROM receipt",
    "wrong_key": "UPDATE receipt SET key='other'",
    "wrong_operation": "UPDATE receipt SET operation='other'",
    "wrong_revision": "UPDATE receipt SET rev=2",
    "wrong_value": "UPDATE receipt SET value=0",
    "lost_log": "DELETE FROM log",
    "wrong_counter": "UPDATE target SET n=0",
}


def snapshot(path):
    with closing(sqlite3.connect(path.as_uri() + "?mode=ro", uri=True)) as db:
        return [
            db.execute(f"SELECT * FROM {table}").fetchall()
            for table in ("intent", "target", "receipt", "log")
        ]


def damaged(path, name, sql):
    key = create(path)
    with session(path) as call:
        check(call("commit", key) == "DONE")
    # Artificial damage AFTER a successful commit, outside normal crash recovery.
    change(path, sql)
    before = snapshot(path)
    reason = (
        "Effect mismatch"
        if name in ("lost_log", "wrong_counter")
        else "Receipt mismatch"
    )
    expect_rejection(path, key, reply(), reason)
    check(revoke(path, key) == "UNKNOWN", name)
    check(snapshot(path) == before, "Revocation changed inconsistent data")
    with session(path) as fresh:
        check(fresh("status", key) == "UNKNOWN", name)
        check(fresh("commit", key) == "UNKNOWN", name)
    check(snapshot(path) == before, "Retry changed inconsistent data")


if __name__ == "__main__":
    with TemporaryDirectory() as root:
        base = Path(root)
        rejected = replies(base / "control.db")
        readback = blocked_readback(base / "readback.db")
        unknown = []
        for name, sql in DAMAGE.items():
            damaged(base / f"{name}.db", name, sql)
            unknown.append(name)
        path = base / "no_trigger.db"
        key = create(path)
        change(path, "DROP TRIGGER record")
        before = snapshot(path)
        with session(path) as call:
            check(call("commit", key) == "UNKNOWN", "Missing effect log")
        check(snapshot(path) == before, "Incomplete effect was committed")
    print(
        json.dumps(
            {
                "author": "OpenAI Codex / Execution guard WORKER",
                "rejected": rejected,
                "readback": readback,
                "unchanged": unknown,
                "missing_trigger": "rolled_back",
            },
            indent=2,
        )
    )
