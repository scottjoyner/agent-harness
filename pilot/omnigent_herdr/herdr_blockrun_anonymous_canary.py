#!/usr/bin/env python3
"""Research-only one-shot, anonymous BlockRun through a HERDR-controlled sandbox pane."""
import hashlib, json, os, pathlib, pty, re, secrets, shutil, socket, ssl, struct, subprocess, tempfile, threading, time, urllib.error, urllib.request, fcntl, termios

MODEL='poolside/laguna-xs-2.1'
URL='https://blockrun.ai/api/v1/chat/completions'
HERDR_SHA='2a02fed16beb651ef006e1d43f048f652ca4dc58ad053cd2d44450563d5c54b7'
CLIENT=r'''
import json,pathlib,socket,hashlib
q=json.loads(pathlib.Path('/workspace/req.json').read_text())
with socket.socket(socket.AF_UNIX,socket.SOCK_STREAM) as s:
 s.settimeout(27);s.connect('/run/blockrun/one.sock');s.sendall(json.dumps(q).encode());s.shutdown(socket.SHUT_WR)
 data=b''
 while True:
  b=s.recv(4096)
  if not b:break
  data+=b
x=json.loads(data)
assert x['nonce']==q['nonce']
print('HERDR_RECEIPT='+hashlib.sha256(json.dumps(x,sort_keys=True).encode()).hexdigest()[:24],flush=True)
'''
GUEST=r'''
import json,pty,os,subprocess,time,fcntl,termios,struct,re,pathlib,socket,errno
s=dict(x.split(':',1) for x in pathlib.Path('/proc/self/status').read_text().splitlines() if ':' in x)
assert int(s['CapEff'].strip(),16)==0 and s['NoNewPrivs'].strip()=='1'
assert not pathlib.Path('/home/scott').exists()
with socket.socket() as sock:assert sock.connect_ex(('192.0.2.1',443)) in (errno.ENETUNREACH,errno.EHOSTUNREACH,errno.ENETDOWN)
pid,fd=pty.fork()
if pid==0:
 fcntl.ioctl(1,termios.TIOCSWINSZ,struct.pack('HHHH',40,120,0,0))
 os.environ.update({'TERM':'xterm','HOME':'/workspace','SHELL':'/bin/bash'})
 os.execv('/app/herdr',['/app/herdr','--session','blockrun-anonymous-once'])
fcntl.ioctl(fd,termios.TIOCSWINSZ,struct.pack('HHHH',40,120,0,0))
time.sleep(3)
def ctl(*argv):
 return subprocess.run(['/app/herdr','--session','blockrun-anonymous-once',*argv],capture_output=True,text=True,timeout=4)
p=ctl('pane','list');assert p.returncode==0
rows=json.loads(p.stdout)['result']['panes'];assert len(rows)==1
pane=rows[0]['pane_id'];assert isinstance(pane,str) and re.fullmatch('[A-Za-z0-9_:.-]{1,150}',pane)
r=ctl('pane','run',pane,'python3 -B /app/client.py');assert r.returncode==0
nonce=json.loads(pathlib.Path('/workspace/req.json').read_text())['nonce']
for _ in range(26):
 time.sleep(1)
 row=ctl('pane','read',pane,'--source','recent','--lines','30')
 m=re.search(r'HERDR_RECEIPT=([a-f0-9]{24})',row.stdout)
 if m:
  print('HERDR_BROKER_RECEIPT='+m.group(1),flush=True)
  break
else:raise RuntimeError('missing_result')
'''

CATALOG_URL = "https://blockrun.ai/api/v1/models"


def _zero_price(v):
    return type(v) in (int, float) and v == 0


def catalog_free_exact(opener):
    """Fail closed if live provider prices do not explicitly say free."""
    req=urllib.request.Request(CATALOG_URL,method="GET",
            headers={"Accept":"application/json",
                     "User-Agent":"herdr-blockrun-public-catalog/1"})
    with opener.open(req,timeout=8) as resp:
        if resp.status!=200 or resp.url!=CATALOG_URL:
            return False
        raw=resp.read(1_500_001)
    if len(raw)>1_500_000:return False
    catalog=json.loads(raw)
    entries=catalog.get("data") if isinstance(catalog,dict) else None
    if not isinstance(entries,list) or len(entries)>4096:
        return False
    exact=[x for x in entries if isinstance(x,dict) and x.get("id")==MODEL]
    if len(exact)!=1:
        return False
    m=exact[0]
    pricing=m.get("pricing")
    return (m.get("billing_mode")=="free"
            and isinstance(pricing,dict)
            and _zero_price(pricing.get("input"))
            and _zero_price(pricing.get("output")))


def do_post(*, opener=None):
    # Never hold a wallet, bearer token, API key or x402 payment header.
    # A provider asking for payment results in a refusal, never a retry.
    class NoRedirect(urllib.request.HTTPRedirectHandler):
        def redirect_request(self,*args,**kwargs):return None
    if opener is None:
        opener=urllib.request.build_opener(
            urllib.request.HTTPSHandler(context=ssl.create_default_context()),
            urllib.request.ProxyHandler({}),NoRedirect())
    try:
        if not catalog_free_exact(opener):
            return {"status":"CATALOG_FREE_GATE_HOLD",
                    "catalog_free_exact":False,
                    "external_provider_inference_requests":0}
    except Exception as e:
        return {"status":"CATALOG_UNAVAILABLE",
                "catalog_free_exact":False,"error_class":type(e).__name__,
                "external_provider_inference_requests":0}
    payload=json.dumps({
        "model":MODEL,"messages":[{"role":"user","content":"Reply with one word: ORBIT"}],
        "max_tokens":48,"stream":False,"temperature":0
    },sort_keys=True).encode()
    req=urllib.request.Request(URL,data=payload,method="POST",
        headers={"Accept":"application/json",
                 "Content-Type":"application/json",
                 "User-Agent":"herdr-blockrun-anonymous-research/1"})
    try:
        with opener.open(req,timeout=21) as resp:
            if resp.status!=200 or resp.url!=URL:
                return {"http_status":resp.status,"status":"REJECT",
                        "catalog_free_exact":True,
                        "external_provider_inference_requests":1}
            # BlockRun explicitly documents the X-Fallback-Model header.
            # A fallback may be a different model even when the response
            # body echoes the requested model. Never treat that as an
            # independently verified exact free-model response.
            fallback=resp.headers.get("X-Fallback-Model")
            if fallback is not None:
                return {"http_status":200,"status":"FALLBACK_MODEL_HOLD",
                        "catalog_free_exact":True,
                        "fallback_header_absent":False,
                        "external_provider_inference_requests":1}
            body=resp.read(65537)
        if len(body)>65536:
            return {"status":"OVERSIZE","catalog_free_exact":True,
                    "external_provider_inference_requests":1}
        obj=json.loads(body)
        choice=obj.get("choices")
        message=choice[0].get("message") if isinstance(choice,list) and len(choice)==1 and isinstance(choice[0],dict) else None
        content=message.get("content") if isinstance(message,dict) else None
        if not isinstance(content,str):
            return {"http_status":200,"status":"NO_TEXT",
                    "catalog_free_exact":True,
                    "external_provider_inference_requests":1}
        answer=content.strip().strip(chr(34)+chr(39)+chr(0x201c)+chr(0x201d)).strip()
        return {
            "http_status":200,"status":"RESPONSE",
            "text_present":bool(content.strip()),
            "exact_answer_passed":answer in ("ORBIT","ORBIT.","ORBIT!"),
            "response_sha256":hashlib.sha256(content.encode()).hexdigest(),
            "model_returned_exact":obj.get("model")==MODEL,
            "fallback_header_absent":True,
            "catalog_free_exact":True,
            "free_without_payment_credentials":True,
            "external_provider_inference_requests":1,
            "independently_verified_billing":False,
        }
    except urllib.error.HTTPError as e:
        return {"http_status":e.code,"status":"HTTP_ERROR",
                "catalog_free_exact":True,"external_provider_inference_requests":1}
    except Exception as e:
        return {"status":"FAIL","error_class":type(e).__name__,
                "catalog_free_exact":True,"external_provider_inference_requests":1}


def run(herdr, *, offline=False):
    outcome={'host':socket.gethostname(),'model':MODEL,'credential_used':False,'provider_requests_sent':0,'herdr_attributed':False,'model_response_received':False,'production_dispatch_authorized':False,'decision':'HOLD','mode':'OFFLINE_MOCK' if offline else 'BLOCKRUN_ANONYMOUS_LIVE'}
    if outcome['host']!='destroyer' or hashlib.sha256(pathlib.Path(herdr).read_bytes()).hexdigest()!=HERDR_SHA or not shutil.which('bwrap'):
        outcome['error']='PREFLIGHT_DENIED';return outcome
    with tempfile.TemporaryDirectory(prefix='herdr-anon-blockrun-') as td:
        td=pathlib.Path(td);(td/'app').mkdir();(td/'broker').mkdir();(td/'work').mkdir()
        (td/'app/client.py').write_text(CLIENT);(td/'app/guest.py').write_text(GUEST)
        nonce=secrets.token_hex(16)
        (td/'work/req.json').write_text(json.dumps({'schema':1,'op':'fixed_synthetic','model':MODEL,'nonce':nonce}))
        path=td/'broker/one.sock';ready=threading.Event();shared={'count':0}
        def serve():
            try:
                with socket.socket(socket.AF_UNIX) as server:
                    server.bind(str(path));os.chmod(path,0o600);server.listen(1);server.settimeout(35);ready.set()
                    with server.accept()[0] as conn:
                        conn.settimeout(28)
                        _pid,uid,_gid=struct.unpack('3i',conn.getsockopt(socket.SOL_SOCKET,socket.SO_PEERCRED,12))
                        raw=conn.recv(1024)
                        expected={'schema':1,'op':'fixed_synthetic','model':MODEL,'nonce':nonce}
                        try:request=json.loads(raw)
                        except ValueError:request=None
                        if uid==os.getuid() and request==expected:
                            shared['count']=1;response=({'status':'MOCK','text_present':True,'response_sha256':'test_only'} if offline else do_post())
                        else:response={'status':'DENIED'}
                        response['nonce']=nonce
                        shared['response']=response
                        conn.sendall(json.dumps(response).encode())
            except Exception as e:shared['error_type']=type(e).__name__;ready.set()
        t=threading.Thread(target=serve,daemon=True);t.start();assert ready.wait(2)
        cmd=['bwrap','--unshare-user','--unshare-pid','--unshare-net','--unshare-ipc','--unshare-uts','--die-with-parent','--new-session','--clearenv','--cap-drop','ALL','--dir','/usr','--ro-bind','/usr','/usr','--symlink','usr/bin','/bin','--symlink','usr/lib','/lib','--symlink','usr/lib64','/lib64','--dev','/dev','--proc','/proc','--tmpfs','/tmp','--dir','/workspace','--bind',str(td/'work'),'/workspace','--dir','/app','--ro-bind',str(herdr),'/app/herdr','--ro-bind',str(td/'app/client.py'),'/app/client.py','--ro-bind',str(td/'app/guest.py'),'/app/guest.py','--dir','/run','--dir','/run/blockrun','--ro-bind',str(td/'broker'),'/run/blockrun','--setenv','HOME','/workspace','--setenv','PATH','/usr/bin:/bin','--setenv','TERM','xterm','--setenv','SHELL','/bin/bash','--chdir','/workspace','--','/usr/bin/python3','-B','/app/guest.py']
        try:p=subprocess.run(cmd,stdin=subprocess.DEVNULL,capture_output=True,text=True,timeout=35,env={'PATH':'/usr/bin:/bin','LANG':'C'})
        except (OSError,subprocess.TimeoutExpired):outcome['error']='SANDBOX_TIMEOUT';return outcome
        outcome['provider_requests_sent']=0 if offline else (
            shared.get('response',{}).get('external_provider_inference_requests',0)
            if isinstance(shared.get('response'),dict) else 0)
        if offline:
            outcome['guest_stdout_tail']=p.stdout[-700:]
            outcome['guest_stderr_tail']=p.stderr[-700:]
        outcome['broker_messages_accepted']=shared['count'];outcome['guest_exit']=p.returncode
        outcome['guest_error_class']='RuntimeError' if 'RuntimeError:' in p.stderr else ('AssertionError' if 'AssertionError' in p.stderr else ('TimeoutExpired' if 'TimeoutExpired' in p.stderr else None))
        response=shared.get('response',{})
        outcome['provider_http_status']=response.get('http_status');outcome['provider_response_status']=response.get('status')
        outcome['provider_error_class']=response.get('error_class')
        outcome['model_response_received']=response.get('status')=='RESPONSE' and response.get('text_present') is True
        outcome['exact_answer_passed']=response.get('exact_answer_passed') is True
        outcome['catalog_free_exact']=response.get('catalog_free_exact') is True
        outcome['fallback_header_absent']=response.get('fallback_header_absent') is True
        outcome['model_identity_verified']=response.get('model_returned_exact') is True
        outcome['free_without_payment_credentials']=response.get('free_without_payment_credentials') is True
        outcome['external_provider_inference_requests']=response.get('external_provider_inference_requests',0)
        outcome['independently_verified_vendor_billing']=False
        found=re.search(r'HERDR_BROKER_RECEIPT=([a-f0-9]{24})',p.stdout)
        if found:
            witness_hash=hashlib.sha256(json.dumps(response,sort_keys=True).encode()).hexdigest()[:24]
            outcome['herdr_broker_roundtrip_verified']=p.returncode==0 and found.group(1)==witness_hash and shared['count']==1
            outcome['herdr_attributed']=outcome['herdr_broker_roundtrip_verified'] and not offline
        if shared.get('error_type'):outcome['broker_error_type']=shared['error_type']
    return outcome

if __name__=='__main__':
 import argparse
 parser=argparse.ArgumentParser();parser.add_argument('--herdr',required=True);parser.add_argument('--execute',action='store_true');parser.add_argument('--offline',action='store_true');a=parser.parse_args()
 if not a.execute and not a.offline:raise SystemExit('HOLD: opt in --execute; no calls sent')
 x=run(a.herdr,offline=a.offline);print(json.dumps(x,sort_keys=True,indent=2));raise SystemExit(0 if (x.get('herdr_broker_roundtrip_verified') if a.offline else x['herdr_attributed'] and x['model_response_received'] and x['exact_answer_passed'] and x['catalog_free_exact'] and x['model_identity_verified'] and x['fallback_header_absent'] and x['free_without_payment_credentials']) else 2)
