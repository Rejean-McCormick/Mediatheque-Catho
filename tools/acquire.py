"""Catholica local acquisition staging. No publication or native DB writes."""
import argparse,csv,datetime,hashlib,io,json,pathlib,re,sqlite3,sys,tempfile,os,zipfile,urllib.parse,urllib.error
from collections import Counter
ROOT=pathlib.Path(__file__).resolve().parents[1]
MAX=64*1024*1024
FIELDS='reference_id source title author language source_url acquisition_url local_file format catalogue_access local_storage automated_processing redistribution rights_evidence network_evidence charset selector'.split()
BIBLE_ID='ebible-engDRA-1899'
BIBLE_ONLINE='https://ebible.org/engDRA/'
BIBLE_DOWNLOAD='https://ebible.org/Scriptures/engDRA_vpl.zip'
BIBLE_RIGHTS='https://ebible.org/engDRA/copyright.htm — Douay-Rheims American Edition 1899, public domain; https://www.ebible.org/find/details.php?id=engDRA'
BOOKS=set('GEN EXO LEV NUM DEU JOS JDG RUT 1SA 2SA 1KI 2KI 1CH 2CH EZR NEH EST JOB PSA PRO ECC SNG ISA JER LAM EZK DAN HOS JOL AMO OBA JON MIC NAM HAB ZEP HAG ZEC MAL TOB JDT WIS SIR BAR 1MA 2MA MAT MRK LUK JHN ACT ROM 1CO 2CO GAL EPH PHP COL 1TH 2TH 1TI 2TI TIT PHM HEB JAS 1PE 2PE 1JN 2JN 3JN JUD REV'.split())
# BibleWorks VPL aliases observed in the engDRA 1899 archive.
# Normalize to the book IDs used by eBible's HTML chapters and our index.
VPL_BOOK_ALIASES = {
    '1JO':'1JN', '2JO':'2JN', '3JO':'3JN', 'EZE':'EZK',
    'JAM':'JAS', 'JOH':'JHN', 'JOE':'JOL', 'MAR':'MRK',
    'NAH':'NAM', 'PHI':'PHP', 'SOL':'SNG',
}
# Host and route allowlist for authorized acquisition. No Gutenberg main-site robot access.
HOSTS={'ebible':['ebible.org','www.ebible.org'],'gutenberg':['gutenberg.pglaf.org','mirror.cs.odu.edu'],'dco':['documentacatholicaomnia.eu','www.documentacatholicaomnia.eu','web.documentacatholicaomnia.eu'],'newadvent':['newadvent.org','www.newadvent.org'],'tertullian':['tertullian.org','www.tertullian.org'],'vatican':['vatican.va','www.vatican.va'],'archive':['archive.org'],'bkv':['bkv.unifr.ch'],'ccel':['ccel.org','www.ccel.org']}

def stamp():return datetime.datetime.now(datetime.timezone.utc).isoformat()
def digest(b):return hashlib.sha256(b).hexdigest()
def csvrows(p):
    with open(p,encoding='utf-8-sig',newline='') as f:return list(csv.DictReader(f,delimiter=';'))
def atomic(p,data):
    p=pathlib.Path(p);p.parent.mkdir(parents=True,exist_ok=True)
    with tempfile.NamedTemporaryFile(dir=p.parent,delete=False) as f:
        t=pathlib.Path(f.name);f.write(data)
    try:os.replace(t,p)
    finally:t.unlink(missing_ok=True)
def writecsv(p,fields,rows):
    s=io.StringIO(newline='');w=csv.DictWriter(s,fields,delimiter=';',extrasaction='ignore');w.writeheader();w.writerows(rows);atomic(p,s.getvalue().encode('utf-8-sig'))
def report(x):print(json.dumps(x,ensure_ascii=False,indent=2))
def init(root):
    for d in ('01_DB','02_STORAGE/source_files','03_IMPORTS','04_EXPORTS'):(root/d).mkdir(parents=True,exist_ok=True)
    db=sqlite3.connect(root/'01_DB/acquisition.sqlite');db.row_factory=sqlite3.Row
    db.executescript('''CREATE TABLE IF NOT EXISTS acquisitions(reference_id TEXT PRIMARY KEY, source TEXT, source_url TEXT, requested_url TEXT, final_url TEXT, format TEXT, charset TEXT, sha256 TEXT, bytes INTEGER, path TEXT, observed_at TEXT, evidence TEXT, status TEXT, detail TEXT);''');return db

def seed():
    return dict.fromkeys(FIELDS,'')|dict(reference_id=BIBLE_ID,source='ebible',title='Douay-Rheims American Edition (1899)',author='English College, Douai',language='en',source_url=BIBLE_ONLINE,acquisition_url=BIBLE_DOWNLOAD,format='vplzip',catalogue_access='public_domain_declared',local_storage='yes',automated_processing='yes',redistribution='review',rights_evidence=BIBLE_RIGHTS,network_evidence='Official downloadable VPL archive listed at https://www.ebible.org/find/details.php?id=engDRA')
def safe_display(x):
    # CSV metadata from untrusted catalogues; prevent formula evaluation.
    x=str(x or '');return "'"+x if x.lstrip().startswith(('=','+','-','@')) else x

def candidate(r):
    if str(r.get('language','')).lower().split('-')[0] not in ('en','eng'):return None
    source=r.get('source','');url=r.get('url','');p=urllib.parse.urlsplit(url);path=p.path.lower();fmt='';target=''
    if path.endswith('.pdf'):fmt='pdf'
    elif path.endswith('.txt'):fmt='txt'
    elif path.endswith(('.html','.htm')) and not path.endswith(('.pdf.html','.docx.html')):fmt='html'
    elif source=='vatican' and '/documents/' in path and not path.endswith('/'):fmt='html'
    if source in ('archive','bkv','ccel','gutenberg') and fmt not in ('txt','pdf'):fmt=''
    if fmt and p.scheme=='https':target=url
    # Gutenberg catalogue entries are kept for resolution through a listed mirror or local file.
    if source=='gutenberg':
        gid=str(r.get('external_id',''))
        if re.fullmatch(r'[1-9][0-9]{0,7}',gid):
            target=f'https://gutenberg.pglaf.org/cache/epub/{gid}/pg{gid}.txt';fmt='txt'
    return dict.fromkeys(FIELDS,'')|dict(reference_id=r.get('reference_id') or r['id'],source=source,title=safe_display(r.get('title')),author=safe_display(r.get('author')),language='en',source_url=url,acquisition_url=target,format=fmt,catalogue_access=r.get('access','unknown'),local_storage='review',automated_processing='review',redistribution='review')

def plan(root,refs):
    data=[seed()];seen={BIBLE_ID}
    with open(refs,encoding='utf-8-sig') as f:
        for line in f:
            if not line.strip():continue
            r=candidate(json.loads(line))
            if r and r['reference_id'] not in seen:data.append(r);seen.add(r['reference_id'])
    out=root/'04_EXPORTS/candidates.csv';writecsv(out,FIELDS,data)
    p=root/'03_IMPORTS/acquisition.csv'
    if p.exists():
        old={r['reference_id']:r for r in csvrows(p)}
        # preserve reviewed rows, including explicitly added sources; do not replace their approval or URLs.
        merged=list(old.values())+[r for r in data if r['reference_id'] not in old]
    else:merged=data
    writecsv(p,FIELDS,merged)
    result={'english_candidates':len(data)-1,'seed_archives':1,'by_source':dict(Counter(r['source'] for r in data)), 'candidate_urls':sum(bool(r['acquisition_url']) for r in data),'review_manifest':str(p),'rights_ready':sum(approved(r) for r in merged)};report(result);return result

def approved(r):
    return (r.get('language')=='en' and r.get('local_storage')=='yes' and r.get('automated_processing')=='yes' and bool(r.get('rights_evidence','').strip()) and r.get('catalogue_access') not in ('restricted','needs_review') and r.get('format') in ('html','txt','pdf','vplzip'))
def checked_url(url,source):
    p=urllib.parse.urlsplit(url)
    if p.scheme!='https' or p.hostname not in HOSTS.get(source,[]) or p.username or p.password or p.port not in (None,443):raise PermissionError('HTTPS source allowlist refused')
    if source=='gutenberg' and not (p.path.startswith('/cache/epub/') or p.path.startswith('/gutenberg/') or p.path.startswith('/gutenberg-epub/')):raise PermissionError('Gutenberg mirror route refused')
    return p

def network_client(idx):
    # Reuse the exact existing network class; no second crawler implementation.
    n=idx.Network(2);n.hosts=HOSTS;n.ua='KOA-Catholica-Acquisition/0.2';return n

def fetch(net,r):
    url=r['acquisition_url'];seen=set()
    for _ in range(6):
        p=checked_url(url,r['source']);origin=f'{p.scheme}://{p.netloc}'
        if url in seen:raise PermissionError('document redirect loop')
        seen.add(url);robot=net.robot_for(origin,r['source'])
        if not robot.can_fetch(net.ua,url):raise PermissionError('robots disallows access')
        rate=robot.request_rate(net.ua) or robot.request_rate('*');delay=max(net.delay,robot.crawl_delay(net.ua) or 0,rate.seconds/rate.requests if rate and rate.requests else 0)
        try:
            raw,ct,cs=net.request(url,r['source'],MAX,delay)
        except urllib.error.HTTPError as e:
            status=e.code;loc=e.headers.get('Location') if e.headers else None;e.close()
            if status in (301,302,303,307,308):url=net.redirect(url,r['source'],loc);continue
            raise
        types={'html':{'text/html','application/xhtml+xml'},'txt':{'text/plain'},'pdf':{'application/pdf'},'vplzip':{'application/zip','application/x-zip-compressed','application/octet-stream'}}
        if ct not in types[r['format']]:raise ValueError('Unexpected MIME: '+ct)
        return raw,url,cs
    raise PermissionError('Too many redirects')

VERSE=re.compile(r'^([1-3]?[A-Za-z]{2,4})\s+(\d+):(\d+[a-z]?(?:-\d+[a-z]?)?)\s+(.+)$')
def bible_verses(raw,strict=True):
    with zipfile.ZipFile(io.BytesIO(raw)) as z:
        members=[i for i in z.infolist() if not i.is_dir() and i.filename.lower().endswith(('.txt','.vpl')) and i.file_size<=MAX]
        if len(members)>100 or sum(i.file_size for i in members)>MAX:raise ValueError('VPL archive exceeds safe limits')
        best=[]
        for info in members:
            text=z.read(info).decode('utf-8-sig',errors='strict');parsed=[]
            for line in text.splitlines():
                m=VERSE.fullmatch(line.strip())
                if m:
                    code=m[1].upper()
                    parsed.append((VPL_BOOK_ALIASES.get(code,code),int(m[2]),m[3],m[4]))
            if len(parsed)>len(best):best=parsed
        if not best:raise ValueError('No recognizable VPL verse lines')
        books={v[0] for v in best};keys={(v[0],v[1],v[2]) for v in best}
        if len(keys)!=len(best):raise ValueError('Duplicate verse locators')
        if strict and (books!=BOOKS or len(best)<30000):raise ValueError(f'Bible coverage needs review: {len(best)} verses, {len(books)} books; missing {sorted(BOOKS-books)}, extra {sorted(books-BOOKS)}')
        return best

def gutenberg_body(raw,charset=''):
    text=raw.decode(charset or 'utf-8-sig')
    start=re.search(r'^\s*\*\*\*\s*START OF (?:THE|THIS) PROJECT GUTENBERG EBOOK[^\n]*\*\*\*\s*$',text,re.I|re.M)
    end=re.search(r'^\s*\*\*\*\s*END OF (?:THE|THIS) PROJECT GUTENBERG EBOOK[^\n]*\*\*\*\s*$',text,re.I|re.M)
    if not start or not end or start.end()>=end.start():raise ValueError('Gutenberg book boundary missing; review before indexing')
    if re.search(r'(?im)^\s*(?:copyrighted work|this (?:e-?book|work) is copyrighted)\b',text[:start.start()]):raise ValueError('Gutenberg copyright notice requires review')
    body=text[start.end():end.start()].strip()
    if not body:raise ValueError('Empty Gutenberg body')
    return body.encode('utf-8')

def validate(raw,r,idx,charset):
    if not raw:raise ValueError('Empty response')
    if r['format']=='vplzip':
        if r['reference_id']!=BIBLE_ID:raise ValueError('VPL adapter only supports the verified Bible seed')
        bible_verses(raw);return
    if r['format']=='pdf':
        if not raw.startswith(b'%PDF-'):raise ValueError('Invalid PDF')
        return # extraction is a separate step; no OCR and no claim of completeness
    if r['format']=='txt' and raw.lstrip().startswith((b'<!DOCTYPE',b'<html',b'%PDF-')):raise ValueError('Unexpected text payload')
    if r['source']=='gutenberg' and r['format']=='txt':gutenberg_body(raw,charset)
    if not idx.extract(raw,r['format'],r.get('selector',''),charset):raise ValueError('No extractable text blocks')

def error_kind(e):
    if isinstance(e,urllib.error.HTTPError):
        return f'http_{e.code}'
    detail=str(e).lower()
    if isinstance(e,PermissionError):
        if 'downgrade' in detail:return 'https_downgrade'
        if 'robots disallows' in detail:return 'robots_denied'
        if 'robots' in detail:return 'robots_unavailable'
        return 'security_or_permission'
    if isinstance(e,(TimeoutError,urllib.error.URLError)):return 'network_transient'
    if isinstance(e,UnicodeError):return 'encoding'
    if isinstance(e,FileNotFoundError):return 'file_missing'
    if 'mime' in detail:return 'mime_mismatch'
    if 'limit' in detail or 'too large' in detail:return 'size_limit'
    if 'gutenberg' in detail:return 'gutenberg_validation'
    if 'bible' in detail or 'verse' in detail or 'vpl' in detail:return 'bible_validation'
    if isinstance(e,ValueError):return 'content_validation'
    return 'other_error'

def acquire(root,db,idx,manifest,network,maxdocs,source):
    stats=Counter();net=network_client(idx) if network else None;paused=set();run_id=stamp()
    db.execute('CREATE TABLE IF NOT EXISTS attempt_log(run_id TEXT, reference_id TEXT, source TEXT, status TEXT, category TEXT, detail TEXT, observed_at TEXT)');db.commit()
    for r in csvrows(manifest):
        if source and source!=r['source']:continue
        if not approved(r):stats['rights_pending']+=1;continue
        if not r.get('reference_id') or not r.get('source_url'):stats['invalid']+=1;continue
        local=r.get('local_file','').strip();url=r.get('acquisition_url','').strip();requested=local or url
        if not requested:stats['resolution_pending']+=1;continue
        if not local and (not net or not r.get('network_evidence','').strip()):stats['network_not_authorized']+=1;continue
        if not local and r['source'] in paused:stats['source_paused']+=1;continue
        prior=db.execute('SELECT * FROM acquisitions WHERE reference_id=?',(r['reference_id'],)).fetchone()
        if prior and prior['status']=='done' and prior['requested_url']==requested and prior['source_url']==r['source_url'] and prior['format']==r['format']:
            path=root/prior['path']
            if path.is_file() and digest(path.read_bytes())==prior['sha256']:
                if not local:stats['cached']+=1;continue
                inp=pathlib.Path(local).expanduser();inp=inp if inp.is_absolute() else root/'03_IMPORTS'/inp
                if inp.is_file() and inp.stat().st_size<=MAX and digest(inp.read_bytes())==prior['sha256']:stats['cached']+=1;continue
        if stats['attempted']>=maxdocs:break
        stats['attempted']+=1;print(f"[{stats['attempted']}] {r['source']} {r['reference_id']}",flush=True)
        try:
            if local:
                p=pathlib.Path(local).expanduser();p=p if p.is_absolute() else root/'03_IMPORTS'/p
                if p.stat().st_size>MAX:raise ValueError('File exceeds limit')
                raw=p.read_bytes();final=r['source_url'];cs=r.get('charset','')
            else:raw,final,cs=fetch(net,r)
            cs=r.get('charset') or cs;validate(raw,r,idx,cs);h=digest(raw);ext='zip' if r['format']=='vplzip' else r['format'];rel=f'02_STORAGE/source_files/{h[:2]}/{h}.{ext}';p=root/rel
            if p.exists() and digest(p.read_bytes())!=h:raise ValueError('Existing content-addressed file damaged')
            if not p.exists():atomic(p,raw)
            with db:db.execute('INSERT OR REPLACE INTO acquisitions VALUES(?,?,?,?,?,?,?,?,?,?,?,?,?,?)',(r['reference_id'],r['source'],r['source_url'],requested,final,r['format'],cs,h,len(raw),rel,stamp(),r['rights_evidence'],'done',''))
            stats['done']+=1
            with db:db.execute('INSERT INTO attempt_log VALUES(?,?,?,?,?,?,?)',(run_id,r['reference_id'],r['source'],'done','','',stamp()))
        except Exception as e:
            detail=f'{type(e).__name__}: {e}';print(detail,flush=True);stats['errors']+=1
            with db:db.execute('INSERT INTO attempt_log VALUES(?,?,?,?,?,?,?)',(run_id,r['reference_id'],r['source'],'error',error_kind(e),detail,stamp()))
            # Never erase successful prior acquisition because a later attempt failed.
            if not prior or prior['status']!='done':
                with db:db.execute('INSERT OR REPLACE INTO acquisitions VALUES(?,?,?,?,?,?,?,?,?,?,?,?,?,?)',(r['reference_id'],r['source'],r['source_url'],requested,'',r['format'],'','',0,'',stamp(),r['rights_evidence'],'error',detail))
            if not local and (isinstance(e,(PermissionError,TimeoutError,urllib.error.URLError)) and not isinstance(e,urllib.error.HTTPError) or isinstance(e,urllib.error.HTTPError) and e.code in (401,403,429,503)):
                # Secure downgrade is item-specific; other permission/network failures pause source.
                if 'downgrade' not in detail:paused.add(r['source'])
    atomic(root/'04_EXPORTS/last-acquisition-run.json',json.dumps(dict(stats),indent=2).encode('utf-8'));report(dict(stats));return stats

def prepare(root,db,manifest):
    rights={r['reference_id']:r for r in csvrows(manifest)};local=[];verses=[];links=[];stats=Counter();failures=[]
    for a in db.execute('SELECT * FROM acquisitions ORDER BY reference_id'):
        r=rights.get(a['reference_id']);path=root/a['path'] if a['path'] else None
        if a['status']!='done' or not r or not approved(r) or (r.get('local_file') or r.get('acquisition_url'))!=a['requested_url'] or r['source_url']!=a['source_url'] or r['format']!=a['format']:continue
        try:
            if not path.is_file() or digest(path.read_bytes())!=a['sha256']:stats['integrity_errors']+=1;raise ValueError('Stored file missing or checksum mismatch')
            evidence=r['rights_evidence']+'; SHA-256 '+a['sha256']
            if a['format']=='vplzip':
                for book,ch,v,text in bible_verses(path.read_bytes()):
                    verses.append(dict(reference_id=f'{BIBLE_ID}-{book}',source='ebible',source_url=f'{BIBLE_ONLINE}{book}{ch:02d}.htm',locator=f'{book} {ch}:{v}',text=text,language='en',approval='approved',evidence=evidence,access='free_catalog',completeness='full_catalog'))
                stats['bible_books']=len({x['reference_id'] for x in verses});stats['bible_verses']=len(verses)
            else:
                scan_path=path;scan_charset=a['charset']
                if a['source']=='gutenberg' and a['format']=='txt':
                    body=gutenberg_body(path.read_bytes(),a['charset']);scan_path=root/f'02_STORAGE/derived/text/{a["sha256"]}.txt';atomic(scan_path,body);scan_charset='utf-8'
                local.append(dict(reference_id=a['reference_id'],source=a['source'],source_url=a['source_url'],text_url=str(scan_path.resolve()),language='en',format=a['format'],access='free_catalog',completeness='unknown',approval='approved',evidence=evidence,selector=r['selector'],charset=scan_charset))
            links.append(dict(reference_id=a['reference_id'],title=r['title'],source=r['source'],online_url=a['source_url'],acquired_url=a['final_url'],offline_path=a['path'],sha256=a['sha256'],bytes=a['bytes'],rights_evidence=r['rights_evidence'],local_storage=r['local_storage'],automated_processing=r['automated_processing'],redistribution=r['redistribution'],observed_at=a['observed_at']))
        except Exception as e:
            stats['prepare_errors']+=1;failures.append(dict(reference_id=a['reference_id'],source=a['source'],category=error_kind(e),detail=f'{type(e).__name__}: {e}'))
    out=root/'04_EXPORTS';writecsv(out/'local-manifest.csv','reference_id source source_url text_url language format access completeness approval evidence selector charset'.split(),local)
    atomic(out/'bible-passages.jsonl',''.join(json.dumps(v,ensure_ascii=False)+'\n' for v in verses).encode('utf-8'))
    writecsv(out/'document-links.csv','reference_id title source online_url acquired_url offline_path sha256 bytes rights_evidence local_storage automated_processing redistribution observed_at'.split(),links)
    writecsv(out/'prepare-errors.csv','reference_id source category detail'.split(),failures)
    stats['local_documents']=len(local);stats['acquired_representations']=len(links);report(dict(stats));return stats

def main():
    p=argparse.ArgumentParser();p.add_argument('--root',type=pathlib.Path,default=ROOT);p.add_argument('--indexer-root',type=pathlib.Path,required=True);p.add_argument('--manifest',type=pathlib.Path);p.add_argument('--refs',type=pathlib.Path);p.add_argument('--catalog',type=pathlib.Path);p.add_argument('--source',default='');p.add_argument('--network',action='store_true');p.add_argument('--max-docs',type=int,default=100);p.add_argument('command',choices=['plan','acquire','prepare','status','review','admit-seeds','gutenberg-review']);a=p.parse_args();root=a.root.resolve();manifest=a.manifest or root/'03_IMPORTS/acquisition.csv';
    if not 1<=a.max_docs<=10000:p.error('Max docs must be 1..10000')
    with init(root) as db:
        if a.command=='plan':
            if not a.refs:p.error('--refs required')
            plan(root,a.refs)
        elif a.command=='status':report({'job_states':dict(db.execute('SELECT status,count(*) FROM acquisitions GROUP BY status').fetchall()),'bytes_unique':db.execute('SELECT coalesce(sum(bytes),0) FROM (SELECT sha256,max(bytes) AS bytes FROM acquisitions WHERE status="done" GROUP BY sha256)').fetchone()[0]})
        elif a.command=='prepare':prepare(root,db,manifest)
        elif a.command=='review':
            from bulk import review
            review(root,db,manifest)
        elif a.command=='gutenberg-review':
            if not a.catalog:p.error('--catalog required')
            from bulk import gutenberg_review
            gutenberg_review(root,manifest,a.catalog)
        elif a.command=='admit-seeds':
            from bulk import admit_seeds
            admit_seeds(root,manifest)
        else:
            sys.path.insert(0,str(a.indexer_root.resolve()));import indexer
            acquire(root,db,indexer,manifest,a.network,a.max_docs,a.source)
if __name__=='__main__':main()
