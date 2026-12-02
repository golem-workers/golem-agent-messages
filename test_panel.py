import os
import re
import tempfile
import unittest
from werkzeug.security import generate_password_hash
from inbox import Store
from panel import create_app, authenticate


class Fixture(unittest.TestCase):
    def setUp(self):
        d = tempfile.TemporaryDirectory()
        self.addCleanup(d.cleanup)
        self.s = Store(os.path.join(d.name,'db.sqlite'))
        self.app = create_app(self.s,generate_password_hash('owner-test'))
        self.c = self.app.test_client()
        self.c.get('/login')
        with self.c.session_transaction() as sess:
            csrf = sess['csrf']
        self.c.post('/login',data={'csrf':csrf,'password':'owner-test'})
        with self.c.session_transaction() as sess:
            self.csrf = sess['csrf']

    def key(self,policy='test'):
        r = self.c.post('/keys',data={'csrf':self.csrf,'name':'tester','policy':policy})
        assert r.status_code == 201
        return re.search(rb'<code>([^<]+)',r.data)[1].decode()


class PanelTest(Fixture):
    def test_auth_edit_revoke(self):
        t = self.key()
        self.assertEqual(authenticate(self.s,t)['version'],1)
        self.assertIsNone(authenticate(self.s,'owner-test'))
        guest = self.app.test_client()
        self.assertEqual(guest.get('/keys',headers={'Authorization':'Bearer '+t}).status_code,401)
        self.assertEqual(self.c.post('/keys/1/revoke').status_code,403)
        self.c.post('/keys/1/edit',data={'csrf':self.csrf,'policy':'new'})
        self.assertEqual(authenticate(self.s,t)['version'],2)
        self.assertNotIn(t.encode(),self.c.get('/keys').data)
        self.c.post('/keys/1/revoke',data={'csrf':self.csrf})
        self.assertIsNone(authenticate(self.s,t))
