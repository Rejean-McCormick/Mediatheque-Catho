"""Independent textometry extension for Latin Mesh. No TXM code reused."""
from __future__ import annotations
import argparse, array, bisect, collections as C, contextlib, itertools, json, math, pathlib, re, sqlite3, struct, time, zlib
import mesh
VERSION='textometry-0.2.0'
BLOCK=200
SCHEMA='''
CREATE TABLE IF NOT EXISTS stat_meta(k TEXT PRIMARY KEY,v TEXT NOT NULL);
CREATE TABLE IF NOT EXISTS stat_state(id INTEGER PRIMARY KEY CHECK(id=1),finalized INTEGER NOT NULL);
CREATE TABLE IF NOT EXISTS stat_docs(doc INTEGER PRIMARY KEY REFERENCES documents(id),words INTEGER NOT NULL,associations INTEGER NOT NULL,blocks INTEGER NOT NULL,forms BLOB NOT NULL,pairs BLOB NOT NULL);
CREATE TABLE IF NOT EXISTS stat_targets(target TEXT PRIMARY KEY,kind TEXT NOT NULL);
CREATE TABLE IF NOT EXISTS stat_profiles(target TEXT NOT NULL REFERENCES stat_targets(target),doc INTEGER NOT NULL REFERENCES documents(id),n INTEGER NOT NULL,ambiguous INTEGER NOT NULL,density REAL NOT NULL,coverage REAL NOT NULL,dp REAL NOT NULL,peak50 INTEGER NOT NULL,at50 INTEGER NOT NULL,peak200 INTEGER NOT NULL,at200 INTEGER NOT NULL,peak1000 INTEGER NOT NULL,at1000 INTEGER NOT NULL,sections INTEGER NOT NULL,blocks BLOB NOT NULL,PRIMARY KEY(target,doc)) WITHOUT ROWID;
CREATE INDEX IF NOT EXISTS stat_profiles_doc ON stat_profiles(doc);
CREATE TABLE IF NOT EXISTS stat_errors(doc INTEGER PRIMARY KEY,message TEXT NOT NULL);
CREATE TABLE IF NOT EXISTS stat_global(target TEXT PRIMARY KEY,n INTEGER NOT NULL,docs INTEGER NOT NULL,ambiguous INTEGER NOT NULL,density REAL NOT NULL,p50 REAL NOT NULL,p90 REAL NOT NULL,p95 REAL NOT NULL,p99 REAL NOT NULL);
CREATE TABLE IF NOT EXISTS stat_distribution(target TEXT NOT NULL,metric TEXT NOT NULL,p50 REAL NOT NULL,p90 REAL NOT NULL,p95 REAL NOT NULL,p99 REAL NOT NULL,PRIMARY KEY(target,metric)) WITHOUT ROWID;
CREATE TABLE IF NOT EXISTS stat_forms(form TEXT PRIMARY KEY,n INTEGER NOT NULL,docs INTEGER NOT NULL);
CREATE TABLE IF NOT EXISTS stat_pairs(a TEXT NOT NULL,b TEXT NOT NULL,blocks INTEGER NOT NULL,PRIMARY KEY(a,b)) WITHOUT ROWID;
'''
def pack(obj):return zlib.compress(json.dumps(obj,ensure_ascii=False,separators=(',',':')).encode(),1)
def unpack(blob):return json.loads(zlib.decompress(blob))
def theme_num(t):return (int(t[1:3])-1)*8+int(t[4:])-1
def theme_id(i):return f"T{i//8+1:02d}.{i%8+1:02d}"
def pack_pairs(pairs):return zlib.compress(b"".join(struct.pack("<BBI",theme_num(a),theme_num(b),n) for a,b,n in pairs),1)
def unpack_pairs(blob):return ((theme_id(a),theme_id(b),n) for a,b,n in struct.iter_unpack("<BBI",zlib.decompress(blob)))
def rulemap(db):
    rows=list(db.execute('SELECT * FROM rules')); lemmas=C.defaultdict(set)
    for r in rows:
        if ' ' not in r['match_key']:lemmas[r['match_key']].update(filter(None,r['lemmas'].split('|')))
    mapping={}; targets={}
    for r in rows:
        k=r['match_key']; t='notion:'+r['notion_id'] if r['notion_id'] else r['theme_id']; ts=[t];targets[t]='notion' if r['notion_id'] else 'theme'
        if ' ' not in k:
            for l in sorted(lemmas[k]):
                name='lemma:'+l;ts.append(name);targets[name]='lemma'
        mapping[r['id']]=(k,tuple(ts),len(lemmas[k])>1)
    return mapping,targets

def source_meta(db):
    m={k:json.loads(v) for k,v in db.execute('SELECT k,v FROM metadata')}
    total,done,words,hits=db.execute("SELECT count(*),sum(status='done'),coalesce(sum(words),0),coalesce(sum(hits),0) FROM documents").fetchone()
    if not total or total!=done or m.get('version')!=mesh.VERSION:raise ValueError('Complete compatible mesh required')
    if hits!=db.execute('SELECT coalesce(sum(n),0) FROM postings').fetchone()[0]:raise ValueError('Source postings count mismatch')
    return dict(version=VERSION,index_version=m['index_version'],documents=total,words=words,associations=hits,block_words=BLOCK,language=m.get('language','la'),scope='local non-commercial research; lexical candidates; no redistribution')

def init(db,meta,targets):
    db.executescript(SCHEMA)
    old={k:json.loads(v) for k,v in db.execute('SELECT k,v FROM stat_meta')}
    if old and old!=meta:raise ValueError('Statistics/source version mismatch; existing stats preserved')
    with db:
        db.executemany('INSERT OR IGNORE INTO stat_meta VALUES (?,?)',[(k,json.dumps(v)) for k,v in meta.items()]);db.executemany('INSERT OR IGNORE INTO stat_targets VALUES (?,?)',targets.items())

def tokens(text):
    starts=array.array('I');ends=array.array('I')
    for m in mesh.WORD.finditer(text):starts.append(m.start());ends.append(m.end())
    return starts,ends

def position(starts,ends,a,b):
    i=bisect.bisect_left(starts,a)
    if i==len(starts) or starts[i]!=a or b<=a:raise ValueError('Invalid posting start')
    j=bisect.bisect_left(ends,b,i)
    if j==len(ends) or ends[j]!=b:raise ValueError('Invalid posting end')
    return i,j

def peak(pos,words,w):
    w=min(w,words)
    if not pos or not w:return 0,0
    left=0;best=0;at=0
    for right,p in enumerate(pos):
        while p-pos[left]>=w:left+=1
        n=right-left+1
        if n>best:best=n;at=max(0,min(pos[left],words-w))
    return best,at

def profile(pos,amb,words):
    p=sorted(pos);n=len(p);B=(words+BLOCK-1)//BLOCK;counts=C.Counter(i//BLOCK for i in p)
    # DP = half absolute difference from length-proportional distribution, including empty blocks.
    mass=sum(min(BLOCK,words-i*BLOCK) for i in counts)/words
    dp=.5*(sum(abs(c/n-min(BLOCK,words-i*BLOCK)/words) for i,c in counts.items())+max(0.,1-mass))
    return (n,len(amb),1000*n/words,len(counts)/B,dp,*peak(p,words,50),*peak(p,words,200),*peak(p,words,1000),len({i//5 for i in counts}),pack(sorted(counts.items())))

def cooc(positions):
    # Symmetric presence in disjoint 200-token blocks. Reject pairs supported only by one shared start.
    bits={};singles=C.defaultdict(list)
    for t,pos in positions.items():
        if not t.startswith('T'):continue
        c=C.Counter(i//BLOCK for i in pos);mask=0
        # Build via bytearray to avoid quadratic big-int construction on large documents.
        raw=bytearray(max(c)//8+1)
        for b in c:raw[b//8]|=1<<(b%8)
        bits[t]=int.from_bytes(raw,'little')
        for i in pos:
            if c[i//BLOCK]==1:singles[i].append(t)
    reject=C.Counter(pair for ts in singles.values() for pair in itertools.combinations(sorted(ts),2))
    out=[]
    for a,b in itertools.combinations(sorted(bits),2):
        n=(bits[a]&bits[b]).bit_count()-reject[a,b]
        if n:out.append([a,b,n])
    return out

def collect(db,root,d,mapping):
    _,text=mesh.read_doc(root,d);starts,ends=tokens(text);words=len(starts)
    if words!=d['words'] or not words:raise ValueError('Source word count mismatch or empty document')
    positions=C.defaultdict(set);ambiguous=C.defaultdict(set);single=set();associations=0
    for r in db.execute('SELECT rule,n,positions FROM postings WHERE doc=?',(d['id'],)):
        k,ts,amb=mapping[r['rule']];length=len(k.split());isword=length==1
        for a,b in mesh.decode(r['positions'],r['n']):
            i,j=position(starts,ends,a,b)
            if j-i+1!=length:raise ValueError('Posting token length mismatch')
            if isword:single.add(i)
            for t in ts:
                positions[t].add(i)
                if amb and t.startswith('lemma:'):ambiguous[t].add(i)
        associations+=r['n']
    if associations!=d['hits']:raise ValueError('Document association mismatch')
    # Exact source spelling for single-word matches, not a normalized substitute.
    forms=C.Counter(text[starts[i]:ends[i]] for i in single)
    rows=[(t,d['id'],*profile(pos,ambiguous[t],words)) for t,pos in positions.items()]
    pairs=cooc(positions)
    return rows,pack(dict(forms)),pack_pairs(pairs),words,associations

def build(root,med,maxdocs):
    _,_,p,out=mesh.locations(root,med)
    if not p.is_file():raise FileNotFoundError(p)
    with contextlib.closing(mesh.connect(p)) as db:
        meta=source_meta(db);mapping,targets=rulemap(db);init(db,meta,targets)
        pending=list(db.execute('SELECT d.* FROM documents d LEFT JOIN stat_docs s ON s.doc=d.id WHERE s.doc IS NULL ORDER BY d.id LIMIT ?',(maxdocs,)))
        with db:db.execute("INSERT OR REPLACE INTO stat_state VALUES (1,0)")
        start=time.monotonic();errors=0
        print(f'Textometry: {len(pending)} pending / {meta["documents"]}; {len(targets)} targets',flush=True)
        for i,d in enumerate(pending,1):
            try:
                rows,forms,pairs,words,hits=collect(db,root,d,mapping)
                with db:
                    db.executemany('INSERT INTO stat_profiles VALUES (?,?,?,?,?,?,?,?,?,?,?,?,?,?,?)',rows)
                    db.execute('INSERT INTO stat_docs VALUES (?,?,?,?,?,?)',(d['id'],words,hits,(words+BLOCK-1)//BLOCK,forms,pairs));db.execute('DELETE FROM stat_errors WHERE doc=?',(d['id'],))
            except (OSError,UnicodeError,ValueError,zlib.error) as e:
                errors+=1
                with db:db.execute('INSERT OR REPLACE INTO stat_errors VALUES (?,?)',(d['id'],str(e)[:500]))
            if i%50==0 or i==len(pending):print(f'{i}/{len(pending)} errors={errors} elapsed={time.monotonic()-start:.0f}s',flush=True)
        report=finalize(db,meta,out/'textometry');db.execute('PRAGMA wal_checkpoint(TRUNCATE)');return report

def percentile(sorted_positive,zero,q):
    # nearest-rank, including missing documents as zero
    count=zero+len(sorted_positive)
    if not count:return 0.
    i=max(0,math.ceil(q*count)-1)-zero
    return 0. if i<0 else sorted_positive[i]

def finalize(db,meta,out):
    docs,words,hits,blocks=db.execute('SELECT count(*),coalesce(sum(words),0),coalesce(sum(associations),0),coalesce(sum(blocks),0) FROM stat_docs').fetchone()
    glob=[];distributions=[];margins={}
    for (t,) in db.execute('SELECT target FROM stat_targets ORDER BY target'):
        vals=list(db.execute('SELECT s.n,s.ambiguous,s.density,s.coverage,s.peak50*1000.0/min(d.words,50),s.peak200*1000.0/min(d.words,200),s.peak1000*1000.0/min(d.words,1000),s.dp,d.blocks FROM stat_profiles s JOIN stat_docs d ON d.doc=s.doc WHERE target=? ORDER BY density',(t,)))
        n=sum(x[0] for x in vals);positive=[x[2] for x in vals];zero=docs-len(vals)
        glob.append((t,n,len(vals),sum(x[1] for x in vals),1000*n/words if words else 0.,*(percentile(positive,zero,q) for q in (.5,.9,.95,.99))))
        margins[t]=sum(round(x[3]*x[8]) for x in vals)
        for metric,col in [('count',0),('density',2),('coverage',3),('peak50_density',4),('peak200_density',5),('peak1000_density',6),('dp_present_only',7)]:
            values=sorted(x[col] for x in vals);distributions.append((t,metric,*(percentile(values,0 if col==7 else zero,q) for q in (.5,.9,.95,.99))))
    forms=C.Counter();df=C.Counter();pairs=C.Counter()
    for r in db.execute('SELECT forms,pairs FROM stat_docs'):
        f=unpack(r[0]);forms.update(f);df.update(f.keys());pairs.update({(a,b):n for a,b,n in unpack_pairs(r[1])})
    with db:
        for table in ('stat_global','stat_forms','stat_pairs','stat_distribution'):db.execute('DELETE FROM '+table)
        db.executemany('INSERT INTO stat_global VALUES (?,?,?,?,?,?,?,?,?)',glob)
        db.executemany('INSERT INTO stat_distribution VALUES (?,?,?,?,?,?)',distributions)
        db.executemany('INSERT INTO stat_forms VALUES (?,?,?)',((f,n,df[f]) for f,n in forms.items()));db.executemany('INSERT INTO stat_pairs VALUES (?,?,?)',((a,b,n) for (a,b),n in pairs.items()))
        db.execute('INSERT OR REPLACE INTO stat_state VALUES (1,?)',(int((docs,words,hits)==(meta['documents'],meta['words'],meta['associations'])),))
    report=meta|dict(done=docs,words_scanned=words,associations_reused=hits,blocks=blocks,complete=docs==meta['documents'] and words==meta['words'] and hits==meta['associations'],profiles=db.execute('SELECT count(*) FROM stat_profiles').fetchone()[0],exact_matched_forms=len(forms),matched_single_word_positions=sum(forms.values()),cooccurring_theme_pairs=len(pairs),errors=db.execute('SELECT count(*) FROM stat_errors').fetchone()[0],note='Counts by target are unique start-token positions, phrase start counted once; cross-target totals not additive. Lemmas are candidates. Blocks and sections are synthetic, not chapters. Cooccurrence means distinct starts in same 200-word block, not semantic relation.')
    mesh.write_json(out/'report.json',report)
    mesh.write_csv(out/'targets.csv',['target','kind','n','docs','ambiguous','density','p50','p90','p95','p99'],(dict(r) for r in db.execute('SELECT g.*,t.kind FROM stat_global g JOIN stat_targets t USING(target) ORDER BY target')))
    mesh.write_csv(out/'errors.csv',['doc','reference_id','message'],(dict(r) for r in db.execute('SELECT e.*,d.reference_id FROM stat_errors e JOIN documents d ON d.id=e.doc')))
    mesh.write_csv(out/'distributions.csv',['target','metric','p50','p90','p95','p99'],(dict(r) for r in db.execute('SELECT * FROM stat_distribution ORDER BY target,metric')))
    mesh.write_csv(out/'cooccurrences.csv',['a','b','blocks','a_blocks','b_blocks','lift_distinct_start'],(dict(a=a,b=b,blocks=n,a_blocks=margins[a],b_blocks=margins[b],lift_distinct_start=n*blocks/(margins[a]*margins[b])) for (a,b),n in pairs.most_common()))
    print(json.dumps(report,indent=2,ensure_ascii=False));return report

def score(N,K,n,k):
    # Model: k marked start tokens in a sample of n tokens from N, K marked in whole corpus.
    if not 0<=k<=min(K,n) or not max(0,n-(N-K))<=k or not 0<=K<=N or not 0<=n<=N:raise ValueError('Invalid margins')
    from scipy.stats import hypergeom
    exp=n*K/N if N else 0
    if k==exp:return 0.
    logp=hypergeom.logsf(k-1,N,K,n) if k>exp else hypergeom.logcdf(k,N,K,n)
    return (-float(logp)/math.log(10))*(1 if k>exp else -1)

def ready(db):
    meta={k:json.loads(v) for k,v in db.execute('SELECT k,v FROM stat_meta')}
    if not meta or meta.get('version')!=VERSION:raise ValueError('Build statistics first')
    done,words,hits=db.execute('SELECT count(*),coalesce(sum(words),0),coalesce(sum(associations),0) FROM stat_docs').fetchone()
    state=db.execute('SELECT finalized FROM stat_state WHERE id=1').fetchone()
    source=db.execute("SELECT v FROM metadata WHERE k='index_version'").fetchone()
    if (done,words,hits)!=(meta['documents'],meta['words'],meta['associations']) or not state or not state[0] or not source or json.loads(source[0])!=meta['index_version']:raise ValueError('Statistics incomplete or stale; resume Build')
    return meta

def query(root,med,target,minimum,density,coverage,peakmin,sort,limit,specificity):
    _,_,p,out=mesh.locations(root,med)
    with contextlib.closing(mesh.connect(p,True)) as db:
        meta=ready(db);g=db.execute('SELECT * FROM stat_global WHERE target=?',(target,)).fetchone()
        if g is None:raise ValueError('Unknown target: '+target)
        allowed={'count':'s.n DESC','density':'s.density DESC','coverage':'s.coverage DESC','peak':'s.peak200*1.0/min(d.words,200) DESC','dispersion':'s.dp ASC'}
        sql='''SELECT s.target,s.doc,d.reference_id,d.text_path,d.words,s.n,s.ambiguous,s.density,s.coverage,s.dp,s.peak50,s.at50,s.peak200,s.at200,s.peak1000,s.at1000,s.sections FROM stat_profiles s JOIN documents d ON d.id=s.doc WHERE target=? AND s.n>=? AND s.density>=? AND s.coverage>=? AND s.peak200>=? ORDER BY '''+allowed[sort]+', s.doc LIMIT ?'
        eligible=db.execute('SELECT count(*) FROM stat_profiles WHERE target=? AND n>=? AND density>=? AND coverage>=? AND peak200>=?',(target,minimum,density,coverage,peakmin)).fetchone()[0]
        if specificity:
            try:import scipy.stats
            except ImportError:raise RuntimeError('Optional SciPy required for -Specificity; ordinary queries do not need it')
        rows=[dict(r) for r in db.execute(sql,(target,minimum,density,coverage,peakmin,limit))]
        for r in rows:
            r['expected']=r['words']*g['n']/meta['words'];r['lift']=r['n']/r['expected'] if r['expected'] else None
            if specificity:r['specificity']=score(meta['words'],g['n'],r['words'],r['n'])
    file=out/'textometry'/'search.csv';fields=['target','doc','reference_id','text_path','words','n','ambiguous','density','coverage','dp','peak50','at50','peak200','at200','peak1000','at1000','sections','expected','lift','specificity'];mesh.write_csv(file,fields,rows);print(f'{len(rows)} / {eligible} matching documents: {file}');return rows

def detail(root,med,target,doc,limit):
    _,_,p,out=mesh.locations(root,med)
    with contextlib.closing(mesh.connect(p,True)) as db:
        ready(db);mapping,targets=rulemap(db);d=db.execute('SELECT * FROM documents WHERE id=?',(doc,)).fetchone()
        if d is None or target not in targets:raise ValueError('Unknown document or target')
        path,text=mesh.read_doc(root,d);starts,ends=tokens(text);spans=C.defaultdict(set)
        # Preserve all matching spans/actual spelling, even those sharing a counted start.
        for r in db.execute('SELECT p.rule,p.n,p.positions,r.rule_id FROM postings p JOIN rules r ON r.id=p.rule WHERE p.doc=?',(doc,)):
            k,ts,amb=mapping[r['rule']]
            if target not in ts:continue
            for a,b in mesh.decode(r['positions'],r['n']):spans[a,b].add(r['rule_id'])
        # Blank-line boundaries are observed text separators, not chapter assertions.
        breaks=[m.end() for m in re.finditer(r'\r?\n[ \t]*\r?\n+',text)]
        rows=[]
        for (a,b),rules in sorted(spans.items())[:limit]:
            i,j=position(starts,ends,a,b);rows.append(dict(doc=doc,reference_id=d['reference_id'],document_sha=d['sha256'],target=target,token=i,start_char=a,end_char=b,form=text[a:b],block200=i//200+1,section1000=i//1000+1,paragraph=bisect.bisect_right(breaks,a)+1,rules='|'.join(sorted(rules)),local_file=str(path)))
        prof=db.execute('SELECT * FROM stat_profiles WHERE doc=? AND target=?',(doc,target)).fetchone()
        parts=[];sections=[];paragraphs=[]
        if prof:
            counts=dict(unpack(prof['blocks']));cum=0
            for i in range((d['words']+199)//200):
                n=counts.get(i,0);cum+=n;length=min(200,d['words']-200*i);parts.append(dict(block=i+1,start_char=starts[200*i],end_char=ends[min(200*(i+1),d['words'])-1],words=length,n=n,cumulative=cum,density=1000*n/length))
        for i in range(0,len(parts),5):
            chunk=parts[i:i+5];length=sum(x['words'] for x in chunk);n=sum(x['n'] for x in chunk);sections.append(dict(section=i//5+1,start_char=chunk[0]['start_char'],end_char=chunk[-1]['end_char'],words=length,n=n,density=1000*n/length))
        para_counts=C.Counter(bisect.bisect_right(breaks,a) for a in {a for a,b in spans})
        boundaries=[0]+breaks+[len(text)]
        for i,(a,b) in enumerate(zip(boundaries,boundaries[1:])):
            length=bisect.bisect_left(starts,b)-bisect.bisect_left(starts,a);n=para_counts[i]
            if length:paragraphs.append(dict(paragraph=i+1,start_char=a,end_char=b,words=length,n=n,density=1000*n/length))
        folder=out/'textometry'/'local-detail';mesh.write_csv(folder/'occurrences.csv',['doc','reference_id','document_sha','target','token','start_char','end_char','form','block200','section1000','paragraph','rules','local_file'],rows);mesh.write_csv(folder/'progression.csv',['block','start_char','end_char','words','n','cumulative','density'],parts);mesh.write_csv(folder/'sections.csv',['section','start_char','end_char','words','n','density'],sections);mesh.write_csv(folder/'paragraphs.csv',['paragraph','start_char','end_char','words','n','density'],paragraphs)
    print(f'{len(rows)} spans returned / {len(spans)}; {folder}');return rows,parts

def forms_export(root,med,limit):
    _,_,p,out=mesh.locations(root,med)
    with contextlib.closing(mesh.connect(p,True)) as db:
        ready(db);file=out/'textometry'/'local-detail'/'forms.csv';mesh.write_csv(file,['form','n','docs'],(dict(r) for r in db.execute('SELECT * FROM stat_forms ORDER BY n DESC,form LIMIT ?',(limit,))))
    print(file)

def main():
    p=argparse.ArgumentParser();p.add_argument('command',choices=['build','status','query','detail','forms']);p.add_argument('--root',type=pathlib.Path,required=True);p.add_argument('--mediatheque',type=pathlib.Path,required=True);p.add_argument('--noncommercial-research',action='store_true');p.add_argument('--max-docs',type=int,default=100000);p.add_argument('--target',default='lemma:veritas');p.add_argument('--doc',type=int,default=0);p.add_argument('--minimum',type=int,default=1);p.add_argument('--density',type=float,default=0);p.add_argument('--coverage',type=float,default=0);p.add_argument('--peak-min',type=int,default=0);p.add_argument('--sort',choices=['count','density','coverage','peak','dispersion'],default='density');p.add_argument('--limit',type=int,default=1000);p.add_argument('--specificity',action='store_true');a=p.parse_args()
    if not a.noncommercial_research:p.error('Local non-commercial research acknowledgement required')
    if a.minimum<1 or a.max_docs<1 or a.limit<1 or a.peak_min<0 or not math.isfinite(a.density) or a.density<0 or not 0<=a.coverage<=1:p.error('Invalid thresholds')
    if a.command=='build':
        rep=build(a.root,a.mediatheque,a.max_docs)
        if rep['errors']:raise SystemExit(2)
    elif a.command=='status':
        _,_,dbpath,out=mesh.locations(a.root,a.mediatheque)
        with contextlib.closing(mesh.connect(dbpath,True)) as db:
            meta={k:json.loads(v) for k,v in db.execute('SELECT k,v FROM stat_meta')};n,w,h=db.execute('SELECT count(*),coalesce(sum(words),0),coalesce(sum(associations),0) FROM stat_docs').fetchone();print(json.dumps(meta|dict(done=n,words_scanned=w,associations_reused=h,errors=db.execute('SELECT count(*) FROM stat_errors').fetchone()[0]),indent=2))
    elif a.command=='query':query(a.root,a.mediatheque,a.target,a.minimum,a.density,a.coverage,a.peak_min,a.sort,a.limit,a.specificity)
    elif a.command=='detail':detail(a.root,a.mediatheque,a.target,a.doc,a.limit)
    else:forms_export(a.root,a.mediatheque,a.limit)
if __name__=='__main__':main()
