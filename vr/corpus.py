"""Immutable official sources, line-preserving Markdown sections."""
from pathlib import Path
import hashlib,json,re,zipfile

ROOT=Path('corpus')
SOURCES={
'v1.10.15': 'usage/models usage/exporting_models usage/model_config usage/validators usage/schema usage/validation_decorator usage/dataclasses',
'v2.10.6': 'concepts/models concepts/config concepts/serialization concepts/validators concepts/fields concepts/strict_mode concepts/type_adapter concepts/validation_decorator migration errors/validation_errors'}
def digest(b):return hashlib.sha256(b).hexdigest()
def read(p):return json.loads(Path(p).read_text(encoding='utf8'))
def save(p,d):Path(p).write_text(json.dumps(d,ensure_ascii=False,indent=2,allow_nan=False),encoding='utf8')

def extract():
    records=[]
    for tag,docs in SOURCES.items():
        path=Path('.cache/pydantic')/tag
        archive=Path(str(path)+'.zip')
        z=zipfile.ZipFile(archive)
        sha=z.comment.decode()
        for file in ['LICENSE']+['docs/'+s+'.md' for s in docs.split()]:
            content=z.read('pydantic-'+tag[1:]+'/'+file)
            out=ROOT/tag/file
            out.parent.mkdir(exist_ok=True,parents=True)
            out.write_bytes(content)
            if file=='LICENSE': continue
            records.append(dict(path=str(out.as_posix()),library='pydantic',version=tag[1],tag=tag,commit=sha,
                acquired=Path(str(path)+'.time').read_text(encoding='utf-8-sig').strip(),
                source_url=f'https://github.com/pydantic/pydantic/blob/{sha}/{file}',
                archive_url=f'https://codeload.github.com/pydantic/pydantic/zip/refs/tags/{tag}',
                archive_hash=digest(archive.read_bytes()),content_hash=digest(content),
                document_id=digest(f'pydantic/{tag}/{file}'.encode())[:16]))
    save(ROOT/'manifest.json',records)

def sections(lines,limit=850,flat=False):
    if flat:
        start=0
        for i in range(len(lines)):
            if i>start and sum(map(len,lines[start:i+1]))>limit:
                yield start+1,i,[],False
                start=i
        yield start+1,len(lines),[],False
        return
    heads=[]; blocks=[]; start=0; fence=None
    for i,line in enumerate(lines):
        if fence:
            if line.strip().startswith(fence):
                blocks.append((start,i+1,list(heads),True))
                start=i+1;fence=None
            continue
        title=re.match(r'^(#{1,6})\s+(.+)',line)
        if title or line.lstrip().startswith(('```','~~~')):
            if i>start:blocks.append((start,i,list(heads),False))
            start=i
            if title:
                level=len(title[1])
                heads=[pair for pair in heads if pair[0]<level]+[(level,title[2].strip())]
            else:fence=line.lstrip()[:3]
        elif not line.strip():
            blocks.append((start,i+1,list(heads),False));start=i+1
    if start<len(lines):blocks.append((start,len(lines),heads,bool(fence)))
    group=None
    for a,b,h,code in blocks:
        if group and (group[2]!=h or (sum(map(len,lines[group[0]:b]))>limit and
            (not code or sum(map(len,lines[group[0]:a]))>260))):
            yield group[0]+1,a,[x[1] for x in group[2]],group[3]
            group=None
        group=(group[0] if group else a,b,h,code or bool(group and group[3]))
    if group:yield group[0]+1,group[1],[x[1] for x in group[2]],group[3]

def chunks(d,flat=False):
    raw=Path(d['path']).read_bytes()
    assert digest(raw)==d['content_hash']
    lines=raw.decode().splitlines(True)
    for a,b,h,code in sections(lines,flat=flat):
        body=''.join(lines[a-1:b])
        clean=re.sub(r'\{![^\n]*!\}', '',body).strip()
        if not clean or not re.search('[a-zA-Z]',clean):continue
        title=h or [Path(d['path']).stem]
        yield dict(document_id=d['document_id'],library=d['library'],version=d['version'],tag=d['tag'],
            path=d['path'],source_url=d['source_url']+f'#L{a}-L{b}',section=title[-1],heading_path=' / '.join(title),
            content_type='migration' if d['path'].endswith('migration.md') else 'example' if code else 'reference',
            content_hash=digest(body.strip().encode()),start=a,end=b,body=body,
            apis=sorted(set(re.findall(r'\b[A-Za-z]\w*_\w+\b|\b[A-Z][a-z]+[A-Z]\w+',clean))))
if __name__=='__main__':extract()

