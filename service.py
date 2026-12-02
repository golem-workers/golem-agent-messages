"""Management and loopback WSGI server for Golem Agent Messages."""
import argparse
import getpass
import os
from pathlib import Path
import signal
import sqlite3
import threading
from waitress import create_server
from werkzeug.security import generate_password_hash
from dispatch import handler
from inbox import Store
from journal import register
from panel import create_app


MIN_PASSWORD_LENGTH = 8


def backup(source, target):
    # Exclusive creation; neither backup nor restore overwrites an existing DB.
    uri = Path(source).resolve().as_uri()+'?mode=ro'
    with sqlite3.connect(uri,uri=True) as src:
        with open(target,'xb'):
            pass
        try:
            with sqlite3.connect(target) as dst:
                src.backup(dst)
                if dst.execute('PRAGMA integrity_check').fetchone()[0]!='ok':
                    raise RuntimeError('Snapshot integrity check failed')
        except BaseException:
            Path(target).unlink(missing_ok=True)
            raise


def serve(path, password_hash, key, port, bind='127.0.0.1'):
    s = Store(path)
    app = create_app(s,password_hash)
    stop,ready = threading.Event(),threading.Event()
    work = handler(s,key)
    def worker():
        try:
            s.run(work,stop,ready)
        finally:
            if ready.is_set() and not stop.is_set():
                # Fail closed. Supervisor can restart; ambiguous turn stays unknown.
                os._exit(1)
    thread = threading.Thread(target=worker,name='dispatch',daemon=True)
    register(app,s,lambda:thread.is_alive() and ready.is_set() and not stop.is_set())
    server = create_server(app,host=bind,port=port,threads=4,
                           max_request_body_size=65536,channel_timeout=30)
    def shutdown(*_):
        stop.set()
        s.wake.set()
        raise KeyboardInterrupt
    signal.signal(signal.SIGTERM,shutdown)
    try:
        thread.start()
        if not ready.wait(5):
            raise RuntimeError('Worker unavailable; check database and single-instance lock')
        server.run()
    except KeyboardInterrupt:
        pass
    finally:
        stop.set()
        s.wake.set()
        server.close()
        thread.join(timeout=145)


def main():
    os.umask(0o077)
    p = argparse.ArgumentParser()
    p.add_argument('--state',default='state')
    cmd = p.add_subparsers(dest='cmd',required=True)
    cmd.add_parser('init').add_argument('--password-file',type=Path,help='Read an owner-only password file instead of prompting')
    for name in ('backup','restore'):
        cmd.add_parser(name).add_argument('file')
    srv = cmd.add_parser('serve')
    srv.add_argument('--session-key',required=True)
    srv.add_argument('--port',type=int,default=8790)
    srv.add_argument('--bind',choices=('127.0.0.1','0.0.0.0'),default='127.0.0.1',
                     help='Use 0.0.0.0 only on an isolated Golem Workers endpoint target')
    args = p.parse_args()
    state = Path(args.state)
    state.mkdir(mode=0o700,parents=True,exist_ok=True)
    db,pw = state/'inbox.sqlite',state/'password.hash'
    if args.cmd=='init':
        if args.password_file is not None:
            import stat
            with args.password_file.open() as f:
                st = os.fstat(f.fileno())
                if not stat.S_ISREG(st.st_mode) or st.st_uid!=os.geteuid() or st.st_mode & 0o077:
                    p.error('Password file must be a regular file owned by this user with mode 0600 or stricter')
                password = f.read(1025).rstrip('\r\n')
            if not MIN_PASSWORD_LENGTH <= len(password) <= 1024 or not password.isprintable():
                p.error(f'Expected one printable password ({MIN_PASSWORD_LENGTH}–1024 characters)')
        else:
            password = getpass.getpass(f'New owner password ({MIN_PASSWORD_LENGTH}+ characters): ')
            if len(password) < MIN_PASSWORD_LENGTH or password != getpass.getpass('Confirm: '):
                p.error(f'Passwords must match and contain at least {MIN_PASSWORD_LENGTH} characters')
        with pw.open('x') as out:
            out.write(generate_password_hash(password))
    elif args.cmd=='backup':
        backup(db,args.file)
    elif args.cmd=='restore':
        backup(args.file,db)
    else:
        serve(db,pw.read_text().strip(),args.session_key,args.port,args.bind)


if __name__=='__main__':
    main()
