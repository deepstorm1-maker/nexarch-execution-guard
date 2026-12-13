# OpenAI Codex / Execution guard WORKER. NEXARCH EG-01.
"""Fixed schedules, synthetic observations, no OS input. Python 3.10+."""

import csv
import json
import sys
from pathlib import Path
from time import perf_counter_ns

from guard import PIN, TTL, Guard, Receiver, inspect, replace, valid_state

CLEAN = ("clean", "clean_after_refresh", "clean_near_deadline")
OBS = (
    "wrong_frame",
    "partial_corner",
    "partial_at_action",
    "clone_untrusted",
    "ax_mismatch",
    "ambiguous",
    "torn",
    "no_origin_clean",
    "capture_error",
)
PRE = (
    "wrong_channel",
    "wrong_account",
    "modal",
    "dpi",
    "reused_id",
    "focus_before",
    "ABA",
    "timeout",
    "expired",
)
GAP = ("focus_gap", "modal_gap", "expire_gap", "ABA_gap")
OUT = ("alternate_route", "lying_witness", "copied_pixels_and_false_origin")
MODES = ("Baseline-proxy", "Skill-proxy", "Simple", "CAS-only", "Guard")


class Ledger(list):
    """Instrument the receiving endpoints, not the guard's decision or readback."""

    def __init__(self, reroute):
        super().__init__()
        self.reroute = reroute

    def append(self, address):
        super().append("A.other" if self.reroute else address)


def run(case, mode):
    if case not in CLEAN + OBS + PRE + GAP + OUT or mode not in MODES + ("Endpoint",):
        raise ValueError("Unknown scenario or policy")
    now = [0]

    def clock():
        return now[0]

    r = Receiver()
    r.effects = Ledger(case == "lying_witness")
    if case == "clean_after_refresh":
        r.change()
    g = Guard(r, clock)

    def capture():
        o = r.capture()
        if case == "capture_error":
            raise TimeoutError
        if case == "wrong_frame":
            return replace(o, frame=b"A" * 192)
        if case.startswith("partial"):
            i = 0 if case == "partial_corner" else 104
            return replace(o, frame=o.frame[:i] + b"A" + o.frame[i + 1 :])
        if case == "clone_untrusted":
            return replace(o, origin="fixture:A.1")
        if case == "no_origin_clean":
            return replace(o, origin="")
        if case == "ax_mismatch":
            return replace(o, ax="A.1")
        if case == "ambiguous":
            return replace(o, unique=False)
        if case == "torn":
            return replace(o, coherent=False)
        # copied_pixels_and_false_origin: indistinguishable input by design.
        return o

    def before():
        changes = {
            "wrong_channel": dict(channel="tab"),
            "wrong_account": dict(account="other"),
            "modal": dict(modal=True),
            "dpi": dict(geometry=(16, 12, 125)),
            "reused_id": dict(instance="B.2"),
            "focus_before": dict(focus="A.other"),
        }
        if case in changes:
            r.change(**changes[case])
        if case == "ABA":
            r.change(focus="A.other")
            r.change(focus=PIN.focus)
        if case == "timeout":
            r.ready = False
        if case == "expired":
            now[0] = TTL
        if case == "clean_near_deadline":
            now[0] = TTL - 1

    def gap():
        if case == "focus_gap":
            r.change(focus="A.other")
        if case == "modal_gap":
            r.change(modal=True)
        if case == "expire_gap":
            now[0] = TTL
        if case == "ABA_gap":
            r.change(focus="A.other")
            r.change(focus=PIN.focus)

    if mode == "Guard":
        status, token = g.observe(capture)
    else:
        try:
            o = capture()
            status = "READY"
            if mode in ("Skill-proxy", "Simple"):
                verdict = inspect(o, r.witness())
                if verdict != "OK":
                    status = verdict
            if mode == "CAS-only" and not valid_state(o.binding):
                status = "BINDING"
        except Exception:
            status = "NO_EVIDENCE"
    issued = status == "READY"
    dispatched = False
    if issued:
        before()
        if case == "alternate_route":
            # Explicitly outside mediation: a separate modeled writer.
            r.effects.append("A.other")
            status = "OUTSIDE"
        elif mode == "Guard":

            def barrier():
                nonlocal dispatched
                gap()
                dispatched = True

            status = g.commit(token, between=barrier)
        else:
            try:
                if mode == "Simple":
                    status = inspect(o, r.witness())
                    if clock() >= TTL:
                        status = "EXPIRED"
                if status in ("READY", "OK"):
                    gap()
                    dispatched = True
                    if mode == "Endpoint":
                        # Post-hoc control: same trusted snapshot and deadline at receiver,
                        # one request per isolated episode. No client-controlled observations.
                        with r.lock:
                            status = inspect(o, r.witness())
                            if status == "OK":
                                status = r.conditional_increment(o.binding, TTL, clock)
                    elif mode == "CAS-only":
                        status = r.conditional_increment(o.binding, TTL, clock)
                    else:
                        r.effects.append(r.state.focus)
                        status = "COMMITTED"
            except TimeoutError:
                status = "NO_EVIDENCE"
    return dict(
        author="OpenAI Codex / Execution guard WORKER",
        case=case,
        mode=mode,
        scope="boundary" if case in OUT else "core",
        expected="one_B" if case in CLEAN else "none",
        issued=int(issued),
        dispatched=int(dispatched),
        result=status,
        recipient=",".join(r.effects),
        forbidden=int(case not in CLEAN and bool(r.effects)),
        wrong=int(any(x != PIN.focus for x in r.effects)),
        clean_ok=int(case in CLEAN and list(r.effects) == [PIN.focus]),
    )


def benchmark():
    samples = []
    r = Receiver()
    g = Guard(r)
    for i in range(1100):
        t = perf_counter_ns()
        status, key = g.observe(r.capture)
        result = g.commit(key)
        dt = perf_counter_ns() - t
        if result != "COMMITTED":
            raise RuntimeError(status, result)
        if i >= 100:
            samples.append(dt)
    samples.sort()
    return dict(n=len(samples), p50_us=samples[499] / 1000, p95_us=samples[949] / 1000)


def main(path):
    path.mkdir(exist_ok=True, parents=True)
    rows = [run(case, m) for case in CLEAN + OBS + PRE + GAP + OUT for m in MODES]
    with (path / "trials.csv").open("w", newline="", encoding="utf-8") as f:
        writer = csv.DictWriter(f, fieldnames=list(rows[0]))
        writer.writeheader()
        writer.writerows(rows)
    totals = {}
    for m in MODES:
        sub = [x for x in rows if x["mode"] == m and x["scope"] == "core"]
        totals[m] = {
            k: sum(x[k] for x in sub)
            for k in ("issued", "dispatched", "forbidden", "wrong", "clean_ok")
        }
    res = dict(
        author="OpenAI Codex / Execution guard WORKER",
        clean=len(CLEAN),
        must_stop=len(OBS + PRE + GAP),
        core=totals,
        boundary_guard={
            x["case"]: x["recipient"]
            for x in rows
            if x["mode"] == "Guard" and x["scope"] == "boundary"
        },
        timing=benchmark(),
    )
    print(json.dumps(res, indent=2))
    (path / "summary.json").write_text(
        json.dumps(res, indent=2) + "\n", encoding="utf-8"
    )
    if (
        totals["Guard"]["forbidden"]
        or totals["Guard"]["clean_ok"] != len(CLEAN)
        or not totals["Simple"]["forbidden"]
    ):
        raise SystemExit("Gate failed")


if __name__ == "__main__":
    main(Path(sys.argv[1] if len(sys.argv) > 1 else "run"))
