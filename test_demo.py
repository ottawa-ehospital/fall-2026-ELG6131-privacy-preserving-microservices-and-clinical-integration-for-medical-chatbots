"""Live HTTP integration checks. Start run_demo.py or docker compose first."""
import httpx,sys,json,os
base='http://127.0.0.1:8100'; c=httpx.Client(timeout=100,trust_env=False);cases=[]
q='My name is John Smith, my email is john@example.test and I have a fever.'
def test(name,fn):
 try:detail=fn();cases.append({'test':name,'result':'PASS','detail':detail});print('PASS',name,detail)
 except Exception as e:cases.append({'test':name,'result':'FAIL','detail':str(e)});print('FAIL',name,str(e))
def chat(key='demo-doctor',pid=101,text=q,engine='mock',scope='clinical'):return c.post(base+'/chat',headers={'X-API-Key':key},json={'patient_id':pid,'question':text,'engine':engine,'scope':scope})
def allowed():
 r=chat();assert r.status_code==200,r.text;d=r.json();assert 'John Smith' not in d['sanitized_question'] and 'john@example.test' not in d['sanitized_question'];assert d['sources'][0]['id']=='KB-FEVER-01';assert d['hospital_projection']['record_forwarded'] is False;assert 'Synthetic Patient' not in r.text;assert d['trace'][-2]['stage']=='validation';a=c.get(base+'/audit',params={'request_id':d['request_id']},headers={'X-Audit-Key':'demo-auditor'});assert a.status_code==200 and len(a.json())==len(d['trace']);assert 'John Smith' not in a.text and 'john@example.test' not in a.text;return f'HTTP 200; {len(a.json())} persisted events; {d["latency_ms"]} ms'
def denied(key,pid,code,reason):
 r=chat(key,pid);assert r.status_code==code,r.text;d=r.json();assert reason in [x['detail'] for x in d['trace']],d;assert 'response' not in d and not any(x['stage']=='retrieval' for x in d['trace']);return f'HTTP {code}; stopped before retrieval'
def unknown():
 r=chat(text='Explain an unindexed topic.');assert r.status_code==422 and r.json()['status']=='insufficient_evidence';return 'HTTP 422; abstained'
def audit_deny():
 r=c.get(base+'/audit',headers={'X-Audit-Key':'demo-doctor'});assert r.status_code==401;return 'HTTP 401'
def retrieval():
 r=chat(text='What is dehydration?');assert r.status_code==200 and r.json()['sources'][0]['id']=='KB-FLUID-01';return 'Correct source KB-FLUID-01'
def direct_workers():
 import pathlib
 e=json.loads((pathlib.Path(__file__).parent/'kb.json').read_text())[:1];r=c.post('http://127.0.0.1:8101/process',json={'question':q},headers={'X-Service-Key':'wrong'});assert r.status_code==401;r=c.post('http://127.0.0.1:8104/process',json={'evidence':e,'draft':'Unsupported draft','source_ids':[e[0]['id']]},headers={'X-Service-Key':'local-service-demo-only'});assert r.status_code==200 and not r.json()['passed'];return 'Worker HTTP 401; modified draft rejected'
test('Authorized, privacy, evidence, audit',allowed)
test('Invalid client key',lambda:denied('wrong',101,401,'invalid_client_key'))
test('Patient consent block',lambda:denied('demo-doctor',102,403,'access_blocked_by_consent_directive'))
test('Wrong doctor assignment',lambda:denied('demo-other-doctor',101,403,'forbidden_not_assigned'))
test('Withdrawn consent',lambda:denied('demo-doctor',103,403,'access_blocked_by_consent_directive'))
test('No evidence',unknown);test('Audit restricted',audit_deny);test('Dehydration retrieval',retrieval)
def compare_patients():
 a=chat(pid=101,text='What is fever?');b=chat(pid=104,text='What is fever?');assert a.status_code==b.status_code==200;assert '38.2 C' in a.json()['response'] and '37.1 C' in b.json()['response'];assert a.json()['hospital_projection']['synthetic_context_forwarded'];return 'Different fictional observations in answers'
def general():
 r=chat(pid=102,text='What is fever?',scope='general');assert r.status_code==200;d=r.json();assert d['hospital_projection']['access']=='not_requested' and not d['hospital_projection']['context'];assert 'temperature:' not in d['response'];return 'No hospital record access'
def cloud_restrict():
 r=chat(text='What is fever for a private patient?',engine='groq');assert r.status_code==422 and r.json()['status']=='cloud_question_not_allowlisted';return 'No cloud call for unapproved question'
test('Fictional clinical context comparison',compare_patients)
test('General mode does not access hospital',general)
test('Cloud prompt allowlist',cloud_restrict)
def expanded_kb():
 pairs=[('What is fever?','FEVER'),('What is dehydration?','FLUID'),('What is blood pressure?','BP'),('What is the common cold?','COLD'),('What is cholesterol?','CHOL'),('What are blood tests?','BLOOD'),('What is diabetes?','DIAB'),('What is asthma?','ASTHMA')]
 for text,code in pairs:
  r=chat(text=text,scope='general');assert r.status_code==200,r.text;d=r.json();assert [x['id'] for x in d['sources']]==[f'KB-{code}-01',f'KB-{code}-02'],d['sources'];assert all(x['summary'] for x in d['sources'])
 return 'All 8 topics retrieve their two source-linked chunks'
def multi_evidence():
 r=chat(text='Explain fever and dehydration.',scope='general');assert r.status_code==200,r.text;assert {x['id'] for x in r.json()['sources']}=={'KB-FEVER-01','KB-FEVER-02','KB-FLUID-01','KB-FLUID-02'};return '4 chunks across 2 topics'
test('Expanded knowledge library',expanded_kb)
test('Multi-topic retrieval',multi_evidence)
if '--groq' in sys.argv:
 def live_groq():
  r=chat(text='What is fever?',engine='groq');assert r.status_code==200,r.text;d=r.json();assert d['engine']=='groq' and d['model']=='openai/gpt-oss-120b';assert '38.2 C' in d['response'];assert 'llm_and_rules_passed_not_clinical_validation' in [x['detail'] for x in d['trace']];return 'Live generation and independent validation accepted'
 test('LIVE Groq end-to-end (requires key and network)',live_groq)
 def live_multi():
  r=chat(text='Explain fever and dehydration.',engine='groq',scope='general');assert r.status_code==200,r.text;d=r.json();assert len(d['sources'])==4 and d['engine']=='groq';assert 'llm_and_rules_passed_not_clinical_validation' in [x['detail'] for x in d['trace']];return 'Live multi-topic synthesis and validation accepted'
 test('LIVE Groq multi-evidence synthesis',live_multi)
if '--local' in sys.argv:
 test('Internal auth and validation rejection',direct_workers)
 def hospital_auth():
  r=c.post('http://127.0.0.1:8106/api/secure/patientRecord',json={'patientId':101});assert r.status_code==401;return 'HTTP 401'
 test('Original hospital route without JWT',hospital_auth)
with open('test_results_groq.json' if '--groq' in sys.argv else 'test_results.json','w') as f:json.dump(cases,f,indent=2)
print(f'{sum(x["result"]=="PASS" for x in cases)}/{len(cases)} passed');sys.exit(any(x['result']=='FAIL' for x in cases))
