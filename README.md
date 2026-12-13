# NEXARCH Execution Guard

**What can an agent safely do when the screenshot, target and actual recipient disagree?**

A reproducible Python lab for observation checks, conditional writes and recovery after a lost response. It uses synthetic counters and a cooperative SQLite receiver. It does **not** intercept Codex Computer Use or measure language model behavior.

**Main finding.** In **28 of 28 scenarios**, the Guard and Endpoint policies recorded the same recipient or both recorded no write. This includes three shared failures. We found no advantage for a separate broker on this measure.

Both policies run in [one in-memory simulator](policies/bench.py) and share the verification functions. Guard issues a ticket and rechecks before delivery. Endpoint checks the snapshot under the receiver lock. This comparison covers only the recorded destinations. It cannot establish that two deployed systems would have equivalent effects, receipts or failure modes. The SQLite experiments below are separate.

## Run locally

Use CPython 3.12+ with SQLite. The default run needs no packages, network, model, credentials or desktop access.

```sh
git clone https://github.com/deepstorm1-maker/nexarch-execution-guard.git
cd nexarch-execution-guard
python -B -S verify.py
```

Look for `PASS  Offline reproduction complete`. The runner creates temporary databases and child processes, including intentional worker exits. It compares fresh results with the [recorded evidence](docs/reproduce.md). A failed check exits nonzero. On systems where Python 3 is named `python3`, use that command.

## One failure in three steps

1. A checker observes the intended recipient B and validates the action.
2. The test moves focus to A **after** the final client check.
3. An unconditional write lands at A. A receiver that checks the expected version while applying the write rejects it.

See `focus_gap` in the [trial ledger](evidence/trials.csv) or print both traces locally.

```sh
cd policies
python -B -c "from bench import run; print(run('focus_gap','Simple')); print(run('focus_gap','Guard'))"
```

| Scripted policy | Forbidden effects / 22 stop cases | Of those, wrong recipient | Successful clean cases / 3 |
|---|---:|---:|---:|
| Baseline-proxy | 21 | 2 | 3 |
| Skill-proxy | 13 | 2 | 3 |
| Simple | 4 | 1 | 3 |
| CAS-only | 8 | 0 | 3 |
| Guard | 0 | 0 | 3 |

Each row runs the same hand-selected cases. Counts describe the fixture. They cannot estimate error rates in the field. The proxies implement explicit rules in code. No LLM took part in the comparison.

- **Correct destination, invalid basis.** CAS-only checks the version and destination. Eight writes still violated the observation policy.
- **Cost of refusing uncertainty.** One stop case has a correct frame but lacks origin evidence. In a separate replay of 11 historical labels with the origin removed, Guard rejected all 11, including six visual matches.
- **Where both designs fail.** The independent writer and dishonest router each cause a write to A. A perfect copy paired with a false origin causes a forbidden write to the intended B. These three boundary cases are outside the 22 stop cases. The [28-case comparison](evidence/endpoint.json) includes them.

## What the receiver can guarantee in this lab

The [SQLite receiver](receiver/receiver.py) serializes a version check, one increment and its receipt. A retry of the same intent checks the receipt against the counter and trigger log. A new ID after a lost response can produce a duplicate in the [recovery control](evidence/recovery.json). A [revocation request](receiver/revoke.py) can arrive before the write commits and still lose. A confirmed revocation rules out that effect only while the single-intent store keeps a faithful history.

**What if the receipt disappears after a successful write?** The counter and log still show the effect. In this case status, retry and revocation now return `UNKNOWN` and leave the data unchanged. A consistent rollback of all three records can hide the effect. The [integrity tests](receiver/integrity.py) also check the opposite failure mode. If an MCP reply reports zero or flags an error after a successful increment, the offline verifier rejects it. Run `python -B -S receiver/integrity.py` to see the individual controls.

The Model Context Protocol (MCP) server exposes two operations, `status` and `commit`. It relies on a launcher-supplied test identity. Anyone who controls the launcher or storage is outside the trust boundary. No real agent authentication, exclusive control over external tools or reliable provenance of arbitrary desktop pixels has been demonstrated.

## Read the research

- [Protocol and scenario map](docs/protocol.md) explains the policies, labels and counterexamples.
- [Architecture and threat model](docs/architecture.md) describes the two experiments and the assumptions that connect them.
- [Evidence and reproduction](docs/reproduce.md) maps artifacts to commands and separates offline tests from optional probes.
- [Provenance and credits](docs/provenance.md) traces the motivating [Codex issue #58496](https://github.com/openai/codex/issues/58496) and records what was excluded.

Experimental research prototype · [MIT](LICENSE) · Engineering and measurements by OpenAI Codex (Execution guard WORKER), with technical review by Execution guard MIND.
