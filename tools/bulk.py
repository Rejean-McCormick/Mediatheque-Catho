"""Batch triage and explicit, edition-scoped seed admissions. Never blanket approve."""
import json,re,urllib.parse
from collections import Counter
import acquire as a

# Catalog records individually checked; ordinary literary copyright term in Canada.
# Redistribution remains review; no permission inferred for other records or editions.
# 16772 excluded from initial admission: additional writings/editorial content needs review.
SEEDS={
 '3296': ('The Confessions of St. Augustine','Augustine of Hippo','E. B. Pusey (1800–1882), translator'),
 '26222': ('The Imitation of Christ','Thomas à Kempis','William Benham (1831–1910), translator'),
 '19690': ('Apologia pro vita sua','John Henry Newman','John Henry Newman (1801–1890), author, original English'),
 '8120': ('The Life of St. Teresa of Jesus','Teresa of Ávila','David Lewis (1814–1895), translator'),
}
CANADA='https://cda-cb.gc.ca/en/unlocatable-owners/general-information-0'
MIRROR='https://www.gutenberg.org/MIRRORS.ALL; https://www.gutenberg.org/policy/robot_access.html'
def pgid(r):
    p=urllib.parse.urlsplit(r.get('source_url',''));m=re.fullmatch(r'/ebooks/([1-9][0-9]*)/?',p.path)
    return m[1] if r.get('source')=='gutenberg' and p.scheme=='https' and p.hostname in ('www.gutenberg.org','gutenberg.org') and not p.query and not p.fragment and m else None

def admit_seeds(root,manifest):
    rows=a.csvrows(manifest); existing={pgid(r):r for r in rows if pgid(r)};count=Counter()
    for gid,(title,author,credits) in SEEDS.items():
        r=existing.get(gid)
        if r is None:
            r=dict.fromkeys(a.FIELDS,'')|dict(reference_id='gutenberg-'+gid,source='gutenberg',source_url=f'https://www.gutenberg.org/ebooks/{gid}',title=title,author=author,language='en',format='txt',catalogue_access='free_catalog',local_storage='review',automated_processing='review',redistribution='review',acquisition_url=f'https://gutenberg.pglaf.org/cache/epub/{gid}/pg{gid}.txt');rows.append(r)
        # Do not override even a partial manual decision, different URL, or explicit prohibition.
        expected=f'https://gutenberg.pglaf.org/cache/epub/{gid}/pg{gid}.txt'
        if r.get('language')!='en' or r.get('local_file') or r.get('acquisition_url')!=expected or r.get('format')!='txt' or r.get('catalogue_access') not in ('free_catalog','unknown','') or any(r.get(k) not in ('','review') for k in ('local_storage','automated_processing','redistribution')) or r.get('rights_evidence') or r.get('network_evidence'):
            count['preserved_existing_decision']+=1;continue
        r.update(local_storage='yes',automated_processing='yes',redistribution='review',rights_evidence=f"Edition-specific review for private Canada processing: {r['source_url']} states English and US public domain; {credits}. Ordinary Canadian copyright term already expired before 2022 extension: {CANADA}. No global redistribution decision.",network_evidence='Official generated-content mirror listed at '+MIRROR)
        count['admitted']+=1
    a.writecsv(manifest,a.FIELDS,rows);a.report(dict(count));return count

def review(root,db,manifest):
    rows=a.csvrows(manifest);jobs={r['reference_id']:r for r in db.execute('SELECT * FROM acquisitions')};haslog=db.execute("SELECT 1 FROM sqlite_master WHERE type='table' AND name='attempt_log'").fetchone();events=list(db.execute('SELECT * FROM attempt_log ORDER BY rowid')) if haslog else [];last={e['reference_id']:e for e in events};out=[];groups=Counter();errors=[]
    for r in rows:
        j=jobs.get(r['reference_id']);ev=last.get(r['reference_id']);category='';detail=''
        if r.get('local_storage')=='no' or r.get('automated_processing')=='no' or r.get('catalogue_access')=='restricted':state='excluded_rights'
        elif not a.approved(r):state='rights_or_format_pending'
        elif not (r.get('local_file') or r.get('acquisition_url')):state='url_pending'
        elif not r.get('local_file') and not r.get('network_evidence'):state='network_permission_pending'
        elif j and j['status']=='done' and j['requested_url']==(r.get('local_file') or r.get('acquisition_url')) and j['source_url']==r['source_url'] and j['format']==r['format']:
            state='acquired_receipt';p=root/j['path']
            if not p.is_file() or p.stat().st_size!=j['bytes']:state='integrity_review'
        elif j and j['status']=='error':state='acquisition_error'
        else:state='ready'
        if ev and ev['status']=='error':category=ev['category'];detail=ev['detail']
        elif j and j['status']=='error':category='legacy_error';detail=j['detail']
        q=dict(reference_id=r['reference_id'],source=r['source'],title=r['title'],source_url=r['source_url'],acquisition_url=r['acquisition_url'],format=r['format'],state=state,error_category=category,detail=detail,local_storage=r['local_storage'],automated_processing=r['automated_processing'],redistribution=r['redistribution'])
        groups[(r['source'],state)]+=1;out.append(q)
        if category:errors.append(q)
    dest=root/'04_EXPORTS';fields='reference_id source title source_url acquisition_url format state error_category detail local_storage automated_processing redistribution'.split()
    a.writecsv(dest/'bulk-queue.csv',fields,out);a.writecsv(dest/'bulk-errors.csv',fields,errors)
    a.writecsv(dest/'bulk-by-source.csv',['source','state','count'],[dict(source=k[0],state=k[1],count=v) for k,v in sorted(groups.items())])
    a.writecsv(dest/'bulk-attempt-history.csv','run_id reference_id source status category detail observed_at'.split(),[dict(e) for e in events]);summary={'manifest_rows':len(rows),'states':dict(Counter(q['state'] for q in out)),'errors_by_category':dict(Counter(q['error_category'] for q in errors)),'attempt_history_rows':len(events),'note':'Acquired receipt is not a complete text or rights audit. Prepare verifies hashes; no redistribution.'};a.atomic(dest/'bulk-report.json',json.dumps(summary,indent=2).encode());a.report(summary);return summary

def gutenberg_review(root,manifest,catalog):
    """Read an official local per-book RDF tar archive, never extract paths or approve rights."""
    import tarfile,xml.etree.ElementTree as ET
    from pathlib import Path
    ns={'pg':'http://www.gutenberg.org/2009/pgterms/','dc':'http://purl.org/dc/terms/','rdf':'http://www.w3.org/1999/02/22-rdf-syntax-ns#','marc':'http://id.loc.gov/vocabulary/relators/'}
    ids={pgid(r):r for r in a.csvrows(manifest) if pgid(r)};found={};path=Path(catalog)
    with tarfile.open(path,'r|*') as archive:
        for member in archive:
            m=re.search(r'(?:^|/)pg([1-9][0-9]*)\.rdf$',member.name)
            if not m or m[1] not in ids or not member.isfile():continue
            gid=m[1]
            if gid in found:found[gid]={'screen':'duplicate_catalog_entry'};continue
            if member.size>4*1024*1024:found[gid]={'screen':'metadata_size_limit'};continue
            try:
                data=archive.extractfile(member).read();doc=ET.fromstring(data);book=doc.find('pg:ebook',ns)
                if book is None or book.get('{'+ns['rdf']+'}about') not in ('ebooks/'+gid,'https://www.gutenberg.org/ebooks/'+gid):raise ValueError('RDF ID mismatch')
                rights=book.findtext('dc:rights','',ns);langs=[e.text or '' for e in book.findall('dc:language//rdf:value',ns)];people=[];unknown=False;creator=False
                for child in book:
                    role=child.tag.split('}')[-1]
                    if child.tag not in ('{'+ns['dc']+'}creator','{'+ns['dc']+'}contributor') and not child.tag.startswith('{'+ns['marc']+'}'):continue
                    creator=creator or role=='creator'
                    agents=child.findall('pg:agent',ns)
                    if not agents:unknown=True
                    for agent in agents:
                        name=agent.findtext('pg:name','',ns);death=agent.findtext('pg:deathdate','',ns);people.append((role,name,death))
                        if not name or not re.fullmatch(r'\d{1,4}',death) or int(death)>1971:unknown=True
                old=bool(people) and creator and not unknown
                status='review_contributors_or_dates'
                if rights.strip().lower().rstrip('.')!='public domain in the usa':status='review_rights'
                elif set(langs)!={'en'}:status='review_language'
                elif old:status='priority_public_domain_candidate'
                found[gid]=dict(screen=status,rights=rights,languages='; '.join(langs),contributors='; '.join(f'{r}: {n} ({d or "unknown"})' for r,n,d in people),rdf_sha256=a.digest(data))
            except (ET.ParseError,ValueError) as e:found[gid]=dict(screen='metadata_parse_error',detail=str(e))
    out=[]
    for gid,r in ids.items():
        out.append(dict(reference_id=r['reference_id'],gutenberg_id=gid,title=r['title'],source_url=r['source_url'])|found.get(gid,{'screen':'not_found_in_catalog'}))
    fields='reference_id gutenberg_id title source_url screen rights languages contributors rdf_sha256 detail'.split();a.writecsv(root/'04_EXPORTS/gutenberg-rights-review.csv',fields,out)
    result={'gutenberg_records':len(ids),'states':dict(Counter(r['screen'] for r in out)),'note':'Metadata screen only; unlisted translators/editors and edition-specific rights still require verification. No manifest permissions changed.'};a.report(result);return result
