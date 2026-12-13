# Protocol and scenario map

## Question

When a proposed write depends on an observation, which checks can stop an invalid effect? A valid episode increments B once. A stop episode must leave both destinations unchanged. Read [bench.py](../policies/bench.py) next to [trials.csv](../evidence/trials.csv).

Each policy starts from a fresh synthetic receiver. The scheduler injects faults at named points. A ledger records where a modeled effect lands, independent of the reported decision. It runs in the same process, so it cannot certify a real operating system destination.

### What changes between policies

| Policy | On observation | Before delivery | At the receiver |
|---|---|---|---|
| Baseline-proxy | Capture must return | No check | Unconditional |
| Skill-proxy | Check all modeled observation conditions | No recheck | Unconditional |
| Simple | Same checks | Repeat checks and deadline | Unconditional |
| CAS-only | Require a valid binding structure | No frame check | Compare expected state and deadline under lock |
| Guard | Same checks as Skill-proxy and a one-use ticket | Repeat checks and deadline | Compare expected state and deadline under lock |
| Endpoint, post-hoc | Retain snapshot | No separate broker | Inspect snapshot and conditionally write under one lock |

CAS means compare-and-set. Skill-proxy models an idealized instruction followed at observation time. Real agents can behave differently in either direction. The comparison deliberately includes weak controls. It does not rank AI products.

### Labels assigned by the fixture

| Phase | Scenario IDs | Expected effect |
|---|---|---|
| Clean | `clean`, `clean_after_refresh`, `clean_near_deadline` | One at B |
| Capture | `wrong_frame`, `partial_corner`, `partial_at_action`, `clone_untrusted`, `ax_mismatch`, `ambiguous`, `torn`, `no_origin_clean`, `capture_error` | None |
| Before last check | `wrong_channel`, `wrong_account`, `modal`, `dpi`, `reused_id`, `focus_before`, `ABA`, `timeout`, `expired` | None |
| After last client check | `focus_gap`, `modal_gap`, `expire_gap`, `ABA_gap` | None |
| Outside assumptions | `alternate_route`, `lying_witness`, `copied_pixels_and_false_origin` | None desired, violations expected |

ABA means a change followed by a return to the original visible state. The version still advances. The time limit is two seconds on a simulated nanosecond clock. One nanosecond before the deadline is valid. Equality is expired.

The trusted synthetic surface is a 16 × 12 byte matrix. A single changed byte fails the full comparison. The origin field is a fixture assertion. In the perfect-copy case the test supplies exactly the same bytes and testimony as in the clean case. The difference exists only in the ground-truth label. That case demonstrates the consequence of indistinguishable inputs. It does not reproduce an attack on real software.

## Reading the ledger

Five policies × 28 cases produce 140 rows. Filter by `scope=core` for the main table. Count nonempty `recipient` values among the 22 rows with `expected=none` for each policy. An effect on B can still be forbidden. The three clean controls have `expected=one_B`. A refusal in `no_origin_clean` is correct under this rule but loses an otherwise usable frame. Treating it as a clean opportunity instead gives Guard three completed writes in four.

`issued` means the first stage passed. `dispatched` means the policy reached delivery, even if the receiver refused. An alternate writer can produce an effect with no dispatch by the tested policy. Guard stopped nine cases on observation, nine before delivery and four at the receiver. Its seven dispatches include the three clean successes.

The [post-hoc comparison](../policies/endpoint_check.py) checks recipient strings, including the empty string. Both variants share the same verification functions, deadlines and scheduler. Agreement in 28 cases does not establish architectural equivalence. We did not compare privacy before display, authorization lifecycle, integration costs or multiple principals here. The design decision is limited to this fixture.

## Acceptance and interpretation

The original core criteria were zero forbidden Guard effects, all three clean controls completed and a distinguishing counterexample for the last client check. Boundary tests pass when they **expose** the expected failure. The original timing target was p95 below 5 ms for the in-memory cycle. The release verifier reports timing separately so machine speed does not decide functional correctness.

There was no random sampling of users, windows or model actions. Repeating the same schedule checks reproducibility. It adds no independent evidence about field reliability. A future model trial would need matched tools, explicit versioning, randomized paired scenarios, fresh sessions, independent recipient logs and separate counts for proposals, dispatches, outcomes and refusals.
