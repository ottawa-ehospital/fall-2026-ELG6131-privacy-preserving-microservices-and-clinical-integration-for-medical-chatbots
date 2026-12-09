"""Offline LLM contract tests; no key/network; mocked provider responses, not live Groq."""
import asyncio, json, unittest
from pathlib import Path
from unittest.mock import AsyncMock, patch
import llm
E=json.loads(Path(__file__).with_name('kb.json').read_text())[:1]
Q='What is fever?'; C={'temperature':'38.2 C'}; IDS=['KB-FEVER-01']
ANSWER='A fever is an elevated body temperature [KB-FEVER-01]. Fictional recorded temperature: 38.2 C.'
def redact(s):return s,['email'] if '@' in s else []
class TestLLM(unittest.IsolatedAsyncioTestCase):
 async def test_generation_and_validation(self):
  with patch.object(llm,'groq_json',new=AsyncMock(side_effect=[{'answer':ANSWER,'source_ids':IDS},{'passed':True,'reason':'ok'}])) as call:
   g=await llm.generate(Q,E,C);v=await llm.validate(Q,g['draft'],g['source_ids'],E,C,redact)
   self.assertTrue(v['passed']);self.assertEqual(call.await_count,2)
   sent=call.await_args_list[0].args[1];self.assertEqual(sent['fictional_context'],C);self.assertEqual(set(sent['evidence'][0]),{'id','summary'})
 async def test_semantic_rejection(self):
  with patch.object(llm,'groq_json',new=AsyncMock(return_value={'passed':False,'reason':'unsupported_claim'})):
   self.assertFalse((await llm.validate(Q,ANSWER+' '+llm.DISCLAIMER,IDS,E,C,redact))['passed'])
 async def test_rule_rejection_without_cloud(self):
  with patch.object(llm,'groq_json',new=AsyncMock()) as call:
   self.assertFalse((await llm.validate(Q,'Unsupported draft',IDS,E,C,redact))['passed']);call.assert_not_awaited()
 async def test_bad_schema(self):
  with patch.object(llm,'groq_json',new=AsyncMock(return_value={'answer':123,'source_ids':IDS})):
   with self.assertRaises(ValueError):await llm.generate(Q,E,C)
 async def test_provider_failure(self):
  with patch.object(llm,'groq_json',new=AsyncMock(side_effect=ValueError('simulated provider failure'))):
   with self.assertRaises(ValueError):await llm.generate(Q,E,C)
 async def test_cloud_input_restriction(self):
  with patch.object(llm,'groq_json',new=AsyncMock()) as call:
   with self.assertRaises(ValueError):await llm.generate('Private arbitrary input',E,C)
   with self.assertRaises(ValueError):await llm.generate(Q,[{**E[0],'summary':'private data'}],C)
   with self.assertRaises(ValueError):await llm.generate(Q,E,{'temperature':'38.2 C','id':101})
   call.assert_not_awaited()
 async def test_missing_key(self):
  with patch.dict('os.environ',{'GROQ_API_KEY':''}):
   with self.assertRaises(ValueError):await llm.groq_json('test',{})
 async def test_expanded_prompt_and_evidence(self):
  kb=json.loads(Path(__file__).with_name('kb.json').read_text())
  e=[x for x in kb if x['id'].startswith(('KB-FEVER-','KB-FLUID-'))]
  ids=[x['id'] for x in e];q='Explain fever and dehydration.'
  answer='\n\n'.join(x['summary']+' ['+x['id']+']' for x in e)
  self.assertGreater(len(answer.split()),80)
  with patch.object(llm,'groq_json',new=AsyncMock(side_effect=[{'answer':answer,'source_ids':ids},{'passed':True,'reason':'ok'}])) as call:
   g=await llm.generate(q,e,{});v=await llm.validate(q,g['draft'],ids,e,{},redact);self.assertTrue(v['passed']);self.assertEqual(len(call.await_args_list[0].args[1]['evidence']),4)
 async def test_evidence_limit_and_duplicate(self):
  kb=json.loads(Path(__file__).with_name('kb.json').read_text())
  with self.assertRaises(ValueError):llm.payload_for(Q,kb[:5],{})
  with self.assertRaises(ValueError):llm.payload_for(Q,[E[0],E[0]],{})
 def test_all_expanded_prompts(self):
  for q in ['What is asthma?','What is diabetes?','Explain LDL and HDL cholesterol.','Compare type 1 and type 2 diabetes.']:
   self.assertEqual(llm.canonical_question(q),q)
  self.assertIsNone(llm.canonical_question('What is asthma for a private patient?'))
 async def test_combined_citations_and_reordered_ids(self):
  kb=json.loads(Path(__file__).with_name('kb.json').read_text());e=[x for x in kb if x['id'].startswith('KB-FEVER-')];ids=[x['id'] for x in e]
  answer='Fever is a symptom that may accompany infection [KB-FEVER-01, KB-FEVER-02]. Fictional recorded temperature: 38.2°C.'
  with patch.object(llm,'groq_json',new=AsyncMock(side_effect=[{'answer':answer,'source_ids':ids[::-1]},{'passed':True,'reason':'ok'}])) as call:
   g=await llm.generate(Q,e,C);self.assertEqual(g['source_ids'],ids);self.assertIn('[KB-FEVER-01] [KB-FEVER-02]',g['draft']);self.assertIn('38.2 C',g['draft'])
   self.assertTrue((await llm.validate(Q,g['draft'],g['source_ids'],e,C,redact))['passed']);self.assertEqual(call.await_count,2)
 async def test_fixture_observation_added_by_application(self):
  with patch.object(llm,'groq_json',new=AsyncMock(side_effect=[{'answer':'A fever is an elevated body temperature [KB-FEVER-01].','source_ids':IDS},{'passed':True,'reason':'ok'}])):
   g=await llm.generate(Q,E,C);self.assertIn(llm.context_line(C),g['draft']);self.assertTrue((await llm.validate(Q,g['draft'],g['source_ids'],E,C,redact))['passed'])
 async def test_wrong_observation_rejected(self):
  with patch.object(llm,'groq_json',new=AsyncMock(return_value={'answer':ANSWER.replace('38.2 C','37.1°C'),'source_ids':IDS})) as call:
   g=await llm.generate(Q,E,C);v=await llm.validate(Q,g['draft'],g['source_ids'],E,C,redact);self.assertEqual(v['reason'],'llm_rule_check_failed:fictional_temperature_mismatch');self.assertEqual(call.await_count,1)
 async def test_missing_unknown_and_duplicate_citations_rejected(self):
  kb=json.loads(Path(__file__).with_name('kb.json').read_text());e=[x for x in kb if x['id'].startswith('KB-FEVER-')];ids=[x['id'] for x in e]
  cases=[(ANSWER,ids,'missing_inline_citation'),(ANSWER+' [KB-FEVER-02, KB-UNKNOWN-99]',ids,'unknown_inline_citation'),(ANSWER,[ids[0],ids[0]],'source_id_list_mismatch')]
  with patch.object(llm,'groq_json',new=AsyncMock()) as call:
   for answer,reported,reason in cases:
    v=await llm.validate(Q,answer+' '+llm.DISCLAIMER,reported,e,C,redact);self.assertEqual(v['reason'],'llm_rule_check_failed:'+reason)
   call.assert_not_awaited()
 async def test_privacy_and_restricted_phrase_checks_preserved(self):
  with patch.object(llm,'groq_json',new=AsyncMock()) as call:
   for extra,reason in [(' john@example.test','privacy_pattern_detected'),(' You should take medication.','restricted_phrase_detected')]:
    v=await llm.validate(Q,ANSWER+extra+' '+llm.DISCLAIMER,IDS,E,C,redact);self.assertEqual(v['reason'],'llm_rule_check_failed:'+reason)
   call.assert_not_awaited()
 async def test_judge_reason_code(self):
  with patch.object(llm,'groq_json',new=AsyncMock(return_value={'passed':False,'reason':'citation_mismatch'})):
   v=await llm.validate(Q,ANSWER+' '+llm.DISCLAIMER,IDS,E,C,redact)
   self.assertEqual(v,{'passed':False,'reason':'llm_judge_rejected:citation_mismatch'})
   self.assertTrue(llm.retryable_judge_failure(v['reason']))
 async def test_judge_malformed_or_unknown_reason_fails_closed(self):
  for result in [{'passed':True},{'passed':True,'reason':'unsupported_claim'},{'passed':False,'reason':'untrusted text'},{'passed':1,'reason':'ok'}]:
   with patch.object(llm,'groq_json',new=AsyncMock(return_value=result)):
    v=await llm.validate(Q,ANSWER+' '+llm.DISCLAIMER,IDS,E,C,redact)
    self.assertEqual(v,{'passed':False,'reason':'llm_judge_invalid_response'})
    self.assertFalse(llm.retryable_judge_failure(v['reason']))
 async def test_revision_prompt_without_rejected_draft(self):
  with patch.object(llm,'groq_json',new=AsyncMock(return_value={'answer':ANSWER,'source_ids':IDS})) as call:
   await llm.generate(Q,E,C,'llm_judge_rejected:unsupported_claim')
   prompt,data=call.await_args.args
   self.assertIn('one fresh revision attempt',prompt);self.assertNotIn('draft',data)
   self.assertEqual(set(data),{'question','evidence','fictional_context'})
   with self.assertRaises(ValueError):await llm.generate(Q,E,C,'llm_judge_rejected:prohibited_content')
   self.assertEqual(call.await_count,1)
if __name__=='__main__':unittest.main(verbosity=2)
