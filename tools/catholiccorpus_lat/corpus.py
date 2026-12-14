"""CatholicCorpus: first mass non-commercial research pass (collection 02).
No legacy database changes; no publication or redistribution permission implied.
"""
from __future__ import annotations
import argparse, collections, concurrent.futures, csv, gzip, hashlib, json, os, pathlib, re, shutil, sys, threading, unicodedata, urllib.parse
from datetime import datetime, timezone

TEXT = 'CatholicCorpus/catholiccorpus-text'
RAW = 'CatholicCorpus/catholiccorpus'
COL = '02_corpus_corporum'
UPSTREAM = 'https://mlat.uzh.ch/home'
EVIDENCE = 'https://github.com/CatholicCorpus/catholiccorpus/blob/main/02_corpus_corporum/_source.json'
STORE_LOCK = threading.Lock()
WORD = re.compile(r'[^\W\d_]+', re.UNICODE)
LAT = set('quod quae quam quia autem atque igitur enim eius ejus sunt esse fuit haec hoc illud ipsius neque quo quoniam sicut quippe etiam tamen nisi utrum cuius cujus omnis omnes quomodo quibus eorum earum illius nostris vobis nobis habet habent dicit dicitur potest debet secundum propter inter vero nihil aliquid aliquis quicumque est non sed cum ego tu'.split())
OTHER = set('the and of to with from was were have has this that these those which their you your not for is are would should but who le les des une dans est-ce pour avec par sur nous vous sont que dont cette ces aux der die das und den dem ein eine nicht ist von mit sich auch il gli della delle degli nella nelle sono uno una degli questo questa che per con los las del para por una uno como sus entre está fueron'.split())
# Homographic tokens do not count as evidence against Latin.
OTHER -= LAT | {'non','est','in','et','ad','per','cum','que','con','inter','ego','tu'}

def utc(): return datetime.now(timezone.utc).isoformat()
def digest(data): return hashlib.sha256(data).hexdigest()
def sha_file(p):
    h=hashlib.sha256()
    with open(p,'rb') as f:
        for b in iter(lambda:f.read(1024*1024),b''):h.update(b)
    return h.hexdigest()
def atomic(p,data):
    p.parent.mkdir(parents=True,exist_ok=True)
    t=p.with_name(p.name+'.tmp');t.write_bytes(data);os.replace(t,p)
def put_json(p,x):atomic(p,(json.dumps(x,ensure_ascii=False,indent=2)+'\n').encode('utf-8'))
def load(p):return json.loads(p.read_text(encoding='utf-8-sig'))
def outcsv(p, fields, rows):
    p.parent.mkdir(parents=True,exist_ok=True);t=p.with_name(p.name+'.tmp')
    with t.open('w',newline='',encoding='utf-8-sig') as f:
        w=csv.DictWriter(f,fields,delimiter=';',extrasaction='ignore');w.writeheader();w.writerows(rows)
    os.replace(t,p)
def path_ok(p):
    return isinstance(p,str) and bool(p) and not any(x in ('','.','..') or re.search(r'[\\:\x00-\x1f]',x) for x in p.split('/'))
def split_col(p):
    if not path_ok(p):return None
    parts=p.split('/')
    if parts.count(COL)!=1:return None
    i=parts.index(COL)
    if i!=0 and parts[:i]!=['extracted']:return None
    return '/'.join(parts[i+1:]) or None

def ident(p):return digest((TEXT+'\n'+p).encode())[:32]
def link(repo,rev,p,download=False):return f'https://huggingface.co/datasets/{repo}/'+('resolve' if download else 'blob')+'/'+rev+'/'+urllib.parse.quote(p,safe='/')
def norm(s):
    s=unicodedata.normalize('NFKC',s).casefold().replace('æ','ae').replace('œ','oe')
    # Retain u/v and i/j distinctions for this first word inventory.
    return ''.join(c for c in unicodedata.normalize('NFD',s) if not unicodedata.combining(c))
def words(s):return (norm(m.group()) for m in WORD.finditer(s))
def lang_screen(text):
    # Bounded samples distributed over the document, not a trained detector.
    if len(text)>120000:
        n=len(text);text=' '.join(text[max(0,i-12000):min(n,i+12000)] for i in (12000,n//4,n//2,3*n//4,n-12000))
    letters=[c for c in text if c.isalpha()]
    greek=sum('GREEK' in unicodedata.name(c,'') for c in letters)
    roman=sum('LATIN' in unicodedata.name(c,'') for c in letters)
    tokens=list(words(text));n=len(tokens);l=sum(w in LAT for w in tokens);o=sum(w in OTHER for w in tokens)
    gr=greek/max(1,len(letters));ro=roman/max(1,len(letters))
    if n<40:state='short_or_empty'
    elif gr>=.08 or ro<.9:state='mixed_or_non_latin_script'
    elif l>=5 and l/n>=.025 and l>=2*max(1,o):state='latin_candidate'
    else:state='language_review'
    return dict(language_state=state,sample_words=n,latin_signals=l,other_signals=o,greek_fraction=round(gr,5))

def locations(root):
    data=root/'02_STORAGE/catholiccorpus-latin';out=root/'04_EXPORTS/catholiccorpus-latin'
    data.mkdir(parents=True,exist_ok=True);out.mkdir(parents=True,exist_ok=True)
    return data,out

def sdk():
    from huggingface_hub import HfApi,hf_hub_download
    return HfApi(),hf_hub_download

def revision(api,repo):
    s=api.dataset_info(repo,token=False).sha
    if not isinstance(s,str) or not re.fullmatch('[0-9a-f]{40}',s):raise ValueError('Unexpected commit SHA '+str(s))
    return s

def inventory(api,repo,rev,path=None):
    from huggingface_hub.hf_api import RepoFile
    return {x.path:int(x.size) for x in api.list_repo_tree(repo,repo_type='dataset',revision=rev,path_in_repo=path,recursive=True,token=False) if isinstance(x,RepoFile)}

def source_license(meta):
    if not isinstance(meta,dict):return 'review'
    lic=meta.get('license');
    if not isinstance(lic,str):return 'review'
    lic=lic.strip().lower();details=str(meta.get('license_details','')).lower()
    if any(x in lic+' '+details for x in ('all rights reserved','permission required','borrow only','borrow-only','no download','not permitted','not allowed','copyrighted / referenced only','unknown','unclear')):return 'review'
    if lic=='non-commercial use permitted; cc-by for software components':return 'research_noncommercial'
    if lic in ('public domain','cc0','cc0 1.0','cc by 4.0','cc-by-4.0','cc by-nc-sa 4.0','cc-by-nc-sa-4.0','cc by-nc 4.0','cc-by-nc-4.0'):return 'research_noncommercial'
    return 'review'

def related_sidecars(rawpath,sidecars):
    p=pathlib.PurePosixPath(rawpath)
    possible={str(p)+'_source.json',str(p.with_suffix(''))+'_source.json'}
    for parent in p.parents:
        if str(parent)=='.':break
        possible.add(str(parent/'_source.json'))
    return sorted(possible.intersection(sidecars))

def make_rows(textfiles,rawfiles,metadata):
    sidecars={p for p in rawfiles if p.lower().endswith('_source.json')}
    rows=[]
    for p,size in sorted(textfiles.items()):
        rel=split_col(p)
        if not rel or not rel.lower().endswith('.txt') or pathlib.PurePosixPath(rel).name.startswith('_'):continue
        # Source extraction replaces the original extension with .txt. A unique match
        # is mandatory; never infer a source from a similar filename.
        base=COL+'/'+rel[:-4]
        matched=[base+ext for ext in ('.xml','.txt','.pdf','.epub','.html','.htm') if base+ext in rawfiles]
        row=dict(reference_id=ident(p),text_path=p,size=size,raw_path='',state='source_mapping_pending',rights='review',source_sidecars=[],source_url='',attribution='')
        if len(matched)==1:
            src=matched[0];row['raw_path']=src;sc=related_sidecars(src,sidecars);row['source_sidecars']=sc
            if not sc or COL+'/_source.json' not in sc or any(source_license(metadata.get(s))!='research_noncommercial' for s in sc):row['state']='rights_pending'
            elif not src.endswith(('.xml','.txt')):row['state']='format_pending'
            else:
                row.update(state='ready_nc',rights='research_noncommercial',source_url='https://mlat.uzh.ch',attribution='Corpus Corporum, University of Zurich; via CatholicCorpus.org')
                # Prefer specific documented URLs and attribution where present.
                for s in sorted(sc,key=lambda x:(x.count('/'),len(x))):
                    m=metadata[s]
                    for key,target in [('source_url','source_url'),('attribution_text','attribution')]:
                        if isinstance(m.get(key),str) and m[key].strip():row[target]=m[key]
        rows.append(row)
    return rows

PLAN_FIELDS=['reference_id','text_path','size','raw_path','state','rights','source_url','attribution','source_sidecars','text_url','raw_url','redistribution']

def plan(root,refresh=False):
    data,out=locations(root);p=out/'plan.json'
    if p.exists() and not refresh:
        result=load(p);print('Plan existant (revisions figees):',result['text_revision'],flush=True);return result
    api,download=sdk();tr=revision(api,TEXT);rr=revision(api,RAW)
    print('Inventaire du depot texte:',tr,flush=True)
    texts=inventory(api,TEXT,tr);print('Inventaire des sources collection 02:',rr,flush=True)
    raws=inventory(api,RAW,rr,COL)
    meta={};errors=[]
    for path,size in sorted(raws.items()):
        if not path.lower().endswith('_source.json') or not path_ok(path):continue
        try:
            if size>2*1024*1024:raise ValueError('sidecar over 2 MiB')
            f=pathlib.Path(download(RAW,path,repo_type='dataset',revision=rr,cache_dir=data/'hub-cache',token=False))
            if f.stat().st_size!=size:raise ValueError('sidecar size mismatch')
            meta[path]=load(f)
        except Exception as e:
            errors.append(dict(path=path,error=type(e).__name__+': '+str(e)[:400]))
            if http_status(e) in (401,403,429):break
    rows=make_rows(texts,raws,meta)
    if not rows:raise RuntimeError('No matching collection 02 .txt paths; inspect remote tree before acquisition.')
    for r in rows:
        r['text_url']=link(TEXT,tr,r['text_path']);r['raw_url']=link(RAW,rr,r['raw_path']) if r['raw_path'] else '';r['redistribution']='review'
    result=dict(created=utc(),text_repo=TEXT,text_revision=tr,raw_repo=RAW,raw_revision=rr,collection=COL,evidence=[UPSTREAM,EVIDENCE],scope='local non-commercial research only',rows=rows,sidecar_errors=errors)
    put_json(out/'source-sidecars.json',meta);put_json(p,result)
    outcsv(out/'plan.csv',PLAN_FIELDS,rows)
    groupcounts=collections.Counter();groupbytes=collections.Counter()
    for path,size in texts.items():
        parts=path.split('/'); group=next((x for x in parts if re.fullmatch(r'\d{2}_[a-zA-Z0-9_]+',x)), '(other)')
        if path.lower().endswith('.txt'):
            groupcounts[group]+=1;groupbytes[group]+=size
    outcsv(out/'repository-collections.csv',['collection','text_files','bytes'],(dict(collection=g,text_files=groupcounts[g],bytes=groupbytes[g]) for g in sorted(groupcounts)))
    stats=dict(text_repo_files=len(texts),collection_candidates=len(rows),states=dict(collections.Counter(r['state'] for r in rows)),ready_bytes=sum(r['size'] for r in rows if r['state']=='ready_nc'),sidecars=len(meta),sidecar_errors=len(errors))
    put_json(out/'plan-summary.json',stats);print(json.dumps(stats,ensure_ascii=False,indent=2),flush=True);return result

def http_status(e):
    return getattr(getattr(e,'response',None),'status_code',None)
def receipt_path(data,row,rev):return data/'receipts'/rev/(row['reference_id']+'.json')
def object_path(data,sha):
    if not isinstance(sha,str) or not re.fullmatch('[0-9a-f]{64}',sha):raise ValueError('Invalid SHA')
    return data/'objects'/sha[:2]/(sha+'.txt')
def verified(data,row,rev):
    rp=receipt_path(data,row,rev)
    if not rp.is_file():return None
    try:
        x=load(rp);f=object_path(data,x['sha256'])
        if x['text_path']==row['text_path'] and x['text_revision']==rev and x['bytes']==row['size'] and f.stat().st_size==row['size'] and sha_file(f)==x['sha256']:return x
    except (OSError,ValueError,KeyError,TypeError):pass
    return None

def store_one(data,row,rev,download):
    old=verified(data,row,rev)
    if old:return 'cached',old
    cached=pathlib.Path(download(TEXT,row['text_path'],repo_type='dataset',revision=rev,cache_dir=data/'hub-cache',token=False))
    if cached.stat().st_size!=row['size']:raise ValueError('remote size mismatch')
    sha=sha_file(cached);dest=object_path(data,sha);dest.parent.mkdir(parents=True,exist_ok=True)
    # Concurrent identical content: atomic replace with same bytes, never modify cached source.
    with STORE_LOCK:
        if not dest.exists() or dest.stat().st_size!=row['size'] or sha_file(dest)!=sha:
            tmp=dest.with_name(dest.name+'.'+row['reference_id']+'.tmp')
            shutil.copyfile(cached,tmp);os.replace(tmp,dest)
    receipt=dict(reference_id=row['reference_id'],text_path=row['text_path'],text_revision=rev,raw_path=row['raw_path'],sha256=sha,bytes=row['size'],acquired_at=utc())
    put_json(receipt_path(data,row,rev),receipt)
    return 'done',receipt

def validate_plan(p):
    if p['text_repo']!=TEXT or p['raw_repo']!=RAW or p['collection']!=COL:raise ValueError('Unexpected plan source')
    for rev in (p['text_revision'],p['raw_revision']):
        if not re.fullmatch('[0-9a-f]{40}',rev):raise ValueError('Invalid revision')
    ids=set()
    for r in p['rows']:
        if not split_col(r['text_path']) or not r['text_path'].lower().endswith('.txt') or r['reference_id']!=ident(r['text_path']) or r['reference_id'] in ids:raise ValueError('Invalid or duplicate path/id')
        ids.add(r['reference_id'])
        if r['state']=='ready_nc' and (r['rights']!='research_noncommercial' or not r['raw_path'].startswith(COL+'/') or not r['source_sidecars'] or r['redistribution']!='review' or r['size']<0):raise ValueError('Unsafe acquisition row')

def bulk(root,workers=4):
    data,out=locations(root);p=load(out/'plan.json');validate_plan(p);rev=p['text_revision'];_,download=sdk()
    rows=[r for r in p['rows'] if r['state']=='ready_nc'];stats=collections.Counter();errors=[]
    need=sum(r['size'] for r in rows if not receipt_path(data,r,rev).exists())
    if shutil.disk_usage(data).free < 2*need+256*1024*1024:raise RuntimeError('Insufficient free disk space (cache + local copy).')
    print(f'Acquisition: {len(rows)} fichiers admissibles, {workers} travailleurs',flush=True)
    pause=False;done=0
    with concurrent.futures.ThreadPoolExecutor(max_workers=workers) as ex:
        for i in range(0,len(rows),workers):
            jobs={ex.submit(store_one,data,r,rev,download):r for r in rows[i:i+workers]}
            for f in concurrent.futures.as_completed(jobs):
                r=jobs[f];done+=1
                try:state,_=f.result();stats[state]+=1
                except Exception as e:
                    status=http_status(e);stats['error']+=1
                    errors.append(dict(reference_id=r['reference_id'],text_path=r['text_path'],http_status=status or '',error=type(e).__name__+': '+str(e)[:500]))
                    if status in (401,403,429,500,502,503,504):pause=True
                if done%100==0 or done==len(rows):print(f'{done}/{len(rows)} {dict(stats)}',flush=True)
            if pause:break
    result=dict(eligible=len(rows),attempted=done,states=dict(stats),paused=pause,remaining=len(rows)-done)
    outcsv(out/'bulk-errors.csv',['reference_id','text_path','http_status','error'],errors);put_json(out/'bulk-summary.json',result);print(json.dumps(result,indent=2),flush=True)
    return result

MAN_FIELDS=PLAN_FIELDS+['sha256','bytes','text_revision','raw_revision','local_file','language_state','sample_words','latin_signals','other_signals','greek_fraction','duplicate_of','word_count','analysis_error']
def review(root):
    data,out=locations(root);p=load(out/'plan.json');validate_plan(p);rev=p['text_revision'];rows=[];seen={};vocab=collections.Counter();counts=collections.Counter();total_words=0
    for n,r in enumerate(p['rows'],1):
        if r['state']!='ready_nc':continue
        rec=verified(data,r,rev)
        if not rec:counts['missing_or_invalid']+=1;continue
        sha=rec['sha256'];path=object_path(data,sha)
        row=dict(r,sha256=sha,bytes=rec['bytes'],text_revision=rev,raw_revision=p['raw_revision'],local_file=str(path),duplicate_of='',word_count=0,analysis_error='')
        if sha in seen:
            row['duplicate_of']=seen[sha];counts['exact_duplicates']+=1
        else:seen[sha]=r['reference_id']
        try:
            text=path.read_text(encoding='utf-8-sig');screen=lang_screen(text);row.update(screen);counts[screen['language_state']]+=1
            if not row['duplicate_of']:
                if screen['language_state']=='latin_candidate':
                    local=collections.Counter(words(text));row['word_count']=sum(local.values());vocab.update(local);total_words+=row['word_count'];counts['unique_latin_candidates']+=1
        except (OSError,UnicodeError) as e:
            row['language_state']='analysis_error';row['analysis_error']=str(e)[:300];counts['analysis_error']+=1
        rows.append(row)
        if n%500==0:print(f'Review: {n}/{len(p["rows"])}',flush=True)
    outcsv(out/'document-manifest.csv',MAN_FIELDS,rows)
    target=out/'latin-vocabulary.csv.gz';tmp=target.with_name(target.name+'.tmp')
    with gzip.open(tmp,'wt',encoding='utf-8',newline='') as f:
        w=csv.writer(f,delimiter=';');w.writerow(['form','frequency']);w.writerows(vocab.most_common())
    os.replace(tmp,target)
    outcsv(out/'latin-vocabulary-top5000.csv',['form','frequency'],(dict(form=k,frequency=v) for k,v in vocab.most_common(5000)))
    result=dict(collection=COL,text_revision=rev,raw_revision=p['raw_revision'],receipts=len(rows),unique_text_hashes=len(seen),unique_bytes=sum(r['bytes'] for r in rows if not r['duplicate_of']),states=dict(counts),latin_candidate_words=total_words,vocabulary_types=len(vocab),scope='local non-commercial; language heuristic, not a linguistic certification; redistribution pending')
    put_json(out/'review-summary.json',result);print(json.dumps(result,ensure_ascii=False,indent=2),flush=True);return result

def main():
    p=argparse.ArgumentParser();p.add_argument('command',choices=['plan','bulk','review','all']);p.add_argument('--root',required=True,type=pathlib.Path);p.add_argument('--workers',type=int,default=4,choices=range(1,9));p.add_argument('--noncommercial-research',action='store_true');p.add_argument('--refresh',action='store_true');args=p.parse_args();root=args.root.resolve()
    if args.command in ('bulk','all') and not args.noncommercial_research: p.error('Bulk requires --noncommercial-research; redistribution is not authorized.')
    if args.command in ('plan','all'):plan(root,args.refresh)
    if args.command in ('bulk','all'):bulk(root,args.workers)
    if args.command in ('review','all'):review(root)
if __name__=='__main__':main()
