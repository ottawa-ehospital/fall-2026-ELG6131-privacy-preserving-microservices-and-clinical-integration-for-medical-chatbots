import os,re,json,uuid,time,sqlite3,hmac
from pathlib import Path
from datetime import datetime,timezone
import httpx
from typing import Literal
import llm
import knowledge
from fastapi import FastAPI, Request, HTTPException
from fastapi.responses import HTMLResponse, JSONResponse
from pydantic import BaseModel, Field
ROOT=Path(__file__).parent
SERVICE=os.getenv('SERVICE','gateway'); KEY=os.getenv('SERVICE_KEY','local-service-demo-only')
HKEY=os.getenv('HOSPITAL_KEY','local-hospital-demo-only'); DOCTOR=os.getenv('DOCTOR_KEY','demo-doctor'); OTHER=os.getenv('OTHER_KEY','demo-other-doctor'); AUDITOR=os.getenv('AUDIT_KEY','demo-auditor')
ports={'privacy':8101,'retrieval':8102,'generation':8103,'validation':8104,'hospital':8106}
def url(name):return os.getenv(name.upper()+'_URL',f'http://127.0.0.1:{ports[name]}')
app=FastAPI(title='Group 7 / '+SERVICE)
KB=json.loads((ROOT/'kb.json').read_text(encoding='utf-8'))
PATTERNS=[('email',r'\b[\w.+-]+@[\w.-]+\.[A-Za-z]{2,}\b'),('phone',r'(?<!\w)(?:\+?1[ .-]?)?(?:\(\d{3}\)|\d{3})[ .-]?\d{3}[ .-]?\d{4}(?!\w)'),('explicit_name',r'(?i:\b(?:my name is|patient name is)\s+)[A-Z][a-z]+(?:\s+[A-Z][a-z]+){0,3}')]
def redact(text):
 cats=[]
 for k,p in PATTERNS:
  text,n=re.subn(p,'[REDACTED_'+k.upper()+']',text)
  if n:cats.append(k)
 return text,cats
DISCLAIMER='Educational prototype only. Not a diagnosis or treatment recommendation.'
def same(a,b):return hmac.compare_digest(a.encode(),b.encode())
def internal(req):
 if not same(req.headers.get('x-service-key',''),KEY):raise HTTPException(401,'invalid_service_key')
async def call(name,payload):
 async with httpx.AsyncClient(timeout=45 if name in ('generation','validation') else 3,trust_env=False) as c:
  r=await c.post(url(name)+'/process',json=payload,headers={'X-Service-Key':KEY});r.raise_for_status();return r.json()
@app.get('/health')
def health():return {'service':SERVICE,'status':'ok'}
@app.post('/process')
async def process(req:Request):
 internal(req);d=await req.json()
 if SERVICE=='privacy':
  t,c=redact(d['question']);return {'text':t,'categories':c}
 if SERVICE=='retrieval':
  return {'evidence':knowledge.retrieve(d['text'],known=llm.canonical_question(d['text']) is not None)}
 if SERVICE=='generation':
  e=d['evidence'];ctx=d.get('context',{});engine=d.get('engine','mock')
  if engine=='groq':
   try:return await llm.generate(d['question'],e,ctx,d.get('retry_reason'))
   except (httpx.HTTPError,ValueError,KeyError,TypeError,IndexError):raise HTTPException(503,'model_generation_unavailable') from None
  return {'draft':mock_draft(e,ctx),'source_ids':[x['id'] for x in e]}
 if SERVICE=='validation':
  e=d['evidence'];ids=[x['id'] for x in e];draft=d['draft'];ctx=d.get('context',{})
  if d.get('engine','mock')=='groq':
   try:return await llm.validate(d['question'],draft,d['source_ids'],e,ctx,redact)
   except (httpx.HTTPError,ValueError,KeyError,TypeError,IndexError):raise HTTPException(503,'model_validation_unavailable') from None
  ok=bool(ids) and draft==mock_draft(e,ctx) and d['source_ids']==ids and not redact(draft)[1];return {'passed':ok,'reason':'exact_evidence_template_match' if ok else 'unsupported_or_modified_draft'}
 raise HTTPException(404,'not_a_worker')
def mock_draft(e,ctx):
 return ' '.join(filter(None,[' '.join(x['summary']+' ['+x['id']+']' for x in e),llm.context_line(ctx),DISCLAIMER]))
def db():
 if os.getenv('DATABASE_URL'):
  import psycopg
  return psycopg.connect(os.environ['DATABASE_URL'])
 return sqlite3.connect(os.getenv('SQLITE_PATH',str(ROOT/'audit.sqlite3')),timeout=5)
def sql(q):return q.replace('?', '%s') if os.getenv('DATABASE_URL') else q
def setup():
 with db() as c:c.execute('CREATE TABLE IF NOT EXISTS audit_events (request_id TEXT, ts TEXT, stage TEXT, decision TEXT, detail TEXT)')
def event(rid,stage,decision,detail):
 with db() as c:c.execute(sql('INSERT INTO audit_events VALUES (?,?,?,?,?)'),(rid,datetime.now(timezone.utc).isoformat(),stage,decision,detail))
class Chat(BaseModel):
 patient_id:int=Field(default=101,ge=101,le=104)
 question:str=Field(min_length=1,max_length=600)
 engine:Literal['mock','groq']='mock'
 scope:Literal['clinical','general']='clinical' 
async def hospital(actor,pid):
 async with httpx.AsyncClient(timeout=3,trust_env=False) as c:
  t=await c.post(url('hospital')+'/demo/token',json={'actor':actor},headers={'X-Hospital-Key':HKEY});t.raise_for_status();r=await c.post(url('hospital')+'/api/secure/patientRecord',json={'patientId':pid},headers={'Authorization':'Bearer '+t.json()['token']});return r.status_code,r.json()
if SERVICE=='gateway':
 setup()
 @app.get('/',response_class=HTMLResponse)
 def home():return (ROOT/'index.html').read_text(encoding='utf-8')
 @app.get('/knowledge')
 def knowledge_status():return knowledge.info()
 @app.get('/status')
 async def status():
  results={'gateway':'online'}
  async with httpx.AsyncClient(timeout=1,trust_env=False) as c:
   import asyncio
   async def check(n):
    try:return n,'online' if (await c.get(url(n)+'/health')).status_code==200 else 'offline'
    except httpx.HTTPError:return n,'offline'
   results.update(dict(await asyncio.gather(*(check(n) for n in ports))))
  return results
 @app.post('/chat')
 async def chat(d:Chat,req:Request):
  rid=str(uuid.uuid4());trace=[];start=time.monotonic()
  def log(stage,decision,detail):event(rid,stage,decision,detail);trace.append({'stage':stage,'decision':decision,'detail':detail})
  def finish(status,reason,**kw):return JSONResponse(status_code=status,content={'request_id':rid,'status':reason,'trace':trace,'latency_ms':round((time.monotonic()-start)*1000),**kw})
  key=req.headers.get('x-api-key','');actor=10 if same(key,DOCTOR) else 20 if same(key,OTHER) else None
  if actor is None:log('gateway','denied','invalid_client_key');return finish(401,'authentication_required')
  log('gateway','allowed','client_key_verified')
  try:
   ctx={}
   if d.scope=='clinical':
    code,data=await hospital(actor,d.patient_id)
    if code!=200:
     log('e-Hospital','denied' if code in (401,403) else 'error',data.get('error','hospital_error'));return finish(code if code in (401,403,404) else 503,'hospital_access_not_granted')
    patient=data.get('patient',{})
    if patient.get('id')!=d.patient_id:raise ValueError('unexpected_patient')
    log('e-Hospital','allowed','original patientRecord security chain: JWT, assignment, RBAC, accdr consent')
    # Extract only an allowlisted, synthetic observation; discard identifiers and JWT.
    temp=patient.get('syntheticContext',{}).get('temperature')
    if temp not in llm.CONTEXTS:raise ValueError('unexpected_fixture_context')
    ctx={'temperature':temp}
   else:log('e-Hospital','skipped','general educational mode; no patient access')
   log('minimization','passed','only allowlisted fictional observation eligible; no identity or full record forwarded')
   p=await call('privacy',{'question':d.question});log('privacy','passed',','.join(p['categories']) or 'no_matching_patterns')
   e=(await call('retrieval',{'text':p['text']}))['evidence'];log('retrieval','passed' if e else 'abstained',','.join(x['id'] for x in e) or 'no_matching_evidence')
   if not e:return finish(422,'insufficient_evidence',response='No matching educational source. No answer generated.',redaction_categories=p['categories'])
   # Only pass the fictional temperature for relevant fever evidence.
   if not any(x['id']=='KB-FEVER-01' for x in e):ctx={}
   question=llm.canonical_question(p['text']) if d.engine=='groq' else p['text']
   if d.engine=='groq' and question is None:
    if not knowledge.safe_general_intent(p['text']):
     log('generation','denied','cloud_question_not_allowlisted');return finish(422,'cloud_question_not_allowlisted',response='Only general educational topics are supported. No personalized diagnosis or treatment advice.')
    question=knowledge.canonical_from_evidence(e,knowledge.classify(p['text']))
    log('cloud_routing','passed','trusted_topic_titles_and_fixed_educational_intent')
   worker_input={'evidence':e,'context':ctx,'engine':d.engine,'question':question}
   g=await call('generation',worker_input);log('generation','passed','groq:'+llm.MODEL if d.engine=='groq' else 'deterministic_template_not_llm')
   v=await call('validation',{**g,**worker_input});log('validation','passed' if v['passed'] else 'denied',v['reason'])
   # Retry once only for a classified semantic rejection, never a failed privacy/rule gate.
   # No rejected draft or free-text verifier output is sent back to the generator.
   if d.engine=='groq' and not v['passed'] and llm.retryable_judge_failure(v['reason']):
    log('generation_retry','started','one_bounded_revision:'+v['reason'])
    g=await call('generation',{**worker_input,'retry_reason':v['reason']});log('generation','passed','groq:'+llm.MODEL+':revision')
    v=await call('validation',{**g,**worker_input});log('validation','passed' if v['passed'] else 'denied',v['reason'])
   if not v['passed']:return finish(422,'draft_withheld')
   log('gateway','completed','technical_checks_only');return finish(200,'passed_technical_checks_only',response=g['draft'],engine=d.engine,model=llm.MODEL if d.engine=='groq' else None,scope=d.scope,redaction_categories=p['categories'],sanitized_question=p['text'],cloud_question=question if d.engine=='groq' else None,sources=[{k:x[k] for k in ('id','title','url','publisher','version','section','summary')} for x in e],hospital_projection={'access':'granted' if d.scope=='clinical' else 'not_requested','record_forwarded':False,'synthetic_context_forwarded':bool(ctx),'context':ctx})
  except (httpx.HTTPError,ValueError,KeyError,TypeError):
   log('dependency','error','upstream_failure_no_answer_released');return finish(503,'dependency_unavailable')
 @app.get('/audit')
 def audit(req:Request,request_id:str=''):
  if not same(req.headers.get('x-audit-key',''),AUDITOR):raise HTTPException(401,'invalid_audit_key')
  with db() as c:
   rows=c.execute(sql('SELECT request_id,ts,stage,decision,detail FROM audit_events WHERE request_id=? ORDER BY ts') if request_id else 'SELECT request_id,ts,stage,decision,detail FROM audit_events ORDER BY ts DESC LIMIT 100',(request_id,) if request_id else ()).fetchall()
  return [dict(zip(('request_id','timestamp','stage','decision','detail'),r)) for r in rows]
