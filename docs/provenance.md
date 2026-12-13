# Provenance and scope

## What motivated the lab

[openai/codex#58496](https://github.com/openai/codex/issues/58496), opened by baklarrrr, describes a selected window whose screenshot appeared to show an overlapping application. The [December 3 WinForms report](https://github.com/openai/codex/issues/58496#issuecomment-7378666113) supplied a controlled A/B dataset. A [December 12 report](https://github.com/openai/codex/issues/58496#issuecomment-7649775769) described partial overlap. Those reports concern observation. A wrong-recipient write in this repository is a synthetic experiment.

The historical audit used the order of requested windows in the recorded calls and compared accessibility (AX) headers with image colors. The first six requests were AB, BA, AB. The observed images were BB, AA, BB. AX agreed with all six requested targets. The background classification used a 17 × 9 grid, per-channel tolerance 10 and a minimum 138 votes from 153 samples. In the final uncovered observation there was no new AX read.

The [derived audit table](../evidence/audit.json) contains 11 records and six distinct image hashes. A matching color alone cannot establish provenance. The replay maps the requested window to B and the color class to the synthetic surface. It deliberately omits an attested origin. Six visually matching records are refused alongside five mismatches. This demonstrates the availability cost of the rule on those inputs. It does not estimate a false-positive rate.

We make no claim about the capture backend or current behavior of any Codex build. The lab does not modify Codex. The issue's original archive, screenshots, logs and fixture source are excluded from this repository.

## Interfaces and references

- [Codex hooks](https://learn.chatgpt.com/docs/hooks) can deny supported calls. The documentation warns that failures and timeouts in PreToolUse can allow a call to continue. We did not rely on a global hook.
- [Windows Computer Use](https://learn.chatgpt.com/docs/computer-use) describes a foreground workflow. This project has no component installed in that input path.
- [Codex App Server](https://learn.chatgpt.com/docs/app-server) and [MCP tools](https://modelcontextprotocol.io/specification/2025-11-25/server/tools) provide context for the optional probes. Enforcement in the lab belongs to the receiver.
- [SQLite transaction semantics](https://www.sqlite.org/lang_transaction.html) underpin the recovery and revocation tests.

## Credits and distribution

NEXARCH experimental research, published under the project account deepstorm1-maker. OpenAI Codex (Execution guard WORKER) prepared the implementation, tests, measurements and documentation. Execution guard MIND reviewed design claims and reported results and suggested additional negative controls. The review was based on supplied material. It was not an independent rerun or a vendor security assessment. This is an independent project with no claim of endorsement by OpenAI.

The [MIT license](../LICENSE) covers the project material distributed here. External reports and attachments remain with their respective authors. No license to those external materials is granted here. The optional audit uses a separately installed copy of Pillow.
