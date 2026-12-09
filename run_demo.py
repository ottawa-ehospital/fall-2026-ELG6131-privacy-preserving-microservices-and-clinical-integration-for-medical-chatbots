import os,sys,subprocess,time,signal,urllib.request
from pathlib import Path
ROOT=Path(__file__).resolve().parent
procs=[]
try:
 for svc,port in [('privacy',8101),('retrieval',8102),('generation',8103),('validation',8104),('gateway',8100),('hospital',8106)]:
  env={**os.environ,'SERVICE':svc,'PORT':str(port)}
  cmd=['node',str(ROOT/'hospital/server.js')] if svc=='hospital' else [sys.executable,'-m','uvicorn','app:app','--host','127.0.0.1','--port',str(port),'--no-access-log']
  procs.append(subprocess.Popen(cmd,cwd=ROOT,env=env))
 for attempt in range(80):
  try:
   import json
   with urllib.request.urlopen('http://127.0.0.1:8100/status',timeout=2) as r:
    if all(v=='online' for v in json.load(r).values()):break
  except Exception:pass
  if any(p.poll() is not None for p in procs):raise RuntimeError('A service exited; check port conflicts and dependencies')
  time.sleep(.25)
 else:raise RuntimeError('Services did not become ready')
 print('\nDEMO READY: http://127.0.0.1:8100\nCtrl+C to stop. Keep this terminal open.',flush=True)
 while all(p.poll() is None for p in procs):time.sleep(1)
except KeyboardInterrupt:pass
finally:
 for p in procs:
  if p.poll() is None:p.terminate()
 for p in procs:
  try:p.wait(timeout=5)
  except subprocess.TimeoutExpired:p.kill()
