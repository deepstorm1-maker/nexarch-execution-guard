# OpenAI Codex / Execution guard WORKER. NEXARCH EG-02.
"""Opt-in local Codex app-server round trip. No model turn, persistent setup or UI."""

import json
import sqlite3
import sys
from pathlib import Path
from queue import Queue
from shutil import which
from subprocess import DEVNULL, PIPE, Popen, TimeoutExpired, check_output
from tempfile import TemporaryDirectory
from threading import Thread

from receiver import create


def probe(db, key):
    codex = which("codex")
    if not codex:
        raise RuntimeError("Codex CLI required")
    root = Path(__file__).resolve().parent
    q = Queue()
    name = "nexarch_lab"
    config = (
        "mcp_servers.nexarch_lab={command="
        + json.dumps(sys.executable, ensure_ascii=False)
        + ',args=["-B",'
        + json.dumps(str(root / "server.py"), ensure_ascii=False)
        + ","
        + json.dumps(str(db), ensure_ascii=False)
        + ',"normal","lab-A"],required=true,enabled_tools=["status","commit"]}'
    )
    version = check_output([codex, "--version"], text=True).strip()
    p = Popen(
        [codex, "app-server", "--stdio", "-c", config],
        stdin=PIPE,
        stdout=PIPE,
        stderr=DEVNULL,
        text=True,
        encoding="utf-8",
        cwd=root,
    )

    def reader():
        for line in p.stdout:
            q.put(json.loads(line))
        q.put(None)

    Thread(target=reader, daemon=True).start()

    def rpc(i, method, **params):
        msg = dict(method=method, params=params)
        if i is not None:
            msg["id"] = i
        print(json.dumps(msg), file=p.stdin, flush=True)
        while i is not None:
            obj = q.get(timeout=30)
            if obj is None:
                raise RuntimeError("App-server closed")
            if "id" in obj and "method" in obj:
                raise RuntimeError("Server request received, stopping without approval")
            if obj.get("id") == i:
                if "error" in obj:
                    raise RuntimeError(method, str(obj["error"])[:280])
                return obj["result"]

    try:
        rpc(
            1,
            "initialize",
            clientInfo=dict(name="nexarch_lab", title="EG-02", version="0.1.0"),
        )
        rpc(None, "initialized")
        thread = rpc(
            2, "thread/start", ephemeral=True, sandbox="read-only", cwd=str(root)
        )["thread"]["id"]
        status = rpc(
            3,
            "mcpServerStatus/list",
            threadId=thread,
            serverName=name,
            detail="toolsAndAuthOnly",
        )
        (row,) = [v for v in status["data"] if v["name"] == name]
        names = sorted(v["name"] for v in row["tools"].values())
        if names != ["commit", "status"]:
            raise RuntimeError("Unexpected tool set", names)

        def call(i, tool, **args):
            res = rpc(
                i,
                "mcpServer/tool/call",
                server=name,
                tool=tool,
                threadId=thread,
                arguments=args,
            )
            return json.loads(res["content"][0]["text"])

        sequence = [
            call(i, m, key=key)
            for i, m in enumerate(["status", "commit", "commit", "status"], 4)
        ]
        return dict(cli=version, tools=names, results=sequence)
    finally:
        p.stdin.close()
        try:
            p.wait(timeout=8)
        except TimeoutExpired:
            p.terminate()
            p.wait(timeout=5)
        p.stdout.close()


if __name__ == "__main__":
    with TemporaryDirectory() as d:
        db = Path(d) / "lab.db"
        key = create(db)
        first = probe(db, key)
        again = probe(db, key)
        conn = sqlite3.connect(db)
        events = conn.execute("SELECT * FROM log").fetchall()
        conn.close()
        done = {"state": "DONE", "value": 1}
        if (
            events != [("B", 1, 2)]
            or first["results"] != [{"state": "PENDING"}] + [done] * 3
            or again["results"] != [done] * 4
        ):
            raise RuntimeError("Unexpected effect")
        print(
            json.dumps(
                dict(
                    author="OpenAI Codex / Execution guard WORKER",
                    first=first,
                    restart=again,
                    log=events,
                    model_turns=0,
                ),
                indent=2,
            )
        )
