"""Latin candidate bank from existing charter IDs, local GF, and corpus vocabulary.
Does not modify GF sources, original corpus, Kristal, or thematic DB. No network.
"""
from __future__ import annotations
import argparse, collections, csv, gzip, hashlib, json, pathlib, re, subprocess, unicodedata, os, sys
HERE=pathlib.Path(__file__).resolve().parent
MARK=re.compile(r'^katholikmarker([0-9]{6})$')
# Only supported GF constructors and literal word arguments. No arbitrary GF commands.
EXPR=re.compile(r'^(?:mkN|mkA|mkV|mkAdv|constN|constA|constV)\s+(?:"[^"\r\n]+"\s*){1,4}(?:(?:masculine|feminine|neuter|True|False)\s*)?$')
WORD=re.compile(r'[^\W\d_]+',re.UNICODE)
CHARTER='urn:kristal:state:charte-universelle'
CHARTER_SHA='4a4758678f636f15825682aa98b3bc2a89720fc5c864ee36c02998502313ed76'

def read_csv(p):
 with p.open(encoding='utf-8-sig',newline='') as f:return list(csv.DictReader(f,delimiter=';'))
def write_csv(p,fields,rows):
 p.parent.mkdir(parents=True,exist_ok=True);t=p.with_suffix(p.suffix+'.tmp')
 with t.open('w',encoding='utf-8-sig',newline='') as f:
  w=csv.DictWriter(f,fields,delimiter=';',extrasaction='ignore');w.writeheader();w.writerows(rows)
 os.replace(t,p)
def write_json(p,obj):
 p.parent.mkdir(parents=True,exist_ok=True);t=p.with_suffix(p.suffix+'.tmp');t.write_text(json.dumps(obj,ensure_ascii=False,indent=2)+'\n',encoding='utf-8');os.replace(t,p)
def sha(p):
 h=hashlib.sha256()
 with p.open('rb') as f:
  for b in iter(lambda:f.read(1024*1024),b''):h.update(b)
 return h.hexdigest()
def norm(s):
 return ''.join(c for c in unicodedata.normalize('NFD',unicodedata.normalize('NFKC',s).casefold().replace('æ','ae').replace('œ','oe')) if not unicodedata.combining(c))
def fold(s):return norm(s).replace('j','i').replace('v','u')
def key(s):return ' '.join(fold(w.group()) for w in WORD.finditer(s))
def valid_form(s):
 return bool(s and all(WORD.fullmatch(x) for x in s.split()) and all('LATIN' in unicodedata.name(c,'') for c in s if c.isalpha()))
def marker(i):return f'cc -table constN "katholikmarker{i:06d}" masculine'
def parse_table(text,ids):
 """A constant-noun table bounds each command. A trailing sentinel detects incomplete output."""
 active=None; seen=set(); tables=collections.defaultdict(list); error_lines=collections.defaultdict(list)
 for raw in text.splitlines():
  line=raw.strip(); field,sep,value=line.rpartition('=>')
  if not sep:
   # e.g. an Adv table may be rendered as `s . libere`
   m=re.fullmatch(r'(s\s*\.\s*)([\wÀ-ÿ]+)',line)
   if m:field,value,sep=m[1],m[2],'.'
   elif active is not None and re.search(r'error|unknown|cannot|not found|not in scope|type mismatch|no overload|syntax',line,re.I):error_lines[active].append(line)
  if not sep:continue
  value=value.strip().strip('"');m=MARK.fullmatch(value)
  if m:
   active=int(m[1]);seen.add(active);continue
  if active in ids and valid_form(value):tables[active].append((field.strip(),norm(value)))
 expected=set(ids)|{max(ids)+1}
 if not expected.issubset(seen):raise RuntimeError(f'GF markers missing: {sorted(expected-seen)}')
 return tables,error_lines

def run_gf(gf,latin,entries,out,chunk_size=24):
 forms={};failures=[];logs=out/'gf-logs';logs.mkdir(parents=True,exist_ok=True)
 # Commands are from validated local data; chunks limit the blast radius of compiler errors.
 items=sorted(entries.items())
 for start in range(0,len(items),chunk_size):
  batch=items[start:start+chunk_size];ids=list(range(start+1,start+len(batch)+1));cmd=['i -retain ParadigmsLat.gf']
  for i,(lemma,expr) in zip(ids,batch):
   if not EXPR.fullmatch(expr):raise ValueError(f'Unsupported GF expression for {lemma}: {expr}')
   cmd.extend((marker(i),'cc -table '+expr))
  cmd.extend((marker(ids[-1]+1),'q'))
  try:
   proc=subprocess.run([str(gf),'--run'],cwd=latin,input='\n'.join(cmd)+'\n',stdout=subprocess.PIPE,stderr=subprocess.PIPE,text=True,encoding='utf-8',errors='replace',timeout=240)
   (logs/f'{start+1:06d}.txt').write_text(proc.stdout+'\n--- stderr ---\n'+proc.stderr,encoding='utf-8')
   if proc.returncode:raise RuntimeError(f'GF exit {proc.returncode}')
   tables,errs=parse_table(proc.stdout,ids)
   for i,(lemma,expr) in zip(ids,batch):
    vals=tables.get(i,[])
    # A failed or unexpectedly empty table is never represented as a successful generation.
    if errs.get(i) or not vals:failures.append(dict(lemma=lemma,error='; '.join(errs.get(i,[])) or 'empty GF table',batch=start+1));continue
    forms[lemma]=vals
  except (RuntimeError,subprocess.TimeoutExpired) as e:
   failures.extend(dict(lemma=l,error=str(e),batch=start+1) for l,_ in batch)
   if start==0:raise RuntimeError('First GF batch failed; inspect gf-logs. No bank published.') from e
  print(f'GF {start+len(batch)}/{len(items)}: {len(forms)} tables, {len(failures)} errors',flush=True)
 return forms,failures

def build(root,gfroot,chunk):
 source=root/'04_EXPORTS/catholiccorpus-latin';out=root/'04_EXPORTS/latin-lexicon-v01';out.mkdir(parents=True,exist_ok=True)
 gf=gfroot/'gf-3.12-windows/gf.exe';latin=gfroot/'gf-rgl/src/latin'
 for p in (gf,latin/'ParadigmsLat.gf',latin/'DictLat.gf',source/'latin-vocabulary.csv.gz',source/'review-summary.json'):
  if not p.is_file():raise FileNotFoundError(p)
 expected=json.loads((HERE/'source-receipt.json').read_text())
 for name,digest in expected['gf_files'].items():
  if sha(latin/name)!=digest:raise RuntimeError('GF source differs from diagnostic: '+name)
 if sha(source/'latin-vocabulary.csv.gz')!=expected['vocabulary_sha256']:raise RuntimeError('Vocabulary differs from diagnostic; regenerate or review seed bank first')
 seeds=read_csv(HERE/'seeds.csv');phrases=read_csv(HERE/'phrases.csv');entries={}
 for r in seeds:
  if r['gf_expression']:
   if r['lemma'] in entries and entries[r['lemma']]!=r['gf_expression']:raise ValueError('Conflicting paradigms')
   entries[r['lemma']]=r['gf_expression']
 tables,errors=run_gf(gf,latin,entries,out,chunk)
 write_csv(out/'gf-errors.csv',['lemma','error','batch'],errors)
 # Count each folded spelling once in vocabulary (the corpus inventory retains i/j and u/v).
 wanted={key(r['lemma']) for r in seeds};wanted.update(key(v) for vals in tables.values() for _,v in vals)
 wanted.update(key(r['expression']) for r in phrases if ' ' not in r['expression'])
 freq=collections.Counter()
 with gzip.open(source/'latin-vocabulary.csv.gz','rt',encoding='utf-8-sig',newline='') as f:
  for r in csv.DictReader(f,delimiter=';'):
   k=key(r['form'])
   if k in wanted:freq[k]+=int(r['frequency'])
 forms=[]
 for r in seeds:
  l=r['lemma'];t=r['theme_id'];n=r['notion_id'];vals=tables.get(l,[])
  # Keep the manually selected spelling even when GF's dictionary spelling differs.
  for field,v,origin in [(f,v,'gf_table') for f,v in vals]+[('',''+l,'editorial_lemma')]:
   k=key(v)
   if not k:continue
   forms.append(dict(theme_id=t,notion_id=n,lemma=l,expression=v,match_key=k,grammar_slot=field,origin=origin,paradigm=r['gf_expression'],frequency=freq[k] if ' ' not in k else '',observed='yes' if freq[k] else 'unmeasured' if ' ' in k else 'no'))
 for r in phrases:
  k=key(r['expression']);forms.append(dict(theme_id=r['theme_id'],notion_id=r['notion_id'],lemma='',expression=r['expression'],match_key=k,grammar_slot='',origin=r['origin'],paradigm='',frequency=freq[k] if ' ' not in k else '',observed='unmeasured' if ' ' in k else 'yes' if freq[k] else 'no'))
 # Distinct target + normalized form; preserve grammar evidence separately.
 groups=collections.defaultdict(list)
 for r in forms:groups[(r['theme_id'],r['notion_id'],r['match_key'])].append(r)
 bank=[];ambig=collections.defaultdict(set)
 for (t,n,k),vals in sorted(groups.items()):
  if vals[0]['observed']=='no':continue
  rid=hashlib.sha256(f'la|{t}|{n}|{k}'.encode()).hexdigest()[:24]
  bank.append(dict(rule_id=rid,theme_id=t,notion_id=n,language='la',expression=vals[0]['expression'],kind='notion_label_candidate' if n else 'lexical_candidate',match_key=k,frequency=vals[0]['frequency'],observed=vals[0]['observed'],lemmas='|'.join(sorted({v['lemma'] for v in vals if v['lemma']}))))
  ambig[k].add('notion:'+n if n else t)
 counts=collections.Counter(r['theme_id'] for r in bank if r['theme_id'] and not r['notion_id']);notions=collections.Counter(r['notion_id'] for r in bank if r['notion_id'])
 write_csv(out/'form-evidence.csv',list(forms[0]),forms);write_csv(out/'lexicon.csv',list(bank[0]),bank)
 write_csv(out/'theme-coverage.csv',['theme_id','rules'],[dict(theme_id=f'T{d:02d}.{i:02d}',rules=counts[f'T{d:02d}.{i:02d}']) for d in range(1,17) for i in range(1,9)])
 write_csv(out/'notion-coverage.csv',['notion_id','rules'],[dict(notion_id=n,rules=notions[n]) for n in sorted({r['notion_id'] for r in seeds+phrases if r['notion_id']})])
 write_csv(out/'ambiguous-forms.csv',['match_key','targets','target_count','frequency'],[dict(match_key=k,targets='|'.join(sorted(v)),target_count=len(v),frequency=freq[k]) for k,v in sorted(ambig.items()) if len(v)>1])
 report=dict(charter_ref=CHARTER,charter_version='0.1.0',previous_charter_sha=CHARTER_SHA,language='la',bank_sha256=sha(out/'lexicon.csv'),source_revision=json.loads((source/'review-summary.json').read_text())['text_revision'],seed_associations=len(seeds),distinct_seeds=len({r['lemma'] for r in seeds}),gf_requested=len(entries),gf_success=len(tables),gf_errors=len(errors),evidence_rows=len(forms),rules=len(bank),observed_single_word_rules=sum(r['observed']=='yes' for r in bank),unmeasured_phrase_rules=sum(r['observed']=='unmeasured' for r in bank),covered_themes=len(counts),covered_notions=len(notions),ambiguous_keys=sum(len(v)>1 for v in ambig.values()),normalization='NFKC + casefold + ligatures + accent removal + j/i and v/u matching',note='Candidate mesh only. Phrase frequencies require scanning. GF errors retained. Not an indexed corpus or native indexer integration; no text or rights redistribution.')
 write_json(out/'report.json',report);print(json.dumps(report,indent=2,ensure_ascii=False));return report
if __name__=='__main__':
 p=argparse.ArgumentParser();p.add_argument('--root',type=pathlib.Path,required=True);p.add_argument('--gf-root',type=pathlib.Path,required=True);p.add_argument('--chunk',type=int,default=24);a=p.parse_args();build(a.root.resolve(),a.gf_root.resolve(),max(1,min(a.chunk,100)))
