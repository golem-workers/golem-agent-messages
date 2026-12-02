from werkzeug.security import generate_password_hash
import os
import tempfile
import unittest
from pathlib import Path
from unittest.mock import patch
from inbox import Store
from panel import create_app
from journal import register


class IdentityTests(unittest.TestCase):
    def test_owner_guest_and_error_pages_share_escaped_identity(self):
        with tempfile.TemporaryDirectory() as td, patch.dict(os.environ, GAM_AGENT_NAME='QA <Alpha>'):
            store = Store(Path(td)/'db.sqlite')
            app = create_app(store,generate_password_hash('test'))
            register(app,store,lambda:True)
            client = app.test_client()
            def check(url, status):
                r = client.get(url)
                self.assertEqual(r.status_code,status)
                self.assertIn(b'data-agent="QA &lt;Alpha&gt;"',r.data)
                self.assertIn(b'class="agent-name">QA &lt;Alpha&gt;</strong>',r.data)
            check('/login',200)
            check('/keys',401)
            client.get('/login')
            with client.session_transaction() as sess:
                csrf = sess['csrf']
            client.post('/login', data={'csrf':csrf,'password':'test'})
            for path in ('/','/compose','/keys','/messages/'+store.enqueue('owner','demo')):
                check(path,200)
            check('/not-found',404)
            self.assertEqual(client.get('/healthz').json,{'ok':True})
