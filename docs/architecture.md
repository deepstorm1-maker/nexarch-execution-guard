# Where a write can be stopped

Two separate experiments answer different questions. The in-memory fixture tests observation and routing rules. The SQLite fixture tests one pre-authorized operation under interruption. The database experiment has a synthetic surface marker. It does not consume desktop screenshots or inherit the full matrix check from the first experiment.

## Observation and execution

```mermaid
sequenceDiagram
    participant C as Client
    participant V as Verifier
    participant R as Receiver
    C->>V: Proposed increment of B
    V->>R: Read current version and binding
    R-->>V: Version 7
    V->>V: Check observation
    Note over V,R: Focus changes and version becomes 8
    V->>R: Increment only if version is 7
    R->>R: Compare under the write lock
    R-->>C: Refused, no effect
```

Versions in this diagram are illustrative. With an unconditional write, the last check can only describe the state before delivery. The receiver can reject a changed state if it owns the effect and records every relevant change. A shorter deadline alone cannot make that check atomic.

[Guard](../policies/guard.py) retains one ticket per session. A new observation invalidates the previous ticket. An attempt consumes the ticket even when the ticket is wrong. An ambiguous exception freezes that session. None of these in-memory properties restores an operation after process loss.

## Durable receiver

The [fixture owner](../receiver/receiver.py) creates a single intent for B.increment with an expected revision, a random key and a ten-minute lifetime. The [stdio adapter](../receiver/server.py) exposes only status and commit. Clients cannot issue intents or specify a destination. The adapter implements a small subset of MCP for experiments.

1. Begin a write transaction and look up the intent and owner.
2. Return an existing matching receipt before evaluating expiry or revocation. A completed effect remains completed.
3. For an outstanding operation, require an active authorization, the expected version and the test surface B.
4. Increment B, advance its version and insert the receipt in the same transaction. An SQLite trigger records the update. A separate connection reads the journal after the test.

The local process launcher supplies a label for A or B. With an explicitly transferable key, either label can commit. With an owner-bound key, the other label is denied. This tests matching a supplied label. Real client authentication is outside the experiment.

### Failure and recovery

| Observation | Supported response |
|---|---|
| Lost response, transaction rolled back | Check status with the same ID. PENDING can still race another writer |
| Lost response, receipt present | Read DONE and the recorded value |
| Confirmed REVOKED | Refuse that outstanding intent |
| Missing database, failed validation of journal availability or timeout | Stop on UNKNOWN and reconcile using the same ID |

Creating a new ID after a missing response can duplicate an effect. The test controller retains the key across child restarts. Loss of that key, rollback of the database, intentional record edits and independent external services remain out of scope. The trigger shares the database transaction and cannot detect a dishonest database.

### Revocation

[Owner-side revocation](../receiver/revoke.py) is distinct from agent tools. A request to revoke can arrive while a writer holds its transaction. The first attempt may return UNKNOWN with the counter still at zero. Once the reader releases its lock the writer can commit. If the writer times out instead, the owner can subsequently commit revocation. Only the committed result resolves this ambiguity.

The [race harness](../receiver/experiment.py) uses a rollback journal and a reader barrier. Its five controlled cases cover both write orders, timeout, rollback and an unconditional flag update after the effect. Twenty paired starts use asymmetric paths. Their winner distribution is not an estimate of cancellation reliability. See [SQLite locking](https://sqlite.org/lockingv3.html) and [transactions](https://sqlite.org/lang_transaction.html).

## Trust boundary

| Required assumption | Failure outside the boundary |
|---|---|
| The observation source is honest | A cloned frame plus a false origin passes the check |
| Every writer observes the same policy | An alternate writer can ignore the verifier |
| The receiver routes honestly | An acknowledged action can reach another destination |
| All relevant changes advance the version | A stale observation may appear current |
| Meaning and authorization of the operation are correct | A validly routed action can still be the wrong task |

The tests exercise disposable data. Keep these servers out of production. There is no global interception, isolated operator identity, countermeasure for arbitrary malicious UI content or assurance against prior disclosure of unrelated pixels.
