import os,sys,tempfile,unittest,zipfile,io,json,sqlite3,pathlib,urllib.error
from unittest.mock import Mock
import acquire as a
sys.path.insert(0,os.environ['CATHOLICA_INDEXER_ROOT'])
import indexer
class Tests(unittest.TestCase):
    def setUp(self):self.temp=tempfile.TemporaryDirectory();self.addCleanup(self.temp.cleanup);self.root=pathlib.Path(self.temp.name);self.db=a.init(self.root);self.addCleanup(self.db.close)
    def row(self,id='fixture'):
        p=self.root/'03_IMPORTS'/f'{id}.txt';p.write_text('Responsibility and justice.\n\nLove and truth.',encoding='utf8');return dict.fromkeys(a.FIELDS,'')|dict(reference_id=id,source='newadvent',source_url=f'https://www.newadvent.org/fathers/{id}.htm',title='Example',language='en',format='txt',local_file=p.name,catalogue_access='unknown',local_storage='yes',automated_processing='yes',redistribution='review',rights_evidence='fixture permission',charset='utf-8')
    def manifest(self,rows):p=self.root/'03_IMPORTS/acquisition.csv';a.writecsv(p,a.FIELDS,rows);return p
    def test_plan_and_preserve(self):
        p=self.root/'refs.jsonl';p.write_text('\n'.join(json.dumps(r) for r in [dict(reference_id='eng',source='gutenberg',url='https://www.gutenberg.org/ebooks/1',external_id='1',language='en'),dict(reference_id='fr',source='vatican',url='https://www.vatican.va/fr.htm',language='fr')]),encoding='utf8');a.plan(self.root,p);m=self.root/'03_IMPORTS/acquisition.csv';r=a.csvrows(m);self.assertEqual(len(r),2);self.assertEqual(r[1]['local_storage'],'review');self.assertIn('gutenberg.pglaf.org',r[1]['acquisition_url']);r[1]['rights_evidence']='reviewed';self.manifest(r);a.plan(self.root,p);self.assertEqual(a.csvrows(m)[1]['rights_evidence'],'reviewed')
    def test_approval(self):
        r=self.row();self.assertTrue(a.approved(r));r['local_storage']='review';self.assertFalse(a.approved(r));r['local_storage']='yes';r['catalogue_access']='restricted';self.assertFalse(a.approved(r))
    def test_local_resume_and_dedupe(self):
        m=self.manifest([self.row('a'),self.row('b')]);s=a.acquire(self.root,self.db,indexer,m,False,100,'');self.assertEqual(s['done'],2);self.assertEqual(len(list((self.root/'02_STORAGE').rglob('*.txt'))),1);self.assertEqual(a.acquire(self.root,self.db,indexer,m,False,100,'')['cached'],2);self.assertEqual(a.prepare(self.root,self.db,m)['local_documents'],2);self.assertEqual(len(a.csvrows(self.root/'04_EXPORTS/document-links.csv')),2)
    def test_revocation_and_integrity(self):
        r=self.row();m=self.manifest([r]);a.acquire(self.root,self.db,indexer,m,False,10,'');r['automated_processing']='no';self.manifest([r]);self.assertEqual(a.prepare(self.root,self.db,m)['local_documents'],0);r['automated_processing']='yes';self.manifest([r]);p=next((self.root/'02_STORAGE').rglob('*.txt'));p.write_text('changed');self.assertEqual(a.prepare(self.root,self.db,m)['integrity_errors'],1)
    def test_no_network(self):
        r=a.seed();m=self.manifest([r]);self.assertEqual(a.acquire(self.root,self.db,indexer,m,False,10,'')['network_not_authorized'],1)
    def test_url_guard(self):
        for url,source in [('http://ebible.org/Scriptures/engDRA_vpl.zip','ebible'),('https://www.gutenberg.org/ebooks/1','gutenberg'),('https://evil.test/file','ebible')]:
            with self.assertRaises(PermissionError):a.checked_url(url,source)
        self.assertEqual(a.checked_url(a.BIBLE_DOWNLOAD,'ebible').hostname,'ebible.org')
    def test_vpl(self):
        b=io.BytesIO()
        with zipfile.ZipFile(b,'w') as z:z.writestr('engDRA_vpl.txt','GEN 1:1 In the beginning.\nMAT 1:1 A genealogy.\n')
        self.assertEqual(len(a.bible_verses(b.getvalue(),strict=False)),2)
        with self.assertRaises(ValueError):a.bible_verses(b.getvalue())
    def test_vpl_observed_aliases(self):
        # Reproduce the exact eleven raw codes reported by the Windows run.
        aliases={'1JO':'1JN','2JO':'2JN','3JO':'3JN','EZE':'EZK','JAM':'JAS','JOH':'JHN','JOE':'JOL','MAR':'MRK','NAH':'NAM','PHI':'PHP','SOL':'SNG'}
        reverse={v:k for k,v in aliases.items()}
        raw=io.BytesIO()
        # Synthetic content, real reported book codes and row count.
        data=''.join(f'{reverse.get(book,book)} {n//50+1}:{n%50+1} Fixture text.\n' for i,book in enumerate(sorted(a.BOOKS)) for n in range(491 if i<41 else 490))
        with zipfile.ZipFile(raw,'w',zipfile.ZIP_DEFLATED) as z:z.writestr('engDRA_vpl.txt',data)
        verses=a.bible_verses(raw.getvalue())
        self.assertEqual({v[0] for v in verses},a.BOOKS)
        self.assertEqual(len(verses),35811)
        self.assertEqual(a.VPL_BOOK_ALIASES,aliases)
        r=a.seed();r['local_file']='bible.zip';(self.root/'03_IMPORTS/bible.zip').write_bytes(raw.getvalue());m=self.manifest([r])
        self.assertEqual(a.acquire(self.root,self.db,indexer,m,False,1,'')['done'],1)
        self.assertEqual(a.prepare(self.root,self.db,m)['bible_verses'],35811)
        with open(self.root/'04_EXPORTS/bible-passages.jsonl',encoding='utf8') as f:
            john=next(json.loads(line) for line in f if '"locator": "JHN 1:1"' in line)
        self.assertEqual(john['source_url'],a.BIBLE_ONLINE+'JHN01.htm')
        self.assertEqual(john['reference_id'],a.BIBLE_ID+'-JHN')
    def test_alias_collision_refused(self):
        raw=io.BytesIO()
        with zipfile.ZipFile(raw,'w') as z:z.writestr('test.txt','JOH 1:1 Example.\nJHN 1:1 Duplicate.\n')
        with self.assertRaisesRegex(ValueError,'Duplicate verse locators'):a.bible_verses(raw.getvalue(),strict=False)
    def test_unknown_book_not_admitted(self):
        raw=io.BytesIO()
        data=''.join(f'{"ZZZ" if book=="JHN" else book} {n//50+1}:{n%50+1} Fixture.\n' for book in sorted(a.BOOKS) for n in range(412))
        with zipfile.ZipFile(raw,'w',zipfile.ZIP_DEFLATED) as z:z.writestr('test.txt',data)
        with self.assertRaisesRegex(ValueError,'missing.*JHN.*extra.*ZZZ'):a.bible_verses(raw.getvalue())
    def test_gutenberg_body(self):
        raw=b'License and header\n*** START OF THE PROJECT GUTENBERG EBOOK TEST ***\n\nBook text.\n\n*** END OF THE PROJECT GUTENBERG EBOOK TEST ***\nLicense'
        self.assertEqual(a.gutenberg_body(raw),b'Book text.')
        with self.assertRaises(ValueError):a.gutenberg_body(b'No boundaries')
    def test_full_bible_handoff(self):
        # Synthetic fixture: only shape and handoff tested, not historical text.
        raw=io.BytesIO()
        data=''.join(f'{book} {n//50+1}:{n%50+1} Fixture text.\n' for book in sorted(a.BOOKS) for n in range(412))
        with zipfile.ZipFile(raw,'w',zipfile.ZIP_DEFLATED) as z:z.writestr('engDRA_vpl.txt',data)
        r=a.seed();r['local_file']='bible.zip';(self.root/'03_IMPORTS/bible.zip').write_bytes(raw.getvalue());m=self.manifest([r])
        self.assertEqual(a.acquire(self.root,self.db,indexer,m,False,1,'')['done'],1)
        result=a.prepare(self.root,self.db,m);self.assertEqual(result['bible_books'],73);self.assertEqual(result['bible_verses'],73*412)
        with open(self.root/'04_EXPORTS/bible-passages.jsonl',encoding='utf8') as f:row=json.loads(f.readline())
        self.assertTrue(row['source_url'].endswith('.htm'));self.assertEqual(row['approval'],'approved')
    def test_redirect_and_robots(self):
        n=a.network_client(indexer);n.robot_for=Mock();robot=n.robot_for.return_value;robot.can_fetch.return_value=False
        n.request=Mock();
        with self.assertRaises(PermissionError):a.fetch(n,a.seed())
        n.request.assert_not_called()
        robot.can_fetch.return_value=True;robot.request_rate.return_value=None;robot.crawl_delay.return_value=None
        n.request.side_effect=urllib.error.HTTPError(a.BIBLE_DOWNLOAD,307,'redirect',{'Location':'http://ebible.org/Scriptures/engDRA_vpl.zip'},io.BytesIO())
        with self.assertRaisesRegex(PermissionError,'downgrade'):a.fetch(n,a.seed())
    def test_bulk_admit_preserves_manual_decisions(self):
        import bulk
        r=a.candidate(dict(reference_id='existing',source='gutenberg',url='https://www.gutenberg.org/ebooks/3296',external_id='3296',language='en',access='free_catalog'))
        r['local_storage']='no';m=self.manifest([r])
        self.assertEqual(bulk.admit_seeds(self.root,m)['admitted'],3)
        rows=a.csvrows(m);self.assertEqual(len(rows),4);self.assertEqual(rows[0]['local_storage'],'no')
        self.assertEqual(bulk.admit_seeds(self.root,m)['admitted'],0)
        self.assertTrue(all(x['redistribution']=='review' for x in rows))
    def test_bulk_continues_and_groups_errors(self):
        import bulk
        bad=self.row('bad');bad['local_file']='missing.txt';m=self.manifest([bad,self.row('good')])
        stats=a.acquire(self.root,self.db,indexer,m,False,100,'');self.assertEqual(stats['done'],1);self.assertEqual(stats['errors'],1)
        result=bulk.review(self.root,self.db,m);self.assertEqual(result['errors_by_category'],{'file_missing':1});self.assertEqual(result['states'],{'acquisition_error':1,'acquired_receipt':1})
        self.assertEqual(result['attempt_history_rows'],2)
    def test_bulk_source_pause_does_not_stop_other_source(self):
        from unittest.mock import patch
        def remote(id,source):
            r=self.row(id);r.update(source=source,local_file='',network_evidence='test permission',acquisition_url='https://example.test/'+id);return r
        m=self.manifest([remote('one','newadvent'),remote('two','newadvent'),remote('three','tertullian')])
        with patch.object(a,'fetch',side_effect=[PermissionError('robots disallows access'),(b'Justice and love.','https://example.test/three','utf-8')]):
            stats=a.acquire(self.root,self.db,indexer,m,True,100,'')
        self.assertEqual(stats['source_paused'],1);self.assertEqual(stats['done'],1);self.assertEqual(stats['errors'],1)
    def test_prepare_continues_after_damaged_file(self):
        bad=self.row('a');good=self.row('b');(self.root/'03_IMPORTS/b.txt').write_text('Different text.',encoding='utf8');m=self.manifest([bad,good]);a.acquire(self.root,self.db,indexer,m,False,100,'')
        p=self.root/self.db.execute("SELECT path FROM acquisitions WHERE reference_id='a'").fetchone()[0];p.write_text('damaged')
        stats=a.prepare(self.root,self.db,m);self.assertEqual(stats['prepare_errors'],1);self.assertEqual(stats['local_documents'],1)
    def test_gutenberg_metadata_screen_is_not_approval(self):
        import bulk,tarfile
        r=a.candidate(dict(reference_id='pg',source='gutenberg',url='https://www.gutenberg.org/ebooks/3296',external_id='3296',language='en',access='free_catalog'));m=self.manifest([r]);cat=self.root/'catalog.tar.bz2'
        xml=b'''<rdf:RDF xmlns:rdf="http://www.w3.org/1999/02/22-rdf-syntax-ns#" xmlns:pg="http://www.gutenberg.org/2009/pgterms/" xmlns:dc="http://purl.org/dc/terms/" xmlns:marc="http://id.loc.gov/vocabulary/relators/"><pg:ebook rdf:about="ebooks/3296"><dc:rights>Public domain in the USA.</dc:rights><dc:language><rdf:Description><rdf:value>en</rdf:value></rdf:Description></dc:language><dc:creator><pg:agent><pg:name>Author</pg:name><pg:deathdate>430</pg:deathdate></pg:agent></dc:creator><marc:trl><pg:agent><pg:name>Translator</pg:name><pg:deathdate>1882</pg:deathdate></pg:agent></marc:trl></pg:ebook></rdf:RDF>'''
        with tarfile.open(cat,'w:bz2') as z:
            info=tarfile.TarInfo('cache/epub/3296/pg3296.rdf');info.size=len(xml);z.addfile(info,io.BytesIO(xml))
        self.assertEqual(bulk.gutenberg_review(self.root,m,cat)['states'],{'priority_public_domain_candidate':1});self.assertFalse(a.approved(a.csvrows(m)[0]))
if __name__=='__main__':unittest.main()
