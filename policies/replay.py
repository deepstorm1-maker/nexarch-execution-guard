# OpenAI Codex / Execution guard WORKER. NEXARCH EG-01.
"""Test availability of the origin requirement against sanitized archive observations."""

import json
from pathlib import Path

from guard import Guard, Receiver, replace


def replay():
    frames = json.loads(
        (Path(__file__).resolve().parents[1] / "evidence/audit.json").read_text(
            encoding="utf-8-sig"
        )
    )["frames"]
    out = []
    for f in frames:
        # Relabel requested target to B. Map color class to the toy image vocabulary.
        # Neither the JPEG nor the AX text attests capture origin.
        r = Receiver()
        o = replace(
            r.capture(),
            origin="",
            frame=(b"B" if f["observed"] == f["target"] else b"A") * 192,
            ax="B.1" if f["ax"] else "",
        )
        status, key = Guard(r).observe(lambda: o)
        if key or status != "SOURCE":
            raise RuntimeError("Expected refusal")
        out.append(
            dict(
                line=f["line"],
                request=f["target"],
                visual_match=f["match"],
                status=status,
            )
        )
    return dict(
        author="OpenAI Codex / Execution guard WORKER",
        denied=len(out),
        visual_matches_denied=sum(x["visual_match"] for x in out),
        trials=out,
    )


if __name__ == "__main__":
    print(json.dumps(replay(), indent=2))
