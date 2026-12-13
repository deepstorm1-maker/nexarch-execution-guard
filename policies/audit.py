# OpenAI Codex / Execution guard WORKER. NEXARCH EG-01.
"""Offline audit of the pinned handoff. No archived code is executed."""

import csv
import json
import re
import sys
from hashlib import sha256
from io import BytesIO
from pathlib import Path
from zipfile import ZipFile

from PIL import Image

PIN = "1b725b8f02af1ca36d7a36b03f5a2b9726877b98203d6c7e937e24ac43cc5bfa"
ROOT = "NEXARCH_CUA_Window_Screenshot_Incident_2026-12-03/"
# Requested order transcribed from call blocks, not inferred from filenames.
PLAN = {2315: "AB", 2327: "BA", 2337: "AB", 2344: "A", 2359: "B", 2419: "BA", 2436: "B"}
COLORS = {"A": (17, 61, 143), "B": (110, 22, 65)}


def require(ok):
    if not ok:
        raise ValueError("Unexpected archive or evidence mismatch")


def audit(path):
    data = Path(path).read_bytes()
    require(sha256(data).hexdigest() == PIN)
    outer = ZipFile(BytesIO(data))
    manifest = json.loads(outer.read(ROOT + "SHA256SUMS.json"))
    for name, spec in manifest.items():
        b = outer.read(ROOT + name)
        require(len(b) == spec["bytes"] and sha256(b).hexdigest() == spec["sha256"])
    z = ZipFile(
        BytesIO(
            outer.read(ROOT + "evidence/CUA-window-binding-investigation-20261203.zip")
        )
    )
    items = [
        json.loads(x)
        for x in z.read("test-cua-events.jsonl").decode("utf-8-sig").splitlines()
    ]
    rows = {
        r["file"]: r
        for r in csv.DictReader(
            z.read("screenshot-verification.csv").decode("utf-8-sig").splitlines()
        )
    }
    results = []
    for line, requests in PLAN.items():
        (event,) = [e for e in items if e["source_line"] == line]
        (call,) = [e for e in items if e["source_line"] == event["call_line"]]
        require(call["call_id"] == event["call_id"])
        out = event["output"]
        paths = [x["image"] for x in out if "image" in x]
        ax = re.findall(
            r'Window: "NEXARCH-TEST-([AB])"', "".join(x.get("text", "") for x in out)
        )
        require("".join(dict.fromkeys(ax)) == (requests if line != 2436 else ""))
        for target, p in zip(requests, paths, strict=True):
            r = rows.pop(p.split("/")[-1])
            data = z.read(p)
            h = sha256(data).hexdigest()
            require(int(r["source_line"]) == line and h == r["sha256"].lower())
            im = Image.open(BytesIO(data)).convert("RGB")
            require(im.size == (int(r["width"]), int(r["height"])))
            # Independent of the recorded central pixel and labels. 153 grid points.
            points = [
                im.getpixel(
                    (im.width * (2 * i + 1) // 34, im.height * (2 * j + 1) // 18)
                )
                for i in range(17)
                for j in range(9)
            ]
            votes = {
                k: sum(max(abs(a - b) for a, b in zip(rgb, c)) <= 10 for rgb in points)
                for k, c in COLORS.items()
            }
            observed = next((k for k, v in votes.items() if v >= 138), "?")
            require(observed == r["marker"])
            results.append(
                dict(
                    line=line,
                    target=target,
                    ax=target if ax else None,
                    observed=observed,
                    votes=votes,
                    sha256=h,
                    match=target == observed,
                )
            )
    require(len(results) == 11 and not rows)
    return dict(
        author="OpenAI Codex / Execution guard WORKER",
        archive=PIN,
        manifest_checked=len(manifest),
        calls=sum(i["kind"] == "call" for i in items),
        unique_frames=len({r["sha256"] for r in results}),
        frames=results,
    )


if __name__ == "__main__":
    print(json.dumps(audit(sys.argv[1]), indent=2))
