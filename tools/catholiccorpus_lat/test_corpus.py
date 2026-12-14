import pathlib,tempfile,unittest,collections,json,unittest.mock as mock
import corpus as c

LATIN=('Quod enim Deus est veritas, quia eius sapientia atque caritas omnibus hominibus manifesta est. '
       'Haec autem sunt verba quae dicuntur in ecclesia; qui credit et quod amat, sicut Dominus dicit. ')*10
ENGLISH=('This is the English language and these are the words that you should have with you. ')*10
META={'license':'Non-commercial use permitted; CC-BY for software components','license_details':'Corpus Corporum permits non-commercial use of TEI XML text data for research.','source_url':'https://mlat.uzh.ch','attribution_text':'Corpus Corporum, University of Zurich'}
TR='a'*40;RR='b'*40
class Tests(unittest.TestCase):
    def fixtures(self):
        texts={'extracted/'+c.COL+'/'+x+'.txt':100 for x in ('A/a','A/b','B/c','C/d','D/e','E/f')}
        texts['17_modern_magisterium/x.txt']=100
        raws={c.COL+'/'+x+'.xml':200 for x in ('A/a','A/b','B/c','C/d','E/f')}
        raws[c.COL+'/E/f.pdf']=100
        root=c.COL+'/_source.json';nested=c.COL+'/B/_source.json';specific=c.COL+'/C/d.xml_source.json'
        raws.update({root:100,nested:100,specific:100})
        meta={root:META,nested:{'license':'All rights reserved'},specific:{'license':'unknown'}}
        return texts,raws,meta
    def test_mapping_and_licenses(self):
        t,r,m=self.fixtures();rows=c.make_rows(t,r,m);self.assertEqual(len(rows),6)
        self.assertEqual(collections.Counter(x['state'] for x in rows),{'ready_nc':2,'rights_pending':2,'source_mapping_pending':2})
        self.assertEqual(c.make_rows(t,r,{})[0]['state'],'rights_pending')
    def test_path_guard(self):
        self.assertIsNone(c.split_col('../'+c.COL+'/x.txt'));self.assertIsNone(c.split_col('17_modern_magisterium/'+c.COL+'/x.txt'))
        self.assertEqual(c.split_col(c.COL+'/x.txt'),'x.txt')
    def test_language(self):
        self.assertEqual(c.lang_screen(LATIN)['language_state'],'latin_candidate')
        self.assertEqual(c.lang_screen(ENGLISH)['language_state'],'language_review')
        self.assertEqual(c.lang_screen('ἀρχὴ λόγος θεός '*100)['language_state'],'mixed_or_non_latin_script')
        self.assertEqual(c.lang_screen('Amen')['language_state'],'short_or_empty')
        self.assertEqual(c.norm('ÆTÉRNA'),'aeterna')
    def test_research_not_redistribution(self):
        self.assertEqual(c.source_license(META),'research_noncommercial')
        self.assertEqual(c.source_license({'license':'CC BY 4.0','license_details':'permission required'}),'review')
        self.assertEqual(c.source_license({'license':'MIT'}),'review')
    def test_bulk_review_resume(self):
        with tempfile.TemporaryDirectory() as d:
            root=pathlib.Path(d);data,out=c.locations(root);source=root/'sample.txt';source.write_text(LATIN,encoding='utf-8');size=source.stat().st_size
            t,r,m=self.fixtures();rows=c.make_rows(t,r,m)
            for x in rows:x.update(size=size,redistribution='review',text_url=c.link(c.TEXT,TR,x['text_path']),raw_url=c.link(c.RAW,RR,x['raw_path']) if x['raw_path'] else '')
            p=dict(text_repo=c.TEXT,raw_repo=c.RAW,collection=c.COL,text_revision=TR,raw_revision=RR,rows=rows)
            c.put_json(out/'plan.json',p)
            download=mock.Mock(return_value=str(source))
            with mock.patch.object(c,'sdk',return_value=(None,download)):
                b=c.bulk(root,2);self.assertEqual(b['states'],{'done':2});self.assertEqual(download.call_count,2)
                b=c.bulk(root,2);self.assertEqual(b['states'],{'cached':2});self.assertEqual(download.call_count,2)
            result=c.review(root);self.assertEqual(result['receipts'],2);self.assertEqual(result['unique_text_hashes'],1);self.assertEqual(result['states']['unique_latin_candidates'],1);self.assertEqual(result['latin_candidate_words'],len(list(c.words(LATIN))))
            self.assertTrue((out/'latin-vocabulary.csv.gz').exists())
            obj=next((data/'objects').rglob('*.txt'));obj.write_bytes(b'corrupt')
            self.assertEqual(c.review(root)['receipts'],0)
    def test_pause(self):
        with tempfile.TemporaryDirectory() as d:
            root=pathlib.Path(d);_,out=c.locations(root);t,r,m=self.fixtures();rows=c.make_rows(t,r,m)
            for x in rows:x['redistribution']='review'
            c.put_json(out/'plan.json',dict(text_repo=c.TEXT,raw_repo=c.RAW,collection=c.COL,text_revision=TR,raw_revision=RR,rows=rows))
            err=RuntimeError('rate limit');err.response=type('Response',(),{'status_code':429})()
            with mock.patch.object(c,'sdk',return_value=(None,mock.Mock(side_effect=err))):
                b=c.bulk(root,1);self.assertTrue(b['paused']);self.assertEqual(b['attempted'],1)
if __name__=='__main__':unittest.main()
