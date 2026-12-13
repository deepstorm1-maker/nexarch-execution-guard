# OpenAI Codex / Execution guard WORKER. NEXARCH EG-02.
"""Minimal experimental MCP adapter. No tool can create or change an intent."""

import json
import sys

from receiver import request

VERSION = "2025-11-25"
TOOLS = [
    dict(
        name=name,
        description=description,
        inputSchema=dict(
            type="object",
            properties=dict(key=dict(type="string")),
            required=["key"],
            additionalProperties=False,
        ),
    )
    for name, description in [
        ("status", "Read synthetic B operation status."),
        ("commit", "Conditionally increment synthetic B once."),
    ]
]


def unique(items):
    o = dict(items)
    if len(o) != len(items):
        raise ValueError("duplicate key")
    return o


class Lab:
    def __init__(self, path, fault, principal):
        self.path, self.fault = path, fault
        self.principal = principal
        self.phase = "new"

    def rpc(self, msg):
        if type(msg) is not dict or msg.get("jsonrpc") != "2.0":
            raise ValueError()
        m = msg.get("method")
        p = msg.get("params", {})
        if "id" not in msg:
            if m == "notifications/initialized" and self.phase == "init":
                self.phase = "ready"
            return
        reply = dict(jsonrpc="2.0", id=msg["id"])
        if type(msg["id"]) not in (int, str) or not isinstance(p, dict):
            raise ValueError()
        if m == "initialize" and self.phase == "new":
            if not all(
                k in p for k in ("protocolVersion", "capabilities", "clientInfo")
            ):
                raise ValueError()
            self.phase = "init"
            result = dict(
                protocolVersion=VERSION,
                capabilities=dict(tools={}),
                serverInfo=dict(name="nexarch-fixture", version="0.2.0"),
            )
        elif m == "ping":
            result = {}
        elif self.phase != "ready":
            return dict(**reply, error=dict(code=-32600, message="Initialize first"))
        elif m == "tools/list":
            result = dict(tools=TOOLS)
        elif m == "tools/call":
            args = p.get("arguments", {})
            name = p.get("name")
            if (
                type(args) is not dict
                or set(args) != {"key"}
                or name not in ("status", "commit")
                or set(p) - {"name", "arguments", "_meta"}
            ):
                return dict(
                    **reply,
                    error=dict(code=-32602, message="Invalid tool or arguments"),
                )
            payload = request(self.path, name, args["key"], self.fault, self.principal)
            result = dict(
                content=[dict(type="text", text=json.dumps(payload))],
                isError=payload["state"] not in ("DONE", "PENDING"),
            )
        else:
            return dict(**reply, error=dict(code=-32601, message="Unknown method"))
        return dict(**reply, result=result)


if __name__ == "__main__":
    principal = sys.argv[3] if len(sys.argv) > 3 else "unassigned"
    lab = Lab(sys.argv[1], sys.argv[2] if len(sys.argv) > 2 else "", principal)
    for line in sys.stdin.buffer:
        try:
            if len(line) > 65536:
                raise ValueError()
            response = lab.rpc(json.loads(line, object_pairs_hook=unique))
        except Exception:
            response = dict(
                jsonrpc="2.0",
                id=None,
                error=dict(code=-32600, message="Invalid request"),
            )
        if response is not None:
            print(json.dumps(response), flush=True)
