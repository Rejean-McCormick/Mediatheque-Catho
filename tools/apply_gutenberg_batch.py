"""Edition-scoped batch proposal from the supplied diagnostic. No network or DB writes."""
import argparse, collections, pathlib, sqlite3, re, tarfile, urllib.parse, xml.etree.ElementTree as ET
import acquire as a
import bulk

DATA=pathlib.Path(__file__).with_name('gutenberg-batch-review.csv')
KEYS=('reference_id','gutenberg_id','source_url','screen','rights','languages','contributors','rdf_sha256','title')

def audit_formats(catalog, batch):
    """Read relevant RDF members only, with bounded size and no archive extraction."""
    ns={'pg':'http://www.gutenberg.org/2009/pgterms/','dc':'http://purl.org/dc/terms/','rdf':'http://www.w3.org/1999/02/22-rdf-syntax-ns#'}
    expected={r['gutenberg_id']:r for r in batch}; found={}
    with tarfile.open(catalog,'r|*') as archive:
        for member in archive:
            m=re.search(r'(?:^|/)pg([1-9][0-9]*)\.rdf$',member.name)
            if not m or m[1] not in expected or not member.isfile():continue
            gid=m[1]
            if gid in found:found[gid]=('duplicate_rdf','','');continue
            if member.size>4*1024*1024:found[gid]=('rdf_size_limit','','');continue
            data=archive.extractfile(member).read()
            if a.digest(data)!=expected[gid]['rdf_sha256']:found[gid]=('rdf_sha_mismatch','','');continue
            try:
                doc=ET.fromstring(data); book=doc.find('pg:ebook',ns)
                if book is None or book.get('{'+ns['rdf']+'}about') not in ('ebooks/'+gid,'https://www.gutenberg.org/ebooks/'+gid):raise ValueError('RDF ID mismatch')
                txt=[]; mime=set()
                for f in book.findall('dc:hasFormat/pg:file',ns):
                    url=f.get('{'+ns['rdf']+'}about',''); vals=[(e.text or '').lower() for e in f.findall('dc:format//rdf:value',ns)];mime.update(vals)
                    u=urllib.parse.urlsplit(url)
                    if u.scheme in ('http','https') and u.hostname in ('www.gutenberg.org','gutenberg.org') and re.fullmatch(r'(?:pg)?'+gid+r'(?:-[0-9]+)?\.txt(?:\.utf-?8)?',u.path.rsplit('/',1)[-1],re.I) and any(v.startswith('text/plain') for v in vals):txt.append(url)
                found[gid]=('plain_text_listed' if txt else 'plain_text_not_confirmed',' | '.join(sorted(set(txt))),' | '.join(sorted(mime)))
            except (ET.ParseError,ValueError):found[gid]=('rdf_parse_error','','')
    return {g:found.get(g,('rdf_missing','','')) for g in expected}

def apply(root,execute=False,catalog=None):
    manifest=root/'03_IMPORTS/acquisition.csv'
    review=root/'04_EXPORTS/gutenberg-rights-review.csv'
    original=manifest.read_bytes()
    rows=a.csvrows(manifest); local=a.csvrows(review); batch=a.csvrows(DATA)
    counts=collections.Counter(); decisions=[]
    for collection,key in [(rows,'reference_id'),(local,'gutenberg_id'),(batch,'gutenberg_id')]:
        if len({r[key] for r in collection})!=len(collection):raise ValueError('Duplicate ID in '+key)
    byref={r['reference_id']:r for r in rows}; byid={r['gutenberg_id']:r for r in local}
    if execute and catalog is None:raise ValueError('--catalog required to apply the batch with format verification')
    formats=audit_formats(catalog,batch) if catalog else {}
    if formats:
        a.writecsv(root/'04_EXPORTS/gutenberg-format-audit.csv',['gutenberg_id','format_state','text_urls','mime_types'],[dict(gutenberg_id=g,format_state=v[0],text_urls=v[1],mime_types=v[2]) for g,v in formats.items()])
    for b in batch:
        gid=b['gutenberg_id']; state=b['batch_state']; r=byref.get(b['reference_id']); obs=byid.get(gid)
        action='no_change'
        if state not in ('proposed_private_admission','audio_not_text'):
            counts[state]+=1
        elif not r or not obs or any(obs.get(k)!=b.get(k) for k in KEYS) or bulk.pgid(r)!=gid or r['source_url']!=b['source_url'] or r['language']!='en':
            action='metadata_mismatch';counts[action]+=1
        else:
            expected=f'https://gutenberg.pglaf.org/cache/epub/{gid}/pg{gid}.txt'
            if state=='audio_not_text':
                if r['format']=='audio' and not r['acquisition_url']:action='already_audio'
                elif (r['format']=='txt' and r['acquisition_url']==expected and not r['local_file'] and r['redistribution']=='review' and r['local_storage']=='yes' and r['automated_processing']=='yes' and r['rights_evidence'].startswith('Edition-specific review for private Canada processing:') and r['network_evidence']=='Official generated-content mirror listed at '+bulk.MIRROR):
                    dbpath=root/'01_DB/acquisition.sqlite'
                    has_success=False
                    if dbpath.is_file():
                        with sqlite3.connect(dbpath.as_uri()+'?mode=ro',uri=True) as db:
                            if db.execute("SELECT 1 FROM sqlite_master WHERE type='table' AND name='acquisitions'").fetchone():
                                has_success=bool(db.execute("SELECT 1 FROM acquisitions WHERE reference_id=? AND status='done'",(r['reference_id'],)).fetchone())
                    if has_success:action='preserve_success'
                    else:
                        r.update(format='audio',acquisition_url='')
                        action='correct_audio_format'
                else:action='preserve_manual_or_changed'
            elif formats and formats[gid][0]!='plain_text_listed':action='text_format_pending'
            elif (r['format']=='txt' and r['acquisition_url']==expected and not r['local_file'] and r['catalogue_access'] in ('free_catalog','unknown','') and all(r[k] in ('','review') for k in ('local_storage','automated_processing','redistribution')) and not r['rights_evidence'] and not r['network_evidence'] and obs['screen']=='priority_public_domain_candidate' and obs['rights'].strip().lower().rstrip('.')=='public domain in the usa' and obs['languages']=='en'):
                r.update(local_storage='yes',automated_processing='yes',redistribution='review',rights_evidence=f"Edition-specific proposal for private Canadian processing, 2026-12-11. {b['edition_evidence']}; {b['credit_review']}; Gutenberg RDF SHA-256 {b['rdf_sha256']}; {bulk.CANADA}. Ordinary literary term assessment, not a global redistribution decision. Original ebook license retained.",network_evidence='Official generated-content mirror listed at '+bulk.MIRROR)
                action='admit_private_processing'
            else:action='preserve_manual_or_changed'
            counts[action]+=1
        decisions.append(dict(reference_id=b['reference_id'],gutenberg_id=gid,title=b['title'],batch_state=state,action=action,document_family=b['document_family'],review_note=b['review_note'],edition_evidence=b['edition_evidence'],credit_review=b['credit_review']))
    changed=counts['admit_private_processing']+counts['correct_audio_format']
    if execute and changed:
        if manifest.read_bytes()!=original:raise RuntimeError('Manifest changed concurrently; no changes applied')
        backup=root/'03_IMPORTS'/('acquisition.before-gutenberg-'+a.digest(original)[:16]+'.csv')
        if not backup.exists():a.atomic(backup,original)
        a.writecsv(manifest,a.FIELDS,rows)
    out=root/'04_EXPORTS'/'gutenberg-batch-decisions.csv'
    a.writecsv(out,list(decisions[0]),decisions)
    result={'mode':'applied' if execute else 'preview','reviewed_records':len(batch),'counts':dict(counts),'manifest_changes':changed if execute else 0,'format_audit':dict(collections.Counter(v[0] for v in formats.values())),'note':'Only selected matching editions. No redistribution approval, no network, no deletion. Other records remain pending.'}
    a.report(result);return result

if __name__=='__main__':
    p=argparse.ArgumentParser();p.add_argument('--root',type=pathlib.Path,required=True);p.add_argument('--apply',action='store_true');p.add_argument('--catalog',type=pathlib.Path);args=p.parse_args();apply(args.root.resolve(),args.apply,args.catalog)
