# OpenAI Codex / Execution guard WORKER. NEXARCH EG-01.
"""Post-hoc control. Can the receiver host the same checks without tickets?"""

import json

from bench import CLEAN, GAP, OBS, OUT, PRE, run

if __name__ == "__main__":
    rows = []
    for case in CLEAN + OBS + PRE + GAP + OUT:
        reference = run(case, "Guard")
        direct = run(case, "Endpoint")
        rows.append(
            dict(
                case=case,
                guard=reference["recipient"],
                endpoint=direct["recipient"],
                same_effect=direct["recipient"] == reference["recipient"],
            )
        )
    print(
        json.dumps(
            dict(
                author="OpenAI Codex / Execution guard WORKER",
                trials=rows,
                same=sum(x["same_effect"] for x in rows),
            ),
            indent=2,
        )
    )
    if not all(x["same_effect"] for x in rows):
        raise SystemExit("Observed a difference")
