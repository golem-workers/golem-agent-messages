"""Client for one explicitly configured Golem Agent Messages inbox."""
import argparse
import http.client
import json
import os
import re
import sys
from urllib.parse import urlsplit


def main():
    parser = argparse.ArgumentParser(description=__doc__)
    commands = parser.add_subparsers(dest='command', required=True)
    commands.add_parser('health', help='Check availability without sending a token')
    send = commands.add_parser('send', help='Read exact UTF-8 message from stdin')
    send.add_argument('--request-id', required=True, help='Stable id for this logical message')
    args = parser.parse_args()
    base = urlsplit(os.environ.get('ENDPOINT_URL', ''))
    secure = base.scheme == 'https'
    if (not base.hostname or base.username is not None or base.password is not None
            or base.path not in ('', '/') or base.query or base.fragment
            or not (secure or base.scheme == 'http' and base.hostname in ('127.0.0.1', '::1'))):
        parser.error('ENDPOINT_URL must be a trusted HTTPS origin (HTTP only on literal loopback)')
    from urllib.request import build_opener, HTTPRedirectHandler, Request
    from urllib.error import HTTPError
    class NoRedirect(HTTPRedirectHandler):
        def redirect_request(self, *args):
            return None
    class Transport:
        def request(self, method, path, body=None, headers=None):
            req = Request(base.geturl().rstrip('/')+path, body, headers or {}, method=method)
            try:
                self.response = build_opener(NoRedirect()).open(req, timeout=15)
            except HTTPError as exc:
                self.response = exc
        def getresponse(self):
            return self.response
        def close(self):
            if hasattr(self, 'response'):
                self.response.close()
    conn = Transport()
    try:
        if args.command == 'health':
            conn.request('GET', '/healthz')
        else:
            token = os.environ.get('MESSAGES_TOKEN', '')
            if not token or not token.isascii() or not token.isprintable():
                parser.error('Provide the sender API key via MESSAGES_TOKEN')
            if not re.fullmatch(r'[A-Za-z0-9._:-]{1,128}', args.request_id):
                parser.error('Invalid request ID (use 1–128 letters, digits or ._:-)')
            raw = sys.stdin.buffer.read(8193)
            if len(raw) > 8192:
                parser.error('Message exceeds 8192 bytes')
            message = raw.decode('utf-8')
            if not message.strip() or any(ord(c) < 32 and c not in '\n\t' for c in message):
                parser.error('Empty message or unsupported control character')
            conn.request('POST', '/api/messages', json.dumps({'text': message}).encode(),
                         {'X-GAM-Token': token, 'Content-Type': 'application/json',
                          'Idempotency-Key': args.request_id})
        r = conn.getresponse()
        if r.status != (200 if args.command == 'health' else 202):
            # Never follow redirects, or print an untrusted response body.
            sys.exit(f'HTTP {r.status}: no confirmed receipt')
        data = json.loads(r.read(4096))
        if args.command == 'health' and isinstance(data, dict) and data.get('ok') is True:
            print('{"ok":true}')
        elif args.command == 'send' and isinstance(data, dict) and re.fullmatch('[a-f0-9]{32}', str(data.get('id'))):
            print(json.dumps({'status':'accepted','id':data['id'],'request_id':args.request_id}))
        else:
            sys.exit('Unexpected response; no confirmed receipt')
    finally:
        conn.close()


if __name__ == '__main__':
    try:
        main()
    except (OSError, ValueError, http.client.HTTPException):
        sys.exit('Invalid input, network failure or invalid response; no confirmed receipt')
