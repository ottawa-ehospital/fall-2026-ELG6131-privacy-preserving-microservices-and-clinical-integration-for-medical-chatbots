"""Offline gateway tests with simulated dependencies; no live model or hospital."""
import json, os, tempfile, unittest
from unittest.mock import AsyncMock, patch
from starlette.requests import Request
# Isolate import-time database creation from real demo audit logs.
_tmp=tempfile.TemporaryDirectory()
os.environ['SERVICE']='gateway'
os.environ.pop('DATABASE_URL',None)
os.environ['SQLITE_PATH']=os.path.join(_tmp.name,'test.sqlite3')
import app

class RetryTests(unittest.IsolatedAsyncioTestCase):
    async def exercise(self, first_reason, second_pass=False):
        evidence=[x for x in app.KB if x['id'].startswith('KB-DIAB-')]
        drafts=[{'draft':'first rejected draft','source_ids':[x['id'] for x in evidence]},
                {'draft':'second draft','source_ids':[x['id'] for x in evidence]}]
        gen_count=0; val_count=0
        async def worker(name,payload):
            nonlocal gen_count,val_count
            if name=='privacy':return {'text':'Compare type 1 and type 2 diabetes.','categories':[]}
            if name=='retrieval':return {'evidence':evidence}
            if name=='generation':
                out=drafts[gen_count];gen_count+=1
                if gen_count==2:
                    self.assertEqual(payload['retry_reason'],first_reason)
                    self.assertNotIn('draft',payload)
                return out
            if name=='validation':
                val_count+=1
                return {'passed':val_count==2 and second_pass,'reason':'llm_and_rules_passed_not_clinical_validation' if val_count==2 and second_pass else first_reason}
            self.fail('unexpected worker')
        request=Request({'type':'http','headers':[(b'x-api-key',app.DOCTOR.encode())]})
        with patch.object(app,'call',new=AsyncMock(side_effect=worker)),patch.object(app,'event') as event:
            r=await app.chat(app.Chat(question='Compare type 1 and type 2 diabetes.',engine='groq',scope='general'),request)
        data=json.loads(r.body)
        self.assertEqual(event.call_count,len(data['trace']))
        return r.status_code,data,gen_count,val_count
    async def test_revision_pass(self):
        code,data,g,v=await self.exercise('llm_judge_rejected:unsupported_claim',True)
        self.assertEqual((code,g,v),(200,2,2));self.assertEqual(data['response'],'second draft')
        self.assertIn('generation_retry',[x['stage'] for x in data['trace']])
    async def test_revision_rejected_no_third_attempt(self):
        code,data,g,v=await self.exercise('llm_judge_rejected:citation_mismatch')
        self.assertEqual((code,g,v),(422,2,2));self.assertNotIn('response',data)
    async def test_security_and_malformed_results_never_retry(self):
        for reason in ['llm_rule_check_failed:privacy_pattern_detected','llm_judge_rejected:prohibited_content','llm_judge_invalid_response']:
            code,data,g,v=await self.exercise(reason)
            self.assertEqual((code,g,v),(422,1,1));self.assertNotIn('response',data)
if __name__=='__main__':unittest.main(verbosity=2)
