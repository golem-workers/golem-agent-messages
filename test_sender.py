import json
import os
from pathlib import Path
import subprocess
import sys
import threading
from werkzeug.serving import make_server
from panel import create_app
from journal import register
from test_panel import Fixture


class SenderTests(Fixture):
    def test_receipt_retry_conflict_and_revoked_token(self):
        app = create_app(self.s, "test-fixture")
        register(app, self.s, lambda: True)
        server = make_server('127.0.0.1', 0, app)
        thread = threading.Thread(target=server.serve_forever)
        thread.start()
        self.addCleanup(server.server_close)
        self.addCleanup(thread.join)
        self.addCleanup(server.shutdown)
        env = dict(os.environ, ENDPOINT_URL=f'http://127.0.0.1:{server.server_port}')
        env.pop('MESSAGES_TOKEN', None)
        script = Path(__file__).parent/'skills/golem-message-sender/scripts/inbox_api.py'

        def run(*args, text=''):
            return subprocess.run([sys.executable, script, *args], input=text, text=True,
                                  env=env, capture_output=True, timeout=5)

        self.assertEqual(json.loads(run('health').stdout), {'ok':True})
        env['MESSAGES_TOKEN'] = self.key()
        cmd = ('send','--request-id','order-42')
        first = json.loads(run(*cmd, text='Привет').stdout)
        self.assertEqual(first['status'], 'accepted')
        self.assertEqual(self.s.get(first['id'])['text'], 'Привет')
        self.assertEqual(json.loads(run(*cmd, text='Привет').stdout), first)
        self.assertIn('HTTP 409', run(*cmd, text='Другой текст').stderr)
        self.c.post('/keys/1/revoke',data={'csrf':self.csrf})
        failure = run(*cmd, text='Привет')
        self.assertNotEqual(failure.returncode, 0)
        self.assertIn('HTTP 401', failure.stderr)
        self.assertNotIn(env['MESSAGES_TOKEN'], failure.stderr+failure.stdout)
        env['ENDPOINT_URL'] = 'http://example.org'
        self.assertIn('trusted HTTPS origin', run(*cmd).stderr)
