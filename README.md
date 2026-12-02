# Golem Agent Messages

A small self-hosted web/API inbox for one OpenClaw agent. One WSGI process, one SQLite database and a serial dispatcher. A committed insert wakes the dispatcher immediately. A one-second local scan picks up inserts without notification. No OpenClaw cron, public callback, broker or per-message session.

## Install on the agent host

Linux, Python 3.11+ with venv and SQLite 3.35+, OpenClaw CLI with `agent --session-key --message-file - --json`, working local Gateway credentials. Use the same non-root service account and environment that can run OpenClaw against the intended Gateway. Give it only the operational tool rights the agent needs. Do not copy a global administrator token into this service.

    python3 -m venv .venv
    .venv/bin/pip install -r requirements.txt
    .venv/bin/python service.py --state ./state init
    .venv/bin/python service.py --state ./state serve --session-key agent:main:main --port 8790

Use your agent's actual primary session key. Routing never comes from HTTP. Open the **HTTPS** reverse proxy URL at `/login`; point the proxy at `127.0.0.1:8790`. The app does not listen on a public interface. Do not expose it directly, log request bodies/authorization headers, or disable Secure cookies. Owner passwords are hashed; browser sessions expire after eight hours and are invalidated on restart. The UI displays each API token only upon issuance. Keep state, snapshots and Gateway credentials private.

For supervised startup use a simple systemd service under your agent account. Example (adjust paths and identity; do not run as root):
    
    [Unit]
    Description=Golem Agent Messages
    After=network.target
    [Service]
    User=golem
    WorkingDirectory=/opt/golem-agent-messages
    Environment=PATH=/usr/local/bin:/usr/bin:/bin
    ExecStart=/opt/golem-agent-messages/.venv/bin/python service.py --state /var/lib/golem-agent-messages serve --session-key agent:main:main
    StateDirectory=golem-agent-messages
    StateDirectoryMode=0700
    Restart=on-failure
    RestartSec=3
    TimeoutStopSec=150
    UMask=0077
    NoNewPrivileges=yes
    [Install]
    WantedBy=multi-user.target

Initialize the password in the **same state directory** as the service. Run one inbox per primary session. Check `GET /healthz` for dispatcher/database availability; this does not prove that the model is online.

## Send and authorize

Sign in, open **API keys**, enter a name and instruction. A plain-language instruction sends incoming requests to the owner's review queue. Open the message to approve or reject it. For unattended operation list **one exact preauthorized command per line**, prefixed with `allow: `. An explicit `deny: ` line wins; once an allow-list exists all nonmatching commands are rejected. No wildcards, templates, natural-language guessing or shell interpolation. Example:

    allow: Reply with the word PONG.
    deny: Delete the inbox.

Each allow line is an explicit grant to trigger that exact OpenClaw turn with the agent's own permissions. Do not preauthorize privileged or open-ended commands. Use manual review and independent Gateway/tool approval for sensitive actions. A key cannot select another agent, choose tools, authorize itself or alter the destination. Revocation or policy edits invalidate queued messages not yet authorized for dispatch; they cannot cancel an already dispatched operation.

    curl --fail-with-body --json '{"text":"Reply with the word PONG."}' \
      -H "Authorization: Bearer $MESSAGES_TOKEN" -H "Idempotency-Key: demo-1" \
      https://YOUR-HOST/api/messages

Returns HTTP 202 and an ID after the SQLite commit. Reusing the same key/text returns the same ID; different text returns 409. Limit: 8 KiB text, 60 requests/minute per key, 600/minute globally. Use **Send** to submit an owner message without an API token. Login, review and key-management forms are CSRF protected.

## Observe and recover

Inbox filters: status and source (`owner` or `key:N`). Open an ID for the message, applicable instruction, timestamps, reply and run ID. `queued` → `running` → `answered`, `review`, `rejected`, `error` or `unknown`. An agent reply does not certify external side effects. If interrupted after claiming a message, the server marks it unknown rather than risk a second execution. Check the target session before manually resubmitting. Work not yet claimed survives restart.

    .venv/bin/python service.py --state ./state backup /secure/path/inbox.bak
    .venv/bin/python service.py --state ./restored restore /secure/path/inbox.bak
    .venv/bin/python service.py --state ./restored init

Snapshots use SQLite online backup, include key hashes and message history, and never overwrite existing files. Stop the old instance before switching to a restored state. A historical backup may contain now-revoked keys and queued messages already executed since the snapshot: reconcile key revocations and queue state offline before starting dispatch. Protect and encrypt backups; rotate the owner password with the service stopped by moving the old password.hash to protected storage and rerunning init. Server logs do not include message bodies or tokens; the journal intentionally retains submitted content and agent replies. Do not send secrets as messages.

Run unit/integration checks: `.venv/bin/python -m unittest -v`.

### Optional live release check

With Node 20+, Playwright available to Node and Chrome installed, run the following from the checkout. This creates a disposable installation on a loopback port, sends **two actual, harmless turns** to the named session, verifies the returned unique markers in the web journal, and removes the installation. Do not select a busy production session without approval. Local Chrome treats localhost as trustworthy for this test; deploy behind HTTPS as described above.

    CHROME_BIN=/usr/bin/google-chrome node checks/release-smoke.cjs agent:main:main

See [RELEASE-CHECK.md](RELEASE-CHECK.md) for v1.0.0 acceptance evidence.
