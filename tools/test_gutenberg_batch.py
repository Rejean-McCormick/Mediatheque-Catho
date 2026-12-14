import unittest,tempfile,pathlib,tarfile,io,shutil,unittest.mock as mock
import acquire as a
import apply_gutenberg_batch as b

class Tests(unittest.TestCase):
    def test_format_and_apply(self):
        with tempfile.TemporaryDirectory() as d:
            root=pathlib.Path(d); (root/'03_IMPORTS').mkdir();(root/'04_EXPORTS').mkdir()
            records=[]; rows=[];tar=root/'rdf.tar.bz2'
            with tarfile.open(tar,'w:bz2') as t:
                for gid,mime in [('1653','text/plain; charset=utf-8'),('999','audio/mpeg'),('26222','audio/mpeg')]:
                    ext='txt' if gid=='1653' else 'mp3'
                    raw=f'''<rdf:RDF xmlns:rdf="http://www.w3.org/1999/02/22-rdf-syntax-ns#" xmlns:pgterms="http://www.gutenberg.org/2009/pgterms/" xmlns:dcterms="http://purl.org/dc/terms/"><pgterms:ebook rdf:about="ebooks/{gid}"><dcterms:hasFormat><pgterms:file rdf:about="https://www.gutenberg.org/cache/epub/{gid}/pg{gid}.{ext}"><dcterms:format><rdf:Description><rdf:value>{mime}</rdf:value></rdf:Description></dcterms:format></pgterms:file></dcterms:hasFormat></pgterms:ebook></rdf:RDF>'''.encode()
                    member=tarfile.TarInfo(f'cache/epub/{gid}/pg{gid}.rdf');member.size=len(raw);t.addfile(member,io.BytesIO(raw))
                    u=f'https://www.gutenberg.org/ebooks/{gid}'
                    records.append(dict(reference_id='gutenberg-'+gid,gutenberg_id=gid,source_url=u,screen='priority_public_domain_candidate',rights='Public domain in the USA.',languages='en',contributors='creator: Test (1900)',rdf_sha256=a.digest(raw),title='Test',batch_state='audio_not_text' if gid=='26222' else 'proposed_private_admission',document_family='test',edition_evidence=u,credit_review='Test',review_note='test'))
                    r=dict.fromkeys(a.FIELDS,'')|dict(reference_id='gutenberg-'+gid,source='gutenberg',source_url=u,title='Test',language='en',format='txt',catalogue_access='free_catalog',acquisition_url=f'https://gutenberg.pglaf.org/cache/epub/{gid}/pg{gid}.txt',local_storage='review',automated_processing='review',redistribution='review')
                    if gid=='26222':r.update(local_storage='yes',automated_processing='yes',rights_evidence='Edition-specific review for private Canada processing: test',network_evidence='Official generated-content mirror listed at '+b.bulk.MIRROR)
                    rows.append(r)
            a.writecsv(root/'03_IMPORTS/acquisition.csv',a.FIELDS,rows)
            a.writecsv(root/'04_EXPORTS/gutenberg-rights-review.csv',list(records[0]),records)
            data=root/'batch.csv';a.writecsv(data,list(records[0]),records)
            with mock.patch.object(b,'DATA',data):
                original=(root/'03_IMPORTS/acquisition.csv').read_bytes()
                prev=b.apply(root,False,tar);self.assertEqual(prev['counts']['admit_private_processing'],1);self.assertEqual(prev['counts']['text_format_pending'],1);self.assertEqual(original,(root/'03_IMPORTS/acquisition.csv').read_bytes())
                with self.assertRaises(ValueError):b.apply(root,True)
                res=b.apply(root,True,tar);self.assertEqual(res['manifest_changes'],2)
                new=a.csvrows(root/'03_IMPORTS/acquisition.csv');self.assertEqual(new[0]['local_storage'],'yes');self.assertEqual(new[1]['local_storage'],'review');self.assertEqual(new[2]['format'],'audio');self.assertEqual(new[0]['redistribution'],'review');self.assertEqual(b.apply(root,True,tar)['manifest_changes'],0)
                self.assertEqual(len(list((root/'03_IMPORTS').glob('acquisition.before*'))),1)
                # User decision remains protected, including explicit prohibition.
                new[0].update(local_storage='no');a.writecsv(root/'03_IMPORTS/acquisition.csv',a.FIELDS,new)
                self.assertEqual(b.apply(root,True,tar)['manifest_changes'],0)
                self.assertEqual(a.csvrows(root/'03_IMPORTS/acquisition.csv')[0]['local_storage'],'no')

if __name__=='__main__':unittest.main()
