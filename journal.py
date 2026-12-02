import json
from flask import abort, redirect, render_template as render, request, session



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
            counts = dict(db.execute("SELECT status,count(*) FROM messages GROUP BY status"))
            names = {'key:'+str(k):v for k,v in db.execute("SELECT id,name FROM keys")}
            rows = db.execute("""SELECT id,source,status,text,datetime(created,'unixepoch') as utc
                FROM messages WHERE (?='' OR status=?) AND (?='' OR source=?)
                ORDER BY created DESC,rowid DESC LIMIT 51 OFFSET ?""",
                (status,status,source,source,(page-1)*50)).fetchall()
        return render('app.html',view='index',rows=rows,status=status,src=source,page=page,
                      counts=counts,total=sum(counts.values()),names=names)

    @app.get('/messages/<mid>')
    def detail(mid):
        row = store.get(mid)
        if row is None:
            abort(404)
        result = json.loads(row['result']) if row['result'] else None
        return render('app.html',view='detail',m=row,result=result,
                      created=utc(row['created']),updated=utc(row['updated']))

def utc(timestamp):
    from datetime import UTC, datetime
    return datetime.fromtimestamp(timestamp,UTC).strftime('%Y-%m-%d %H:%M:%S')
