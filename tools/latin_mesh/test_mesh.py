import unittest,tempfile,pathlib,sqlite3,array,collections,contextlib,io
import mesh
from unittest.mock import patch

class Tests(unittest.TestCase):
    def test_fold(self):
        self.assertEqual(mesh.key('Jūstitia VĪTÆ Œ'), 'iustitia uitae oe')
    def test_phrases_and_offsets(self):
        s,t=mesh.build_matcher([{'id':1,'match_key':'conceptio'},{'id':2,'match_key':'immaculata conceptio'},{'id':3,'match_key':'immaculata conceptio mariae'},{'id':4,'match_key':'conceptio'}])
        text='Immaculata conceptio Mariæ. immaculata. conceptio\n\nimmaculata\n\nconceptio.'
        n,h=mesh.scan_text(text,s,t);self.assertEqual(n,7);self.assertEqual(len(h[1])//2,3);self.assertEqual(list(h[1]),list(h[4]));self.assertEqual(len(h[2]),2);self.assertEqual(len(h[3]),2)
        a,b=list(mesh.decode(mesh.encode(h[3]),1))[0];self.assertEqual(text[a:b],'Immaculata conceptio Mariæ')
    def test_posting_roundtrip(self):
        a=array.array('I',[0,3,100,2,250000,4]);self.assertEqual(list(mesh.decode(mesh.encode(a),3)),[(0,3),(100,102),(250000,250004)])
    def test_prefix_and_overlap(self):
        s,t=mesh.build_matcher([{'id':1,'match_key':'a a'},{'id':2,'match_key':'a a a'}]);_,h=mesh.scan_text('a a a a',s,t);self.assertEqual(len(h[1])//2,3);self.assertEqual(len(h[2])//2,2)
    def test_db_resume_integrity_query(self):
        with tempfile.TemporaryDirectory() as td:
            root=pathlib.Path(td);med=root/'med';_,_,p,out=mesh.locations(root,med)
            raw='Veritas. Immaculata conceptio Mariæ. VERITAS'.encode();h=mesh.digest(raw);obj=root/'02_STORAGE/catholiccorpus-latin/objects'/h[:2]/(h+'.txt');obj.parent.mkdir(parents=True);obj.write_bytes(raw)
            d=dict(reference_id='a'*32,sha256=h,text_path='02_corpus_corporum/fixture.txt',text_url='https://example.org/text',raw_url='',source_url='https://example.org',attribution='Test',rights='research_noncommercial',redistribution='review',bytes=len(raw),word_count=5)
            rules=[dict(rule_id='r1',theme_id='T07.01',notion_id='',expression='veritas',match_key='ueritas',lemmas='veritas',frequency='2'),dict(rule_id='r2',theme_id='T14.01',notion_id='immaculate-conception',expression='immaculata conceptio',match_key='immaculata conceptio',lemmas='',frequency='')]
            db=mesh.connect(p)
            try:
                mesh.init(db,{'index_version':'test'},rules,[d]);s,t=mesh.build_matcher(db.execute('SELECT id,match_key FROM rules'));r=db.execute('SELECT * FROM documents').fetchone();self.assertEqual(mesh.process(db,root,r,s,t),3);self.assertEqual(mesh.process(db,root,r,s,t),3);self.assertEqual(db.execute('SELECT sum(n) FROM postings').fetchone()[0],3);mesh.init(db,{'index_version':'test'},rules,[d]);self.assertEqual(db.execute("SELECT count(*) FROM documents WHERE status!='done'").fetchone()[0],0)
                with self.assertRaises(ValueError):mesh.init(db,{'index_version':'other'},rules,[d])
                with contextlib.redirect_stdout(io.StringIO()):report=mesh.export(db,out,p)
                # Explicitly verify closure even on platforms that allow unlinking open databases.
                opened=[]
                original_connect=mesh.connect
                def track_connect(*args,**kwargs):
                    conn=original_connect(*args,**kwargs);opened.append(conn);return conn
                with patch.object(mesh,'connect',side_effect=track_connect),contextlib.redirect_stdout(io.StringIO()):
                    q=mesh.query(root,med,'notion:immaculate-conception',10)
                    mesh.status(root,med)
                self.assertEqual(len(opened),2)
                for conn in opened:
                    with self.assertRaises(sqlite3.ProgrammingError):conn.execute('SELECT 1')
                self.assertEqual(report['occurrences'],3);self.assertTrue(report['complete']);self.assertEqual(len(q),1);self.assertEqual(raw.decode()[q[0]['start_char']:q[0]['end_char']],'Immaculata conceptio')
                obj.write_bytes(b'changed')
                with self.assertRaises(ValueError):mesh.process(db,root,r,s,t)
                self.assertEqual(db.execute('SELECT sum(n) FROM postings').fetchone()[0],3)
            finally:db.close()

if __name__=='__main__':unittest.main()
