from flask import abort, redirect, render_template_string as render, request, session
from panel import CSRF

NAV = '<nav><a href="/">Inbox</a> | <a href="/compose">Send</a> | <a href="/keys">API keys</a></nav>'


def register(app,store,healthy):
    @app.get('/healthz')
    def health():
        if not healthy():
            return {'ok':False},503
        with store.db() as db:
            db.execute('SELECT id FROM messages LIMIT 1').fetchone()
        return {'ok':True}

    @app.get('/')
    def index():
        if not session.get('owner'):
            return redirect('/login')
        status,source = (request.args.get(k,'') for k in ('status','source'))
        page = request.args.get('page',1,type=int)
        if not 1 <= page <= 1000000:
            abort(400)
        with store.db() as db:
            rows = db.execute("""SELECT id,source,status,text,datetime(created,'unixepoch') as utc
                FROM messages WHERE (?='' OR status=?) AND (?='' OR source=?)
                ORDER BY created DESC,rowid DESC LIMIT 51 OFFSET ?""",
                (status,status,source,source,(page-1)*50)).fetchall()
        return render(NAV+"""<h1>Inbox</h1><form><label>Status <input name="status" value="{{ status }}"></label>
            <label>Source (owner or key:N) <input name="source" value="{{ filter_source }}"></label><button>Filter</button></form>
            {% for m in rows[:50] %}<p>{{ m.utc }} UTC · {{ m.source }} · <b>{{ m.status }}</b>
            <a href="/messages/{{ m.id }}">{{ m.text[:120] }}</a></p>{% endfor %}
            {% if rows|length > 50 %}<a href="{{ url_for('index',status=status,source=filter_source,page=page+1) }}">Next</a>{% endif %}""",
            rows=rows,status=status,filter_source=source,page=page)

    @app.get('/messages/<mid>')
    def detail(mid):
        row = store.get(mid)
        if row is None:
            abort(404)
        return render(NAV+"""<h1>{{ m.status }}</h1><p>ID {{ m.id }} · {{ m.source }} · policy v{{ m.version }}</p>
            <p>Created {{ created }} UTC · updated {{ updated }} UTC</p>
            <h2>Message</h2><pre>{{ m.text }}</pre><h2>Key instruction</h2><pre>{{ m.policy }}</pre>
            <h2>Result</h2><pre>{{ m.result or 'Pending' }}</pre>
            {% if m.status=='review' %}<p>Approving authorizes this exact message to run in the primary session.</p>
            {% for action in ('approve','reject') %}<form method="post" action="/messages/{{ m.id }}/{{ action }}">"""+
            CSRF+"""<button>{{ action }}</button></form>{% endfor %}{% endif %}""",
            m=row,created=utc(row['created']),updated=utc(row['updated']))


def utc(timestamp):
    from datetime import UTC, datetime
    return datetime.fromtimestamp(timestamp,UTC).strftime('%Y-%m-%d %H:%M:%S')
