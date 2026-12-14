import unittest,tempfile,pathlib,contextlib,io,sqlite3,math,random
import mesh,stats
class TextometryTests(unittest.TestCase):
    def test_peak_matches_bruteforce(self):
        rng=random.Random(7)
        for n in (1,9,50,215):
            p=sorted(rng.sample(range(n),max(1,n//3)))
            for w in (1,5,50,200,1000):
                count,at=stats.peak(p,n,w);w=min(w,n)
                self.assertEqual(count,max(sum(a<=i<a+w for i in p) for a in range(n-w+1)))
                self.assertEqual(count,sum(at<=i<at+w for i in p))
    def test_dispersion_and_tail(self):
        p=stats.profile({0,200,400},set(),401)
        self.assertEqual(p[0],3);self.assertEqual(p[3],1);self.assertTrue(0<=p[4]<=1)
        self.assertEqual(stats.profile({0,200},set(),400)[4],0)
        self.assertAlmostEqual(stats.profile({0,1},set(),400)[4],.5)
    def test_pairs(self):
        self.assertEqual(stats.cooc({'T01.01':{0},'T01.02':{0}}),[])
        self.assertEqual(stats.cooc({'T01.01':{0,201},'T01.02':{0,202}}),[['T01.01','T01.02',1]])
        self.assertEqual(stats.cooc({'T01.01':{0,1},'T01.02':{0}}),[['T01.01','T01.02',1]])
    def test_percentile(self):
        self.assertEqual(stats.percentile([2,4],8,.5),0)
        self.assertEqual(stats.percentile([2,4],8,.9),2)
    def test_specificity(self):
        try:import scipy
        except ImportError:self.skipTest('optional SciPy absent')
        self.assertAlmostEqual(stats.score(10,2,2,2),math.log10(45))
        self.assertLess(stats.score(10,2,2,0),0)
    def test_full(self):
        with tempfile.TemporaryDirectory() as td,contextlib.redirect_stdout(io.StringIO()):
            root=pathlib.Path(td);med=root/'med';_,_,p,out=mesh.locations(root,med)
            text='VERITAS veritatis veritatem.\r\n\r\nCausa immaculata conceptio.';raw=text.encode();h=mesh.digest(raw);obj=root/'02_STORAGE/catholiccorpus-latin/objects'/h[:2]/(h+'.txt');obj.parent.mkdir(parents=True);obj.write_bytes(raw)
            d=dict(reference_id='a'*32,sha256=h,text_path='fixture.txt',text_url='',raw_url='',source_url='',attribution='Test',rights='research_noncommercial',redistribution='review',bytes=len(raw),word_count=6)
            def rule(i,t,k,l,n=''):return dict(rule_id=str(i),theme_id=t,notion_id=n,expression=k,match_key=k,lemmas=l,frequency='')
            rules=[rule(1,'T01.01','ueritas','veritas'),rule(2,'T01.02','ueritas','veritas'),rule(3,'T01.01','ueritatis','veritas'),rule(4,'T01.01','ueritatem','veritas'),rule(5,'T01.02','causa','causa|causare'),rule(6,'T01.01','immaculata conceptio','','immaculate-conception')]
            with contextlib.closing(mesh.connect(p)) as db:
                mesh.init(db,{'index_version':'test','version':mesh.VERSION},rules,[d]);s,t=mesh.build_matcher(db.execute('SELECT id,match_key FROM rules'));mesh.process(db,root,db.execute('SELECT * FROM documents').fetchone(),s,t)
                original=list(map(tuple,db.execute('SELECT * FROM postings ORDER BY rule,doc')))
            report=stats.build(root,med,100);self.assertTrue(report['complete']);self.assertEqual(report['associations_reused'],6);self.assertEqual(report['matched_single_word_positions'],4)
            self.assertEqual(stats.build(root,med,100)['profiles'],report['profiles'])
            q=stats.query(root,med,'lemma:veritas',1,0,0,0,'density',10,False);self.assertEqual(q[0]['n'],3)
            q=stats.query(root,med,'lemma:causare',1,0,0,0,'density',10,False);self.assertEqual(q[0]['ambiguous'],1)
            rows,parts=stats.detail(root,med,'lemma:veritas',1,100);self.assertEqual([x['form'] for x in rows],['VERITAS','veritatis','veritatem']);self.assertEqual(parts[0]['n'],3)
            rows,parts=stats.detail(root,med,'notion:immaculate-conception',1,100);self.assertEqual(rows[0]['form'],'immaculata conceptio');self.assertEqual(rows[0]['paragraph'],2)
            with contextlib.closing(mesh.connect(p,True)) as db:self.assertEqual(original,list(map(tuple,db.execute('SELECT * FROM postings ORDER BY rule,doc'))))
    def test_partial_resume(self):
        with tempfile.TemporaryDirectory() as td,contextlib.redirect_stdout(io.StringIO()):
            root=pathlib.Path(td);med=root/'med';_,_,p,out=mesh.locations(root,med);docs=[]
            for i,text in enumerate(('veritas est','veritas veritas')):
                raw=text.encode();h=mesh.digest(raw);obj=root/'02_STORAGE/catholiccorpus-latin/objects'/h[:2]/(h+'.txt');obj.parent.mkdir(parents=True,exist_ok=True);obj.write_bytes(raw)
                docs.append(dict(reference_id=str(i)*32,sha256=h,text_path=str(i)+'.txt',text_url='',raw_url='',source_url='',attribution='Test',rights='research_noncommercial',redistribution='review',bytes=len(raw),word_count=2))
            rules=[dict(rule_id='r',theme_id='T01.01',notion_id='',expression='veritas',match_key='ueritas',lemmas='veritas',frequency='3')]
            with contextlib.closing(mesh.connect(p)) as db:
                mesh.init(db,{'index_version':'test','version':mesh.VERSION},rules,docs);s,t=mesh.build_matcher(db.execute('SELECT id,match_key FROM rules'))
                for d in list(db.execute('SELECT * FROM documents')):mesh.process(db,root,d,s,t)
            self.assertFalse(stats.build(root,med,1)['complete'])
            with self.assertRaises(ValueError):stats.query(root,med,'lemma:veritas',1,0,0,0,'density',10,False)
            self.assertTrue(stats.build(root,med,1)['complete'])
            self.assertEqual(sum(r['n'] for r in stats.query(root,med,'lemma:veritas',1,0,0,0,'density',10,False)),3)
            with contextlib.closing(mesh.connect(p)) as db:
                with db:db.execute('UPDATE stat_state SET finalized=0')
            with self.assertRaises(ValueError):stats.query(root,med,'lemma:veritas',1,0,0,0,'density',10,False)
            self.assertTrue(stats.build(root,med,1)['complete'])
    def test_bad_source(self):
        with tempfile.TemporaryDirectory() as td:
            root=pathlib.Path(td);med=root/'med';_,_,p,out=mesh.locations(root,med)
            with self.assertRaises(FileNotFoundError):stats.build(root,med,1)
if __name__=='__main__':unittest.main()
