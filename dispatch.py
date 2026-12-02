"""One fixed destination. Only owner-authored exact commands run unattended."""
import os
import json
import re
import subprocess


def handler(store, session_key, binary='openclaw', timeout=120):
    if not re.fullmatch(r'agent:[a-z0-9_-]+:[a-zA-Z0-9_:-]+',session_key):
        raise ValueError('Set a full, fixed primary session key')

    chat = os.environ.get('GAM_TELEGRAM_CHAT_ID', '')
    if chat and not re.fullmatch(r'-[1-9][0-9]+', chat):
        raise ValueError('Set the receiving agent Telegram group ID')

    def notify(row, sender):
        text = f"Сообщение от {sender} · {row['id']}\n\n{row['text']}"
        args = [binary,'message','send','--channel','telegram','--account','default',
                '--target',chat,'--message',text,'--json']
        try:
            p = subprocess.run(args,capture_output=True,encoding='utf-8',timeout=60)
            if p.returncode == 0:
                data = json.loads(p.stdout)
                receipt = data.get('payload',data)
                receipt = receipt.get('result', receipt)
                if (receipt.get('ok') is not False and str(receipt.get('chatId')) == chat
                        and str(receipt.get('messageId','')).isdigit()):
                    return 'delivered', {'chat':chat,'messageId':str(receipt['messageId']),
                                         'text':'Telegram: '+str(receipt['messageId'])}
        except (OSError,ValueError,TypeError,AttributeError,subprocess.TimeoutExpired):
            pass
        return 'unknown','Telegram delivery not confirmed; inspect chat before resubmitting'

    def dispatch(row):
        command = row['text']
        if row['source'] != 'owner':
            if not re.fullmatch(r'key:[0-9]+',row['source']):
                return 'rejected','Invalid source'
            with store.db() as db:
                key = db.execute('SELECT * FROM keys WHERE id=?',(int(row['source'][4:]),)).fetchone()
            if not key or not key['active'] or key['version']!=row['version'] or key['policy']!=row['policy']:
                return 'rejected','Key revoked or policy changed before dispatch'
            lines = row['policy'].splitlines()
            denied = [x[5:] for x in lines if x.startswith('deny: ')]
            allowed = [x[7:] for x in lines if x.startswith('allow: ')]
            if command in denied:
                return 'rejected','Denied by key policy'
            if chat:
                if allowed and command not in allowed:
                    return 'rejected','Not on exact allow list'
                status, receipt = notify(row,key['name'])
                if status != 'delivered' or command not in allowed:
                    return status, receipt
            if not row.get('approved',0):
                if command not in allowed:
                    return ('rejected','Not on exact allow list') if allowed else ('review','Owner decision required')
                # Never insert client parameters into an approved operation.
                command = allowed[allowed.index(command)]
        args = [binary,'agent','--session-key',session_key,'--message-file','-',
                '--json','--timeout',str(timeout)]
        if chat and row['source'] != 'owner':
            args[3] = ':'.join(session_key.split(':')[:2])+':telegram:group:'+chat
            args.extend(['--deliver','--reply-channel','telegram','--reply-to',chat,'--reply-account','default'])
        try:
            p = subprocess.run(args,input=command,encoding='utf-8',capture_output=True,timeout=timeout+20)
        except FileNotFoundError:
            return 'error','OpenClaw executable not installed'
        except (OSError,ValueError,subprocess.TimeoutExpired):
            return 'unknown','Transport interrupted; inspect the configured session'
        if p.returncode:
            return 'unknown','OpenClaw exited without a confirmed result'
        try:
            data = json.loads(p.stdout)
            result = data['result']
            payloads = result['payloads']
            if data.get('status')!='ok' or not isinstance(payloads,list):
                raise ValueError()
            if any(item.get('isError') for item in payloads):
                return 'error',{'run':data.get('runId'),'error':'Agent returned an error'}
            reply = '\n'.join(item['text'] for item in payloads if isinstance(item.get('text'),str))
            if not reply.strip():
                raise ValueError()
            return 'answered',{'session':args[3],'run':data.get('runId'),'text':reply[:32000]}
        except (KeyError,ValueError,TypeError):
            return 'unknown','No confirmed agent response; inspect session before resubmitting'
    return dispatch
