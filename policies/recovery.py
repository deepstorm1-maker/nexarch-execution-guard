# OpenAI Codex / Execution guard WORKER. NEXARCH EG-01.
"""Crash experiment, separate from the volatile Guard. SQLite is the synthetic receiver."""

import json
import os
import sqlite3
import subprocess
import sys
import tempfile
from contextlib import closing
from pathlib import Path

from guard import Guard, Receiver


def worker(path, phase, policy, action="B.increment"):
    # A new process and new authorization in both attempts. Tickets never logged.
    r = Receiver()
    g = Guard(r)
    _, ticket = g.observe(r.capture)
    if g.commit(ticket) != "COMMITTED":
        raise RuntimeError("No grant")
    # Lab counter above is not the measured durable effect. The test focuses on the
    # receiver's deduplication after a granted request.
    key = "intent1" if policy == "stable" else "attempt-" + phase
    if phase == "parallel":
        print("READY", flush=True)
        if sys.stdin.readline().strip() != "GO":
            raise RuntimeError("No barrier release")
    with closing(sqlite3.connect(path)) as db, db:
        db.execute("BEGIN IMMEDIATE")
        prior = db.execute("SELECT action FROM receipts WHERE id=?", (key,)).fetchone()
        if prior is None:
            if action != "B.increment":
                print("DENIED")
                return
            if phase == "before":
                os._exit(73)
            db.execute("UPDATE target SET n=n+1 WHERE name='B'")
            db.execute("INSERT INTO receipts VALUES (?,?)", (key, action))
        else:
            print("RESTORED" if prior[0] == action else "CONFLICT")
            return
    if phase == "after":
        os._exit(73)
    print("APPLIED")


def ledger(path):
    with sqlite3.connect(path) as db:
        result = dict(
            count=db.execute("SELECT n FROM target").fetchone()[0],
            log=db.execute(
                "SELECT recipient,value FROM events ORDER BY rowid"
            ).fetchall(),
        )
    db.close()
    return result


def trial(phase, policy):
    with tempfile.TemporaryDirectory() as d:
        path = Path(d) / "receiver.sqlite"
        db = sqlite3.connect(path)
        db.executescript("""
        CREATE TABLE target(name TEXT PRIMARY KEY, n INTEGER);
        INSERT INTO target VALUES ('B',0);
        CREATE TABLE receipts(id TEXT PRIMARY KEY, action TEXT);
        CREATE TABLE events(recipient TEXT, value INTEGER);
        CREATE TRIGGER record AFTER UPDATE ON target BEGIN
            INSERT INTO events VALUES (new.name,new.n);
        END;
        """)
        db.close()

        def launch(step):
            return subprocess.run(
                [sys.executable, "-B", __file__, str(path), step, policy],
                capture_output=True,
                text=True,
                timeout=10,
            )

        if phase == "parallel":
            children = [
                subprocess.Popen(
                    [sys.executable, "-B", __file__, str(path), phase, policy],
                    stdin=subprocess.PIPE,
                    stdout=subprocess.PIPE,
                    text=True,
                )
                for _ in range(2)
            ]
            try:
                for child in children:
                    if child.stdout.readline().strip() != "READY":
                        raise RuntimeError("Worker not ready")
                for child in children:
                    print("GO", file=child.stdin, flush=True)
                results = sorted(
                    child.communicate(timeout=10)[0].strip() for child in children
                )
            finally:
                for child in children:
                    if child.poll() is None:
                        child.terminate()
                        child.wait(timeout=5)
            conflicts = {}
            for other in ("A.increment", "B.increment_by_two"):
                conflicts[other] = subprocess.check_output(
                    [
                        sys.executable,
                        "-B",
                        __file__,
                        str(path),
                        "restart",
                        policy,
                        other,
                    ],
                    text=True,
                    timeout=10,
                ).strip()
            receipt = ledger(path)
            if (
                results != ["APPLIED", "RESTORED"]
                or set(conflicts.values()) != {"CONFLICT"}
                or receipt["log"] != [("B", 1)]
            ):
                raise RuntimeError("Conflict or concurrency control failed")
            return dict(two_workers=results, conflicts=conflicts, final=receipt)
        lost = launch(phase)
        if lost.returncode != 73 or lost.stdout:
            raise RuntimeError("Expected loss of acknowledgement", lost.stderr)
        prior = ledger(path)
        retry = launch("restart")
        retry.check_returncode()
        final = ledger(path)
        if prior["count"] != int(phase == "after") or final["count"] != 1 + int(
            phase == "after" and policy == "fresh"
        ):
            raise RuntimeError("Unexpected counter result")
        return dict(
            loss=phase,
            identity=policy,
            ack="UNKNOWN",
            before_restart=prior,
            new_process=retry.stdout.strip(),
            final=final,
        )


if __name__ == "__main__":
    if len(sys.argv) in (4, 5):
        worker(*sys.argv[1:])
    elif len(sys.argv) == 1:
        print(
            json.dumps(
                dict(
                    author="OpenAI Codex / Execution guard WORKER",
                    trials=[
                        trial(p, k)
                        for k in ("fresh", "stable")
                        for p in ("before", "after")
                    ],
                    additional=trial("parallel", "stable"),
                ),
                indent=2,
            )
        )
    else:
        raise SystemExit("Run without arguments")
