"""Both transports persist before acknowledging. Never accept routing metadata."""
from flask import abort, jsonify, redirect, render_template as render, request
from inbox import Conflict
from panel import authenticate


def valid(text):
    return isinstance(text,str) and text.strip() and len(text.encode('utf-8',errors='replace')) <= 8192 and not any(
        ord(ch)<32 and ch not in '\n\t' or 0xd800 <= ord(ch) <= 0xdfff for ch in text)


def register(app,store):
    limits = app.extensions['limits']

    @app.post('/api/messages')
    def receive():
        if not limits.allow('api-total',600):
            abort(429)
        auth = request.headers.get('Authorization','')
        # Managed HTTPS may remove Authorization; the same scoped key is still required.
        alt = request.headers.get('X-GAM-Token', '')
        token = auth[7:] if auth.startswith('Bearer ') else alt if not auth else ''
        key = authenticate(store, token) if not (alt and auth and alt != token) else None
        if key is None:
            abort(401)
        if not limits.allow(('key',key['id']),60):
            abort(429)
        data = request.get_json()
        if not isinstance(data,dict) or set(data) != {'text'} or not valid(data['text']):
            abort(400)
        idem = request.headers.get('Idempotency-Key')
        if idem is not None and (not 1 <= len(idem) <= 128 or not idem.isascii() or not idem.isprintable()):
            abort(400)
        try:
            mid = store.enqueue('key:'+str(key['id']),data['text'],key['policy'],key['version'],idem)
        except Conflict:
            abort(409)
        return jsonify(id=mid),202

    @app.route('/compose',methods=['GET','POST'])
    def compose():
        if request.method == 'GET':
            return render('app.html',view='compose')
        text = request.form.get('text','')
        if not valid(text):
            abort(400)
        mid = store.enqueue('owner',text)
        return redirect('/messages/'+mid,303)
