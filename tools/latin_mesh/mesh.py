"""Offline Latin thematic index handoff. Existing charter IDs and GF bank; no network.
Positional postings in a separate Médiathèque SQLite sidecar, not native DB migration.
"""
from __future__ import annotations
import argparse, array, collections, contextlib, csv, functools, hashlib, json, pathlib, re, sqlite3, sys, time, unicodedata, zlib, os
VERSION='latin-mesh-0.1.0'
CHARTER='urn:kristal:state:charte-universelle'
CHARTER_SHA='4a4758678f636f15825682aa98b3bc2a89720fc5c864ee36c02998502313ed76'
WORD=re.compile(r'[^\W\d_]+',re.UNICODE)
HEX=re.compile(r'[0-9a-f]{64}\Z')
THEMES={f'T{d:02d}.{i:02d}' for d in range(1,17) for i in range(1,9)}
NOTION=re.compile(r'[a-z][a-z0-9-]*\Z')
# Identical folding to Lexicon Latinum v0.1. Original char offsets are never folded.
@functools.lru_cache(maxsize=200000)
def fold(s):
    s=unicodedata.normalize('NFKC',s).casefold().replace('æ','ae').replace('œ','oe')
    return ''.join(c for c in unicodedata.normalize('NFD',s) if not unicodedata.combining(c)).replace('j','i').replace('v','u')
def key(s):return ' '.join(fold(m.group()) for m in WORD.finditer(s))
def digest(b):return hashlib.sha256(b).hexdigest()
def csvrows(p):
    with p.open(encoding='utf-8-sig',newline='') as f:return list(csv.DictReader(f,delimiter=';'))
def readjson(p):return json.loads(p.read_text(encoding='utf-8-sig'))
def write_csv(p,fields,rows):
    p.parent.mkdir(parents=True,exist_ok=True);tmp=p.with_suffix(p.suffix+'.tmp')
    with tmp.open('w',encoding='utf-8-sig',newline='') as f:
        w=csv.DictWriter(f,fields,delimiter=';',extrasaction='ignore');w.writeheader();w.writerows(rows)
    os.replace(tmp,p)
def write_json(p,data):
    p.parent.mkdir(parents=True,exist_ok=True);tmp=p.with_suffix(p.suffix+'.tmp');tmp.write_text(json.dumps(data,indent=2,ensure_ascii=False)+'\n',encoding='utf-8');os.replace(tmp,p)
def locations(root,med):
    return (root/'04_EXPORTS/catholiccorpus-latin',root/'04_EXPORTS/latin-lexicon-v01',med/'01_DB/thematic-local-la.sqlite',med/'04_EXPORTS/thematic-local-la')
def load_inputs(root,med):
    src,lex,db,out=locations(root,med);rep=readjson(lex/'report.json');review=readjson(src/'review-summary.json');bank=lex/'lexicon.csv';manifest=src/'document-manifest.csv'
    bank_sha=digest(bank.read_bytes());manifest_sha=digest(manifest.read_bytes())
    if rep.get('bank_sha256')!=bank_sha or rep.get('charter_ref')!=CHARTER or rep.get('charter_version')!='0.1.0' or rep.get('previous_charter_sha')!=CHARTER_SHA or rep.get('language')!='la' or rep.get('source_revision')!=review.get('text_revision'):raise ValueError('Bank, charter or corpus revision mismatch')
    rev=review['text_revision'];rules=csvrows(bank);docs=[];refs=set();hashes=set();ids=set();pairs=set()
    for r in rules:
        t,n,k=r['theme_id'],r['notion_id'],r['match_key'];rid=r['rule_id']
        if r['language']!='la' or t not in THEMES or (n and not NOTION.fullmatch(n)) or not k or key(r['expression'])!=k or key(k)!=k or len(k.split())>32 or rid!=digest(f'la|{t}|{n}|{k}'.encode())[:24] or rid in ids or (t,n,k) in pairs:raise ValueError('Invalid or duplicate lexical rule: '+rid)
        ids.add(rid);pairs.add((t,n,k))
    if len(rules)!=rep['rules'] or {r['theme_id'] for r in rules if not r['notion_id']}!=THEMES or len({r['notion_id'] for r in rules if r['notion_id']})!=27:raise ValueError('Incomplete bank')
    for r in csvrows(manifest):
        if r['language_state']!='latin_candidate' or r['duplicate_of']:continue
        if r['state']!='ready_nc' or r['rights']!='research_noncommercial' or r['redistribution']!='review' or r['text_revision']!=rev:raise ValueError('Candidate rights/revision mismatch: '+r['reference_id'])
        h=r['sha256'];rid=r['reference_id']
        if not HEX.fullmatch(h) or not re.fullmatch(r'[0-9a-f]{32}',rid) or rid in refs or h in hashes or int(r['bytes'])<1 or not r['text_url'].startswith('https://huggingface.co/datasets/CatholicCorpus/catholiccorpus-text/blob/'+rev+'/') or not r['attribution']:raise ValueError('Invalid/duplicate manifest record: '+rid)
        refs.add(rid);hashes.add(h);docs.append(r)
    if len(docs)!=review['states']['unique_latin_candidates'] or sum(int(r['word_count']) for r in docs)!=review['latin_candidate_words']:raise ValueError('Corpus manifest totals mismatch')
    meta=dict(version=VERSION,charter_ref=CHARTER,charter_version='0.1.0',charter_sha=CHARTER_SHA,bank_sha256=bank_sha,manifest_sha256=manifest_sha,source_revision=rev,language='la',scope='local non-commercial research; lexical candidates; no text redistribution',positions='zero-based Unicode character offsets, UTF-8 decoded with BOM removed, exclusive end; no newline conversion')
    meta['index_version']=digest(json.dumps(meta,sort_keys=True).encode());return meta,rules,docs
SCHEMA='''CREATE TABLE IF NOT EXISTS metadata(k TEXT PRIMARY KEY,v TEXT NOT NULL);
CREATE TABLE IF NOT EXISTS rules(id INTEGER PRIMARY KEY, rule_id TEXT UNIQUE NOT NULL,theme_id TEXT NOT NULL,notion_id TEXT NOT NULL,expression TEXT NOT NULL,match_key TEXT NOT NULL,lemmas TEXT NOT NULL,frequency INTEGER,signal TEXT NOT NULL);
CREATE TABLE IF NOT EXISTS documents(id INTEGER PRIMARY KEY, reference_id TEXT UNIQUE NOT NULL, sha256 TEXT UNIQUE NOT NULL, text_path TEXT NOT NULL, text_url TEXT NOT NULL, raw_url TEXT NOT NULL,source_url TEXT NOT NULL,attribution TEXT NOT NULL,rights TEXT NOT NULL,redistribution TEXT NOT NULL,bytes INTEGER NOT NULL,expected_words INTEGER NOT NULL, status TEXT NOT NULL DEFAULT 'pending', words INTEGER NOT NULL DEFAULT 0,hits INTEGER NOT NULL DEFAULT 0,error TEXT NOT NULL DEFAULT '');
CREATE TABLE IF NOT EXISTS postings(rule INTEGER NOT NULL REFERENCES rules(id),doc INTEGER NOT NULL REFERENCES documents(id),n INTEGER NOT NULL CHECK(n>0),positions BLOB NOT NULL,PRIMARY KEY(rule,doc)) WITHOUT ROWID;
CREATE INDEX IF NOT EXISTS postings_doc ON postings(doc);
CREATE INDEX IF NOT EXISTS rules_theme ON rules(theme_id,notion_id);
CREATE INDEX IF NOT EXISTS rules_notion ON rules(notion_id);
'''
def connect(p,readonly=False):
    if readonly:
        db=sqlite3.connect(p.resolve().as_uri()+'?mode=ro',uri=True,timeout=20)
    else:
        p.parent.mkdir(parents=True,exist_ok=True);db=sqlite3.connect(p,timeout=20);db.execute('PRAGMA journal_mode=WAL');db.execute('PRAGMA synchronous=NORMAL');db.execute('PRAGMA foreign_keys=ON')
    db.row_factory=sqlite3.Row;return db
def init(db,meta,rules,docs):
    db.executescript(SCHEMA)
    old=dict(db.execute('SELECT k,v FROM metadata'))
    if old:
        if json.loads(old['index_version'])!=meta['index_version']:raise ValueError('Index version mismatch; preserve old DB and use a new explicit index version')
        return
    with db:
        db.executemany('INSERT INTO metadata VALUES (?,?)',[(k,json.dumps(v,ensure_ascii=False)) for k,v in meta.items()])
        db.executemany('INSERT INTO rules VALUES (?,?,?,?,?,?,?,?,?)',[(i,r['rule_id'],r['theme_id'],r['notion_id'],r['expression'],r['match_key'],r['lemmas'],int(r['frequency']) if r['frequency'] else None,'single_word_review' if ' ' not in r['match_key'] else 'phrase_candidate') for i,r in enumerate(rules,1)])
        db.executemany('INSERT INTO documents(id,reference_id,sha256,text_path,text_url,raw_url,source_url,attribution,rights,redistribution,bytes,expected_words) VALUES (?,?,?,?,?,?,?,?,?,?,?,?)',[(i,r['reference_id'],r['sha256'],r['text_path'],r['text_url'],r['raw_url'],r['source_url'],r['attribution'],r['rights'],r['redistribution'],int(r['bytes']),int(r['word_count'])) for i,r in enumerate(docs,1)])
def build_matcher(rules):
    single=collections.defaultdict(list);trie={}
    for r in rules:
        parts=r['match_key'].split();i=r['id']
        if len(parts)==1:single[parts[0]].append(i)
        else:
            node=trie
            for part in parts:node=node.setdefault(part,{})
            node.setdefault(None,[]).append(i)
    return single,trie
# Phrases are consecutive word tokens; do not cross paragraph breaks or sentence punctuation.
BREAK=re.compile(r'[.!?;]|\r?\n[ \t]*\r?\n')
def scan_text(text,single,trie):
    hits={};active=[];prev_end=0;count=0
    def add(ids,a,b):
        for rid in ids:
            v=hits.get(rid)
            if v is None:v=array.array('I');hits[rid]=v
            v.extend((a,b-a))
    for m in WORD.finditer(text):
        count+=1;start,end=m.span();k=fold(m.group())
        ids=single.get(k)
        if ids:add(ids,start,end)
        if active and BREAK.search(text,prev_end,start):active=[]
        new=[]
        for node,a in active:
            nxt=node.get(k)
            if nxt is not None:
                if None in nxt:add(nxt[None],a,end)
                if len(nxt)>int(None in nxt):new.append((nxt,a))
        nxt=trie.get(k)
        if nxt is not None:new.append((nxt,start))
        active=new;prev_end=end
    return count,hits
def encode(a):
    if a.itemsize!=4:raise RuntimeError('32-bit unsigned int required')
    # Delta from prior start; retain length. Fixed little endian, compressed.
    prev=0
    for i in range(0,len(a),2):
        cur=a[i];a[i]=cur-prev;prev=cur
    if sys.byteorder!='little':a.byteswap()
    return zlib.compress(a.tobytes(),1)
def decode(blob,n):
    a=array.array('I');a.frombytes(zlib.decompress(blob))
    if a.itemsize!=4 or len(a)!=2*n:raise ValueError('Invalid postings blob')
    if sys.byteorder!='little':a.byteswap()
    p=0
    for i in range(0,len(a),2):p+=a[i];yield p,p+a[i+1]
def read_doc(root,r):
    h=r['sha256'];base=(root/'02_STORAGE/catholiccorpus-latin/objects').resolve();p=(base/h[:2]/(h+'.txt')).resolve()
    if not p.is_relative_to(base):raise ValueError('Object outside store')
    raw=p.read_bytes()
    if len(raw)!=r['bytes'] or digest(raw)!=h:raise ValueError('Size or SHA-256 mismatch')
    return p,raw.decode('utf-8-sig')
def process(db,root,r,single,trie):
    doc=r['id'];p,text=read_doc(root,r);words,hits=scan_text(text,single,trie)
    if words!=r['expected_words']:raise ValueError(f'Word count mismatch: {words} != {r["expected_words"]}')
    n=sum(len(a)//2 for a in hits.values())
    with db:
        db.execute('DELETE FROM postings WHERE doc=?',(doc,))
        db.executemany('INSERT INTO postings VALUES (?,?,?,?)',((rid,doc,len(a)//2,encode(a)) for rid,a in hits.items()))
        db.execute("UPDATE documents SET status='done',words=?,hits=?,error='' WHERE id=?",(words,n,doc))
    return n
def scan(root,med,maxdocs):
    meta,rules,docs=load_inputs(root,med);_,_,p,out=locations(root,med)
    with contextlib.closing(connect(p)) as db:
        init(db,meta,rules,docs);single,trie=build_matcher(db.execute('SELECT id,match_key FROM rules'))
        pending=list(db.execute("SELECT * FROM documents WHERE status!='done' ORDER BY id LIMIT ?",(maxdocs,)));start=time.monotonic();tot=0;errors=0
        print(f'Latin mesh: {len(docs)} documents, {len(rules)} rules, {len(pending)} pending in this run',flush=True)
        for i,r in enumerate(pending,1):
            try:tot+=process(db,root,r,single,trie)
            except (OSError,UnicodeError,ValueError) as e:
                errors+=1
                with db:db.execute("UPDATE documents SET status='error',error=? WHERE id=?",(str(e)[:500],r['id']))
            # Disk/SQLite failures deliberately stop; no silent skipped writes.
            if i%50==0 or i==len(pending):print(f'{i}/{len(pending)} | new hits {tot:,} | errors {errors} | {time.monotonic()-start:.0f}s',flush=True)
        db.execute('PRAGMA wal_checkpoint(TRUNCATE)');report=export(db,out,p)
    return report
def export(db,out,p):
    out.mkdir(parents=True,exist_ok=True);meta={k:json.loads(v) for k,v in db.execute('SELECT k,v FROM metadata')}
    states={k:n for k,n in db.execute('SELECT status,count(*) FROM documents GROUP BY status')}
    words,hits=db.execute('SELECT coalesce(sum(words),0),coalesce(sum(hits),0) FROM documents WHERE status="done"').fetchone()
    targets={r['theme_id'] for r in db.execute('SELECT theme_id FROM rules WHERE notion_id=""')};notions={r['notion_id'] for r in db.execute('SELECT notion_id FROM rules WHERE notion_id!=""')}
    def coverage(field,where,universe):
        stats={r[0]:(r[1],r[2]) for r in db.execute(f'SELECT r.{field},sum(p.n),count(DISTINCT p.doc) FROM postings p JOIN rules r ON r.id=p.rule WHERE {where} GROUP BY r.{field}')}
        return [dict(target_id=t,occurrences=stats.get(t,(0,0))[0],documents=stats.get(t,(0,0))[1]) for t in sorted(universe)]
    themes=coverage('theme_id',"r.notion_id=''",targets);notions_rows=coverage('notion_id',"r.notion_id!=''",notions)
    write_csv(out/'themes.csv',['target_id','occurrences','documents'],themes);write_csv(out/'notions.csv',['target_id','occurrences','documents'],notions_rows)
    write_csv(out/'rules.csv',['rule_id','theme_id','notion_id','match_key','expected_frequency','occurrences'],(dict(r) for r in db.execute('SELECT r.rule_id,r.theme_id,r.notion_id,r.match_key,r.frequency expected_frequency,coalesce(sum(p.n),0) occurrences FROM rules r LEFT JOIN postings p ON r.id=p.rule GROUP BY r.id')))
    write_csv(out/'documents.csv',['reference_id','sha256','text_path','text_url','raw_url','source_url','attribution','rights','redistribution','status','words','hits','error'],(dict(r) for r in db.execute('SELECT * FROM documents ORDER BY id')))
    write_csv(out/'errors.csv',['reference_id','text_path','error'],(dict(r) for r in db.execute("SELECT reference_id,text_path,error FROM documents WHERE status='error'")))
    expected_words,expected_hits=db.execute('SELECT coalesce(sum(expected_words),0),count(*) FROM documents').fetchone();expected_single=db.execute('SELECT coalesce(sum(frequency),0) FROM rules').fetchone()[0]
    actual_single=db.execute("SELECT coalesce(sum(p.n),0) FROM postings p JOIN rules r ON r.id=p.rule WHERE r.signal='single_word_review'").fetchone()[0]
    report=meta|dict(document_states=states,expected_documents=expected_hits,expected_words=expected_words,words_scanned=words,expected_single_word_hits=expected_single,single_word_hits=actual_single,phrase_hits=hits-actual_single,occurrences=hits,themes_detected=sum(x['occurrences']>0 for x in themes),notions_detected=sum(x['occurrences']>0 for x in notions_rows),database_bytes=p.stat().st_size,complete=states.get('done',0)==expected_hits,note='Counts are rule-position associations, not unique passages or semantic assertions. Notion counts separate from universal theme counts. Latin/collection relevance is heuristic. Native Médiathèque UI not yet wired.')
    report['single_word_reconciliation'] = ('match' if actual_single==expected_single else 'difference') if report['complete'] else 'partial'
    report['single_word_difference'] = actual_single-expected_single if report['complete'] else None
    write_json(out/'report.json',report);print(json.dumps(report,ensure_ascii=False,indent=2));return report
def status(root,med):
    _,_,p,out=locations(root,med)
    with contextlib.closing(connect(p,True)) as db:return export(db,out,p)
def query(root,med,target,limit):
    _,_,p,out=locations(root,med);notion=target.startswith('notion:');value=target[7:] if notion else target
    if (notion and not NOTION.fullmatch(value)) or (not notion and value not in THEMES):raise ValueError('Use T01.01 or notion:immaculate-conception')
    cond="r.notion_id=?" if notion else "r.theme_id=? AND r.notion_id=''";rows=[];total=0
    with contextlib.closing(connect(p,True)) as db:
        total=db.execute('SELECT coalesce(sum(p.n),0) FROM postings p JOIN rules r ON r.id=p.rule WHERE '+cond,(value,)).fetchone()[0]
        for r in db.execute('SELECT d.*,r.rule_id,r.expression,r.match_key,r.theme_id,r.notion_id,p.positions,p.n FROM postings p JOIN rules r ON r.id=p.rule JOIN documents d ON d.id=p.doc WHERE '+cond+' ORDER BY p.rule,p.doc',(value,)):
            path,text=read_doc(root,r)
            for start,end in decode(r['positions'],r['n']):
                if not 0<=start<end<=len(text) or key(text[start:end])!=r['match_key']:raise ValueError('Position verification failed')
                rows.append(dict(reference_id=r['reference_id'],text_path=r['text_path'],text_url=r['text_url'],local_file=str(path),document_sha=r['sha256'],start_char=start,end_char=end,locator=f'text:char:{start}-{end}',rule_id=r['rule_id'],theme_id=r['theme_id'],notion_id=r['notion_id'],expression=r['expression'],review_status='pending'))
                if len(rows)>=limit:break
            if len(rows)>=limit:break
    fields=['reference_id','text_path','text_url','local_file','document_sha','start_char','end_char','locator','rule_id','theme_id','notion_id','expression','review_status'];file=out/('query-'+value+'.csv');write_csv(file,fields,rows);print(json.dumps(dict(target=target,total_rule_occurrences=total,returned=len(rows),file=str(file)),indent=2));return rows
if __name__=='__main__':
    p=argparse.ArgumentParser();p.add_argument('command',choices=['scan','status','query']);p.add_argument('--root',type=pathlib.Path,required=True);p.add_argument('--mediatheque',type=pathlib.Path,required=True);p.add_argument('--noncommercial-research',action='store_true');p.add_argument('--max-docs',type=int,default=100000);p.add_argument('--target',default='notion:immaculate-conception');p.add_argument('--limit',type=int,default=500);a=p.parse_args()
    if not a.noncommercial_research:p.error('Explicit local noncommercial research acknowledgement required')
    if a.max_docs<1 or not 1<=a.limit<=100000:p.error('Invalid limit')
    root=a.root.resolve();med=a.mediatheque.resolve()
    if not med.is_dir() or not (med/'01_DB').is_dir():p.error('Existing Médiathèque instance required')
    if a.command=='scan':scan(root,med,a.max_docs)
    elif a.command=='status':status(root,med)
    else:query(root,med,a.target,a.limit)
