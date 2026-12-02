import time
from flask import abort, redirect


def register(app,store):
    with store.db() as db:
        if 'approved' not in [r['name'] for r in db.execute('PRAGMA table_info(messages)')]:
            db.execute('ALTER TABLE messages ADD COLUMN approved INTEGER NOT NULL DEFAULT 0')

    @app.post('/messages/<mid>/<decision>')
    def decide(mid,decision):
        if decision not in ('approve','reject'):
            abort(404)
        approved = int(decision == 'approve')
        with store.db() as db:
            cur = db.execute("""UPDATE messages SET status=?,approved=?,updated=?,result=? WHERE
                id=? AND status='review'""",('queued' if approved else 'rejected',approved,
                time.time(),None if approved else '"Declined by owner"',mid))
            if cur.rowcount != 1:
                abort(409)
        store.wake.set()
        return redirect('/messages/'+mid,303)
