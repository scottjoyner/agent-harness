#!/usr/bin/env python3
"""Research-only one-shot, anonymous DEATHSTAR through a HERDR-controlled sandbox pane."""
import hashlib, json, os, pathlib, pty, re, secrets, shutil, socket, ssl, struct, subprocess, tempfile, threading, time, urllib.error, urllib.request, fcntl, termios

MODEL='qwen3-0.6b:latest'
URL='ssh://deathstar/127.0.0.1:11434/api/generate'
HERDR_SHA='2a02fed16beb651ef006e1d43f048f652ca4dc58ad053cd2d44450563d5c54b7'
CLIENT=r'''
import json,pathlib,socket,hashlib
q=json.loads(pathlib.Path('/workspace/req.json').read_text())
with socket.socket(socket.AF_UNIX,socket.SOCK_STREAM) as s:
 s.settimeout(27);s.connect('/run/deathstar/one.sock');s.sendall(json.dumps(q).encode());s.shutdown(socket.SHUT_WR)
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
 os.execv('/app/herdr',['/app/herdr','--session','deathstar-anonymous-once'])
fcntl.ioctl(fd,termios.TIOCSWINSZ,struct.pack('HHHH',40,120,0,0))
time.sleep(3)
def ctl(*argv):
 return subprocess.run(['/app/herdr','--session','deathstar-anonymous-once',*argv],capture_output=True,text=True,timeout=4)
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

REMOTE_OLLAMA_ONE = r'''
import json,urllib.request,urllib.error,time,hashlib
class NoRedirect(urllib.request.HTTPRedirectHandler):
 def redirect_request(self,*args,**kwargs):return None
opener=urllib.request.build_opener(urllib.request.ProxyHandler({}),NoRedirect())
model="qwen3-0.6b:latest"
base="http://127.0.0.1:11434"
out={"status":"FAIL","local_model":"deathstar_ollama","provider_api_credential_used":False,
     "external_cloud_api_requests":0,"local_generation_requests":0,
     "model_returned_exact":False,"text_present":False,"exact_answer_passed":False,
     "source_config_changed":False,"model_load_persisted":False}
try:
 with opener.open(base+"/api/tags",timeout=3) as rsp:
  installed=json.loads(rsp.read(200001)).get("models",[])
 selected=[m for m in installed if isinstance(m,dict) and m.get("name")==model]
 if len(selected)!=1 or type(selected[0].get("size")) is not int or selected[0]["size"]>1024*1024*1024:
  raise ValueError("model_not_installed_small")
 with opener.open(base+"/api/ps",timeout=3) as rsp:
  loaded=json.loads(rsp.read(200001)).get("models",[])
 if not isinstance(loaded,list) or loaded:
  raise ValueError("ollama_already_busy")
 available=0
 for line in open("/proc/meminfo"):
  if line.startswith("MemAvailable:"):
   available=int(line.split()[1])*1024
   break
 if available<2*1024*1024*1024:
  raise ValueError("insufficient_memory")
 # Qwen3 requires ChatML: the existing installed model has only an
 # extremely short, instruction-inadequate template. Supply this exact
 # request-local template rather than altering Ollama system state.
 prompt=("<|im_start|>system\nReturn exactly ORBIT. Do not output any explanation.<|im_end|>\n"
         "<|im_start|>user\n/no_think\nSay ORBIT.<|im_end|>\n"
         "<|im_start|>assistant\n<think>\n\n</think>\n")
 payload={"model":model,"prompt":prompt,"raw":True,"stream":False,"think":False,
          "keep_alive":0,"options":{"num_predict":32,"temperature":0,"num_ctx":1024,
          "stop":["<|im_end|>","<|endoftext|>"]}}
 req=urllib.request.Request(base+"/api/generate",data=json.dumps(payload).encode(),
        method="POST",headers={"Content-Type":"application/json"})
 out["local_generation_requests"]=1
 with opener.open(req,timeout=14) as rsp:
  if rsp.url!=base+"/api/generate":raise ValueError("unexpected_redirect")
  out["http_status"]=rsp.status
  raw=rsp.read(65537)
 if len(raw)>65536:raise ValueError("oversized_local_response")
 j=json.loads(raw)
 response=j.get("response")
 if not isinstance(response,str):raise ValueError("no_model_text")
 out["response_sha256"]=hashlib.sha256(response.encode()).hexdigest()
 out["model_returned_exact"]=j.get("model")==model
 out["text_present"]=bool(response.strip())
 out["exact_answer_passed"]=response.strip().strip(".!")=="ORBIT"
 out["model_done_normally"]=j.get("done") is True and j.get("done_reason")=="stop"
 out["status"]="RESPONSE" if out["http_status"]==200 else "REJECT"
except urllib.error.HTTPError as exc:
 out["http_status"]=exc.code
 out["error_class"]="HTTPError"
except Exception as exc:
 out["error_class"]=type(exc).__name__
print(json.dumps(out,sort_keys=True))
'''


def do_post(*, runner=None):
    # This bridge never sends the model task to a public API. SSH executes
    # fixed source on Deathstar, where the model endpoint is loopback only.
    # All SSH auth remains in the host-side broker, not the HERDR guest.
    runner = runner or subprocess.run
    cmd = [
        "ssh", "-T", "-o", "BatchMode=yes", "-o", "ConnectTimeout=3",
        "-o", "StrictHostKeyChecking=yes", "-o", "ForwardAgent=no",
        "-o", "ClearAllForwardings=yes",
        "deathstar", "python3 -B -",
    ]
    try:
        result = runner(cmd, input=REMOTE_OLLAMA_ONE, capture_output=True,
                        text=True, timeout=21,
                        env={"PATH":"/usr/bin:/bin", "LANG":"C"})
        if result.returncode != 0 or len(result.stdout)>8192:
            return {"status":"FAIL","error_class":"remote_exec_failed"}
        report=json.loads(result.stdout)
        if not isinstance(report,dict):
            return {"status":"FAIL","error_class":"invalid_remote_result"}
        allowed={
            "status","local_model","provider_api_credential_used",
            "external_cloud_api_requests","local_generation_requests",
            "model_returned_exact","text_present","exact_answer_passed",
            "source_config_changed","model_load_persisted","http_status",
            "response_sha256","model_done_normally","error_class",
        }
        return {k:v for k,v in report.items() if k in allowed}
    except (OSError,subprocess.TimeoutExpired,ValueError) as exc:
        return {"status":"FAIL","error_class":type(exc).__name__}

def run(herdr, *, offline=False):
    outcome={'host':socket.gethostname(),'model':MODEL,'credential_used':False,'provider_requests_sent':0,'herdr_attributed':False,'model_response_received':False,'production_dispatch_authorized':False,'decision':'HOLD','mode':'OFFLINE_MOCK' if offline else 'DEATHSTAR_LOCAL_LIVE'}
    if outcome['host']!='destroyer' or hashlib.sha256(pathlib.Path(herdr).read_bytes()).hexdigest()!=HERDR_SHA or not shutil.which('bwrap'):
        outcome['error']='PREFLIGHT_DENIED';return outcome
    with tempfile.TemporaryDirectory(prefix='herdr-anon-deathstar-') as td:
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
        cmd=['bwrap','--unshare-user','--unshare-pid','--unshare-net','--unshare-ipc','--unshare-uts','--die-with-parent','--new-session','--clearenv','--cap-drop','ALL','--dir','/usr','--ro-bind','/usr','/usr','--symlink','usr/bin','/bin','--symlink','usr/lib','/lib','--symlink','usr/lib64','/lib64','--dev','/dev','--proc','/proc','--tmpfs','/tmp','--dir','/workspace','--bind',str(td/'work'),'/workspace','--dir','/app','--ro-bind',str(herdr),'/app/herdr','--ro-bind',str(td/'app/client.py'),'/app/client.py','--ro-bind',str(td/'app/guest.py'),'/app/guest.py','--dir','/run','--dir','/run/deathstar','--ro-bind',str(td/'broker'),'/run/deathstar','--setenv','HOME','/workspace','--setenv','PATH','/usr/bin:/bin','--setenv','TERM','xterm','--setenv','SHELL','/bin/bash','--chdir','/workspace','--','/usr/bin/python3','-B','/app/guest.py']
        try:p=subprocess.run(cmd,stdin=subprocess.DEVNULL,capture_output=True,text=True,timeout=35,env={'PATH':'/usr/bin:/bin','LANG':'C'})
        except (OSError,subprocess.TimeoutExpired):outcome['error']='SANDBOX_TIMEOUT';return outcome
        outcome['provider_requests_sent']=0 if offline else shared['count']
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
        outcome['model_identity_verified']=response.get('model_returned_exact') is True
        outcome['local_model_done_normally']=response.get('model_done_normally') is True
        outcome['local_zero_cloud_cost']=response.get('external_cloud_api_requests')==0 and response.get('provider_api_credential_used') is False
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
 x=run(a.herdr,offline=a.offline);print(json.dumps(x,sort_keys=True,indent=2));raise SystemExit(0 if (x.get('herdr_broker_roundtrip_verified') if a.offline else x['herdr_attributed'] and x['model_response_received'] and x['exact_answer_passed'] and x['model_identity_verified'] and x['local_model_done_normally'] and x['local_zero_cloud_cost']) else 2)
