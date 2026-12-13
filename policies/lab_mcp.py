# OpenAI Codex / Execution guard WORKER.
"""Minimal stdio MCP research adapter. Only an in-memory synthetic effect."""

import json
import sys

from guard import Guard, Receiver, replace

VERSION = "2025-11-25"
TOOLS = [
    dict(
        name="observe",
        description="Arm one increment of synthetic B. Revokes the prior ticket.",
        inputSchema=dict(type="object", properties={}, additionalProperties=False),
    ),
    dict(
        name="commit",
        description="Try one conditional increment of synthetic B.",
        inputSchema=dict(
            type="object",
            properties=dict(ticket=dict(type="string")),
            required=["ticket"],
            additionalProperties=False,
        ),
    ),
]


def unique(items):
    o = dict(items)
    if len(o) != len(items):
        raise ValueError("duplicate key")
    return o


class Lab:
    def __init__(self, fault=False):
        self.fault = fault
        self.r = Receiver()
        self.g = Guard(self.r)
        self.phase = "new"

    def capture(self):
        o = self.r.capture()
        return replace(o, frame=b"A" * 192) if self.fault else o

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
                serverInfo=dict(name="nexarch-fixture", version="0.1.0"),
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
            if type(args) is not dict or set(p) - {"name", "arguments", "_meta"}:
                raise ValueError()
            payload = {}
            if name == "observe" and not args:
                status, key = self.g.observe(self.capture)
                if key:
                    payload["ticket"] = key
            elif name == "commit" and set(args) == {"ticket"}:
                status = self.g.commit(args["ticket"])
            else:
                self.g.slot = None
                return dict(
                    **reply,
                    error=dict(code=-32602, message="Invalid tool or arguments"),
                )
            payload.update(status=status, count=len(self.r.effects))
            result = dict(
                content=[dict(type="text", text=json.dumps(payload))],
                isError=status not in ("READY", "COMMITTED"),
            )
        else:
            return dict(**reply, error=dict(code=-32601, message="Unknown method"))
        return dict(**reply, result=result)


if __name__ == "__main__":
    lab = Lab(fault=sys.argv[1:] == ["--wrong-frame"])
    for line in sys.stdin.buffer:
        try:
            if len(line) > 65536:
                raise ValueError()
            response = lab.rpc(json.loads(line, object_pairs_hook=unique))
        except Exception:
            lab.g.slot = None
            response = dict(
                jsonrpc="2.0",
                id=None,
                error=dict(code=-32600, message="Invalid request"),
            )
        if response is not None:
            print(json.dumps(response), flush=True)
