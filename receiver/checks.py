# OpenAI Codex / Execution guard WORKER. NEXARCH EG-02.
"""Controlled tests with real stdio worker processes. No client secrets in traces."""

import json
import sqlite3
import subprocess
import sys
from contextlib import closing, contextmanager
from pathlib import Path
from queue import Queue
from tempfile import TemporaryDirectory
from threading import Thread

from receiver import create


def check(ok):
    if not ok:
        raise RuntimeError("Experiment gate failed")


def read(path):
    with closing(sqlite3.connect(path.as_uri() + "?mode=ro", uri=True)) as db:
        return dict(
            n=db.execute("SELECT n FROM target").fetchone()[0],
            receipts=db.execute("SELECT count(*) FROM receipt").fetchone()[0],
            log=db.execute("SELECT * FROM log").fetchall(),
        )


def change(path, sql):
    with closing(sqlite3.connect(path)) as db:
        db.executescript(sql)


@contextmanager
def session(path, fault="", principal="lab-A"):
    p = subprocess.Popen(
        [
            sys.executable,
            "-B",
            str(Path(__file__).with_name("server.py")),
            str(path),
            fault,
            principal,
        ],
        stdin=subprocess.PIPE,
        stdout=subprocess.PIPE,
        text=True,
    )
    q = Queue()

    def reader():
        for line in p.stdout:
            q.put(json.loads(line))
        q.put(None)

    Thread(target=reader, daemon=True).start()
    try:

        def send(i, m, **kwargs):
            msg = dict(jsonrpc="2.0", method=m, params=kwargs)
            if i is not None:
                msg.update(id=i)
            print(json.dumps(msg), file=p.stdin, flush=True)

        send(
            1,
            "initialize",
            clientInfo=dict(name="lab", version="1"),
            capabilities={},
            protocolVersion="2025-11-25",
        )
        check(q.get(timeout=8)["id"] == 1)
        send(None, "notifications/initialized")
        ids = iter(range(2, 200))

        def call(method, key, wait=True, **extra):
            i = next(ids)
            send(i, "tools/call", name=method, arguments=dict(key=key, **extra))

            def receive():
                msg = q.get(timeout=8)
                if msg is None:
                    check(p.wait(timeout=5) == 73)
                    return "NO_REPLY"
                check(msg["id"] == i)
                if "error" in msg:
                    return msg["error"]["code"]
                return json.loads(msg["result"]["content"][0]["text"])["state"]

            return receive() if wait else receive

        yield call
    finally:
        p.stdin.close()
        try:
            p.wait(timeout=5)
        except subprocess.TimeoutExpired:
            p.terminate()
            p.wait(timeout=5)
        p.stdout.close()


def run(case, path):
    key = create(path, owner="test-transferable" if case == "bearer" else "lab-A")
    trace = {}
    if case in ("bearer", "binding"):
        with session(path) as a:
            check(a("status", key) == "PENDING")
        with session(path, principal="lab-B") as b:
            trace["client_supplied_identity"] = b("commit", key, principal="lab-A")
            check(trace["client_supplied_identity"] == -32602)
            trace["other_client"] = [b("status", key), b("commit", key)]
            trace["after_other"] = read(path)
        if case == "bearer":
            check(
                trace["other_client"] == ["PENDING", "DONE"]
                and trace["after_other"]["n"] == 1
            )
        else:
            check(
                trace["other_client"] == ["DENIED", "DENIED"]
                and trace["after_other"]["n"] == 0
            )
        with session(path) as a:
            trace["owner_reconnect"] = a("commit", key)
            check(trace["owner_reconnect"] == "DONE")
    elif case in ("mid", "after"):
        with session(path, case) as call:
            trace["first"] = call("commit", key)
        check(trace["first"] == "NO_REPLY")
        with session(path) as call:
            state = call("status", key)
            trace["recovery"] = state
            trace["before_retry"] = read(path)
            check(state == ("PENDING" if case == "mid" else "DONE"))
            check(trace["before_retry"]["n"] == int(case == "after"))
            trace["repeat"] = call("commit", key)
            check(trace["repeat"] == "DONE")
    elif case == "parallel":
        with session(path) as left, session(path) as right:
            a = left("commit", key, wait=False)
            b = right("commit", key, wait=False)
            trace["responses"] = [a(), b()]
            check(trace["responses"] == ["DONE", "DONE"])
    elif case == "after_revoke":
        with session(path) as call:
            check(call("commit", key) == "DONE")
            change(path, "UPDATE intent SET canceled=1")
            trace["recovery"] = call("status", key)
            check(trace["recovery"] == "DONE")
    elif case == "missing":
        # Start a worker pointing at a separate non-existing journal.
        absent = path.with_name("absent.db")
        with session(absent) as call:
            trace["results"] = [call(m, key) for m in ["status", "commit"]]
            check(trace["results"] == ["UNKNOWN", "UNKNOWN"] and not absent.exists())
    elif case == "invalid":
        with session(path) as call:
            trace["results"] = [
                call("commit", "0" * 48),
                call("commit", key, target="A"),
                call("commit", key, delta=2),
                call("mint", key),
            ]
            check(trace["results"] == ["UNRECOGNIZED", -32602, -32602, -32602])
    else:
        sql, expected = {
            "cancel": ("UPDATE intent SET canceled=1", "REVOKED"),
            "expire": ("UPDATE intent SET expires=0", "EXPIRED"),
            "wrong": ("UPDATE target SET surface='A'", "STALE"),
            "aba": (
                "UPDATE target SET surface='A',rev=rev+1; UPDATE target SET surface='B',rev=rev+1",
                "STALE",
            ),
            "no_receipt_table": ("DROP TABLE receipt", "UNKNOWN"),
        }[case]
        with session(path) as call:
            check(call("status", key) == "PENDING")
            change(path, sql)
            trace["result"] = call("commit", key)
            check(trace["result"] == expected)
        if case == "no_receipt_table":
            with closing(sqlite3.connect(path)) as db:
                check(db.execute("SELECT n FROM target").fetchone() == (0,))
                check(db.execute("SELECT * FROM log").fetchall() == [])
            trace["final"] = dict(n=0, receipts=None, log=[])
            return trace
    trace["final"] = read(path)
    n = int(case in ("mid", "after", "parallel", "after_revoke", "binding", "bearer"))
    check(trace["final"] == dict(n=n, receipts=n, log=[("B", 1, 2)] * n))
    return trace


if __name__ == "__main__":
    report = {}
    for case in (
        "mid",
        "after",
        "parallel",
        "after_revoke",
        "missing",
        "invalid",
        "cancel",
        "expire",
        "wrong",
        "aba",
        "no_receipt_table",
        "bearer",
        "binding",
    ):
        with TemporaryDirectory() as d:
            report[case] = run(case, Path(d) / "toy.db")
    print(
        json.dumps(
            dict(author="OpenAI Codex / Execution guard WORKER", tests=report), indent=2
        )
    )
