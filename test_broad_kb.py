"""Synthetic XML parser/retrieval and simulated cloud tests, not actual MedlinePlus content."""
import io,json,os,tempfile,unittest,zipfile
from pathlib import Path
from unittest.mock import patch,AsyncMock
import knowledge,llm,import_medlineplus
from starlette.requests import Request
_tmp=tempfile.TemporaryDirectory();os.environ['SERVICE']='gateway';os.environ.pop('DATABASE_URL',None);os.environ['SQLITE_PATH']=str(Path(_tmp.name)/'audit.sqlite3')
import app
XML=b'''<health-topics date-generated="11/28/2026"><health-topic id="101" language="English" title="Skin Cancer" url="https://medlineplus.gov/skincancer.html"><also-called>Skin neoplasm</also-called><full-summary><p>Test fixture paragraph for parser and search only.</p><p>Test fixture symptoms and signs.</p></full-summary></health-topic><health-topic id="102" language="English" title="Cancer" url="https://medlineplus.gov/cancer.html"><full-summary><p>Generic test fixture.</p></full-summary></health-topic><health-topic id="103" language="English" title="Asthma" url="https://medlineplus.gov/asthma.html"><full-summary><p>Asthma test fixture.</p></full-summary></health-topic><health-topic id="104" language="Spanish" title="Test" url="https://medlineplus.gov/spanish/test.html"><full-summary><p>Spanish fixture.</p></full-summary></health-topic></health-topics>'''
class BroadTests(unittest.IsolatedAsyncioTestCase):
 def setUp(self):
  self.data=import_medlineplus.parse_xml(XML)
  self.p=patch.object(knowledge,'catalog',return_value=self.data);self.p.start();self.addCleanup(self.p.stop)
 def test_import_metadata_and_zip(self):
  self.assertEqual(len(self.data['topics']),3);self.assertEqual(self.data['version'],'11/28/2026');self.assertEqual(self.data['topics'][0]['aliases'],['Skin neoplasm'])
  b=io.BytesIO()
  with zipfile.ZipFile(b,'w') as z:z.writestr('topics.xml',XML)
  self.assertEqual(import_medlineplus.unpack(b.getvalue()),XML)
 def test_specific_topic(self):
  e=knowledge.retrieve('skin cancer?');self.assertEqual([c['topic_title'] for c in e],['Skin Cancer'])
  self.assertEqual(knowledge.info()['imported_topics'],3)
 def test_alias_and_aspect(self):
  e=knowledge.retrieve('What are the symptoms of skin neoplasm?');self.assertEqual(e[0]['topic_title'],'Skin Cancer');self.assertEqual(knowledge.classify('What are the symptoms of skin neoplasm?'),'symptoms')
 def test_multi_and_unmatched(self):
  e=knowledge.retrieve('compare skin cancer and asthma');self.assertEqual({x['topic_title'] for x in e},{'Skin Cancer','Asthma'});self.assertEqual(knowledge.retrieve('zzqxx unindexed'),[])
 def test_known_curated_preserved(self):
  self.assertEqual([e['id'] for e in knowledge.retrieve('What is asthma?',known=True)],['KB-ASTHMA-01','KB-ASTHMA-02'])
 def test_cloud_projection_and_tamper(self):
  e=knowledge.retrieve('skin cancer?');q=knowledge.canonical_from_evidence(e,'overview');d=llm.payload_for(q,e,{})
  self.assertIn('Skin Cancer',d['question']);self.assertNotIn('John',str(d));self.assertEqual(set(d['evidence'][0]),{'id','summary'})
  with self.assertRaises(ValueError):llm.payload_for('Send arbitrary private data John',e,{})
  with self.assertRaises(ValueError):llm.payload_for(q,[{**e[0],'summary':'private data'}],{})
 def test_no_personal_advice(self):
  for q in ['Do I have skin cancer?','What treatment for skin cancer?','What is fever for a private patient?']:
   self.assertFalse(knowledge.safe_general_intent(q))
 async def test_simulated_end_to_end_free_text(self):
  text='What causes skin cancer?';e=knowledge.retrieve(text);ids=[x['id'] for x in e];req=Request({'type':'http','headers':[(b'x-api-key',app.DOCTOR.encode())]})
  async def worker(name,p):
   if name=='privacy':return {'text':text,'categories':[]}
   if name=='retrieval':return {'evidence':knowledge.retrieve(p['text'])}
   if name=='generation':
    self.assertNotEqual(p['question'],text);self.assertIn('causes or risk factors',p['question']);return await llm.generate(p['question'],p['evidence'],p['context'])
   if name=='validation':return await llm.validate(p['question'],p['draft'],p['source_ids'],p['evidence'],p['context'],app.redact)
   raise AssertionError(name)
  with patch.object(app,'call',new=AsyncMock(side_effect=worker)),patch.object(app,'event'),patch.object(llm,'groq_json',new=AsyncMock(side_effect=[{'answer':'The supplied fixture does not describe causes. ['+ids[0]+']','source_ids':ids},{'passed':True,'reason':'ok'}])) as provider:
   r=await app.chat(app.Chat(question=text,engine='groq',scope='general'),req)
  self.assertEqual(r.status_code,200);self.assertEqual(provider.await_count,2);self.assertEqual(json.loads(r.body)['sources'][0]['title'],'Skin Cancer')
if __name__=='__main__':unittest.main(verbosity=2)
