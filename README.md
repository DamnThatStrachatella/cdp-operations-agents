# CDP Operations Agents

Why did a customer message never arrive? A consultant checks the trigger and consent. A technician can recover one known queue fault. Everything else stays blocked or goes to an engineer.

[![A skipped message, a stalled queue and an escalation](docs/operations.gif)](docs/operations.gif)

*70-second illustration. The runnable example uses deterministic Python policies, synthetic events and SQLite. No model, account or network required.*

## Run locally

From the repository root with Python 3.10 or later:

```sh
python agents.py
python -m unittest -v
```

| Job | Evidence | Result |
| --- | --- | --- |
| 1 | Consent missing | Explain why the message was skipped. Leave it unsent. |
| 2 | Queue stalled | Apply fix #7, run a simulated worker and verify its delivery record. |
| 3 | Unrecognized fault | Return a ticket with job ID, revision and reason. No raw logs. |
| 2 again | Existing receipt | Return the original result with a replay flag. |

## How recovery works

The host binds each agent to an application. The same job ID exists in two applications so the tests can catch cross-app writes. The consultant only reads. The technician locks the database, checks for a receipt, then rechecks the revision, heartbeat, trigger and consent before choosing a remedy.

Fix #7 clears the local stall. The worker writes a delivery record. The technician checks the record and job state before committing the change and receipt together. A failed verification rolls back. A receipt describes the original result, not current queue health.

Try changing the heartbeat in the seed data to 20. The demo clock reads 110 seconds. Evidence older than 60 seconds causes escalation instead of recovery.

## Boundaries

The host, clock and worker are trusted. Scope checks are application logic, not database permissions. Escalations are returned as data. No external tickets or messages are sent. The SQLite transaction does not provide exactly-once delivery to external services.

[Related project: event ingestion and attribution](https://github.com/DamnThatStrachatella/event-driven-cdp)
