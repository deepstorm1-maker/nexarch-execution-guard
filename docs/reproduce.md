# Reproduce the results

Run from the root with CPython 3.12 or later, SQLite and permission to launch child processes and write temporary files. Use a local disk with SQLite file locking. The reference run used Windows 11, Python 3.12.14 and SQLite 3.53.1.

```sh
python -B -S verify.py
```

The [runner](../verify.py) needs only the standard library. It runs unit tests and scripts as subprocesses, recounts effects from the recorded destinations and exits nonzero on disagreement. It reads committed evidence without overwriting it. The [CI workflow](../.github/workflows/reproduce.yml) runs the same command on Ubuntu and Windows.

## Offline evidence map

| Command from the repository root | Recorded evidence | What to compare |
|---|---|---|
| `python -B -m unittest discover -s policies -v` | [12 tests](../policies/test_guard.py) | All pass, including the expected boundary failures |
| `python -B policies/bench.py run` | [trials.csv](../evidence/trials.csv), [summary.json](../evidence/summary.json) | Compare all 140 rows and counts. Timings are local |
| `python -B policies/endpoint_check.py` | [endpoint.json](../evidence/endpoint.json) | Same recorded destination or absence of effect in 28 cases |
| `python -B policies/replay.py` | [replay.json](../evidence/replay.json) | Reads the saved audit labels. With no trusted origin all 11 are refused |
| `python -B policies/recovery.py` | [recovery.json](../evidence/recovery.json) | Compare new vs stable ID, two workers and changed operation conflicts |
| `python -B receiver/checks.py` | [checks.json](../evidence/checks.json) | 13 scenarios including interruption, missing storage and transferred keys |
| `python -B -S receiver/integrity.py` | [Controls](../receiver/integrity.py) and [required results](../verify.py) | Same-key retry and restart, four rejected replies, seven inconsistent stores and one rollback |
| `python -B receiver/experiment.py` | [races.json](../evidence/races.json) | Compare the first five fixed schedules, then validate each of 20 paired starts |

The timing measurement covers 1,000 clean cycles after 100 warmups. It excludes SQLite, process startup, MCP calls, real images and model inference. Paired starts can yield different counts on the same machine. The checker verifies each terminal state and its journal, including after a server restart, and recounts the winners. In the archived run all 20 paired starts ended in revocation. A different split also passes if every result is consistent.

### Check the receiver independently

The integrity run commits once, repeats the same key and checks status and commit through a fresh stdio process. A separate decoder test supplies a successful reply and four single-field changes. It must reject zero and a Boolean as the returned value, and reject both a true error flag and a numeric zero in place of a Boolean flag.

The readback control takes an exclusive SQLite lock after the client receives DONE and before it reads the receipt. The real read with a zero timeout encounters SQLITE_BUSY. The report lists the error, the client's UNKNOWN, status and retry after restart (both DONE), and the final counter (1). The client never issues a new key.

Each storage control starts from its own committed operation. The tests remove the receipt, change its key, operation, revision or value, remove the trigger log or change the counter. They require a failed client cross-check, UNKNOWN from owner revocation, status and retry, and unchanged table contents. A final control removes the trigger before the first write and checks rollback. These are artificial consistency faults in temporary fixtures. The existing crash and race tests run separately.

### Trace one case

In [bench.py](../policies/bench.py), locate `focus_gap`. The scheduler changes focus between verification and delivery. Find the five rows for this case in [trials.csv](../evidence/trials.csv). Simple reaches A.other. Guard reaches the receiver and returns VERSION with an empty recipient. Follow the version comparison in [guard.py](../policies/guard.py). The corresponding endpoint result is in [endpoint.json](../evidence/endpoint.json).

### Optional checks outside the default suite

- **Archive audit.** Obtain the exact December 3 attachment from the [original report](https://github.com/openai/codex/issues/58496#issuecomment-7378666113) if appropriate for your environment. Use Pillow (tested with 12.3.0) in a separate environment. Run `python policies/audit.py PATH_TO_ORIGINAL_ZIP`. The script requires the pinned SHA-256, opens the nested archive in memory and executes no archived code. Compare the JSON with [audit.json](../evidence/audit.json). Neither the external file nor Pillow is needed for label replay.
- **Codex integration probes.** In an authorized environment with a compatible Codex CLI, run `python policies/probe.py` and `python receiver/probe.py` separately. Each starts temporary local App Server processes and ephemeral read-only threads, passing its own stdio server configuration for that run. No model turn is started. The installed CLI may use its normal environment and services. The archived [in-memory probe](../evidence/policies-probe.json) and [persistent probe](../evidence/receiver-probe.json) used codex-cli 0.163.0. Compare tool names, response order and effects. Compatibility with other builds is unverified. These probes are outside CI.

The in-memory adapter has a two-second ticket lifetime. The separate SQLite server uses ten-minute intents. A probe that misses its deadline should fail, even if a faster machine completes it. Never run either experiment against a production database.
