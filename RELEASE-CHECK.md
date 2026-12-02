# Acceptance: v1.0.0 (2026-12-02 UTC)

- Linux, Python 3.12.3, isolated environment installed from requirements.txt, Waitress WSGI server on loopback. OpenClaw 2026.11.12, real local Gateway, fixed session agent:main:main. No cron and no public deployment for the test.
- Seven unittest cases passed. Covered restart, ambiguous outcome, duplicate signals, idempotency, rate limits, authentication, key edits/revocation, CSRF, policy rejection/review, escaped output, backup and restore.
- Dispatch proof: accepted API message echoed its unique marker. Duplicate submission reused the same ID; the forbidden message never invoked OpenClaw. Exactly one CLI invocation; real run 07173055-b252-43fe-b3bd-33cdff53f2a4.
- Clean install and browser acceptance: initialized an owner password, started service, checked health, signed in with Chrome and created a scoped key. A nonmatching request was rejected. API submission and its duplicate shared an ID and produced one matching reply. Submitted a different unique marker through the owner web form; read its reply from the journal (run 75824bee-b45a-48f9-83e9-7fac8adea898). Journal filter showed exactly two answered messages. Process stopped and disposable data removed.
- These tests confirm receipt and agent replies, not execution of external business operations. TLS proxy configuration and Gateway privileges belong to each deployment. Historical backup restore requires reconciliation before dispatch.

Repeat with the commands in README. The live smoke test requires an explicitly selected target and uses only echo requests.
