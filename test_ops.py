import os
from journal import register
from service import backup
from inbox import Store
from test_panel import Fixture


class OpsTest(Fixture):
    def test_backup_restore(self):
        mid = self.s.enqueue('owner','<script>test</script>')
        self.s.claim()
        self.s.finish(mid,'answered',{'text':'<unsafe>'})
        copy = self.s.path+'.bak'
        backup(self.s.path,copy)
        with self.assertRaises(FileExistsError):
            backup(self.s.path,copy)
        restored = self.s.path+'.restored'
        backup(copy,restored)
        s = Store(restored)
        from panel import create_app
        app = create_app(s,'unused')
        register(app,s,lambda:True)
        c = app.test_client()
        self.assertEqual(c.get('/healthz').status_code,200)
        self.assertEqual(c.get('/').status_code,302)
        with c.session_transaction() as sess:
            sess['owner']=True
        self.assertEqual(c.get('/').status_code,200)
        self.assertIn(mid.encode(),c.get('/').data)
        self.assertNotIn(b'<script>',c.get('/').data)
        detail = c.get('/messages/'+mid).data
        self.assertIn(b'answered',detail)
        self.assertIn(b'&lt;unsafe&gt;',detail)
        self.assertNotIn(mid.encode(),c.get('/?status=unknown').data)
