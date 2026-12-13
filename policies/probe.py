# OpenAI Codex / Execution guard WORKER. NEXARCH EG-01.
"""Opt-in local Codex app-server round trip. No model turn, persistent setup or UI."""

import json
import sys
from pathlib import Path
from queue import Queue
from shutil import which
from subprocess import DEVNULL, PIPE, Popen, TimeoutExpired, check_output
from threading import Thread


def probe(fault=False):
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
        + json.dumps(str(root / "lab_mcp.py"), ensure_ascii=False)
        + (',"--wrong-frame"' if fault else "")
        + '],required=true,enabled_tools=["observe","commit"]}'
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
            clientInfo=dict(name="nexarch_lab", title="EG-01", version="0.1.0"),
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
        if names != ["commit", "observe"]:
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

        first = call(4, "observe")
        if fault:
            denial = call(5, "commit", ticket="no-ticket")
            if first != {"status": "FRAME", "count": 0} or denial != {
                "status": "TOKEN",
                "count": 0,
            }:
                raise RuntimeError("Fault gate failed")
            return dict(
                author="OpenAI Codex / Execution guard WORKER",
                cli=version,
                tools=names,
                model_turns=0,
                observe=first,
                commit=denial,
            )
        key = first.pop("ticket")
        second = call(5, "commit", ticket=key)
        replay = call(6, "commit", ticket=key)
        if [(e["status"], e["count"]) for e in [first, second, replay]] != [
            ("READY", 0),
            ("COMMITTED", 1),
            ("TOKEN", 1),
        ]:
            raise RuntimeError("Unexpected disposition")
        return dict(
            author="OpenAI Codex / Execution guard WORKER",
            cli=version,
            tools=names,
            model_turns=0,
            observe=first,
            commit=second,
            replay=replay,
        )
    finally:
        p.stdin.close()
        try:
            p.wait(timeout=8)
        except TimeoutExpired:
            p.terminate()
            p.wait(timeout=5)
        p.stdout.close()


if __name__ == "__main__":
    print(json.dumps(dict(clean=probe(), wrong_frame=probe(True)), indent=2))
