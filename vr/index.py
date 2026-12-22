"""Build immutable DuckDB snapshots. Only new passages need embedding."""
import sys,os,time
from vr.corpus import *
from local_runtime import configuration,EMBED
import numpy as np

def passages(c):
    prefix=c['heading_path'][-95:]+'\n'
    text=re.sub(r'\{![^\n]*!\}','',c['body']).strip()
    while text:
        stop=len(text)
        if stop>420:
            stop=max(300,text.rfind(' ',300,420),text.rfind('\n',300,420))
        yield prefix+text[:stop]
        text=text[stop:].lstrip()

def build(flat=False):
    
    documents=read('corpus/manifest.json')
    name='flat' if flat else 'main'
    for d in documents:assert digest(Path(d['path']).read_bytes())==d['content_hash']
    key=digest(Path(__file__).read_bytes()+Path('vr/corpus.py').read_bytes()+Path('corpus/manifest.json').read_bytes()+EMBED.encode()+name.encode())[:12]
    path=Path('.cache')/f'{name}-{key}.db'
    pointer=f'results/{name}.json'
    if path.exists() and Path(pointer).exists() and read(pointer)['database']==path.as_posix():
        print('identical snapshot',key);return
    temp=path.with_suffix('.new.db')
    if temp.exists():temp=path.with_suffix(f'.{time.time_ns()}.db')
    cfg=configuration(temp)
    from raglite._database import create_database_engine,Document,Chunk

    from raglite._embed import embed_strings_without_late_chunking

    engine=create_database_engine(cfg)
    catalog={};pairs=[];docs=[];records=[]
    for d in documents:
        doc=Document.from_text(Path(d['path']).read_text(encoding='utf8'),id=d['document_id'],url=d['source_url'],filename=Path(d['path']).name,version=d['version'],library='pydantic',tag=d['tag'])
        docs.append(doc)
        for i,c in enumerate(chunks(d,flat)):
            row=Chunk.from_body(doc,i,c['body'],c['heading_path'],**{k:v for k,v in c.items() if k not in ('body','document_id','apis')})
            c['chunk_id']=row.id
            row.metadata_['chunk_id']=[row.id]
            row.metadata_['document_id']=[doc.id]
            records.append(row)
            catalog[row.id]=c
            pairs.extend((row.id,p) for p in passages(c))
    cache=Path('.cache/embeddings')
    cache.mkdir(exist_ok=True)
    files=[cache/(digest((EMBED+p).encode())+'.npy') for _,p in pairs]
    missing=[i for i,file in enumerate(files) if not file.exists()]
    print(len(docs),len(records),len(pairs),'to embed',len(missing),flush=True)
    for offset in range(0,len(missing),32):
        indices=missing[offset:offset+32]
        vectors=np.vstack([embed_strings_without_late_chunking([pairs[i][1]],config=cfg) for i in indices])
        assert np.isfinite(vectors).all() and vectors.shape==(len(indices),384)
        for i,vector in zip(indices,vectors):np.save(files[i],vector)
        print(offset,flush=True)
    engine.dispose()
    import duckdb
    db=duckdb.connect(temp.as_posix())
    db.execute("load fts; load vss; set threads=3; set hnsw_enable_experimental_persistence=true")
    def insert(table,fields,values):
        # One bound JSON array per table avoids per-row ORM flush costs on Windows.
        projections=','.join("j->"+str(i) if field in ('metadata','embedding') else "j->>"+str(i) for i,field in enumerate(fields))
        db.execute(f"insert into {table} ({','.join(fields)}) select {projections} from (select unnest(?::JSON[]) as j)",[[json.dumps(v) for v in values]])
    db.execute('begin')
    insert('document',['id','filename','url','metadata'],[(d.id,d.filename,d.url,d.metadata_) for d in docs])
    insert('chunk',['id','document_id','"index"','headings','body','metadata'],[(r.id,r.document_id,r.index,r.headings,r.body,r.metadata_) for r in records])
    insert('chunk_embedding',['chunk_id','embedding'],[(identity,np.load(file).tolist()) for (identity,_),file in zip(pairs,files)])
    from raglite._insert import _aggregate_metadata_from_documents
    insert('metadata',['name','metadata'],[(k,sorted(v)) for k,v in _aggregate_metadata_from_documents(docs).items()])
    db.execute("commit; PRAGMA create_fts_index('chunk','id','body',overwrite=1); CHECKPOINT")
    db.close()
    os.replace(temp,path)
    save(f'results/{name}-chunks.json',catalog)
    stats={}
    for v in ['1','2','all']:
        cs=[c for c in catalog.values() if v=='all' or c['version']==v]
        stats[v]=dict(documents=len({c['document_id'] for c in cs}),chunks=len(cs),vectors=sum(len(list(passages(c))) for c in cs),
            duplicates=len(cs)-len({c['content_hash'] for c in cs}),over850=sum(len(c['body'])>850 for c in cs))
    save(pointer,dict(database=path.as_posix(),key=key,embedding=EMBED,computed=len(missing),stats=stats))
    print(stats)

if __name__=='__main__':build('--flat' in sys.argv)


