#!/usr/bin/env bash
set -euo pipefail
# Never start HERDR, its server, or OpenCode without this physical deny gate.
/usr/bin/python3 -B - <<'PREGATE'
import errno,os,pathlib,socket
assert os.environ.get("HOME")=="/workspace"
assert not pathlib.Path("/home/scott").exists()
status=dict(line.split(":",1) for line in pathlib.Path("/proc/self/status").read_text().splitlines() if ":" in line)
assert int(status.get("CapEff","1").strip(),16)==0
assert status.get("NoNewPrivs","").strip()=="1"
sock=socket.socket(socket.AF_INET,socket.SOCK_STREAM)
sock.settimeout(1)
try:
 assert sock.connect_ex(("192.0.2.1",443)) in (errno.ENETUNREACH,errno.EHOSTUNREACH,errno.ENETDOWN)
finally:
 sock.close()
print("SANDBOX_PRE_GATE_PASS")
PREGATE
(sleep 22 | /usr/bin/script -q -c "/bin/sh -c 'stty rows 40 cols 120; exec /app/herdr --session guarded-free-probe'" /dev/null > /workspace/tui.log 2>&1) &
ui_pid=$!
trap 'kill -TERM "$ui_pid" 2>/dev/null || true' EXIT
sleep 3
/app/herdr --session guarded-free-probe status server > /workspace/status.out 2>/workspace/status.err
/app/herdr --session guarded-free-probe pane list > /workspace/panes.out 2>/workspace/panes.err
pane_id=$(/usr/bin/python3 -B - <<'PY'
import json,re,pathlib,sys
j=json.loads(pathlib.Path('/workspace/panes.out').read_text())
r=j.get('result')
if not isinstance(r,dict):
 print("INVALID_RESULT",file=sys.stderr);sys.exit(2)
panes=r.get('panes')
if not isinstance(panes,list) or len(panes)!=1 or not isinstance(panes[0],dict):
 print('INVALID_PANES',file=sys.stderr);sys.exit(2)
pid=panes[0].get('pane_id')
if not isinstance(pid,str) or not re.fullmatch('[a-zA-Z0-9_:.-]{1,200}',pid):
 print('INVALID_PANE_ID',file=sys.stderr);sys.exit(2)
print(pid)
PY
)
echo "NAMED_SOCKET_PANE_COUNT=1"
/app/herdr --session guarded-free-probe pane run "$pane_id" '/app/opencode --version' > /workspace/run.json 2>/workspace/run.err
sleep 2
/app/herdr --session guarded-free-probe pane read "$pane_id" --source recent --lines 30 > /workspace/read.out 2>/workspace/read.err
/usr/bin/python3 -B - <<'PY'
import json,re,pathlib
read=lambda x: pathlib.Path('/workspace/'+x).read_text(errors='replace')
status=read('status.out')
result=read('run.json')
pane=read('read.out')
print('NAMED_SERVER_RUNNING',bool(re.search(r"status: running",status)))
print('PANE_RUN_CLI_EXIT_SUCCESS',True)
print('OPENCODE_BINARY_VERSION_OBSERVED',bool(re.search(r"(?i)(?:opencode[ :v]*)?[0-9]+\.[0-9]+\.[0-9]+",pane)))
print('PANE_OUTPUT_BYTES',len(pane))
print('SANDBOX_EXTERNAL_REQUESTS_AUTHORIZED=False')
PY
set +e
/app/herdr --session guarded-free-probe agent start freeworker --kind opencode --pane "$pane_id" --timeout 5500   > /workspace/agent-start.out 2>/workspace/agent-start.err
agent_start_rc=$?
/app/herdr --session guarded-free-probe agent list > /workspace/agent-list.out 2>/workspace/agent-list.err
agent_list_rc=$?
set -e
/usr/bin/python3 -B - "$agent_start_rc" "$agent_list_rc" <<'PY'
import json,pathlib,sys
rc,lr=sys.argv[1:]
read=lambda n:pathlib.Path('/workspace/'+n).read_text(errors='replace')
start=read('agent-start.out')
start_err=read('agent-start.err')
agents=read('agent-list.out')
print('AGENT_START_RC',rc,'AGENT_LIST_RC',lr)
print('AGENT_START_STATUS_BYTES',len(start),'ERROR_BYTES',len(start_err))
try:
 obj=json.loads(agents)
 print('AGENT_LIST_JSON',True,'ROOT_KEYS',list(obj)[:8] if isinstance(obj,dict) else None)
 result=obj.get('result',{}) if isinstance(obj,dict) else {}
 if isinstance(result,dict):
  arr=result.get('agents')
  if isinstance(arr,list):
   print('AGENT_COUNT',len(arr))
   print('HERDR_MANAGED_OPENCODE_AGENT_LISTED',any(
       isinstance(a,dict) and
       ('freeworker' in (str(a.get('name','')),str(a.get('agent_name',''))))
       for a in arr))
except Exception as exc:
 print('AGENT_LIST_JSON',False,'ERROR_CLASS',type(exc).__name__)
if start_err:
 try:
  err=json.loads(start_err)
  print('START_ERR_CODE',err.get('error',{}).get('code','unknown'))
 except (ValueError,AttributeError): print('START_ERR_FORMAT','non_json')
PY
