# OpenAI Codex / Execution guard WORKER · NEXARCH
"""Run the offline experiments and cross-check recorded outcomes. Python 3.12+."""

import csv
import json
import sqlite3
import subprocess
import sys
import tempfile
from pathlib import Path

ROOT = Path(__file__).resolve().parent
REFERENCE = ROOT / "evidence"


def require(condition, label):
    if not condition:
        raise RuntimeError(f"Evidence check failed: {label}")


def run(folder, *args):
    cmd = [sys.executable, "-B", "-E", "-s", "-S", *args]
    proc = subprocess.run(cmd, cwd=ROOT / folder, capture_output=True, timeout=100)
    if proc.returncode:
        sys.stderr.buffer.write(proc.stderr)
        raise RuntimeError(f"{folder}/{args[0]} returned {proc.returncode}")
    return proc.stdout.decode("utf-8")


def reference(name):
    return json.loads((REFERENCE / name).read_text(encoding="utf-8-sig"))


def table(path):
    with path.open(encoding="utf-8-sig", newline="") as stream:
        return list(csv.DictReader(stream))


def compare_matrix(out):
    current = json.loads(run("policies", "bench.py", str(out)))
    recorded = reference("summary.json")
    rows = table(out / "trials.csv")
    require(rows == table(REFERENCE / "trials.csv"), "trial-by-trial comparison")
    require(
        len(rows) == len({(r["case"], r["mode"]) for r in rows}) == 140, "unique cases"
    )
    measures = current.pop("timing")
    recorded.pop("timing")
    require(current == recorded, "policy summaries")
    print("policy             forbidden/22   wrong/22   clean/3")
    for mode, counts in current["core"].items():
        core = [r for r in rows if r["mode"] == mode and r["scope"] == "core"]
        stops = [r for r in core if r["expected"] == "none"]
        clean = [r for r in core if r["expected"] == "one_B"]
        require((len(stops), len(clean)) == (22, 3), mode)
        # Recount from actual destinations, independently of the flag columns.
        f = sum(bool(r["recipient"]) for r in stops)
        w = sum(r["recipient"] not in ("", "B.increment") for r in stops)
        c = sum(r["recipient"] == "B.increment" for r in clean)
        require(
            (f, w, c) == (counts["forbidden"], counts["wrong"], counts["clean_ok"]),
            mode,
        )
        print(f"{mode:17} {f:10} {w:10} {c:9}")
    print(
        f"PASS  140 rows including boundary cases. Local p95 {measures['p95_us']} us (informational)."
    )


def check_integrity():
    report = json.loads(run("receiver", "integrity.py"))
    require(
        report["readback"] == ["SQLITE_BUSY", "UNKNOWN", "DONE", "DONE", 1],
        "blocked readback and same-key recovery",
    )
    print(
        "PASS  Blocked readback returned UNKNOWN. Same-key recovery found one effect."
    )
    require(
        report["rejected"] == ["zero", "boolean_value", "error_flag", "numeric_flag"],
        "MCP reply controls",
    )
    require(
        report["unchanged"]
        == [
            "lost_receipt",
            "wrong_key",
            "wrong_operation",
            "wrong_revision",
            "wrong_value",
            "lost_log",
            "wrong_counter",
        ],
        "storage controls",
    )
    require(report["missing_trigger"] == "rolled_back", "incomplete write")
    print(
        "PASS  Same-key restart, 4 rejected replies, 7 inconsistent stores and 1 rollback"
    )


def compare_races():
    saved = reference("races.json")
    fresh = json.loads(run("receiver", "experiment.py"))
    for data in (fresh, saved):
        runs = data["runs"]
        require(
            len(runs) == 25 and all(r["case"] == "race" for r in runs[5:]), "race count"
        )
        for r in runs:
            state = r["status"]
            require(state in ("DONE", "REVOKED"), "terminal state")
            require(
                state == r["retry"] == r["owner_retry"] == r["owner_resolution"],
                "terminal repeat",
            )
            n = int(state == "DONE")
            require(
                r["journal"] == dict(n=n, receipts=n, log=[["B", 1, 2]] * n),
                "effect journal",
            )
            require(
                r["cancel_flag"] == int(not n or r["case"] == "simple_flag"),
                "cancel flag",
            )
            if r["case"] == "race":
                require(r["actor"] == state, "concurrent actor")
        totals = {
            s: sum(r["status"] == s for r in runs[5:]) for s in ("DONE", "REVOKED")
        }
        require(
            {k: v for k, v in totals.items() if v} == data["paired_starts"],
            "concurrent counts",
        )
    require(fresh["runs"][:5] == saved["runs"][:5], "five controlled schedules")
    print("PASS  5 controlled schedules and 20 paired starts:", fresh["paired_starts"])


def main():
    if sys.version_info < (3, 12):
        raise SystemExit("Use Python 3.12 or later.")
    print("Python", sys.version.split()[0], "SQLite", sqlite3.sqlite_version)
    run("policies", "-m", "unittest", "-v")
    print("PASS  Policy unit tests")
    with tempfile.TemporaryDirectory() as d:
        compare_matrix(Path(d))
    for folder, script, artifact in (
        ("policies", "endpoint_check.py", "endpoint.json"),
        ("policies", "replay.py", "replay.json"),
        ("policies", "recovery.py", "recovery.json"),
        ("receiver", "checks.py", "checks.json"),
    ):
        result = json.loads(run(folder, script))
        require(result == reference(artifact), artifact)
        if artifact == "endpoint.json":
            require(result["same"] == len(result["trials"]) == 28, "endpoint")
        if artifact == "checks.json":
            require(len(result["tests"]) == 13, "MCP cases")
        print("PASS ", artifact)
    check_integrity()
    compare_races()
    print(
        "PASS  Offline reproduction complete. Optional archive and Codex probes excluded."
    )


if __name__ == "__main__":
    main()
