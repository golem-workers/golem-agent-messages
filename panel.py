"""Owner UI. A separate high-entropy bearer authenticates each API source."""
import os
import socket
import hashlib
import hmac
import secrets
import threading
import time
from datetime import timedelta
from flask import Flask, abort, redirect, render_template as render, request, session
from werkzeug.exceptions import HTTPException
from werkzeug.security import check_password_hash



class Limits:
    """Fixed windows per bounded identity, plus global pre-auth bucket."""
    def __init__(self):
        self.items = {}
        self.lock = threading.Lock()

    def allow(self, key, cap, seconds=60):
        epoch = int(time.monotonic() // seconds)
        with self.lock:
            previous, count = self.items.get(key, (epoch, 0))
            count = count + 1 if epoch == previous else 1
            self.items[key] = (epoch, count)
            return count <= cap


def digest(secret):
    return hashlib.sha256(secret.encode()).hexdigest()


def authenticate(store, token):
    if not token or len(token) > 200:
        return None
    with store.db() as db:
        return db.execute('SELECT id,name,policy,version FROM keys WHERE hash=? AND active=1',
                          (digest(token),)).fetchone()


def create_app(store, password_hash):
    app = Flask(__name__)
    name = os.environ.get('GAM_AGENT_NAME',socket.gethostname()).strip()
    if not name or len(name)>80 or not name.isprintable():
        raise ValueError('GAM_AGENT_NAME must be 1–80 printable characters')
    app.jinja_env.globals['agent_name'] = name

    @app.errorhandler(HTTPException)
    def http_error(exc):
        response = exc.get_response()
        if not request.path.startswith('/api/') and request.path != '/healthz':
            response.set_data(render('app.html',view='problem',code=exc.code,problem=exc.name))
        return response

    app.config.update(SECRET_KEY=secrets.token_bytes(32), SESSION_COOKIE_SECURE=True,
                      SESSION_COOKIE_HTTPONLY=True, SESSION_COOKIE_SAMESITE='Strict',
                      PERMANENT_SESSION_LIFETIME=timedelta(hours=8), MAX_CONTENT_LENGTH=65536)
    limits = Limits()
    app.extensions['limits'] = limits
    with store.db() as db:
        db.execute("""CREATE TABLE IF NOT EXISTS keys(
            id INTEGER PRIMARY KEY, name TEXT NOT NULL, hash TEXT NOT NULL UNIQUE,
            policy TEXT NOT NULL, version INTEGER NOT NULL DEFAULT 1,
            active INTEGER NOT NULL DEFAULT 1)""")

    @app.before_request
    def guard():
        if request.endpoint in (None,'static') or request.path.startswith('/api/') or request.path == '/healthz':
            return
        if request.endpoint != 'login' and not session.get('owner'):
            if request.endpoint == 'index':
                return redirect('/login')
            abort(401)
        if request.method == 'POST':
            csrf = session.get('csrf')
            if not csrf or not hmac.compare_digest(csrf.encode(),request.form.get('csrf','').encode()):
                abort(403)

    @app.after_request
    def headers(response):
        response.headers.update({'Cache-Control':'no-store','X-Content-Type-Options':'nosniff',
            'Referrer-Policy':'no-referrer','Content-Security-Policy':
            "default-src 'none'; style-src 'self'; img-src 'self'; form-action 'self'; frame-ancestors 'none'; base-uri 'none'"})
        return response

    @app.route('/login',methods=['GET','POST'])
    def login():
        if request.method == 'GET':
            session.setdefault('csrf',secrets.token_urlsafe(24))
            return render('app.html',view='login')
        if not limits.allow('login',10):
            abort(429)
        if not check_password_hash(password_hash,request.form.get('password','')):
            abort(401)
        session.clear()
        session.update(owner=True,csrf=secrets.token_urlsafe(24))
        session.permanent = True
        return redirect('/keys')

    @app.post('/logout')
    def logout():
        session.clear()
        return redirect('/login')

    @app.get('/keys')
    def keys():
        with store.db() as db:
            rows = db.execute('SELECT id,name,policy,version,active FROM keys ORDER BY id DESC').fetchall()
        return render('app.html',view='keys',rows=rows)

    @app.post('/keys')
    def new_key():
        name = request.form.get('name','').strip()
        policy = request.form.get('policy','').strip()
        if not (0 < len(name) <= 100 and 0 < len(policy) <= 4096):
            abort(400)
        token = 'gam_'+secrets.token_urlsafe(32)
        with store.db() as db:
            db.execute('INSERT INTO keys(name,hash,policy) VALUES(?,?,?)',(name,digest(token),policy))
        return render('app.html',view='issued',token=token),201

    @app.post('/keys/<int:kid>/<action>')
    def change_key(kid,action):
        with store.db() as db:
            if action == 'revoke':
                cur = db.execute('UPDATE keys SET active=0,version=version+1 WHERE id=? AND active=1',(kid,))
            elif action == 'edit':
                policy = request.form.get('policy','').strip()
                if not 0 < len(policy) <= 4096:
                    abort(400)
                cur = db.execute('UPDATE keys SET policy=?,version=version+1 WHERE id=? AND active=1',(policy,kid))
            else:
                abort(404)
            if not cur.rowcount:
                abort(404)
        return redirect('/keys')

    from intake import register
    register(app,store)

    from review import register as review_routes
    review_routes(app,store)

    return app
