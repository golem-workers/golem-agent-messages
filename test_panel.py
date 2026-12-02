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

class RememberedLoginTest(Fixture):
    def test_restart_expiry_rotation_and_revocation(self):
        # A fresh app + cookie jar models a service and browser restart.
        name = self.app.config['SESSION_COOKIE_NAME']
        remembered = self.c.get_cookie(name)
        self.assertTrue(remembered.secure and remembered.http_only)
        self.assertEqual(remembered.same_site, 'Strict')
        self.assertIsNotNone(remembered.expires)
        # Reuse the production hash, not a new random password salt.
        from unittest.mock import patch
        from time import time
        password_hash = generate_password_hash('new-password')
        app = create_app(self.s,password_hash)
        fresh = app.test_client()
        fresh.set_cookie(name,remembered.value)
        self.assertEqual(fresh.get('/keys').status_code,401)
        fresh.get('/login')
        with fresh.session_transaction() as sess:
            csrf = sess['csrf']
        fresh.post('/login', data={'csrf':csrf,'password':'new-password'})
        token = fresh.get_cookie(name).value
        resumed = create_app(self.s,password_hash).test_client()
        resumed.set_cookie(name,token)
        self.assertEqual(resumed.get('/keys').status_code,200)
        with patch('time.time', return_value=time()+31*86400):
            self.assertEqual(resumed.get('/keys').status_code,401)
        with fresh.session_transaction() as sess:
            csrf = sess['csrf']
        fresh.post('/logout',data={'csrf':csrf})
        resumed.set_cookie(name,token)
        self.assertEqual(resumed.get('/keys').status_code,401)
