from test_panel import Fixture


class IntakeTest(Fixture):
    def test_api_and_form(self):
        url = '/api/messages'
        h = {'Authorization':'Bearer '+self.key(),'Idempotency-Key':'a'}
        def send(text):
            return self.c.post(url,json={'text':text},headers=h)
        self.assertEqual(self.c.post(url,json={}).status_code,401)
        self.assertEqual(send(' ').status_code,400)
        self.assertEqual(self.c.post(url,json={'text':'x','session':'main'},headers=h).status_code,400)
        self.assertIsNone(self.s.claim())
        r = send('hello')
        self.assertEqual(r.status_code,202)
        self.assertEqual(send('hello').json,r.json)
        self.assertEqual(send('other').status_code,409)
        self.assertEqual(self.s.claim()['id'],r.json['id'])
        self.assertIsNone(self.s.claim())
        r = self.c.post('/compose',data={'csrf':self.csrf,'text':'from UI'})
        self.assertEqual(r.status_code,303)
        self.assertEqual(self.s.claim()['source'],'owner')

    def test_quota(self):
        h = {'Authorization':'Bearer '+self.key()}
        for i in range(60):
            self.c.post('/api/messages',json={'text':''},headers=h)
        self.assertEqual(self.c.post('/api/messages',json={'text':'hi'},headers=h).status_code,429)
        self.assertIsNone(self.s.claim())

    def test_proxy_header_uses_same_key_and_rejects_conflict(self):
        token = self.key()
        def send(**headers):
            return self.c.post('/api/messages', json={'text':'proxy check'}, headers=headers)
        self.assertEqual(send(**{'X-GAM-Token':'invalid'}).status_code,401)
        self.assertEqual(send(**{'X-GAM-Token':token, 'Authorization':'Bearer other'}).status_code,401)
        self.assertEqual(send(**{'X-GAM-Token':'other', 'Authorization':'Bearer '+token}).status_code,401)
        self.assertIsNone(self.s.claim())
        self.assertEqual(send(**{'X-GAM-Token':token}).status_code,202)
        self.assertEqual(self.s.claim()['source'],'key:1')
