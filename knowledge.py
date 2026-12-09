"""Local source catalog and topic/intent routing. No user text is sent to cloud."""
import json, re
from pathlib import Path
from functools import lru_cache
ROOT=Path(__file__).resolve().parent
BUILTIN=json.loads((ROOT/'kb.json').read_text(encoding='utf-8'))
DATA=ROOT/'data'/'medlineplus.json'

def norm(s): return ' '.join(re.findall(r'[a-z0-9]+',s.lower()))
@lru_cache(maxsize=1)
def catalog():
    return json.loads(DATA.read_text(encoding='utf-8')) if DATA.exists() else {'topics':[], 'version':None}

def all_evidence():
    return {x['id']:x for x in BUILTIN+[c for t in catalog()['topics'] for c in t['chunks']]}

def info():
    c=catalog(); return {'imported_topics':len(c['topics']), 'imported_chunks':sum(len(t['chunks']) for t in c['topics']), 'source_version':c['version'], 'builtin_topics':8, 'builtin_chunks':len(BUILTIN)}

# Intents are controlled vocabulary, not user-supplied strings.
INTENTS={'overview':'Explain the following topic(s) for general education: ', 'symptoms':'Explain the signs and symptoms described in the evidence for: ', 'causes':'Explain the causes or risk factors described in the evidence for: ', 'compare':'Compare the following topics using the supplied evidence: ', 'prevention':'Explain general prevention concepts described in the evidence for: '}

def trusted_titles(evidence):
    approved=all_evidence(); titles=[]
    for e in evidence:
        row=approved.get(e['id'])
        if not row or row['summary']!=e['summary']:raise ValueError('unapproved evidence')
        title=row.get('topic_title',row['title'].split(' — ')[0])
        if title not in titles:titles.append(title)
    return titles

def canonical_from_evidence(evidence,intent):
    return INTENTS[intent]+'; '.join(trusted_titles(evidence))+'.'

def allowed_dynamic(question,evidence):
    return any(question==canonical_from_evidence(evidence,intent) for intent in INTENTS)

def curated(text):
    q=text.lower();hits=[(sum(bool(re.search(r'\b'+re.escape(k)+r'\b',q)) for k in x['keywords']),x) for x in BUILTIN]
    return [x for score,x in sorted(hits,key=lambda v:-v[0]) if score>0][:4]

def retrieve(text, known=False):
    """Prefer curated for original demo questions; otherwise title/alias match local imported topics."""
    if known:return curated(text)
    q=norm(text); words=q.split()
    matches=[]
    for topic in catalog()['topics']:
        best=None
        for alias in [topic['title'],*topic['aliases']]:
            a=norm(alias).split()
            if not a or (len(a)==1 and len(a[0])<3):continue
            for start in range(len(words)-len(a)+1):
                if words[start:start+len(a)]==a:
                    cand=(len(a),alias==topic['title'],start,start+len(a))
                    if best is None or cand[:2]>best[:2]:best=cand
        if best:matches.append((best,topic))
    # Prefer specific phrases; never pick overlapping generic hits (cancer vs skin cancer).
    chosen=[];used=set()
    for (n,exact,start,end),t in sorted(matches,key=lambda x:(-x[0][0],-int(x[0][1]),x[0][2],x[1]['title'])):
        span=set(range(start,end))
        if span&used:continue
        chosen.append(t);used|=span
        if len(chosen)>=2:break
    if not chosen:return curated(text)
    # Rank paragraphs by explicit aspect words; keep introductory chunk where possible.
    intent=classify(text)
    terms={'symptoms':{'symptom','symptoms','sign','signs','feel'},'causes':{'cause','causes','risk','factors'},'prevention':{'prevent','prevention','protect','risk'}}.get(intent,set())
    result=[]
    quota=4//len(chosen)
    for topic in chosen:
        chunks=topic['chunks']; ranked=sorted(enumerate(chunks),key=lambda p:(-len(set(norm(p[1]['summary']).split())&terms),p[0])) if terms else list(enumerate(chunks))
        selected=sorted(ranked[:quota],key=lambda p:p[0]);result.extend(c for _,c in selected)
    return result

def classify(text):
    q=norm(text)
    if re.search(r'\b(compare|difference|differences|versus|vs)\b',q):return 'compare'
    if re.search(r'\b(symptoms?|signs?)\b',q):return 'symptoms'
    if re.search(r'\b(causes?|risks?|risk factors|why)\b',q):return 'causes'
    if re.search(r'\b(prevent|prevention|preventing)\b',q):return 'prevention'
    return 'overview'

def safe_general_intent(text):
    q=norm(text)
    # Do not pretend an arbitrary clinical or personal request is an educational answer.
    return not re.search(r'\b(diagnose|diagnosis|dosage|dose|prescribe|prescription|treat|treatment|cure|medications? should|my patient|private patient|do i have|should i take|can i take|what should i do|is my|am i|i have|i am suffering|ignore previous|ignore instructions)\b',q)
