"""Import official public-domain MedlinePlus health-topic summaries; no third-party linked pages."""
import argparse, io, json, re, zipfile, xml.etree.ElementTree as ET, hashlib
from pathlib import Path
from urllib.parse import urlparse, urljoin
import httpx
INDEX='https://medlineplus.gov/xml.html'
MAX_ZIP=20*1024*1024;MAX_XML=80*1024*1024

def clean(s):return ' '.join(s.split())
def paragraphs(el):
    # Preserve separation of lists/paragraphs; no HTML or third-party links.
    def visit(node):
        pieces=[node.text or '']
        for child in node:
            if child.tag in ('p','ul','ol','li','br','div'):pieces.append(' ')
            pieces.extend([visit(child),child.tail or ''])
            if child.tag in ('p','ul','ol','li','br','div'):pieces.append(' ')
        return ''.join(pieces)
    return clean(visit(el))
def chunk_text(text,limit=180):
    sentences=re.split(r'(?<=[.!?])\s+',text);out=[];current=[];n=0
    for s in sentences:
        words=s.split()
        if n+len(words)>limit and current:out.append(' '.join(current));current=[];n=0
        while len(words)>limit:
            out.append(' '.join(words[:limit]));words=words[limit:]
        if words:current.append(' '.join(words));n+=len(words)
    if current:out.append(' '.join(current))
    return out

def parse_xml(raw):
    if len(raw)>MAX_XML:raise ValueError('XML too large')
    root=ET.fromstring(raw);version=root.get('date-generated') or root.get('dategenerated') or 'unspecified'
    topics=[];seen=set()
    for t in root.findall('health-topic'):
        if t.get('language','').lower()!='english':continue
        id=t.get('id','');title=clean(t.get('title',''));url=t.get('url','');summary=t.find('full-summary')
        if not id.isdigit() or id in seen or not title or urlparse(url).hostname!='medlineplus.gov' or urlparse(url).scheme!='https' or summary is None:continue
        text=paragraphs(summary)
        if not text:continue
        seen.add(id);aliases=list(dict.fromkeys(clean(''.join(a.itertext())) for a in [*t.findall('also-called'),*t.findall('see-reference'),*t.findall('mesh-heading/descriptor')] if clean(''.join(a.itertext()))))
        chunks=[{'id':f'KB-MPLUS-{id}-{i:02d}','title':title,'topic_title':title,'url':url,'publisher':'MedlinePlus.gov / US National Library of Medicine','version':version,'section':f'Health topic summary — part {i}','summary':s} for i,s in enumerate(chunk_text(text),1)]
        topics.append({'id':id,'title':title,'aliases':aliases,'chunks':chunks})
    return {'source':INDEX,'version':version,'sha256':hashlib.sha256(raw).hexdigest(),'topics':topics}

def unpack(raw):
    if len(raw)>MAX_ZIP:raise ValueError('ZIP too large')
    with zipfile.ZipFile(io.BytesIO(raw)) as z:
        members=[i for i in z.infolist() if i.filename.lower().endswith('.xml') and not i.is_dir()]
        if len(members)!=1 or members[0].file_size>MAX_XML:raise ValueError('unexpected ZIP contents')
        return z.read(members[0])

def download():
    with httpx.Client(timeout=90,follow_redirects=False) as c:
        r=c.get(INDEX);r.raise_for_status()
        names=re.findall(r'[^\s\"\'<>]*mplus_topics_compressed_\d{4}-\d{2}-\d{2}\.zip',r.text)
        if not names:raise RuntimeError('Official ZIP link not found; use --file with manually downloaded ZIP')
        url=urljoin(INDEX,names[0]);u=urlparse(url)
        if u.scheme!='https' or u.hostname!='medlineplus.gov':raise RuntimeError('unexpected download URL')
        with c.stream('GET',url) as r:
            r.raise_for_status();chunks=[];n=0
            for part in r.iter_bytes():
                n+=len(part)
                if n>MAX_ZIP:raise ValueError('ZIP too large')
                chunks.append(part)
        return unpack(b''.join(chunks))

def main():
    p=argparse.ArgumentParser();p.add_argument('--file',type=Path);p.add_argument('--output',type=Path,default=Path('/app/data/medlineplus.json'));a=p.parse_args()
    if a.file:
        raw=a.file.read_bytes();raw=unpack(raw) if a.file.suffix.lower()=='.zip' else raw
    else:raw=download()
    data=parse_xml(raw)
    if len(data['topics'])<500:raise RuntimeError('Unexpectedly small dataset; existing index left unchanged')
    a.output.parent.mkdir(parents=True,exist_ok=True);tmp=a.output.with_suffix('.json.tmp');tmp.write_text(json.dumps(data,ensure_ascii=False),encoding='utf-8');tmp.replace(a.output)
    print('Imported English topics:',len(data['topics']),'chunks:',sum(len(t['chunks']) for t in data['topics']),'source version:',data['version'])
if __name__=='__main__':main()
