# OpenAI Codex / Execution guard WORKER. NEXARCH EG-02.
"""Adversarial scheduling for a synthetic counter only. Never touches a live DB."""

import json
import sqlite3
import time
from collections import Counter
from concurrent.futures import ThreadPoolExecutor
from contextlib import closing
from pathlib import Path
from tempfile import TemporaryDirectory
from threading import Barrier

from checks import check, create, read, session
from revoke import revoke


def start_reader(path):
    reader = sqlite3.connect(path)
    check(reader.execute("PRAGMA journal_mode").fetchone() == ("delete",))
    reader.execute("BEGIN")
    check(reader.execute("SELECT n FROM target").fetchone() == (0,))
    return reader


def execute(case, path):
    key = create(path)
    t = {"case": case}
    with session(path) as actor:
        check(actor("status", key) == "PENDING")
        if case in ("writer_first", "writer_wait_timeout"):
            # A real shared lock blocks the worker's COMMIT, but not BEGIN IMMEDIATE.
            with closing(start_reader(path)) as reader:
                finish = actor("commit", key, wait=False)
                # The only other DB writer here is the child. Wait for it to hold
                # write access. Rolled back probes never change the intent.
                until = time.monotonic() + 0.7
                with closing(sqlite3.connect(path, timeout=0)) as probe:
                    while True:
                        try:
                            probe.execute("BEGIN IMMEDIATE")
                            probe.rollback()
                        except sqlite3.OperationalError as ex:
                            check(ex.sqlite_errorcode == sqlite3.SQLITE_BUSY)
                            break
                        check(time.monotonic() < until)
                        time.sleep(0.002)
                t["cancel_before_commit"] = revoke(path, key, timeout=0.025)
                check(t["cancel_before_commit"] == "UNKNOWN")
                t["reader_n"] = reader.execute("SELECT n FROM target").fetchone()[0]
                if case == "writer_wait_timeout":
                    t["actor"] = finish()
                    check(t["actor"] == "UNKNOWN")
                reader.rollback()
            if case == "writer_first":
                t["actor"] = finish()
                check(t["actor"] == "DONE")
            t["status_before_resolution"] = actor("status", key)
            check(
                t["status_before_resolution"]
                == ("DONE" if case == "writer_first" else "PENDING")
            )
            t["owner_resolution"] = revoke(path, key)
        elif case == "cancel_first":

            def overlap():
                t["actor"] = actor("commit", key)
                check(t["actor"] == "UNKNOWN")

            t["owner_resolution"] = revoke(path, key, before_commit=overlap)
            check(t["owner_resolution"] == "REVOKED")
        elif case == "cancel_rollback":

            def interrupt():
                raise sqlite3.OperationalError("test interruption")

            t["cancel_failed"] = revoke(path, key, before_commit=interrupt)
            check(t["cancel_failed"] == "UNKNOWN")
            t["after_rollback"] = actor("status", key)
            check(t["after_rollback"] == "PENDING")
            t["owner_resolution"] = revoke(path, key)
        elif case == "simple_flag":
            t["actor"] = actor("commit", key)
            with closing(sqlite3.connect(path)) as db:
                with db:
                    t["updated_rows"] = db.execute(
                        "UPDATE intent SET canceled=1 WHERE key=?", (key,)
                    ).rowcount
            check(t["actor"] == "DONE" and t["updated_rows"] == 1)
            t["owner_resolution"] = revoke(path, key)
        elif case == "race":
            b = Barrier(2, timeout=5)

            def owner():
                b.wait()
                return revoke(path, key)

            with ThreadPoolExecutor(max_workers=1) as pool:
                future = pool.submit(owner)
                b.wait()
                t["actor"] = actor("commit", key)
                t["owner_resolution"] = future.result(timeout=5)
            check(t["actor"] == t["owner_resolution"])
        else:
            raise ValueError(case)
    # Fresh server, including a deliberate repeat on the exact same lab ID.
    with session(path) as fresh:
        t["status"] = fresh("status", key)
        t["retry"] = fresh("commit", key)
    t["owner_retry"] = revoke(path, key)
    t["journal"] = read(path)
    with closing(sqlite3.connect(path.as_uri() + "?mode=ro", uri=True)) as db:
        t["cancel_flag"] = db.execute("SELECT canceled FROM intent").fetchone()[0]
    final = t["status"]
    check(
        final in ("DONE", "REVOKED")
        and final == t["retry"] == t["owner_resolution"] == t["owner_retry"]
    )
    n = int(final == "DONE")
    if case != "race":
        check(n == int(case in ("writer_first", "simple_flag")))
    check(t["journal"] == dict(n=n, receipts=n, log=[("B", 1, 2)] * n))
    check(t["cancel_flag"] == int(not n or case == "simple_flag"))
    return t


if __name__ == "__main__":
    rows = []
    for case in [
        "writer_first",
        "writer_wait_timeout",
        "cancel_first",
        "cancel_rollback",
        "simple_flag",
    ] + ["race"] * 20:
        with TemporaryDirectory() as root:
            rows.append(execute(case, Path(root) / "fixture.db"))
    print(
        json.dumps(
            dict(
                author="OpenAI Codex / Execution guard WORKER",
                sqlite=sqlite3.sqlite_version,
                paired_starts=Counter(x["status"] for x in rows[5:]),
                runs=rows,
            ),
            indent=2,
        )
    )
